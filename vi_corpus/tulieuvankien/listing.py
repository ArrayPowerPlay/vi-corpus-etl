"""
Đọc danh mục của `tulieuvankien` (TL-01, TL-03): cấu hình module `Content.Listing`, gọi redraw, parse bảng văn bản,
danh sách sách và widget hỗn hợp. Chỉ có hàm thuần (nhận HTML / trả cấu trúc), không gọi mạng ngoài `redraw_url`/`redraw_form`.

Cơ chế (TASKS G0): HTML trang chuyên mục nhúng `decode64('<base64 JSON>')` kèm `{"module":"Content.Listing","page":..,"id":..}`;
POST cấu hình đó + `pageNo` tới `?module=Content.Listing&cmd=redraw...` trả HTML một trang. `itemsPerPage` giữ mặc định.
"""

from __future__ import annotations

import base64
import html as htmllib
import json
import re
import time
from dataclasses import dataclass, field

from .storage import normalize_path

MODULE_RE = re.compile(r"decode64\('([^']+)'\)\),\{\"module\":\"Content\.Listing\",\"page\":\"([^\"]+)\",\"id\":\"(\d+)\"")
TOTAL_RE = re.compile(r"totalItems:\s*(\d+)")
SITE_ID = "3000006"
DROP_KEYS = ("totalItems", "index", "path")

# Chuyên mục văn bản (Article.Document): khoá -> (đường dẫn trang chuyên mục, nhóm)
DOC_CATS = {
    "qppl": "/he-thong-van-ban/van-ban-quy-pham-phap-luat?categoryId=102000093",
    "dang": "/he-thong-van-ban/van-ban-cua-dang?categoryId=102000092",
    "cp": "/he-thong-van-ban/nghi-quyet-cua-chinh-phu?categoryId=102000095",
    "cd": "/he-thong-van-ban/van-ban-chi-dao-dieu-hanh?categoryId=102000094",
}
# Chuyên mục sách (Article.Book)
BOOK_CATS = {
    "vkdtt": "/tu-lieu-van-kien-dang/van-kien-dang-toan-tap",
    "lsd": "/tu-lieu-van-kien-dang/lich-su-dang",
    "mac": "/c.-mac-ph.-angghen-v.-i.-lenin-ho-chi-minh/c.-mac/tac-pham",
    "ang": "/c.-mac-ph.-angghen-v.-i.-lenin-ho-chi-minh/ph.-angghen/tac-pham",
    "lenin": "/c.-mac-ph.-angghen-v.-i.-lenin-ho-chi-minh/v.-i.-lenin/tac-pham",
    "hcm": "/c.-mac-ph.-angghen-v.-i.-lenin-ho-chi-minh/ho-chi-minh/tac-pham",
    "hcm_bn": "/c.-mac-ph.-angghen-v.-i.-lenin-ho-chi-minh/ho-chi-minh/tieu-su-cuoc-doi-va-su-nghiep/bien-nien-tieu-su",
}
# Widget "Bài viết hỗn hợp": nguồn phụ liệt kê toàn site (tin, bài, tiểu sử, sách chưa có trong 7 chuyên mục sách)
MIXED_CAT = "mixed"
MIXED_PATH = "/chu-chuong-chinh-sach-moi"
BIO_PREFIXES = ("bo-chinh-tri-ban-bi-thu-ban-chap-hanh-trung-uong", "lanh-dao-dang-nha-nuoc")


@dataclass
class Module:
    """Cấu hình một module danh sách đọc từ HTML trang chuyên mục."""

    id: str
    page: str
    total: int
    config: dict = field(default_factory=dict)

    @property
    def type(self) -> str:
        """Kiểu module (`Article.Document`, `Article.Book`, `Article.News`...)."""
        return str(self.config.get("type") or "")

    @property
    def per_page(self) -> int:
        """Số mục mỗi trang theo cấu hình (mặc định 30)."""
        try:
            return int(self.config.get("itemsPerPage") or 30)
        except (TypeError, ValueError):
            return 30

    @property
    def n_pages(self) -> int:
        """Số trang = ceil(total / per_page)."""
        return (self.total + self.per_page - 1) // self.per_page if self.total > 0 else 0


def parse_modules(page_html: str) -> list[Module]:
    """Mọi module `Content.Listing` trong HTML một trang chuyên mục (bỏ qua cấu hình base64 hỏng)."""
    out = []
    for m in MODULE_RE.finditer(page_html):
        try:
            cfg = json.loads(base64.b64decode(m.group(1)))
        except (ValueError, TypeError):
            continue
        if not isinstance(cfg, dict):
            continue
        tail = TOTAL_RE.search(page_html[m.end():m.end() + 400])
        total = int(tail.group(1)) if tail else int(cfg.get("totalItems") or 0)
        out.append(Module(id=m.group(3), page=m.group(2), total=total, config=cfg))
    return out


def pick_module(mods: list[Module], mtype: str) -> Module | None:
    """Module kiểu `mtype` (`"*"` = mọi kiểu: widget hỗn hợp không có `type`) có nhiều mục nhất, hoặc None."""
    c = [m for m in mods if mtype == "*" or m.type == mtype]
    return max(c, key=lambda m: m.total) if c else None


def redraw_url(m: Module) -> str:
    """Đường dẫn POST redraw của module (tương đối so với miền)."""
    return (f"/?module=Content.Listing&moduleId={m.id}&cmd=redraw&url_mode=&submitFormId={m.id}"
            f"&moduleId={m.id}&page={m.page}&site={SITE_ID}")


def redraw_form(m: Module, page_no: int) -> dict:
    """Body form của redraw: cấu hình module (chỉ giá trị chuỗi/số, bỏ `totalItems`/`index`/`path`) + `pageNo` + `_t`."""
    p = {k: v for k, v in m.config.items() if isinstance(v, (str, int)) and k not in DROP_KEYS}
    p.update({"pageNo": page_no, "_t": int(time.time() * 1000)})
    return p


def _text(s: str) -> str:
    """Bỏ thẻ HTML, giải mã thực thể, gộp khoảng trắng."""
    return htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()


def _href(s: str) -> str:
    """Giải mã thực thể trong href (`&amp;` -> `&`)."""
    return htmllib.unescape(s).strip()


def parse_doc_rows(page_html: str) -> list[dict]:
    """
    Các dòng của bảng văn bản (Article.Document): `so_hieu`, `title`, `url` (trang chi tiết, đã bỏ query), `issue_date`,
    `eff_date`, `file_urls` (đường dẫn `/upload/...` ở cột cuối, đã giải mã `&amp;`).
    """
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 5:
            continue  # dòng tiêu đề (th) hoặc dòng lạ
        a = re.search(r'href="([^"]+)"', tds[2])
        files = [_href(h) for h in re.findall(r'href="([^"]+)"', tds[-1])]
        rows.append({
            "so_hieu": _text(tds[1]), "title": _text(tds[2]),
            "url": normalize_path(_href(a.group(1))) if a else "",
            "issue_date": _text(tds[3]), "eff_date": _text(tds[4]) if len(tds) >= 6 else "",
            "file_urls": [normalize_path_keep(f) for f in files if "/upload" in f],
        })
    return rows


def normalize_path_keep(p: str) -> str:
    """Đường dẫn file: bỏ host nếu có, giữ nguyên phần còn lại (tên file có thể chứa `?`/`%`)."""
    return re.sub(r"^https?://[^/]+", "", p.strip())


BOOK_RE = re.compile(r'href="([^"]*/book/[^"]+)"')


def parse_book_links(page_html: str) -> list[str]:
    """Đường dẫn chi tiết sách (chứa `/book/`) trong một trang danh sách sách, bỏ query, giữ thứ tự, không trùng."""
    seen: dict[str, None] = {}
    for h in BOOK_RE.findall(page_html):
        seen.setdefault(normalize_path(_href(h)), None)
    return list(seen)


def parse_mixed_links(page_html: str) -> list[tuple[str, str]]:
    """(đường dẫn, tiêu đề) của mọi liên kết bài trong widget hỗn hợp; bỏ `/upload`, ảnh thu nhỏ, `javascript:`."""
    out: dict[str, str] = {}
    for h, txt in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.S):
        h = _href(h)
        if "/upload" in h or "thumbnail" in h or h.startswith(("javascript", "#", "mailto")):
            continue
        p = normalize_path(h)
        if not p.startswith("/") or p == "/":
            continue
        t = _text(txt)
        if p not in out or (t and not out[p]):
            out[p] = t
    return list(out.items())


def parse_book_files(detail_html: str) -> list[str]:
    """Các `/upload/...pdf` duy nhất trong trang chi tiết sách (giữ thứ tự xuất hiện)."""
    seen: dict[str, None] = {}
    for p in re.findall(r"""(/upload/[^"'\s<>]+?\.pdf)""", detail_html, re.I):
        seen.setdefault(_href(p), None)
    return list(seen)


def nhom_of(path: str) -> str:
    """Nhóm của một URL từ widget hỗn hợp: `doc` (đã có ở bảng văn bản), `book`, `bio` (tiểu sử) hoặc `news`."""
    first = path.strip("/").split("/")[0]
    if first == "he-thong-van-ban":
        return "doc"
    if "/book/" in path:
        return "book"
    return "bio" if first in BIO_PREFIXES else "news"
