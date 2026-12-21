"""Kiểm phần riêng của nguồn hplt3_vi: đổi jsonl.zst sang parquet, luật làm sạch, meta của adapter, hồ sơ, vân tay và lớp lọc rác web."""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vi_corpus.common.registry import SOURCES
from vi_corpus.common.schema import text_sha256
from vi_corpus.fineweb2 import junk
from vi_corpus.hplt3.clean import clean_hplt3
from vi_corpus.hplt3.convert import convert_file, iter_lines
from vi_corpus.hplt3.spam import is_brand_host, is_injected_spam, is_keyword_stuffed, is_machine_translated, is_noise_injected, is_tag_page, is_vni_mojibake
from vi_corpus.pipeline import content
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY, RunConfig
from vi_corpus.pipeline.ingest import iter_row_group_source
from vi_corpus.pipeline.runner import stage_params


def _record(i: int, text: str) -> dict:
    """Một bản ghi giả theo cấu trúc HPLT 3.0."""
    return {"id": f"id{i}", "u": f"http://a.vn/{i}", "ts": "2024-10-16T06:26:43Z", "crawl_id": "CC-MAIN-2024-42", "doc_scores": [7.9, 10],
            "web-register": {"IN": 0.1, "IP": 0.9, "it": 0.9}, "cluster_size": 2, "text": text, "xml": "<doc/>", "pii": []}


def _write_zst(path, records) -> None:
    """Ghi file jsonl.zst."""
    with pa.output_stream(str(path), compression="zstd") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8"))


def test_convert_keeps_every_row_in_order_and_adapter_reads_it(tmp_path):
    """Parquet giữ đủ dòng đúng thứ tự; meta có url / date / dump / id / wds / register / cluster; băm là của chữ gốc."""
    raw = tmp_path / "raw" / "hplt3_vi"
    raw.mkdir(parents=True)
    texts = [f"Tiêu đề {i}\n-\nNội dung bài viết số {i}." for i in range(2500)]
    _write_zst(raw / "7_1.jsonl.zst", [_record(i, t) for i, t in enumerate(texts)])
    assert convert_file(raw / "7_1.jsonl.zst", tmp_path / "interim" / "hplt3_vi" / "7_1.parquet") == 2500
    table = pq.read_table(tmp_path / "interim" / "hplt3_vi" / "7_1.parquet")
    assert table["id"].to_pylist() == [f"id{i}" for i in range(2500)] and "xml" not in table.column_names
    read = lambda shard: list(iter_row_group_source(SOURCES["hplt3_vi"], tmp_path, RunConfig(mix={"hplt3_vi": 1}, shard=shard)))  # noqa: E731
    rec = read(None)[0]
    assert rec["text"] == "Tiêu đề 0\nNội dung bài viết số 0."
    assert rec["source_sha256"] == text_sha256(texts[0])
    assert json.loads(rec["meta"]) == {"url": "http://a.vn/0", "date": "2024-10-16T06:26:43Z", "dump": "CC-MAIN-2024-42", "id": "id0",
                                       "wds": 7.9, "register": "IP", "cluster": 2}
    parts = [r["doc_id"] for i in range(2) for r in read((i, 2))]
    assert len(parts) == len(set(parts)) == 2500


def test_truncated_file_is_an_error_unless_allowed(tmp_path):
    """File cụt phải báo lỗi; chỉ mẫu thử mới được đọc phần trọn vẹn."""
    path = tmp_path / "x.jsonl.zst"
    _write_zst(path, [_record(i, "chữ " * 50 + str(i)) for i in range(2000)])
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    with pytest.raises((OSError, ValueError)):
        list(iter_lines(path))
    list(iter_lines(path, allow_truncated=True))


def test_clean_rules_of_hplt3():
    """Khung bình luận, chỗ trống khuôn trang và email bị Cloudflare che; câu chứa cùng cụm từ thì giữ."""
    text = "\n".join(["Quạt trần", "Chưa có đánh giá nào.", "0 nhận xét:", "- Đăng nhận xét", "{{item.Body}}", "{{item.Title}} - {{item.Date}} |",
                      "Email: [email protected]", "Sản phẩm chưa có đánh giá nào đáng tin trên thị trường.", "Công thức {{a}^{2}} của bài."])
    assert clean_hplt3(text).split("\n") == ["Quạt trần", "Email: [EMAIL]", "Sản phẩm chưa có đánh giá nào đáng tin trên thị trường.",
                                            "Công thức {{a}^{2}} của bài."]


def test_clean_restores_dense_lookalikes_only_in_vietnamese():
    """Chữ giả dày trong chữ Việt được đổi lại; phiên âm IPA lẻ trong văn bản thì giữ."""
    assert clean_hplt3("Chuyếᥒ đò tìᥒh ᥒăm ấy, ɳgười ɡià") == "Chuyến đò tình năm ấy, người già"
    ipa = "Từ này đọc là /ɡoʊ/, /ɑːm/ và /ɦa/ trong tiếng Anh."
    assert clean_hplt3(ipa) == ipa


def test_profile_priority_fingerprint_and_content_layers():
    """Cùng hồ sơ hplt2_vi, ưu tiên thấp nhất, khoá vân tay riêng, đi qua lớp lọc rác web; nguồn khác không có khoá mới."""
    assert PROFILES["hplt3_vi"] == PROFILES["hplt2_vi"]
    assert SOURCE_PRIORITY["hplt3_vi"] > SOURCE_PRIORITY["hplt2_vi"]  # dưới hplt2_vi; cbba_toaan 14 / medical_vi 13 xếp sau (không trùng web)
    assert "hplt3_clean" in stage_params("ingest", RunConfig(mix={"hplt3_vi": 1}))
    assert "hplt3_clean" not in stage_params("ingest", RunConfig(mix={"hplt2_vi": 1}))
    assert "hplt3_vi" in junk.SOURCES
    assert {"fineweb2_junk", "hplt2_doorway"} <= set(content.identity(RunConfig(mix={"hplt3_vi": 1})))


def test_spam_rules_of_hplt3():
    """Chèn từ khoá và tên miền nhà cái bị bắt; bài gõ ẩu, trang báo đường dẫn số thì không."""
    stuffed = ("Cầu thủ bước vào sân.,xổ số bạc liêu thứ ba,Anh ấy rất vui.,việc làm thêm ở hà nội,Trận đấu bắt đầu!,"
               "mơ thấy cặp rắn đánh con gì")
    assert is_keyword_stuffed(stuffed)
    assert not is_keyword_stuffed("Xin lỗi bác.,vì đọc không kỹ nên tôi tưởng vậy.,,thế thôi.,mong bác bỏ qua.,cảm ơn")
    assert not is_keyword_stuffed("Kết quả xổ số hôm nay.,xem thêm ở dưới")
    assert is_brand_host("https://98winok14.win/810542971.html")
    assert not is_brand_host("https://motthegioi.vn/print/95662.html")
    assert is_injected_spam("Không nên mua.-MB66 điều kiện và điều khoản ưu đãi", "http://a.com/x")
    assert is_injected_spam("Sòng bạc Macau giảm giao dịch.", "http://vwvortexforums.com/show-557/1.html")
    assert not is_injected_spam("Trận đấu hay.\n- Đội Awakens, B52 và Chargers.", "http://a.com/show-557/1.html")
    assert not is_injected_spam("Máy bay ném bom.-B52 bị bắn rơi.", "http://baotang.vn/x")
    assert is_injected_spam("Truyện.", "https://www.asma.org/impakredirect.aspx?url=https://x.weebly.com/")
    assert is_tag_page("https://webthethao.vn/tag/ryan-marchand.htm") and is_tag_page("http://x.com/tags/viet-nam")
    assert is_tag_page("http://kimiou.wordpress.com/tag/hac-dao/") and is_tag_page("https://a.vn/tag-xyz.html") and is_tag_page("http://a.vn/?tag=abc")
    assert not is_tag_page("https://vnexpress.net/stagnation-1.html") and not is_tag_page("https://a.vn/heritage/x")
    assert is_machine_translated("MT") and not is_machine_translated("MT,IP") and not is_machine_translated(None)
    noisy = " ".join(["Nghe nhxegXcoắc tới nK5x9bpgười vợK5x9bp quK5x9bpỷ xegXcodạ K5x9bpxoa củArdjTAa mìnxegXcoh"] * 5)
    assert is_noise_injected(noisy)
    assert not is_noise_injected("Tôi dùng iPhone và YouTube, WordPress, PostgreSQL rất nhiều trong công việc hằng ngày của mình. " * 3)
    assert is_vni_mojibake("Döï baùo nghieäp coâng hoaïch Ñaàu tö quy moâ nghieäp khai thaùc vaø cheá bieán ñòa theo yeâu caàu chuyeân moân ñoäng " * 3)
    assert not is_vni_mojibake("Bài viết về món ăn truyền thống của Việt Nam, kể cả phở và bún chả.")
    assert "hplt3_spam" in content.identity(RunConfig(mix={"hplt3_vi": 1}))
    assert "hplt3_spam" not in content.identity(RunConfig(mix={"hplt2_vi": 1}))


GOLDEN = [json.loads(line) for line in (Path(__file__).parent / "data" / "hplt3_golden.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("case", GOLDEN, ids=[c["note"] for c in GOLDEN])
def test_golden(case):
    """Ca vàng từ đọc tay: dòng làm sạch, chữ chèn từ khoá và tên miền nhà cái."""
    if case["kind"] == "stuffed":
        assert is_keyword_stuffed(case["raw"]) is case["expect"]
    elif case["kind"] == "host":
        assert is_brand_host(case["url"]) is case["expect"]
    else:
        assert clean_hplt3(case["raw"]) == case["expect"]
