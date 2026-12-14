"""
Nhận trang "cửa sinh tự động" trên tên miền nước ngoài đã hết hạn, chỉ dùng cho hplt2_vi ở stage content (reason `content_doorway`).

Đọc tay mẫu HPLT 2.0 (2026-12-14): khoảng 0,7% đoạn còn giữ là trang spam tiếng Việt (chữ cóp hoặc dịch máy về máy nghiền đá, găng tay, bỉm...)
đặt trên tên miền Âu (.pl, .nl, .be, .fr...), URL do máy sinh: đường dẫn chỉ gồm số và mốc ngày
("/2021-01-28219.html", "/Dec-2021_25020.html"), "/vn3/19753.html" hoặc trang gốc "?p=30504". Bộ lọc từ khoá và lọc chất lượng không bắt được vì câu chữ vẫn đọc được. Luật chỉ xét URL nên rẻ và không
đụng trang của người Việt ở nước ngoài (đường dẫn của họ có chữ: "/blog/...", "/2015/05/ten-bai.html"; blogspot, wordpress được bỏ qua).
"""

import re
from urllib.parse import urlsplit

DOORWAY_VERSION = "2"  # đổi luật thì nâng số này

_HOST = re.compile(r"\.(?:pl|nl|be|fr|de|es|it|ch|at|cz|sk|dk|se|no|fi|pt|ro|hu|gr|eu|uk)$")
_SKIP_HOST = re.compile(r"blogspot|wordpress")
_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
_PATH = re.compile(r"^/(?:(?:\d+|" + _MON + r")(?:[-_+/]|(?=\.)|$))+(?:\.s?html?)?/?$")  # cả đường dẫn chỉ gồm số / tên tháng, thứ
_YEAR = re.compile(r"199\d|20[0-2]\d")
_VN_PATH = re.compile(r"/vn\d*/(?:[^/]*/)*\d+\.html$")  # "/nitrile-gloves/vn3/19753.html"
_POST_QUERY = re.compile(r"p=\d+")
_POST_HOST = re.compile(r"\.(?:pl|nl|be)$")  # luật ?p=N chỉ cho các đuôi đã thấy spam, tránh trang WordPress của người Việt ở .de / .fr / .cz


def is_doorway(url: str) -> bool:
    """
    URL có dạng trang cửa sinh tự động trên tên miền nước ngoài (không phải blogspot / wordpress) không. Ba dạng, đọc mẫu đều là spam:
    đường dẫn chỉ gồm số / tên tháng, thứ với ít nhất hai cụm số, đuôi .html; đường dẫn "/vnN/.../N.html"; trang gốc "?p=N" (chỉ .pl .nl .be).
    """
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return False
    host = parts.netloc.lower().split(":")[0]
    if not _HOST.search(host) or _SKIP_HOST.search(host):
        return False
    if parts.query:
        return bool(_POST_HOST.search(host) and parts.path in ("", "/") and _POST_QUERY.fullmatch(parts.query))
    if _VN_PATH.search(parts.path):
        return True
    if not _PATH.match(parts.path):
        return False
    numbers = re.findall(r"\d+", parts.path)
    if len(numbers) < 2:
        return False
    return parts.path.endswith((".html", ".htm")) or any(len(n) >= 4 and not _YEAR.fullmatch(n) for n in numbers)
