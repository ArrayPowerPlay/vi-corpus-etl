"""
Đường dẫn raw của `tulieuvankien` (TL-01, TL-03).

Cấu trúc `raw/tulieuvankien/`:
    list/<chuyên mục>/<pageNo>.html.gz     HTML nguyên byte của mỗi trang redraw (cùng `_category.html.gz`: trang chuyên mục)
    html/<2 ký tự sha256(url)>/<sha256(url)>.html.gz   trang chi tiết (tin, bài, tiểu sử, sách)
    files/<2 ký tự sha256(url)>/<sha256(url)><đuôi>    PDF / doc / docx nguyên byte
    index.jsonl                            danh mục dựng từ list + manifest (ghi lại mỗi lần chạy `list`/`books`)
    manifest.jsonl                         nhật ký từng việc
"""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from vi_corpus.vbpl.storage import write_bytes_atomic  # noqa: F401 — dùng chung, xuất lại cho crawler

BASE = "https://tulieuvankien.dangcongsan.vn"
FILE_EXTS = (".pdf", ".doc", ".docx", ".xls", ".xlsx")


def url_key(path: str) -> str:
    """sha256 (hex) của đường dẫn đã chuẩn hoá: khoá của file, trang HTML và dòng manifest."""
    return hashlib.sha256(path.encode("utf-8")).hexdigest()


def normalize_path(url: str) -> str:
    """Bỏ scheme + host và query/fragment: `/chuyen-muc/bai.html`. Chuỗi rỗng nếu không phải đường dẫn."""
    p = re.sub(r"^https?://[^/]+", "", url.strip())
    return p.split("#")[0].split("?")[0]


def absolute(path: str) -> str:
    """URL đầy đủ, mã hoá phần ký tự không ASCII / khoảng trắng nhưng giữ nguyên `%XX` có sẵn."""
    p = path if path.startswith("/") else "/" + path
    return BASE + urllib.parse.quote(p, safe="/%&=+,;:@!$'()*~?")


def file_ext(path: str) -> str:
    """Đuôi file thường (`.pdf`...) nếu thuộc `FILE_EXTS`, ngược lại `.bin`."""
    e = Path(path.split("?")[0]).suffix.lower()
    return e if e in FILE_EXTS else ".bin"


@dataclass(frozen=True)
class TlvkPaths:
    """Các đường dẫn của `tulieuvankien` dưới một `data_root`."""

    raw: Path
    state: Path
    logs: Path

    @classmethod
    def for_root(cls, data_root: Path) -> "TlvkPaths":
        """Tính raw/state/logs từ `data_root`."""
        root = Path(data_root)
        return cls(raw=root / "raw" / "tulieuvankien", state=root / "state" / "tulieuvankien", logs=root / "logs")

    @property
    def manifest(self) -> Path:
        """Nhật ký `raw/tulieuvankien/manifest.jsonl`."""
        return self.raw / "manifest.jsonl"

    @property
    def index(self) -> Path:
        """Danh mục `raw/tulieuvankien/index.jsonl`."""
        return self.raw / "index.jsonl"

    def list_page(self, cat: str, page: int | str) -> Path:
        """HTML một trang redraw (`page` = số trang hoặc `_category`)."""
        return self.raw / "list" / cat / f"{page}.html.gz"

    def html_file(self, key: str) -> Path:
        """HTML trang chi tiết theo `url_key`."""
        return self.raw / "html" / key[:2] / f"{key}.html.gz"

    def data_file(self, key: str, ext: str) -> Path:
        """PDF/doc nguyên byte theo `url_key`."""
        return self.raw / "files" / key[:2] / f"{key}{ext}"
