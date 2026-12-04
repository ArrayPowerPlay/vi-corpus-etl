"""
Làm sạch chữ trích từ PDF bản án / án lệ (AL-04: D3, D4, D7), áp dụng lúc sinh bản ghi, không ghi vào checkpoint.

Các bước, theo thứ tự (mỗi bước có số đo trong `stats`):
0. Chuẩn hoá NFC, đổi vài ký tự font lạ (CHAR_FIX: ƣ -> ư, Ð -> Đ ...).
1. D3: ký tự vùng private-use (U+F02D, U+F0B7 là gạch đầu dòng của Word -> "-"; ký tự khác như U+F098 trong đường kẻ trang trí bị bỏ).
2. Bỏ dòng chỉ gồm gạch / dấu câu (đường kẻ "-----"), khoảng trắng thừa, NBSP.
3. D4: bỏ số trang lẻ ở hai dòng đầu / cuối của trang ("3", "Trang 3", "3/12") và đầu / chân trang lặp ở >= 3 trang (và >= 25% số trang).
4. D7 (K-39, chọn: cắt phần khuôn, giữ phần nội dung): bỏ quốc hiệu / tiêu ngữ / "NHÂN DANH NƯỚC ..." và khối cuối từ "Nơi nhận" (danh sách nơi nhận + chữ ký).
   Giữ tên toà, loại văn bản, số, ngày, "V/v" vì là thông tin của vụ việc.
5. D4: ghép các dòng ngắt cứng của PDF thành đoạn: xuống đoạn khi dòng sau mở đầu mục (1., 1.1., a), -, I.) hoặc là dòng tiêu đề chữ hoa, hoặc dòng trước kết thúc
   bằng . : ; ? ! và dòng sau bắt đầu bằng chữ hoa. Các đoạn cách nhau một dòng trống (stage chunk cắt ở ranh giới đoạn).
"""

import re
import unicodedata

PRIVATE_USE = re.compile("[-]")
PUA_DASH = {"": "-", "": "-", "": "-", "": "-"}
CHAR_FIX = str.maketrans({"ƣ": "ư", "Ƣ": "Ư", "Ð": "Đ", "Ɖ": "Đ", "ǎ": "ă", "㎡": "m²"})  # font ghi ư bằng ƣ (U+01A3), Đ bằng Ð / Ɖ (đo trên 1.726 bài)
_SPACES = re.compile(r"[ \t ​]+")
_RULE_LINE = re.compile(r"^[\W_]{3,}$")  # chỉ gồm gạch / ký hiệu, vd "------------"
_PAGE_NO = re.compile(r"^(?:trang\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?$", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")
_BOILER = re.compile(
    r"^(?:cộng hòa xã hội chủ nghĩa việt|cộng hòa xã hội chủ nghĩa việt nam|cộng hoà xã hội chủ nghĩa việt nam|độc lập\s*[-–—]\s*tự do\s*[-–—]\s*hạnh phúc|"
    r"nhân danh|nước|nước cộng hòa xã hội chủ nghĩa việt nam|nước cộng hoà xã hội chủ nghĩa việt nam|nhân danh nước cộng hòa xã hội chủ nghĩa việt nam)$",
    re.IGNORECASE)
_INLINE_BOILER = re.compile(r"CỘNG H(?:ÒA|OÀ) XÃ HỘI CHỦ NGHĨA VIỆT NAM|(?i:Độc lập\s*[-–—]\s*Tự do\s*[-–—]\s*Hạnh phúc)")  # hai cột dính một dòng: "TẠI ĐÀ NẴNG Độc lập - Tự do - Hạnh phúc Quyết định ..."; quốc hiệu CHỈ khớp chữ hoa (vòng 7: "nước Cộng hòa xã hội chủ nghĩa Việt Nam" trong thân bản án không được xoá giữa câu)
_QUOC_HIEU_LINE = re.compile(r"^(?:NƯỚC\s+)?CỘNG\s+H(?:ÒA|OÀ)\s+XÃ\s+HỘI\b.{0,45}$")  # dòng quốc hiệu kể cả khi lớp chữ rơi chữ ("CHỦ N VIỆT NAM", "VỆT NAM"); chỉ chữ hoa, để dòng thân văn bản bắt đầu bằng "Cộng hòa xã hội chủ nghĩa Việt Nam ..." không bị bỏ
_RECIPIENTS = re.compile(r"^\W*nơi\s+nhận\s*:?\s*(?:(?:TM|KT|TL|T/M|THẨM PHÁN|CHỦ TỌA)\b.*)?$", re.IGNORECASE)  # "* Nơi nhận:", "Nơi nhận: TM. HỘI ĐỒNG ..." (hai cột dính một dòng)
_SIGN_TITLE = re.compile(r"^(?:THẨM PHÁN|CHỦ TỌA|CÁC THẨM PHÁN|\(Đã ký\))", re.IGNORECASE)
_GLUED_RECIPIENTS = re.compile(r"([.;])(?=Nơi\s+nhận\s*:)")  # "tuyên án.Nơi nhận:" dính một dòng
_SIGNATURE = re.compile(r"^(?:TM\.|T/M|KT\.|TL\.)\s*\S")  # "TM. HỘI ĐỒNG ...", "TM.HỘI ĐỒNG ..." (chữ hoa "TM."; vòng 7: không phân biệt hoa thường như trước, thiếu khoảng trắng sau "TM." cũng khớp)
_SIGN_BLOCK = re.compile(r"^(?:CÁC THẨM PHÁN|THẨM PHÁN|THÀNH VIÊN HỘI ĐỒNG|CHỦ TỌA PHIÊN|\(Đã ký\))")  # khối chữ ký chữ hoa khi bản án không có "Nơi nhận" (chỉ chữ hoa: "Thẩm phán ..." trong thân văn bản giữ nguyên)
MAX_TAIL_LINES = 45  # khối "Nơi nhận" + chữ ký dài hơn số dòng này thì không cắt (không phải khối cuối)
HEADER_MIN_PAGES = 3
HEADER_MIN_SHARE = 0.25
_LIST_START = re.compile(r"^(?:\d+(?:\.\d+)*[.)]\s|[a-zđ]\)\s|[-•+*]\s|[IVX]+[.)]\s)")
_SENTENCE_END = (".", ":", ";", "?", "!", "”", '"', ")")


def replace_private_use(text: str) -> tuple[str, int]:
    """D3: đổi gạch đầu dòng private-use (PUA_DASH) thành "-", bỏ ký tự private-use còn lại. Trả (text, số ký tự đã đổi / bỏ)."""
    n = len(PRIVATE_USE.findall(text))
    return PRIVATE_USE.sub(lambda m: PUA_DASH.get(m.group(), ""), text), n


def _is_heading(line: str) -> bool:
    """Dòng tiêu đề chữ hoa (>= 4 chữ cái, không có chữ thường), vd "NHẬN ĐỊNH CỦA TÒA ÁN:"."""
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 4 and not any(c.islower() for c in letters)


def _page_lines(page: str, stats: dict) -> list[str]:
    """Dòng của một trang sau bước 1-2 (đổi private-use, gộp khoảng trắng, bỏ dòng trống và đường kẻ)."""
    page = _GLUED_RECIPIENTS.sub(r"\1\n", unicodedata.normalize("NFC", page).translate(CHAR_FIX))
    page, n = replace_private_use(page)
    stats["private_use"] = stats.get("private_use", 0) + n
    lines = []
    for raw in page.splitlines():
        line = _SPACES.sub(" ", raw).strip()
        if not line:
            continue
        if _RULE_LINE.match(line):
            stats["rule_lines"] = stats.get("rule_lines", 0) + 1
            continue
        lines.append(line)
    return lines


def _edges(lines: list[str]) -> set[int]:
    """Chỉ số các dòng thuộc hai dòng đầu / hai dòng cuối của trang."""
    n = len(lines)
    return set(range(min(2, n))) | set(range(max(n - 2, 0), n))


def strip_page_furniture(pages_lines: list[list[str]], stats: dict) -> list[list[str]]:
    """D4: bỏ số trang lẻ và đầu / chân trang lặp (xem docstring module). Trả danh sách dòng mỗi trang."""
    seen: dict[str, int] = {}
    for lines in pages_lines:
        for k in {_DIGITS.sub("#", lines[i]) for i in _edges(lines)}:
            seen[k] = seen.get(k, 0) + 1
    need = max(HEADER_MIN_PAGES, HEADER_MIN_SHARE * len(pages_lines))
    out = []
    for lines in pages_lines:
        edges, kept = _edges(lines), []
        for i, line in enumerate(lines):
            if i in edges and (_PAGE_NO.match(line) or (len(pages_lines) >= HEADER_MIN_PAGES and seen[_DIGITS.sub("#", line)] >= need)):
                stats["furniture_lines"] = stats.get("furniture_lines", 0) + 1
                continue
            kept.append(line)
        out.append(kept)
    return out


def strip_boilerplate(lines: list[str], stats: dict) -> list[str]:
    """D7: bỏ dòng quốc hiệu / tiêu ngữ và khối cuối từ "Nơi nhận" (hoặc từ dòng ký "TM. ..." / "THẨM PHÁN ..." chữ hoa trong 12 dòng cuối nếu không có "Nơi nhận")."""
    stripped = []
    for ln in lines:
        new = _SPACES.sub(" ", _INLINE_BOILER.sub(" ", ln)).strip()
        if new != ln:
            stats["boilerplate_lines"] = stats.get("boilerplate_lines", 0) + 1
        if new:
            stripped.append(new)
    lines, prev_dropped_viet = [], False
    for ln in stripped:
        if _BOILER.match(ln) or _QUOC_HIEU_LINE.match(ln) or (prev_dropped_viet and ln.lower() == "nam"):  # "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT" + "NAM" ngắt hai dòng
            stats["boilerplate_lines"] = stats.get("boilerplate_lines", 0) + 1
            prev_dropped_viet = ln.lower().endswith("nghĩa việt")
            continue
        prev_dropped_viet = False
        lines.append(ln)
    cut = None
    for i in range(len(lines) - 1, -1, -1):
        if _RECIPIENTS.match(lines[i]):
            cut = i
            break
    if cut is not None and len(lines) - cut <= MAX_TAIL_LINES:
        stats["tail_lines"] = stats.get("tail_lines", 0) + len(lines) - cut
        stats["tail_cut"] = 1
        lines = lines[:cut]
        window = 6  # khối ký của văn bản đứng NGAY TRƯỚC "Nơi nhận" (hai cột đọc theo thứ tự ngược): chỉ nhìn vài dòng cuối còn lại
    else:
        window = 12
    for i in range(max(0, len(lines) - window), len(lines)):
        if _SIGNATURE.match(lines[i]) or _SIGN_BLOCK.match(lines[i]):
            stats["tail_lines"] = stats.get("tail_lines", 0) + len(lines) - i
            stats["tail_cut"] = 1
            lines = lines[:i]
            break
    out, i = [], 0
    while i < len(lines):  # khối "Nơi nhận" ở giữa (văn bản kèm bản án khác): bỏ dòng "Nơi nhận", các dòng gạch đầu dòng và dòng ký tên liền sau
        if _RECIPIENTS.match(lines[i]):
            stats["mid_recipients"] = stats.get("mid_recipients", 0) + 1
            i += 1
            while i < len(lines) and (lines[i][:1] in "-•*" or _SIGNATURE.match(lines[i]) or _SIGN_TITLE.match(lines[i])):
                i += 1
            continue
        out.append(lines[i])
        i += 1
    return out


def join_paragraphs(lines: list[str]) -> str:
    """D4: ghép dòng ngắt cứng thành đoạn (quy tắc ở docstring module); các đoạn cách nhau một dòng trống."""
    paras: list[str] = []
    for line in lines:
        if not paras:
            paras.append(line)
            continue
        prev = paras[-1]
        new_para = (_LIST_START.match(line) or _is_heading(line) or _is_heading(prev.rsplit("\n", 1)[-1])
                    or (prev.endswith(_SENTENCE_END) and line[0].isupper()))  # "Điều N" chỉ mở đoạn mới sau câu đã kết thúc (nhánh cuối, vì "Điều" viết hoa): "... quy định tại" + "Điều 51 ..." là một câu
        if new_para:
            paras.append(line)
        else:
            paras[-1] = prev + " " + line
    return "\n\n".join(paras)


def clean_anle_pages(pages: list[str]) -> tuple[str, dict]:
    """
    Làm sạch chữ các trang của một văn bản (bước 1-5 ở docstring module).

    Args:
        pages: Chữ từng trang (trang chưa OCR / rỗng truyền "").

    Returns:
        (văn bản đã làm sạch, stats: private_use, rule_lines, furniture_lines, boilerplate_lines, tail_lines, tail_cut).
    """
    stats: dict = {}
    pages_lines = strip_page_furniture([_page_lines(p, stats) for p in pages], stats)
    lines = strip_boilerplate([ln for page in pages_lines for ln in page], stats)
    return join_paragraphs(lines), stats
