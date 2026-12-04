"""
Xử lý thô tulieuvankien (TL-20, TL-21): trích text từng trang của PDF / doc / docx đã tải về `raw/tulieuvankien/files/`.

Khung chạy (kiểm kê theo sha256, checkpoint từng file, flock nhiều tiến trình, OCR nạp lười) dùng chung với giáo trình và
VJOL ở `vi_corpus.common.batch_extract`; định dạng đọc bằng `vi_corpus.common.parsers.parse_file`. Ghi
`interim/tulieuvankien_text/<sha256>.json` cho mỗi file duy nhất:

    {"sha256", "size", "paths", "nhom", "entries": [{url, nhom, so_hieu, title, issue_date}], "format",
     "pages": [{"text", "method"}], "error", "skipped", "parser_version", "extract_version", "created_at"}

Phần riêng của nguồn này:
- Tên file là `url_key(đường dẫn)` nên đối chiếu được với `index.jsonl` (mỗi mục có `file_urls`); một file có thể thuộc nhiều mục.
- Sách (nhóm `books`) có lớp chữ font TCVN3 mà Văn kiện Đảng toàn tập không tự nhận ra, nên PDF của mục sách đổi mọi span (TL-21).
- Trang scan (~90% văn bản) đi OCR bằng bộ OCR do `make_ocr_getter` / cascade VLM đưa vào; `--no-ocr` để trang là `needs_ocr`
  và đếm được số trang cần OCR trước khi dùng GPU.
- Trang HTML tin / tiểu sử không qua bước này: `records.py` đọc thẳng từ raw (không cần checkpoint).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from vi_corpus.common.batch_extract import checkpoint_path as _checkpoint_path
from vi_corpus.common.batch_extract import run_batch
from vi_corpus.common.batch_extract import status as _status
from vi_corpus.common.garbled import load_vocab
from vi_corpus.common.parsers import detect_format, parse_file
from vi_corpus.tulieuvankien.storage import normalize_path, url_key

TEXT_DIR = "interim/tulieuvankien_text"
RAW_FILES = "raw/tulieuvankien/files"
SYLLABLES_REL = "processed/ocr_bakeoff/syllables.json"  # cùng tập âm tiết với VJOL (tín hiệu "unknown" của bộ dò chữ hỏng)
INDEX_REL = "raw/tulieuvankien/index.jsonl"
# 1 = bản đầu; 2 = vòng lặp 2 (2026-12-04): PDF văn bản dò chữ hỏng + PDF do phần mềm máy scan tạo thì cả tệp đi OCR (lớp chữ của chúng mất dấu / sai ký tự).
EXTRACT_VERSION = "2"
# (đầu producer, chuỗi con creator): đo trên mẫu 228 mục (tlvk_loop_r1), mọi chunk của các producer này đều bị loại `lost_diacritics` / `low_lang_score`
# (PaperPort 47/47, Advanced PDF Compressor 31/31, OmniPage 17/18, KONICA MINOLTA 7/7, Kodak 6/6); Aspose / Word / Foxit sạch (0 trên 50 chunk).
OCR_ALL_PRODUCERS = (("PaperPort", ""), ("Advanced PDF Compresso", ""), ("OmniPage", ""), ("KONICA MINOLTA", ""), ("Kodak", ""))
BOOK_GROUPS = frozenset({"books"})  # nhóm có lớp chữ TCVN3 (đổi mọi span)
MAX_ENTRIES = 5  # số mục tối đa ghi vào checkpoint cho một file dùng chung


def checkpoint_path(data_root: Path, sha256: str) -> Path:
    """Đường dẫn checkpoint của một file tulieuvankien."""
    return _checkpoint_path(data_root, TEXT_DIR, sha256)


def load_index(data_root: Path) -> list[dict]:
    """Đọc `index.jsonl` (một dòng một mục); thiếu file thì danh sách rỗng."""
    path = data_root / INDEX_REL
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def file_key_index(entries: list[dict]) -> dict[str, list[dict]]:
    """
    Đổi danh mục thành {url_key của file: [mục chứa file đó]}.

    Khoá giống tên file `files/<2 ký tự>/<khoá>.<đuôi>` mà crawler ghi (`url_key(normalize_path(file_url))`).
    """
    out: dict[str, list[dict]] = {}
    for e in entries:
        for u in e.get("file_urls") or []:
            out.setdefault(url_key(normalize_path(u)), []).append(e)
    return out


def _compact(e: dict) -> dict:
    """Phần metadata của một mục ghi vào checkpoint."""
    return {k: e.get(k) for k in ("url", "nhom", "so_hieu", "title", "issue_date", "eff_date")}


def make_extract_file(by_key: dict[str, list[dict]], data_root: Path | None = None) -> Callable[[Path, Callable[[], object | None]], dict]:
    """
    Tạo hàm trích text một file (dùng cho `run_batch`): PDF của mục sách đổi mọi span TCVN3, còn lại theo `parse_file`.

    Returns:
        Hàm (đường dẫn, get_ocr) -> {"format", "pages", "error", "skipped", "parser_version", "extract_version"}; không ném lỗi.
    """
    vocab = load_vocab(data_root / SYLLABLES_REL) if data_root is not None else None

    def _parse(path: Path, get_ocr: Callable[[], object | None]) -> dict:
        """parse_file, nhưng PDF văn bản (không phải sách) dò chữ hỏng và ép OCR cả tệp theo producer."""
        if detect_format(path) != "pdf":
            return parse_file(path, get_ocr)
        from vi_corpus.common.parsers import PARSER_VERSION
        from vi_corpus.common.pdf_text import extract_pdf

        out = {"format": "pdf", "pages": [], "error": None, "skipped": None, "parser_version": PARSER_VERSION}
        try:
            out["pages"] = extract_pdf(path, get_ocr, detect_garbled=True, garbled_vocab=vocab, ocr_all_producers=OCR_ALL_PRODUCERS)
        except Exception as exc:  # noqa: BLE001 — một file lỗi không được dừng cả lô
            out["error"] = f"{type(exc).__name__}: {exc}"[:300]
        return out

    def extract_file(path: Path, get_ocr: Callable[[], object | None]) -> dict:
        """Trích text một file; PDF thuộc mục sách thì tcvn3_all."""
        entries = by_key.get(path.stem, [])
        is_book = any(e.get("nhom") in BOOK_GROUPS for e in entries)
        if is_book and detect_format(path) == "pdf":
            from vi_corpus.common.parsers import PARSER_VERSION
            from vi_corpus.common.pdf_text import extract_pdf

            out = {"format": "pdf", "pages": [], "error": None, "skipped": None, "parser_version": PARSER_VERSION}
            try:
                out["pages"] = extract_pdf(path, get_ocr, tcvn3_all=True)
            except Exception as exc:  # noqa: BLE001 — một file lỗi không được dừng cả lô
                out["error"] = f"{type(exc).__name__}: {exc}"[:300]
        else:
            out = _parse(path, get_ocr)
        return {**out, "extract_version": EXTRACT_VERSION}

    return extract_file


def run_extract(data_root: Path, get_ocr: Callable[[], object | None], ocr_enabled: bool = True,
                limit_files: int | None = None, retry_skipped: bool = False, claim_dir: str | None = None,
                ids: set[str] | None = None) -> int:
    """
    Kiểm kê `raw/tulieuvankien/files/` rồi trích text mọi file chưa làm (xem `batch_extract.run_batch`).

    Args:
        data_root:     Thư mục gốc dữ liệu.
        get_ocr:       Hàm lấy bộ OCR (`make_ocr_getter`, hoặc cascade VLM).
        ocr_enabled:   False thì trang scan để `needs_ocr`.
        limit_files:   Chỉ xử lý N file đầu (chạy thử).
        retry_skipped: Làm lại cả file từng bị bỏ qua (vd sau khi cài LibreOffice).
        claim_dir:     Thư mục khoá để nhiều tiến trình (mỗi GPU một) không làm trùng file.
        ids:           Chỉ xử lý tệp của các mục có đường dẫn trang trong tập này (mẫu của vòng lặp sửa pipeline); None = mọi tệp.

    Returns:
        Số file bị lỗi trong lần chạy này.
    """
    by_key = file_key_index(load_index(data_root))
    files = None
    if ids is not None:
        keep = {k for k, es in by_key.items() if any(normalize_path(e["url"]) in ids for e in es)}
        files = sorted(p for p in (data_root / RAW_FILES).rglob("*") if p.is_file() and p.stem in keep)

    def path_meta(path: Path) -> dict:
        """Metadata mục của file (nhóm + tối đa MAX_ENTRIES mục)."""
        entries = by_key.get(path.stem, [])
        return {"nhom": entries[0].get("nhom") if entries else None, "entries": [_compact(e) for e in entries[:MAX_ENTRIES]]}

    return run_batch(data_root / RAW_FILES, data_root, TEXT_DIR, make_extract_file(by_key, data_root), path_meta, get_ocr,
                     ocr_enabled=ocr_enabled, limit_files=limit_files, desc="Trích text tulieuvankien",
                     retry_skipped=retry_skipped, claim_dir=claim_dir, files=files, extract_versions={EXTRACT_VERSION})


def status(data_root: Path) -> dict:
    """Tóm tắt tiến độ (xem `batch_extract.status`)."""
    return _status(data_root / RAW_FILES, data_root, TEXT_DIR)
