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
    """Đoạn văn thành dòng, ô bảng ngăn bằng " | ", khoảng trắng thừa bị bỏ."""
    out = html_to_paragraphs("<div><p>Điều  1.</p><p>Nội dung<br>dòng hai</p><table><tr><td>A</td><td>B</td></tr></table></div>")
    assert out.split("\n") == ["Điều 1.", "Nội dung", "dòng hai", "A | B"]
    assert html_to_paragraphs("") == "" and html_to_paragraphs("<p>  </p>") == ""


def test_merged_only_rows_with_text(tmp_path):
    """Bảng gộp: bỏ pdf_ocr, none và dòng rỗng; meta giữ ID, nguồn đã chọn, cờ."""
    root = _make_root(tmp_path)
    rows = list(iter_records(SOURCES["phap_luat"], root, with_meta=True))
    assert [json.loads(r["meta"])["vbpl_id"] for r in rows] == ["1", "2"]
    assert set(rows[0]) == SCHEMA_KEYS and rows[0]["source_key"] == "phap_luat"
    assert json.loads(rows[1]["meta"])["flag"] == "site_error" and rows[1]["rights_status"] == "open"
    assert "Điều 1. Phạm vi\nLuật này quy định" in rows[0]["text"]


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
