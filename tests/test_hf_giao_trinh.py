"""
Kiểm phần xuất giáo trình lên Hugging Face (GT-11): làm phẳng meta giáo trình, ghi file đúng bố cục repo đang có, số liệu thật,
và vá dataset card (thêm config + mục mô tả, chạy lại thì thay mục cũ, không đụng phần VJOL / VISTA). Không cần mạng.
"""

import json

import pyarrow.parquet as pq
import pytest

from vi_corpus import hf_export as hx

CARD = """---
pretty_name: Kho ngữ liệu
configs:
- config_name: vjol
  data_files: data/vjol/*.parquet
  default: true
- config_name: vista
  data_files: data/vista/*.parquet
- config_name: cpt_segments
  data_files: data/cpt_segments/*.parquet
---

# Kho ngữ liệu

## Hạn chế đã biết

- Ngưỡng là bản đầu.

## Bản quyền và cách dùng

Chưa rõ.
"""


def _clean_row(i: int, lang: str = "vi") -> dict:
    """Một dòng clean.parquet của giáo trình (cột và meta đúng như vi_corpus/giao_trinh/records.py)."""
    return {"doc_id": f"giao_trinh:abc:0#c{i}", "parent_doc_id": "giao_trinh:abc:0", "chunk_index": i, "source_key": "giao_trinh",
            "text": f"Nồng độ hạt dẫn {i}", "language": lang, "lang_score": 0.99, "token_count": 10 + i, "char_count": 20, "word_count": 5,
            "quality_band": "A", "quality_score": 100.0, "reason_codes": [], "dedup_family_id": "fam1", "domain": "giao_trinh",
            "rights_status": "unknown", "license": "chưa rõ", "source_path": "dien/mach.pdf", "source_sha256": "ff",
            "meta": json.dumps({"format": "pdf", "nganh": "Điện", "mon": "Mạch", "page_lines_removed": 3, "pages": 40,
                                "ocr_pages": 7, "ocr_flagged_pages": 1, "needs_ocr_pages": 2}, ensure_ascii=False)}


def _cpt_row() -> dict:
    """Một dòng cpt_segments.parquet của giáo trình (có cột title, meta_json, text_format mà repo không giữ)."""
    return {"segment_id": "s0", "parent_doc_id": "giao_trinh:abc:0", "source_key": "giao_trinh", "source_path": "dien/mach.pdf",
            "source_sha256": "ff", "language": "vi", "domain": "giao_trinh", "license": "chưa rõ", "rights_status": "unknown",
            "dedup_family_id": "fam1", "split_bucket": 7, "doc_ids": ["a", "b"], "quality_bands": ["A", "A"], "chunk_start": 0,
            "chunk_end": 2, "chunk_token_counts": [10, 11], "chunk_char_offsets": [0, 20], "doc_start": True, "doc_end": True,
            "doc_complete": True, "break_reason": "doc_end", "title": "Mạch điện", "meta_json": json.dumps({"format": "pdf"}),
            "text_format": "plain", "text": "Nồng độ hạt dẫn", "token_count": 21}


def test_flatten_giao_trinh_lam_phang_meta():
    """Cột riêng của giáo trình (format, nganh, mon, pages, ocr_pages, ocr_flagged_pages) lấy đúng từ meta; split_bucket 0..99."""
    t = hx.flatten_clean([_clean_row(0)], "giao_trinh").to_pylist()[0]
    assert (t["format"], t["nganh"], t["mon"], t["pages"], t["ocr_pages"], t["ocr_flagged_pages"], t["no_text_layer_pages"]) == (
        "pdf", "Điện", "Mạch", 40, 7, 1, 2)
    assert 0 <= t["split_bucket"] < 100 and "meta" not in t and "doc_minhash" not in t


def test_flatten_cpt_giao_trinh_year_journal_none():
    """cpt_segments giữ schema chung của repo: giáo trình không có year / journal_title nên để trống."""
    t = hx.flatten_cpt([_cpt_row()]).to_pylist()[0]
    assert t["year"] is None and t["journal_title"] is None and t["title"] == "Mạch điện"
    assert hx.cpt_schema().names == list(t.keys())


def test_xuat_giao_trinh_dung_bo_cuc_repo(tmp_path):
    """plan_tasks(dirs=[run]) + write_group ghi data/giao_trinh/train-00000-of-00001 và data/cpt_segments/giao_trinh-00000-of-00001."""
    run = tmp_path / "pipeline_runs" / "giao_trinh_full_x"
    run.mkdir(parents=True)
    pq.write_table(hx.pa.Table.from_pylist([_clean_row(0), _clean_row(1, "en")]), run / "clean.parquet")
    pq.write_table(hx.pa.Table.from_pylist([_cpt_row()]), run / "cpt_segments.parquet")
    out = tmp_path / "out"
    tasks = hx.plan_tasks(run.parent, out, "giao_trinh", 1, 1, 1, dirs=[run])
    assert sorted(str(t[2].relative_to(out)).replace("\\", "/") for t in tasks) == [
        "data/cpt_segments/giao_trinh-00000-of-00001.parquet", "data/giao_trinh/train-00000-of-00001.parquet"]
    for t in tasks:
        hx.write_group(*t)
    st = hx.collect_source_stats(out, "giao_trinh")
    assert (st["chunks"], st["docs"], st["tokens"], st["segments"], st["segment_tokens"]) == (2, 1, 21, 1, 21)
    assert st["tokens_by_language"] == {"vi": 10, "en": 11}
    assert (st["docs_with_missing_pages"], st["missing_pages"], st["ocr_pages"]) == (1, 2, 7)
    assert st["by_nganh"] == {"Điện": {"docs": 1, "chunks": 2, "tokens": 21, "tokens_vi": 10}}
    assert st["by_format"]["pdf"]["tokens"] == 21 and st["chunks_by_band"] == {"A": 2}  # mỗi tài liệu tính một lần, không nhân theo đoạn
    assert pq.ParquetFile(out / "data/giao_trinh/train-00000-of-00001.parquet").schema_arrow.names == hx.clean_schema("giao_trinh").names


def test_vá_card_them_config_va_muc_idempotent():
    """patch_card_giao_trinh chèn config sau vista, thêm mục trước 'Hạn chế', giữ nguyên phần cũ; chạy lại chỉ thay số liệu."""
    stats = {"chunks": 5, "docs": 2, "tokens": 100, "tokens_by_language": {"vi": 60, "en": 40}, "segments": 3, "segment_tokens": 90}
    card = hx.patch_card_giao_trinh(CARD, stats, "run_a")
    assert "đã được OCR bằng chuỗi Qwen3-VL-8B" in card and "Chỉ lớp chữ" not in card
    assert "- config_name: giao_trinh\n  data_files: data/giao_trinh/*.parquet\n- config_name: cpt_segments" in card
    assert card.index("giao_trinh:start") < card.index("## Hạn chế đã biết") and "Chưa rõ." in card
    assert card.count("config_name: giao_trinh") == 1 and "run_a" in card
    again = hx.patch_card_giao_trinh(card, dict(stats, chunks=9), "run_b")
    assert again.count("giao_trinh:start") == 1 and again.count("config_name: giao_trinh") == 1
    assert "run_b" in again and "run_a" not in again and again.endswith("Chưa rõ.\n")
    assert again.split("<!-- giao_trinh:end -->")[1] == card.split("<!-- giao_trinh:end -->")[1]


def test_vá_card_bao_loi_khi_khong_thay_config_vista():
    """Card không có config vista thì báo lỗi thay vì đẩy card hỏng."""
    with pytest.raises(ValueError):
        hx.patch_card_giao_trinh("---\nconfigs: []\n---\n", {}, "r")


def test_muc_card_ban_chi_lop_chu_khong_nhac_ocr_gpu():
    """text_layer_only: mục card ghi như VJOL / VISTA v0 (chưa OCR GPU, số tài liệu / trang thiếu), không khẳng định đã OCR."""
    stats = {"chunks": 5, "docs": 2, "tokens": 100, "tokens_by_language": {"vi": 60}, "segments": 3, "segment_tokens": 90,
             "text_layer_only": True, "docs_with_missing_pages": 1189, "missing_pages": 35663}
    card = hx.patch_card_giao_trinh(CARD, stats, "giao_trinh_full_20261120")
    assert "v0, chỉ lớp chữ, chạy CPU" in card and "1.189 tài liệu" in card and "35.663 trang" in card
    assert "đã được OCR bằng" not in card and "`giao_trinh_full_20261120`" in card
    assert "toàn bộ giáo trình có" not in card  # không có số tổng thì không bịa câu về tổng thể
    full = hx.patch_card_giao_trinh(CARD, dict(stats, total_files=1663, total_needs_ocr_pages=35663), "r")
    assert "toàn bộ giáo trình có 1.663 file" in full and "35.663 trang chưa có chữ" in full


def test_muc_card_day_du_co_bang_theo_nganh_va_vi_du():
    """Có by_nganh / by_format thì mục card có hai bảng, tỷ lệ tiếng Việt từng ngành, ví dụ load_dataset đúng repo và cảnh báo email / bản quyền."""
    stats = {"chunks": 10, "docs": 4, "tokens": 1000, "tokens_by_language": {"vi": 400, "en": 600}, "segments": 3, "segment_tokens": 990,
             "chunks_by_band": {"A": 9, "B": 1}, "text_layer_only": True, "docs_with_missing_pages": 2, "missing_pages": 9,
             "by_nganh": {"Điện": {"docs": 3, "chunks": 8, "tokens": 700, "tokens_vi": 100},
                          "Y": {"docs": 1, "chunks": 2, "tokens": 300, "tokens_vi": 300}},
             "by_format": {"pdf": {"docs": 4, "chunks": 10, "tokens": 1000, "tokens_vi": 400}}}
    sec = hx.render_giao_trinh_section(stats, "run_x", "org/repo")
    assert "| Điện | 3 | 8 | 700 | 14% |" in sec and "| Y | 1 | 2 | 300 | 100% |" in sec and "| pdf | 4 | 10 | 1.000 | 40% |" in sec
    assert sec.index("| Điện |") < sec.index("| Y |")  # xếp theo token giảm dần
    assert 'load_dataset("org/repo", "giao_trinh"' in sec and 'r["nganh"] == "Điện"' in sec and "(2 ngành)" in sec
    assert "A: 9, B: 1" in sec and "tiếng Việt chiếm 40%" in sec and "Chưa che email" in sec and "Bản quyền chưa được làm rõ" in sec
    assert sec.startswith("<!-- giao_trinh:start -->") and sec.rstrip().endswith("<!-- giao_trinh:end -->")
    assert "Qwen3-VL-8B" not in sec  # bản chỉ lớp chữ không nhắc OCR GPU


def test_so_nganh_khong_tinh_nhom_khong_ro():
    """Nhóm "(không rõ)" (tài liệu không có ngành) không được đếm là một ngành và có chú thích dưới bảng; câu giới thiệu dùng số ngành thật."""
    e = {"docs": 1, "chunks": 2, "tokens": 50, "tokens_vi": 50}
    stats = {"chunks": 4, "docs": 2, "tokens": 100, "tokens_by_language": {"vi": 100}, "segments": 1, "segment_tokens": 99,
             "by_nganh": {"Điện": dict(e, tokens=50), "(không rõ)": dict(e, tokens=1)}}
    sec = hx.render_giao_trinh_section(stats, "r")
    assert "(1 ngành)" in sec and "thuộc 1 ngành" in sec and "không xác định được ngành" in sec
    assert "thuộc nhiều ngành" in hx.render_giao_trinh_section({k: v for k, v in stats.items() if k != "by_nganh"}, "r")


def test_plan_tasks_khong_xuat_cpt_khi_cpt_files_0(tmp_path):
    """cpt_files = 0 (mặc định của export_giao_trinh.py, quy tắc chỉ đẩy đoạn sạch sau dedup): chỉ có task clean, không task cpt_segments."""
    run = tmp_path / "runs" / "gt"
    run.mkdir(parents=True)
    tasks = hx.plan_tasks(run.parent, tmp_path / "out", "giao_trinh", 1, 1, 0, dirs=[run])
    assert [t[3] for t in tasks] == ["clean"]
    assert tasks[0][2].relative_to(tmp_path / "out").as_posix() == "data/giao_trinh/train-00000-of-00001.parquet"
