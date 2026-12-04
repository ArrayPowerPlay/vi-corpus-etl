"""Test adapter ingest `anle` (AL-06, AL-08): nối nhãn ViLA, loại văn bản chờ OCR, che PII, khoá `meta` dùng được cho dedup_ident; dữ liệu giả dựng trong tmp_path."""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.anle.layout import METADATA_REL, TEXT_DIR
from vi_corpus.anle.records import iter_records
from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.dedup import doc_ident


def _checkpoint(root, sha: str, name: str, pages: list[tuple[str, str]]) -> None:
    """Ghi một checkpoint trích chữ giả: pages = [(method, text)]."""
    d = root / TEXT_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{sha}.json").write_text(json.dumps({"sha256": sha, "paths": [f"raw/anle/pdf/{name}.pdf"], "error": None, "skipped": None,
                                               "pages": [{"method": m, "text": t} for m, t in pages]}), encoding="utf-8")


def test_records_join_labels_skip_pending_ocr_and_mask_pii(tmp_path) -> None:
    """Văn bản đủ chữ thành bản ghi có meta (số hiệu, ngày, nhãn, PII đã che); văn bản còn trang needs_ocr bị bỏ."""
    body = "Bị cáo Nguyễn Văn A, số điện thoại 0912941980, bị xét xử về tội trộm cắp tài sản. " * 3
    _checkpoint(tmp_path, "a" * 64, "TAND1", [("text", body)])
    _checkpoint(tmp_path, "b" * 64, "TAND2", [("text", body), ("needs_ocr", "rác")])
    (tmp_path / "raw" / "anle").mkdir(parents=True)
    labels = {c: [None] for c in ("official_document_id", "issued_date", "category", "instance_level", "court", "court_level", "is_precedent",
                                  "precedent_number", "confidence", "flags", "year", "web_url", "pdf_url", "num_pages")}
    labels.update(doc_name=["TAND1"], official_document_id=["38/2021/DS-PT"], issued_date=["2021-03-11"], category=["Civil"], year=[2021.0],
                  is_precedent=[False], flags=[[]], confidence=[1.0], num_pages=[1])
    pq.write_table(pa.table(labels), tmp_path / "raw" / "anle" / METADATA_REL)
    recs = list(iter_records(SOURCES["anle"], tmp_path, with_meta=True))
    assert len(recs) == 1
    meta = json.loads(recs[0]["meta"])
    assert meta["so_hieu"] == "38/2021/DS-PT" and meta["ngay_ban_hanh"] == "11/03/2021" and meta["category"] == "Civil" and meta["labels_found"]
    assert meta["pii_masked"] == {"phone": 3} and "0912941980" not in recs[0]["text"]
    assert doc_ident(meta).endswith("|2021|2021-03-11") and doc_ident(meta).startswith("38~") and recs[0]["rights_status"] == "open"


def test_doc_ident_scope_separates_courts_and_types() -> None:
    """Cùng số + năm + ngày nhưng khác toà hoặc khác loại bản án thì ident khác; nguồn không có ident_scope giữ ident cũ."""
    from vi_corpus.anle.records import _ident_scope
    a = _ident_scope({"court": "Tòa án nhân dân CẤP CAO TẠI HÀ NỘI", "official_document_id": "3/2022/DS-PT"})
    b = _ident_scope({"court": "Tòa án nhân dân CẤP CAO TẠI ĐÀ NẴNG", "official_document_id": "3/2022/DS-PT"})
    c = _ident_scope({"court": "Tòa án nhân dân CẤP CAO TẠI HÀ NỘI", "official_document_id": "3/2022/HS-PT"})
    assert len({a, b, c}) == 3
    base = {"so_hieu": "3/2022/DS-PT", "ngay_ban_hanh": "21/02/2022"}
    assert doc_ident(base) == "3|2022|2022-02-21" and doc_ident({**base, "ident_scope": a}) == f"3~{a}|2022|2022-02-21"
