"""
Đọc lại raw của `vbpl` (JSON gateway, trang SSR) và đổi HTML thành chữ để đo / so sánh (V-15, V-20, V-23).

Chữ để so sánh là chữ **đã chuẩn hóa** (bỏ thẻ, `<head>`, `<style>`, `<script>`, gộp mọi khoảng trắng), không so HTML thô:
khảo sát NS-31 cho thấy HTML thô lệch ở ~21% văn bản nhưng chỉ ~1,9% lệch chữ đáng kể.
"""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

from .ssr import parse_ssr
from .storage import VbplPaths

REAL_TEXT_MIN = 200  # số ký tự chữ tối thiểu để coi là "có chữ thật" (E0)
_DROP = ("head", "style", "script", "noscript", "template")
_WS = re.compile(r"\s+")


def html_to_text(html: str) -> str:
    """Chữ của HTML: bỏ `<head>`/`<style>`/`<script>`, gộp khoảng trắng (cả `&nbsp;`); rỗng nếu không phân tích được."""
    if not html or not html.strip():
        return ""
    from lxml import html as lhtml  # nạp muộn: chỉ bước gộp / so sánh cần

    try:
        root = lhtml.fromstring(html)
    except Exception:  # noqa: BLE001 — HTML hỏng thì coi như không có chữ
        return ""
    for el in list(root.iter(*_DROP)):
        el.drop_tree()
    return _WS.sub(" ", root.text_content()).strip()


def norm_title(title: str | None) -> str:
    """Tiêu đề đã gộp khoảng trắng (dataset HF đã bỏ xuống dòng nên phải so bằng chuỗi này)."""
    return _WS.sub(" ", title or "").strip()


def read_gz_bytes(path: Path) -> bytes | None:
    """Giải nén một file `.gz`; None nếu không có file hoặc file hỏng."""
    try:
        return gzip.decompress(path.read_bytes())
    except (OSError, EOFError, gzip.BadGzipFile):
        return None


def read_doc_data(paths: VbplPaths, doc_id: str) -> dict | None:
    """Trường `data` của JSON gateway đã lưu; None nếu không có file / không phải JSON thành công."""
    body = read_gz_bytes(paths.doc_file(doc_id))
    if body is None:
        return None
    try:
        j = json.loads(body)
    except ValueError:
        return None
    data = j.get("data") if j.get("success") is True else None
    return data if isinstance(data, dict) else None


def doc_html(data: dict | None) -> str:
    """Toàn văn HTML của một văn bản (chuỗi rỗng nếu không có)."""
    return ((data or {}).get("documentContent") or {}).get("content") or ""


def read_site_html(paths: VbplPaths, doc_id: str) -> str | None:
    """
    Toàn văn HTML từ site cho `doc_id`: ưu tiên JSON gateway, rồi trang SSR dự phòng; None nếu không có cái nào.

    Chuỗi rỗng nghĩa là site có văn bản nhưng khung nội dung rỗng.
    """
    data = read_doc_data(paths, doc_id)
    if data is not None:
        return doc_html(data)
    raw = read_gz_bytes(paths.ssr_file(doc_id))
    if raw is not None:
        doc = parse_ssr(raw.decode("utf-8", "replace"))
        if doc is not None:
            return doc_html(doc)
    return None
