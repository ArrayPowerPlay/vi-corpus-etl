"""
Test adapter ingest `phap_luat` / `phap_luat_legacy` (V-26, NS-38) trên bảng giả nhỏ, không cần mạng.
"""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import PROFILES, RunConfig
from vi_corpus.pipeline.ingest import input_files, sample_text_source
from vi_corpus.vbpl.records import MERGED_REL, LEGACY_DIR_REL, html_to_paragraphs, iter_records

SCHEMA_KEYS = {"doc_id", "source_key", "source_path", "source_sha256", "text", "language", "domain", "license",
               "owner", "rights_status", "quality_band", "reason_codes", "token_count", "dedup_family_id", "meta"}


def _make_root(tmp_path: Path) -> Path:
    """Dựng data_root giả: bảng gộp 5 dòng (site, hf, pdf_ocr, none, site rỗng) và legacy 3 dòng."""
    html = "<html><body><p>Điều 1. Phạm vi</p><p>Luật này quy định</p><table><tr><td>A</td><td>B</td></tr></table></body></html>"
    merged = pa.table({
        "id": ["1", "2", "3", "4", "5"],
        "source_used": ["site", "hf", "pdf_ocr", "none", "site"],
        "content_html": [html, "<p>Chữ của bản HF</p>", "", "", "<p>   </p>"],
        "site_sha256": ["s1", None, None, None, "s5"], "hf_sha256": [None, "h2", None, None, None],
        "flag": ["-", "site_error", "needs_pdf_ocr", "no_text", "-"],
    })
    path = tmp_path / MERGED_REL
    path.parent.mkdir(parents=True)
    pq.write_table(merged, path)
    leg = tmp_path / LEGACY_DIR_REL
    leg.mkdir(parents=True)
    pq.write_table(pa.table({"id": [10, 11, 12], "content": ["Văn bản cũ một", "", "Văn bản cũ ba"]}), leg / "content.parquet")
    pq.write_table(pa.table({"id": [10, 11, 12], "document_number": ["1/QĐ", "2/QĐ", "3/QĐ"], "title": ["a", "b", "c"],
                             "legal_type": ["Decision"] * 3, "issuance_date": ["2020-01-01"] * 3,
                             "effect_status": ["In effect"] * 3, "issuing_authority": ["x"] * 3}), leg / "metadata.parquet")
    return tmp_path


def test_html_to_paragraphs_keeps_paragraphs_and_cells():
    """Dòng liền nhau cách một xuống dòng, dòng trống trước Điều và quanh bảng, hàng bảng là MỘT dòng kể cả ô nhiều đoạn."""
    out = html_to_paragraphs("<div><p>Điều  1.</p><p>Nội dung<br>dòng hai</p><p>Điều 2. X</p><p>1. a</p>"
                             "<table><tr><td><p>A</p><p>a2</p></td><td>B</td></tr><tr><td>C</td><td>D</td></tr></table><p>Hết</p></div>")
    assert out == "Điều 1.\nNội dung\ndòng hai\n\nĐiều 2. X\n1. a\n\nA a2 | B\nC | D\n\nHết"
    assert html_to_paragraphs("") == "" and html_to_paragraphs("<p>  </p>") == ""


def test_table_cells_survive_line_cleaning():
    """Bảng giá lặp "Đồng/cây" không còn thành dòng ngắn lặp để xoá nhầm: mỗi hàng là một dòng dài khác nhau."""
    html = "<table>" + "".join(f"<tr><td><p>Loại {i}</p></td><td><p>{i}00</p></td><td><p>Đồng/cây</p></td></tr>" for i in range(5)) + "</table>"
    lines = html_to_paragraphs(html).split("\n")
    assert lines[0] == "Loại 0 | 000 | Đồng/cây" and len(lines) == 5


def test_clean_legacy_text_drops_empty_cells():
    """Legacy: hàng bảng bỏ ô trống, dòng phân cách (trống và `---|---`) biến mất, dòng thường giữ nguyên."""
    from vi_corpus.vbpl.records import clean_legacy_text
    out = clean_legacy_text("Điều 1.\n\n| STT | | Tên | |\n|||||\n|---|---|\n| 1 | | A | |\nHết")
    assert out == "Điều 1.\n\nSTT | Tên\n1 | A\n\nHết"


def test_legacy_and_site_share_paragraph_layout():
    """V-33: legacy (dòng trống giữa mọi đoạn) và site (một xuống dòng) cho cùng đoạn văn, nên hash đoạn của L1 khớp nhau."""
    from vi_corpus.pipeline.dedup import paragraph_hashes
    from vi_corpus.vbpl.records import clean_legacy_text
    body = ["Căn cứ Luật Tổ chức chính quyền địa phương ngày 19 tháng 6 năm 2015 và các văn bản hướng dẫn thi hành có liên quan đến lĩnh vực này;",
            "Theo đề nghị của Giám đốc Sở Tư pháp tại Tờ trình số 12/TTr-STP ngày 01 tháng 3 năm 2020 về việc ban hành quy định mới."]
    art = ["Điều 1. Phạm vi điều chỉnh", "Quy định này áp dụng đối với mọi tổ chức và cá nhân có liên quan trên địa bàn tỉnh trong thời gian có hiệu lực của quyết định.",
           "Điều 2. Hiệu lực thi hành", "Quyết định này có hiệu lực kể từ ngày ký ban hành và thay thế các quy định trước đây có nội dung trái với quy định này."]
    site = html_to_paragraphs("".join(f"<p>{t}</p>" for t in body + art))
    legacy = clean_legacy_text("\n\n".join(body + art))
    rows = lambda t: [{"text": t}]  # noqa: E731
    assert paragraph_hashes(rows(site), 20) == paragraph_hashes(rows(legacy), 20) and len(paragraph_hashes(rows(site), 20)) == 3


def test_merged_only_rows_with_text(tmp_path):
    """Bảng gộp: bỏ pdf_ocr, none và dòng rỗng; meta giữ ID, nguồn đã chọn, cờ."""
    root = _make_root(tmp_path)
    rows = list(iter_records(SOURCES["phap_luat"], root, with_meta=True))
    assert [json.loads(r["meta"])["vbpl_id"] for r in rows] == ["1", "2"]
    assert set(rows[0]) == SCHEMA_KEYS and rows[0]["source_key"] == "phap_luat"
    assert json.loads(rows[1]["meta"])["flag"] == "site_error" and rows[1]["rights_status"] == "open"
    assert "Điều 1. Phạm vi\nLuật này quy định" in rows[0]["text"]
    m = json.loads(rows[0]["meta"])
    assert m["ngon_ngu_id"] == "vi" and m["lineage_url"].startswith("https://vbpl-bientap-gateway") and "hieu_luc" in m
    assert json.loads(rows[1]["meta"])["lineage_url"].startswith("hf://datasets/")


def test_legacy_joins_metadata_and_skips_empty(tmp_path):
    """Legacy: nối metadata theo id, bỏ dòng rỗng, doc_id khác nguồn phap_luat."""
    root = _make_root(tmp_path)
    rows = list(iter_records(SOURCES["phap_luat_legacy"], root, with_meta=True))
    assert [json.loads(r["meta"])["legacy_id"] for r in rows] == ["10", "12"]
    assert json.loads(rows[0]["meta"])["document_number"] == "1/QĐ"
    assert rows[0]["doc_id"].startswith("phap_luat_legacy:")


def test_sample_text_source_and_fingerprint_inputs(tmp_path):
    """Qua sample_text_source: n nhỏ lấy ngẫu nhiên tái lập, n lớn lấy hết; input_files trả file parquet."""
    root = _make_root(tmp_path)
    cfg = RunConfig(mix={})
    spec = SOURCES["phap_luat"]
    assert len(sample_text_source(spec, root, 100, cfg)) == 2
    a = sample_text_source(spec, root, 1, cfg)
    assert len(a) == 1 and a == sample_text_source(spec, root, 1, cfg)
    assert len(sample_text_source(SOURCES["phap_luat_legacy"], root, 100, cfg)) == 2
    assert [p.name for p in input_files(spec, root, chunked=False)] == ["phap_luat_merged.parquet"]
    assert {p.name for p in input_files(SOURCES["phap_luat_legacy"], root, chunked=False)} == {"content.parquet", "metadata.parquet"}


def test_profiles_and_priority():
    """Hồ sơ phap_luat không chunk; legacy xếp sau bản hiện tại khi trùng."""
    cfg = RunConfig(mix={})
    assert not PROFILES["phap_luat"].chunked and PROFILES["phap_luat_legacy"] is PROFILES["phap_luat"]
    assert cfg.priority("phap_luat") < cfg.priority("phap_luat_legacy")


def test_take_all_cho_phap_luat():
    """V-27: phap_luat* có cờ take_all nên `--take-all` nhận được; nguồn không có cờ take_all (và không phải nguồn sách) vẫn bị từ chối; SEA có cờ từ H-02."""
    import pytest

    from scripts.run_pipeline import specs_chunked, take_all_mix
    from vi_corpus.pipeline.config import TAKE_ALL

    assert PROFILES["phap_luat"].take_all and PROFILES["phap_luat_legacy"].take_all and PROFILES["sea_pile_v2"].take_all
    got = take_all_mix({"phap_luat": 1, "phap_luat_legacy": 1}, specs_chunked(SOURCES))
    assert got == {"phap_luat": TAKE_ALL, "phap_luat_legacy": TAKE_ALL}
    with pytest.raises(ValueError, match="nguon_la"):
        take_all_mix({"phap_luat": 1, "nguon_la": 1}, specs_chunked(SOURCES))


def test_in_id_shard_phan_roi_nhau():
    """V-28: băm id chia ID thành N phần rời nhau, hợp lại đủ tập, ổn định giữa các lần gọi; shard None = tất cả."""
    from vi_corpus.vbpl.records import in_id_shard

    ids = [str(i) for i in range(400)] + ["vbpqta_9", "3f2a-uuid"]
    parts = [{x for x in ids if in_id_shard(x, (i, 4))} for i in range(4)]
    assert sum(map(len, parts)) == len(ids) and set().union(*parts) == set(ids)
    assert all(60 < len(p) < 140 for p in parts)
    assert all(in_id_shard(x, None) for x in ids)


def test_shard_va_take_all_qua_sample_text_source(tmp_path):
    """V-27 + V-28: n = TAKE_ALL và shard (I, N): các phần không giao nhau, hợp lại đúng bằng lấy hết, cả bảng gộp lẫn legacy."""
    from vi_corpus.pipeline.config import TAKE_ALL

    root = _make_root(tmp_path)
    for key, field in (("phap_luat", "vbpl_id"), ("phap_luat_legacy", "legacy_id")):
        spec = SOURCES[key]
        whole = [json.loads(r["meta"])[field] for r in sample_text_source(spec, root, TAKE_ALL, RunConfig(mix={}))]
        parts = [[json.loads(r["meta"])[field] for r in sample_text_source(spec, root, TAKE_ALL, RunConfig(mix={}, shard=(i, 3)))]
                 for i in range(3)]
        assert len(whole) == 2 and sorted(sum(parts, [])) == sorted(whole)
        assert len({x for p in parts for x in p}) == len(whole)
