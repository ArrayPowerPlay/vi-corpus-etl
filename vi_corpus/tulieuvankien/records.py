"""
Bản ghi schema chung (CORPUS_SCHEMA) của tulieuvankien (TL-20): mỗi MỤC trong `index.jsonl` một bản ghi.

Nguồn chữ của một mục, theo thứ tự:
1. Tệp đính kèm đã trích text (`interim/tulieuvankien_text/`): ưu tiên docx / doc (chữ có sẵn, không OCR), rồi PDF. Mục có nhiều tệp
   (vd PDF + docx của cùng văn bản) chỉ lấy MỘT tệp đầu tiên có chữ, để không tạo hai bản của cùng một văn bản.
2. Với tin / tiểu sử / bài không có tệp: khối `div.article-content` của trang HTML trong `raw/tulieuvankien/html/`.
Mục không có chữ (chỉ metadata, TL-25) bị bỏ. Trang `needs_ocr` (chưa OCR) bị bỏ vì chữ của chúng là rác.

Metadata (`meta`, JSON) dùng khoá `so_hieu` và `ngay_ban_hanh` (dd/mm/yyyy) giống `phap_luat`, để dedup theo định danh
(`dedup.doc_ident`, TL-23) so được văn bản QPPL của nguồn này với vbpl.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections.abc import Iterator
from pathlib import Path

from vi_corpus.common.pdf_text import clean_pages
from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.common.state import read_json
from vi_corpus.giao_trinh.records import LINE_PARAGRAPH_FORMATS
from vi_corpus.tulieuvankien.extract import TEXT_DIR, load_index
from vi_corpus.tulieuvankien.storage import normalize_path, url_key
from vi_corpus.vbpl.records import html_to_paragraphs

logger = logging.getLogger("vi_corpus")

SKIP_GROUPS = frozenset({"bio"})  # tiểu sử: trang chỉ có ~300 ký tự thông tin mỗi người, còn lại là menu lặp (đo 2026-12-02: 8/862 trang có article-content)
FORMAT_ORDER = {"docx": 0, "doc": 1, "pdf": 2}  # thứ tự ưu tiên khi một mục có nhiều tệp
CONTENT_XPATH = "//div[contains(concat(' ', normalize-space(@class), ' '), ' article-content ')]"


def html_article_text(html: str) -> str:
    """
    Chữ của trang chi tiết: chỉ khối `div.article-content` (bỏ menu, sidebar "Văn bản khác"), qua `html_to_paragraphs`.

    Returns:
        Chữ có giữ đoạn; rỗng nếu trang không có khối này hoặc khối không có chữ (trang thuần metadata).
    """
    from lxml import html as lhtml

    try:
        root = lhtml.fromstring(html)
    except Exception:  # noqa: BLE001 — HTML hỏng coi như không có chữ
        return ""
    blocks = root.xpath(CONTENT_XPATH)
    if not blocks:
        return ""
    return html_to_paragraphs(lhtml.tostring(blocks[0], encoding="unicode"))


def read_html_page(data_root: Path, url: str) -> str:
    """Đọc trang chi tiết đã lưu (`html/<2 ký tự>/<url_key>.html.gz`); chuỗi rỗng nếu chưa tải."""
    key = url_key(normalize_path(url))
    path = data_root / "raw/tulieuvankien/html" / key[:2] / f"{key}.html.gz"
    if not path.is_file():
        return ""
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
        return f.read()


def checkpoint_by_file_key(data_root: Path) -> dict[str, Path]:
    """
    {url_key của file: đường dẫn checkpoint}, đọc từ cache kiểm kê `state/inventory_tulieuvankien_text.json` do `run_batch` ghi
    ({đường dẫn: [size, mtime, sha256]}); file nào không có trong cache thì không có checkpoint để join.
    """
    cache = read_json(data_root / "state" / f"inventory_{Path(TEXT_DIR).name}.json") or {}
    out: dict[str, Path] = {}
    for rel, (_size, _mtime, sha) in cache.items():
        ckpt = data_root / TEXT_DIR / f"{sha}.json"
        if ckpt.is_file():
            out[Path(rel).stem] = ckpt
    return out


def _file_text(done: dict | None) -> tuple[str, dict]:
    """Chữ đã làm sạch của một checkpoint + thống kê; ("", {}) nếu checkpoint lỗi / bỏ qua / không có chữ."""
    if not done or done.get("error") or done.get("skipped"):
        return "", {}
    pages = [p["text"] for p in done["pages"] if p["method"] != "needs_ocr"]
    stats: dict = {}
    text = clean_pages(pages, slides=done["format"] in LINE_PARAGRAPH_FORMATS, stats=stats)
    return text, {"format": done["format"], "pages": len(done["pages"]), "page_lines_removed": stats.get("lines_removed", 0)}


def entry_text(entry: dict, data_root: Path, ckpts: dict[str, Path]) -> tuple[str, dict]:
    """
    Chữ của một mục: tệp đính kèm trước (docx > doc > pdf), nếu mục không có tệp nào có chữ thì trang HTML.

    Returns:
        (chữ, thông tin nguồn chữ: `source` = "file" | "html", format, số trang...). Rỗng nếu không có chữ.
    """
    cands = []
    for u in entry.get("file_urls") or []:
        path = ckpts.get(url_key(normalize_path(u)))
        done = read_json(path) if path else None
        if done:
            cands.append(done)
    cands.sort(key=lambda d: FORMAT_ORDER.get(d.get("format"), 9))
    for done in cands:
        text, info = _file_text(done)
        if text:
            return text, {"source": "file", **info}
    if entry.get("file_urls") and not entry.get("nhom") in ("news", "bio"):
        return "", {}  # văn bản có tệp mà chưa có chữ (chưa OCR): không lấy trang HTML (chỉ có metadata)
    text = html_article_text(read_html_page(data_root, entry["url"]))
    return (f"{entry['title']}\n\n{text}" if text and entry.get("title") else text), {"source": "html"}


def iter_records(spec: SourceSpec, data_root: Path, limit: int | None = None, with_meta: bool = False,
                 ids: set[str] | None = None) -> Iterator[dict]:
    """
    Sinh bản ghi CORPUS_SCHEMA, mỗi mục của `index.jsonl` có chữ một bản ghi.

    Args:
        spec:      Nguồn tulieuvankien trong registry.
        data_root: Thư mục gốc dữ liệu.
        limit:     Chỉ xét N mục đầu (chạy thử).
        ids:       Chỉ lấy các mục có `source_path` trong tập này (mẫu cố định của vòng lặp sửa pipeline, `--ids-file`); None = tất cả.
        with_meta: Thêm khoá "meta" (JSON: nhóm, số hiệu, ngày ban hành dd/mm/yyyy, tiêu đề, url, nguồn chữ).
    """
    ckpts = checkpoint_by_file_key(data_root)
    for entry in load_index(data_root)[:limit]:
        if entry.get("nhom") in SKIP_GROUPS or (ids is not None and normalize_path(entry["url"]) not in ids):
            continue
        text, info = entry_text(entry, data_root, ckpts)
        if not text:
            continue
        rec = {
            "doc_id": make_doc_id(spec.key, normalize_path(entry["url"]), 0),
            "source_key": spec.key,
            "source_path": normalize_path(entry["url"]),
            "source_sha256": text_sha256(text),
            "text": text,
            "language": None,
            "domain": spec.domain,
            "license": spec.license,
            "owner": spec.owner,
            "rights_status": spec.rights_status,
            "quality_band": None,
            "reason_codes": [],
            "token_count": None,
            "dedup_family_id": None,
        }
        if with_meta:
            rec["meta"] = json.dumps({"nhom": entry.get("nhom"), "so_hieu": entry.get("so_hieu") or "", "title": entry.get("title") or "",
                                      "ngay_ban_hanh": entry.get("issue_date") or "", "ngay_hieu_luc": entry.get("eff_date") or "",
                                      **info}, ensure_ascii=False)
        yield rec
