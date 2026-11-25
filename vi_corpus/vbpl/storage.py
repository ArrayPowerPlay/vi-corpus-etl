"""
Ghi file nguyên tử và đường dẫn raw của `vbpl` (V-03, V-05).

Cấu trúc `raw/vbpl/`:
    sitemap/<ngày>/<i>.xml.gz       bản chụp sitemap
    doc/<2 ký tự md5(id)>/<id>.json.gz   JSON gateway, nguyên byte (chỉ nén gzip)
    pdf/<2 ký tự md5(id)>/<id>/<tên file>.pdf
    ssr/<2 ký tự md5(id)>/<id>.html.gz   trang SSR (đường dự phòng)
    manifest.jsonl                  nhật ký từng văn bản
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path


def write_bytes_atomic(path: Path, data: bytes) -> None:
    """Ghi `data` ra `path` nguyên tử: file tạm cùng thư mục, fsync, rồi `os.replace`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def shard(doc_id: str) -> str:
    """Thư mục con: 2 ký tự đầu của md5(id), để mỗi thư mục chỉ ~700 file."""
    return hashlib.md5(doc_id.encode("utf-8")).hexdigest()[:2]


def safe_filename(name: str) -> str:
    """Tên file PDF an toàn: bỏ đường dẫn, thay ký tự điều khiển và `/` bằng `_`, cắt còn 150 ký tự."""
    base = re.sub(r"[\x00-\x1f/\\]", "_", Path(name).name).strip(". ") or "file.pdf"
    return base[:150]


@dataclass(frozen=True)
class VbplPaths:
    """Các đường dẫn của `vbpl` dưới một `data_root`."""

    raw: Path
    state: Path
    logs: Path

    @classmethod
    def for_root(cls, data_root: Path) -> "VbplPaths":
        """Tính raw/state/logs từ `data_root`."""
        root = Path(data_root)
        return cls(raw=root / "raw" / "vbpl", state=root / "state" / "vbpl", logs=root / "logs")

    @property
    def manifest(self) -> Path:
        """File nhật ký `raw/vbpl/manifest.jsonl`."""
        return self.raw / "manifest.jsonl"

    def doc_file(self, doc_id: str) -> Path:
        """Đường dẫn JSON gateway của một văn bản."""
        return self.raw / "doc" / shard(doc_id) / f"{doc_id}.json.gz"

    def ssr_file(self, doc_id: str) -> Path:
        """Đường dẫn HTML trang SSR của một văn bản."""
        return self.raw / "ssr" / shard(doc_id) / f"{doc_id}.html.gz"

    def pdf_file(self, doc_id: str, name: str) -> Path:
        """Đường dẫn PDF gốc của một văn bản."""
        return self.raw / "pdf" / shard(doc_id) / doc_id / safe_filename(name)
