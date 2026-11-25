"""
Parser trang chi tiết SSR của vbpl.vn (V-04): dữ liệu nằm trong luồng RSC của Next.js (`self.__next_f.push`).

Hai bài học khảo sát thành test: (1) dòng RSC kiểu `id:T<hex>,<thân>` có độ dài tính theo **byte UTF-8** và không kết
thúc bằng xuống dòng, dòng sau dính liền thân, nên không tách theo `\\n` được; (2) `"initialDoc":null` nghĩa là không có
văn bản (trang 404), không phải lỗi parse.
"""

from __future__ import annotations

import json
import re

_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
_HEAD = re.compile(rb"([0-9a-zA-Z]+):")


def flight_stream(html: str) -> str:
    """Ghép các mảnh `self.__next_f.push([1,"..."])` thành luồng RSC hoàn chỉnh."""
    return "".join(json.loads('"' + c + '"') for c in _PUSH_RE.findall(html))


def flight_rows(stream: str) -> dict[str, str]:
    """Tách luồng RSC thành `{id dòng: nội dung}`; dòng `T<hex>,` đọc đúng số byte UTF-8 chứ không theo `\\n`."""
    b = stream.encode("utf-8")
    rows: dict[str, str] = {}
    pos, n = 0, len(b)
    while pos < n:
        m = _HEAD.match(b, pos)
        if not m:
            nl = b.find(b"\n", pos)
            pos = n if nl < 0 else nl + 1
            continue
        rid, pos = m.group(1).decode(), m.end()
        if b[pos:pos + 1] == b"T":
            c = b.index(b",", pos)
            ln = int(b[pos + 1:c], 16)
            rows[rid] = b[c + 1:c + 1 + ln].decode("utf-8", "replace")
            pos = c + 1 + ln
        else:
            nl = b.find(b"\n", pos)
            end = n if nl < 0 else nl
            rows[rid] = b[pos:end].decode("utf-8", "replace")
            pos = end + 1
    return rows


def parse_ssr(html: str) -> dict | None:
    """
    Lấy object `initialDoc` từ trang SSR, thay tham chiếu `$<id>` của toàn văn bằng nội dung thật.

    Returns:
        dict văn bản, hoặc None nếu trang không có `initialDoc` (404, hoặc `"initialDoc":null`).
    """
    rows = flight_rows(flight_stream(html))
    for body in rows.values():
        i = body.find('"initialDoc":')
        if i < 0:
            continue
        doc, _ = json.JSONDecoder().raw_decode(body, i + len('"initialDoc":'))
        if not isinstance(doc, dict):
            return None
        c = (doc.get("documentContent") or {}).get("content")
        if isinstance(c, str) and c.startswith("$") and c[1:] in rows:
            doc["documentContent"]["content"] = rows[c[1:]]
        return doc
    return None
