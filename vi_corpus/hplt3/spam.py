"""
Các luật riêng của hplt3_vi ở stage content (đọc tay vòng 1-2, 2026-12-15); bộ lọc từ khoá và lớp rác web dùng chung không bắt được.

1. Chèn từ khoá: truyện dịch máy bị nhét dính sau dấu câu các cụm tìm kiếm (".,xổ số bạc liêu thứ ba,việc làm thêm ở hà nội"), đăng trên
   tên miền hết hạn ("/tag/469237.html"). Khoảng 0,7% đoạn còn giữ. Đòi >= MIN_GLUED chỗ dính VÀ có ít nhất một cụm từ khoá quen thuộc, để
   bài gõ ẩu ("...,vì đọc không kỹ") không bị loại.
2. Tên miền nhà cái dạng "98winok14.win": số + "win" / "bet" trong tên miền (trang đăng tin giả chèn tên thương hiệu).
4. Trang tag (chủ dự án chốt 2026-12-15): danh sách tiêu đề + sapô của một thẻ, "/tag/x", "/tags/x", "/tag-x.html", "?tag=x".
5. Trang chỉ mang nhãn dịch máy "MT" của HPLT (*Claude chọn, chờ duyệt*): đọc 40 trang, ~60% là rác (spam chèn từ khoá, bài xoay chữ, trang nhà
   cái) hoặc bản dịch máy kém (trang sản phẩm Alibaba / AliExpress); tập trung nhiều ở file WDS 9_1 (17% đoạn giữ).
6. Chuỗi rác chống chép chèn giữa các chữ ("nhxegXcoắc tới nK5x9bpgười", gacsach.com, tunghoanh.com): >= 12% số từ (>= 30 từ dài >= 5 ký tự)
   có chữ hoa nằm sau chữ thường. Văn bản thật dưới 11% (đo trên ~110.000 đoạn: 189 đoạn >= 15%, đều thuộc hai trang truyện này).
7. Chữ Việt mã VNI / TCVN bị đọc sai ("Döï baùo nghieäp coâng", scribd, issuu, tailieu123...): >= 1% chữ cái là ñ ö ï ø å (>= 10 chữ).
   Đo trên ~110.000 đoạn: 369 đoạn (0,33%), dồn ở trang đăng tài liệu; tiếng Việt thật không có các chữ này.
3. Tin chép lại bị chèn đuôi thương hiệu (agent soát, 2026-12-15): "...không nên mua.-MB66 điều kiện ưu đãi" trên trang "/show-933/1.html",
   khoảng 0,3% đoạn còn giữ; trang chuyển hướng hở "redirect.aspx?url=http..." đổ truyện rác.
"""

import re
from urllib.parse import urlsplit

SPAM_VERSION = "5"  # đổi luật thì nâng số này
MIN_GLUED = 3

_GLUED = re.compile(r"[.…!?\"”],(?=[a-zàáâãèéêìíòóôõùúăđĩũơư])")
_KEYWORD = re.compile(r"xổ số|xsm[bnt]\b|soi cầu|bóng đá|đánh con gì|đánh (?:lô|đề)\b|việc làm (?:thêm|tại|part)|tìm việc làm|thanh toán|world cup", re.IGNORECASE)
_BRAND_HOST = re.compile(r"(?:^|\.)\d{2,3}(?:win|bet)(?:ok)?\d*\.|winok\d")

# "b52" không có trong danh sách: bài lịch sử nhắc máy bay B52
_BRANDS = r"(?:mb66|ok9|78win|new88|jun88|f8bet|shbet|hi88|8kbet|kubet|ku11|789bet|okvip|33win|77win|good88|vn88|go88|sunwin|fun88|w88|188bet|12bet|bk8|st666|qh88|hb88|cf68|vin777|i9bet|one88)"
_BRAND_TAIL = re.compile(r"[.?!…”\"]\s?-(?!\s)[^\n.]{0,60}?\b" + _BRANDS + r"\b", re.IGNORECASE)
_FARM_PATH = re.compile(r"/(?:show|list)-\d+/\d+\.html")
_FARM_MARK = re.compile(r"\b" + _BRANDS + r"\b|\b6623\b|sòng bạc|casino", re.IGNORECASE)
_OPEN_REDIRECT = re.compile(r"redirect\.aspx\?url=http", re.IGNORECASE)


def is_injected_spam(text: str, url: str) -> bool:
    """Đuôi thương hiệu nhà cái dính sau câu; hoặc trang nông trại "/show-N/M.html" có dấu cờ bạc; hoặc chuyển hướng hở."""
    url = url or ""
    if _BRAND_TAIL.search(text) or _OPEN_REDIRECT.search(url):
        return True
    return bool(_FARM_PATH.search(url)) and bool(_FARM_MARK.search(text))

_TAG_URL = re.compile(r"(?:/tags?(?:/|\.|$)|/tags?-[^/]*|[?&]tags?=)", re.IGNORECASE)


def is_tag_page(url: str) -> bool:
    """URL là trang tag / thẻ (danh sách bài của một thẻ)."""
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return False
    return bool(_TAG_URL.search(parts.path + ("?" + parts.query if parts.query else "")))


def is_machine_translated(register: str | None) -> bool:
    """Nhãn thể loại của HPLT chỉ có "MT" (dịch máy), không kèm nhãn nào khác."""
    return (register or "").strip() == "MT"

_INNER_UPPER = re.compile(r"[a-zà-ỹđ][A-Z]")
NOISE_MIN_WORDS, NOISE_MIN_HITS, NOISE_RATIO = 30, 30, 0.12


def is_noise_injected(text: str) -> bool:
    """Chữ bị chèn chuỗi rác chữ hoa / số giữa các từ (chống chép)."""
    words = text.split()
    if len(words) < NOISE_MIN_WORDS:
        return False
    hits = sum(1 for w in words if len(w) >= 5 and _INNER_UPPER.search(w))
    return hits >= NOISE_MIN_HITS and hits / len(words) >= NOISE_RATIO

_VNI_CHARS = re.compile(r"[ñöïøåÑÖÏØÅ]")


def is_vni_mojibake(text: str) -> bool:
    """Chữ Việt mã cũ (VNI) bị đọc thành ñ ö ï ø å."""
    n = len(_VNI_CHARS.findall(text))
    return n >= 10 and n / max(1, sum(c.isalpha() for c in text)) >= 0.01


def is_keyword_stuffed(text: str) -> bool:
    """Chữ có bị chèn từ khoá dính sau dấu câu không."""
    return len(_GLUED.findall(text)) >= MIN_GLUED and bool(_KEYWORD.search(text))


def is_brand_host(url: str) -> bool:
    """Tên miền có dạng tên nhà cái ("98winok14.win", "78win.com") không."""
    try:
        host = urlsplit(url or "").netloc.lower()
    except ValueError:
        return False
    return bool(_BRAND_HOST.search(host))
