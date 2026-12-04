"""
Test xử lý thô tulieuvankien (TL-20): join index.jsonl <-> tệp, trích text không OCR, ưu tiên tệp docx, trang HTML, bản ghi schema.
Không cần mạng, không cần OCR.
"""

import gzip
import json

import pymupdf

from vi_corpus.common.registry import SOURCES
from vi_corpus.common.schema import CORPUS_SCHEMA  # noqa: F401
from vi_corpus.pipeline.dedup import doc_ident
from vi_corpus.tulieuvankien.extract import file_key_index, run_extract, status
from vi_corpus.tulieuvankien.records import html_article_text, iter_records
from vi_corpus.tulieuvankien.storage import file_ext, normalize_path, url_key

LONG = "Nghị quyết này quy định về việc phát triển khoa học công nghệ và đổi mới sáng tạo quốc gia. " * 3


def _put_file(root, url, writer):
    """Ghi tệp raw đúng tên mà crawler đặt (files/<2 ký tự>/<url_key><đuôi>)."""
    key = url_key(normalize_path(url))
    dest = root / "raw/tulieuvankien/files" / key[:2] / f"{key}{file_ext(url)}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer(dest)


def _pdf(path):
    """PDF một trang có lớp chữ."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "The resolution on science and technology development of the nation is adopted by the committee today.")
    doc.save(path)
    doc.close()


def _make_root(tmp_path):
    """Gốc dữ liệu giả: 1 văn bản có PDF, 1 mục không tệp, 1 tin có HTML."""
    root = tmp_path
    raw = root / "raw/tulieuvankien"
    entries = [
        {"url": "/van-ban/a.html", "nhom": "qppl", "so_hieu": "279/NQ-UBTVQH16", "title": "Nghị quyết A", "issue_date": "03/06/2026",
         "eff_date": "", "file_urls": ["/upload/x/a.pdf"]},
        {"url": "/van-ban/b.html", "nhom": "qppl", "so_hieu": "1/QĐ", "title": "B", "issue_date": "", "eff_date": "", "file_urls": []},
        {"url": "/tin/c.html", "nhom": "news", "so_hieu": "", "title": "Tin C", "issue_date": "", "eff_date": "", "file_urls": []},
    ]
    raw.mkdir(parents=True)
    (raw / "index.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in entries), encoding="utf-8")
    _put_file(root, "/upload/x/a.pdf", _pdf)
    html = f"<html><body><div class='menu'>MENU RAC</div><div class='article-content x'><p>{LONG}</p></div></body></html>"
    key = url_key("/tin/c.html")
    page = raw / "html" / key[:2] / f"{key}.html.gz"
    page.parent.mkdir(parents=True)
    page.write_bytes(gzip.compress(html.encode()))
    return root


def test_html_article_text_chi_lay_khoi_noi_dung():
    """Chỉ lấy div.article-content, bỏ menu; không có khối thì rỗng."""
    out = html_article_text("<div class='menu'>MENU</div><div class='a article-content'><p>Nội dung chính</p></div>")
    assert out == "Nội dung chính"
    assert html_article_text("<div>không có</div>") == ""


def test_file_key_index_khop_ten_tep():
    """Khoá index trùng tên tệp crawler ghi."""
    by_key = file_key_index([{"url": "/a", "file_urls": ["/upload/x/a.pdf?v=1"]}])
    assert url_key("/upload/x/a.pdf") in by_key


def test_trich_text_va_ban_ghi(tmp_path):
    """Trích text không OCR, join metadata; mục không tệp bị bỏ; tin lấy từ HTML; ident khớp định dạng của phap_luat."""
    root = _make_root(tmp_path)
    assert run_extract(root, lambda: None, ocr_enabled=False) == 0
    assert status(root)["checkpoints"] == 1
    # chạy lại: không làm lại
    assert run_extract(root, lambda: None, ocr_enabled=False) == 0
    recs = list(iter_records(SOURCES["tulieuvankien"], root, with_meta=True))
    assert [r["source_path"] for r in recs] == ["/van-ban/a.html", "/tin/c.html"]
    law, news = recs
    assert "resolution on science" in law["text"]
    assert news["text"].startswith("Tin C\n\n") and "MENU" not in news["text"]
    assert doc_ident(json.loads(law["meta"])) == "279|2026|2026-06-03"
    assert law["rights_status"] == "unknown" and law["doc_id"].startswith("tulieuvankien:")
