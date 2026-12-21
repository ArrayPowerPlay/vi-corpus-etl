"""Test nguồn `cbba_toaan` (CB-01..CB-03): làm sạch chữ markdown của ViLA (chữ tách, font cũ, trang lệch dấu, PII) và adapter ingest (meta dùng được cho dedup_ident, chia phần); dữ liệu giả."""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.cbba.clean import clean_cbba, fix_split_articles, fix_split_dates, fix_tcvn3_fragments, join_split_letters, split_pages
from vi_corpus.cbba.records import BATCH_ROWS, iter_records, sample_records
from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.dedup import doc_ident

FREQ = {"khoản": 200000, "ản": 13000, "kho": 7800, "vào": 166000, "o": 15000, "và": 730000, "bạc": 27000, "thịt": 280, "thị": 336000, "bà": 90000, "bàn": 10000}
VOCAB = frozenset({"biên", "bản", "bạc", "đánh", "định", "sự", "khoản", "kho", "ản", "và", "vào", "o", "thị", "t", "tại", "ại", "quyết", "nguyễn", "văn", "b", "đ", "ịnh", "ạc", "s", "ự",
                   "thịt", "bà", "bàn", "n", "q"})


def test_split_pages_drops_markers() -> None:
    """Dòng `## Page N` bị bỏ, chữ giữ theo trang; văn bản không có dấu trang là một trang."""
    assert [p.strip() for p in split_pages("## Page 1\n\nA\n\n## Page 2\n\nB")] == ["", "A", "B"]
    assert split_pages("chỉ một trang") == ["chỉ một trang"]


def test_join_split_letters_merges_pieces_but_not_anonymised_names() -> None:
    """Mảnh âm tiết bị tách thì ghép (kể cả dấu câu dính); chữ cái ẩn danh sau "Thị" / "bà" và âm tiết thật đứng cạnh nhau giữ nguyên."""
    assert join_split_letters("Biên b ản về “Đánh b ạc”.", VOCAB, FREQ) == ("Biên bản về “Đánh bạc”.", 2)
    assert join_split_letters("Q uyết đ ịnh", VOCAB, FREQ)[0] == "Quyết định"
    assert join_split_letters("Kho ản 3 và o", VOCAB, FREQ)[0] == "Khoản 3 vào"  # 'ản' không phải âm tiết đứng riêng
    assert join_split_letters("Nguyễn Thị T", VOCAB, FREQ) == ("Nguyễn Thị T", 0)  # "Thịt" hợp lệ nhưng T là chữ ẩn danh
    assert join_split_letters("bà N", VOCAB, FREQ) == ("bà N", 0)
    assert join_split_letters("tại 12 b", VOCAB, FREQ)[1] == 0  # chữ số chen giữa
    assert join_split_letters("1.500.000 đ ồng/tháng", {*VOCAB, "đồng", "ồng"}, {**FREQ, "đồng": 500000, "ồng": 900, "đ": 800})[0] == "1.500.000 đồng/tháng"


def test_clean_cbba_pipeline_masks_pii_and_strips_boilerplate() -> None:
    """Chữ sạch: bỏ khối Nơi nhận, ghép chữ tách, che số điện thoại; stats đếm."""
    md = ("## Page 1\n\nBiên b ản của bà Thị liên hệ 0912941980 về việc đánh bạc kéo dài rất lâu và nhiều lần.\n"
          "Nơi nhận:\n- Lưu hồ sơ.\n")
    text, stats, pii = clean_cbba(md, VOCAB)
    assert "Biên bản" in text and "0912941980" not in text and pii == {"phone": 1} and "Nơi nhận" not in text and stats["joined"] >= 1


def test_clean_cbba_drops_old_font_page_and_keeps_good_page() -> None:
    """Trang font cũ không đổi được ("TOØA AÙN ... Ñoäc laäp", kiểu VNI) bị bỏ (tính vào tcvn3_dropped hoặc vni_dropped), trang tốt giữ."""
    vni = "TOØA AÙN NHAÂN DAÂN COÄNG HOØA XAÕ HOÄI CHUÛ NGHÓA VIEÄT NAM Ñoäc laäp Töï do Haïnh phuùc thaønh phoá " * 3
    good = "Bị cáo đánh bạc tại nhà riêng vào buổi tối và bị bắt quả tang cùng nhiều người khác."
    text, stats, _ = clean_cbba(f"## Page 1\n\n{vni}\n\n## Page 2\n\n{good}", None)
    assert good in text and "TOØA" not in text and stats.get("vni_dropped", 0) + stats.get("tcvn3_dropped", 0) == 1


def _write(root, rows: list[dict]) -> None:
    """Ghi file parquet giả `raw/cbba_toaan/documents-00000-of-00001.parquet` với các cột adapter đọc."""
    cols = ["doc_name", "official_document_id", "issued_date", "category", "instance_level", "court", "court_level", "is_precedent", "year", "flags",
            "web_url", "pdf_url", "num_pages", "code", "markdown"]
    table = pa.table({c: [r.get(c) for r in rows] for c in cols})
    d = root / "raw" / "cbba_toaan"
    d.mkdir(parents=True)
    pq.write_table(table, d / "documents-00000-of-00001.parquet")


def _row(i: int) -> dict:
    """Một dòng giả của bản án số i."""
    return {"doc_name": str(i), "official_document_id": f"{i}/2021/DS-PT", "issued_date": "2021-03-11", "category": "Civil", "court": "Tòa án nhân dân tỉnh A", "court_level": "Provincial",
            "is_precedent": False, "year": 2021.0, "flags": [], "web_url": f"https://congbobanan.toaan.gov.vn/{i}", "num_pages": 1, "code": "DS-PT",
            "markdown": f"## Page 1\n\nBị cáo Nguyễn Văn A, số điện thoại 0912941980, bị xét xử về tội trộm cắp tài sản số {i}. " * 3}


def test_records_meta_ident_pii_and_shards(tmp_path) -> None:
    """Bản ghi có meta (số hiệu, ngày dd/mm/yyyy, ident dùng được, lineage), PII đã che, dòng rỗng bị bỏ; các phần chia theo lô không chồng nhau và đủ cả kho."""
    rows = [_row(i) for i in range(5)] + [{**_row(9), "markdown": "## Page 1\n\n"}]
    _write(tmp_path, rows)
    spec = SOURCES["cbba_toaan"]
    recs = list(iter_records(spec, tmp_path, with_meta=True))
    assert len(recs) == 5
    meta = json.loads(recs[0]["meta"])
    assert meta["so_hieu"] == "0/2021/DS-PT" and meta["ngay_ban_hanh"] == "11/03/2021" and meta["lineage_url"].endswith("/0") and meta["pii_masked"] == {"phone": 3}
    assert doc_ident(meta).endswith("|2021|2021-03-11") and recs[0]["rights_status"] == "open" and "0912941980" not in recs[0]["text"]
    assert len({r["doc_id"] for r in recs}) == 5
    parts = [list(iter_records(spec, tmp_path, shard=(i, 2))) for i in range(2)]
    assert sum(len(p) for p in parts) == 5 and BATCH_ROWS > 6 and len(parts[1]) == 0  # 6 dòng nằm trọn trong lô 0 -> phần 0


def test_sample_records_respects_n_and_take_all(tmp_path) -> None:
    """Chế độ mẫu lấy tối đa n bản ghi; n rất lớn (--take-all) lấy hết."""
    _write(tmp_path, [_row(i) for i in range(20)])
    spec = SOURCES["cbba_toaan"]
    assert len(sample_records(spec, tmp_path, 7, 1)) == 7
    assert len(sample_records(spec, tmp_path, 10**12, 1)) == 20


def test_fix_split_dates_merges_only_date_digits() -> None:
    """Số năm / ngày bị tách chữ số được ghép; số khác (số hiệu, tiền) giữ nguyên."""
    assert fix_split_dates("ngày 0 6 tháng 1 1 năm 20 21 theo số 537/201 8/TLST và /20 19.") == ("ngày 06 tháng 11 năm 2021 theo số 537/2018/TLST và /2019.", 5)
    assert fix_split_dates("số 12 34 đồng, năm 2021, ngày 3 tháng 5")[1] == 0


def test_fix_tcvn3_fragments_converts_only_legacy_tokens() -> None:
    """Từ TCVN3 lẫn trong dòng Unicode được đổi (kể cả từ nhập nhằng đứng sát), từ Unicode ("đã", "án") giữ nguyên."""
    vocab = frozenset({"tòa", "toà", "án", "nhân", "dân", "cơ", "sở", "đã", "được", "ngày", "kể", "từ"})
    assert fix_tcvn3_fragments("Căn cứ Toµ ¸n nh©n d©n đã được", vocab) == ("Căn cứ Toà án nhân dân đã được", 4)
    assert fix_tcvn3_fragments("c¬ së ngµy kÓ tõ", vocab)[0] == "cơ sở ngày kể từ"
    assert fix_tcvn3_fragments("Tòa án đã được", vocab) == ("Tòa án đã được", 0)


def test_clean_cbba_cuts_inline_recipients() -> None:
    """"Nơi nhận: - A; - B" dính một dòng (hoặc dính cuối câu) vẫn bị cắt cùng khối chữ ký."""
    body = "Bản án này có hiệu lực pháp luật kể từ ngày tuyên án và không bị kháng cáo theo thủ tục phúc thẩm của pháp luật hiện hành./. Nơi nhận: - VKSND huyện G; - Lưu hồ sơ."
    text, _, _ = clean_cbba("## Page 1\n\n" + body, None)
    assert "Nơi nhận" not in text and "VKSND" not in text and text.endswith("hiện hành./.")


def test_fix_split_articles() -> None:
    """Số điều luật bị tách được nối; số đếm thông thường sau "Điều" (có đơn vị theo sau) giữ nguyên."""
    assert fix_split_articles("khoản 1 Điều 2 17; Điều 4 7 Bộ luật; điều 5 1; Điều 3 5")[0] == "khoản 1 Điều 217; Điều 47 Bộ luật; điều 51; Điều 35"


def _real_vocab() -> tuple[frozenset[str], dict[str, int]]:
    """Tập âm tiết thật + bảng tần suất thật (bỏ qua test nếu máy không có tập âm tiết)."""
    import pytest
    from pathlib import Path
    from vi_corpus.common.garbled import load_vocab
    from vi_corpus.cbba.clean import token_freq
    path = Path(__file__).resolve().parents[1] / "data" / "processed" / "ocr_bakeoff" / "syllables.json"
    if not path.is_file():
        pytest.skip("không có syllables.json")
    return load_vocab(path), token_freq()


def test_join_keeps_names_and_acronyms_with_real_vocab() -> None:
    """CB-D1 (soát 2026-12-17): tên ẩn danh, tên dân tộc, từ viết tắt không bị ghép; chữ tách thật vẫn ghép."""
    vocab, freq = _real_vocab()
    for line in ["bà Nguyễn Thị Ch", "Thị Nh sinh năm", "bà Ng", "Ông Sành A S", "Lý A D", "- TAND TP Cần Thơ", "THADS TP", "Căn cứ Nghị định"]:
        assert join_split_letters(line, vocab, freq) == (line, 0), line
    assert join_split_letters("Biên b ản", vocab, freq)[0] == "Biên bản"
    assert join_split_letters("1.500.000 đ ồng", vocab, freq)[0] == "1.500.000 đồng"


def test_more_dates_and_tone_gap_and_pii() -> None:
    """Số ngày / năm / số hiệu còn tách, dấu nặng tách rời, số giấy tờ lọt luật chung (hạng B2, dấu chấm, dòng dưới, nhắc lại)."""
    for bad, good in [("ngày 3 0/12/2016", "ngày 30/12/2016"), ("30/12/2 016", "30/12/2016"), ("Nghị quyết 32 6/2016", "Nghị quyết 326/2016"),
                      ("25/1 2/2017", "25/12/2017"), ("năm 2 018", "năm 2018")]:
        assert fix_split_dates(bad)[0] == good, bad
    text, _, pii = clean_cbba("## Page 1\n\nGiấy phép lái xe hạng B2 số 310169851987; chứng minh nhân dân số 250.674.903; Số căn cước công dân:\n\n004089004511; "
                              "đổi số [SỐ GIẤY TỜ] thành số 001063005660 và đã nộp 250.674.903 đồng", None)
    assert "310169851987" not in text and "250.674.903;" not in text and "004089004511" not in text and "001063005660" not in text
    assert "250.674.903 đồng" in text and pii["id"] >= 4
    assert clean_cbba("## Page 1\n\nviê ̣c cô ̣ng", None)[0].strip() == "việc cộng"


def test_case_number_drops_law_numbers() -> None:
    """Số hiệu của văn bản luật bị ViLA ghi nhầm làm số hiệu bản án thì bỏ; số hiệu bản án thật giữ nguyên."""
    from vi_corpus.cbba.records import _case_number
    assert _case_number("326/2016/UBTVQH14") is None and _case_number("97/2015/QH13") is None
    assert _case_number("40/2021/HS-GĐT") == "40/2021/HS-GĐT" and _case_number(None) is None


def test_v9_pii_dates_and_ingest_fingerprint(tmp_path):
    """v9: che "số định danh cá nhân" / "Số …, hạng FC"; nối ngày hai dấu cách và ngày gạch ngang; vân tay ingest có bảng âm tiết + tần suất."""
    from pathlib import Path
    from vi_corpus.cbba.clean import clean_cbba, FREQ_PATH
    from vi_corpus.common.registry import SOURCES
    from vi_corpus.pipeline.ingest import input_files
    md = ("## Page 1\n\nSố định danh cá nhân: 014092011255. Giấy phép lái xe, nơi cư trú: Hà Nội; Số 310153018455, hạng FC. "
          "Căn cư ớc công dân số 020176008635. Ngày 1  0 tháng 12 năm  20 18, sinh ngày 0 9-7-2018.")
    text, _, pii = clean_cbba(md, None)
    for so in ("014092011255", "310153018455", "020176008635"):
        assert so not in text
    assert pii.get("id", 0) >= 3
    assert "ngày 10 tháng 12 năm 2018" in text.lower() and "ngày 09-7-2018" in text
    root = tmp_path
    (root / "raw" / "cbba_toaan").mkdir(parents=True)
    (root / "raw" / "cbba_toaan" / "documents-00000.parquet").write_bytes(b"x")
    files = input_files(SOURCES["cbba_toaan"], root, chunked=False, shard=(0, 128))
    assert any(p.name == "documents-00000.parquet" for p in files)
    if FREQ_PATH.is_file():
        assert FREQ_PATH in files


def test_join_keeps_uppercase_acronym_pairs():
    """Từ viết tắt hoa + chữ hoa ẩn danh không bị ghép ("UBND TP", "THÀNH PHỐ T"); "Định danh cá nhân số: …" bị che."""
    from pathlib import Path
    import pytest
    from vi_corpus.cbba.clean import clean_cbba, join_split_letters
    from vi_corpus.common.garbled import load_vocab
    vocab = load_vocab(Path("data/processed/ocr_bakeoff/syllables.json")) or load_vocab(Path("data/scratch/cbba_review/processed/ocr_bakeoff/syllables.json"))
    if vocab is None:
        pytest.skip("không có syllables.json")
    for line in ("UBND TP Hà Nội", "THÀNH PHỐ T, TỈNH B", "VKSND TP Cần Thơ"):
        assert join_split_letters(line, vocab)[0] == line
    assert "012345678901" not in clean_cbba("## Page 1\n\nĐịnh danh cá nhân số: 012345678901.", None)[0]
