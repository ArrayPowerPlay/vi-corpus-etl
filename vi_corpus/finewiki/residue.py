"""
Rác còn sót trong chữ FineWiki, tìm được khi đọc tay mẫu pipeline (WK-12, 2026-12-08; số bài đo trên cả kho 1,28 triệu bài).

Các hàm ở đây được vi_corpus.finewiki.clean.clean_text gọi. Nguyên tắc: chỉ xoá / sửa mẫu nhận ra chắc chắn là rác của bước dựng HTML -> markdown;
chữ nội dung giữ nguyên. Khối mã và công thức đã được thay bằng chỗ giữ chỗ trước khi các luật chạy nên không bị đụng.

1. Khối mã bị vỡ (269 bài): FineWiki xuống dòng quanh từng từ tô màu ("int\\n\\ntotal\\n\\n="). Cột `wikitext` còn nguyên mã trong
   <syntaxhighlight> / <source> / <pre>: khối nào trùng từng ký tự (bỏ mọi khoảng trắng) thì thay bằng bản trong wikitext (~74% khối vỡ).
   Khối ``` chứa cây MathML trải thành mỗi ký hiệu một dòng (công thức đặt trong dòng thụt lề, ~70 khối) chỉ giữ công thức LaTeX `{\\displaystyle ...}` ở cuối.
2. Bàn cờ vua (73 bài, ~373.000 lần): mỗi ô của bảng là mô tả CẢ bàn cờ ("a8 black rook · c8 black bishop · ..."). Bỏ các dòng bàn cờ.
3. Chú thích tiếng Anh / Pháp của bảng dân số xã Pháp ("From the year 1962 on: No double counting...", 4.739 bài). Bỏ dòng.
4. Chữ giao diện: "Upload image" (129 bài), "Lưu trữ ... tại Wayback Machine", "Bài viết này vẫn còn sơ khai...", "[sửa | sửa mã nguồn]",
   "Lỗi Lua: ...", tuỳ chọn ảnh "liên_kết=|viền", tên tệp ảnh "Tập tin:x.jpg", khoá sắp xếp tuổi "&0000000000000999.000000".
5. Mã wiki chưa dựng (~900 bài): khối bản mẫu chưa đóng ("{{Bảng phân loại" + "| regnum = ..."), "}}" / "|}" lẻ, "[[a|b]]" -> "b",
   "'''đậm'''" -> "đậm", "== Mục ==" -> "## Mục", thuộc tính ô bảng 'style="..." class="..."', thẻ HTML của công cụ dịch (id="mw...", cx-link).
6. Bảng lồng nhau bị trải thành "\\| \\| \\| ..." (888 bài, cây phả hệ / bảng trong bảng): gộp thành " · ", giữ mọi chữ.
7. Hộp "Đánh giá chuyên môn" của album mà mọi điểm đều rỗng (sao là ảnh, 427 bài): bỏ cả hộp.
8. Dấu đầu dòng dồn "- - X" (danh sách lồng nhau, 463 bài) thành "- X"; ô "không khung" (tuỳ chọn ảnh bị dịch, 232 bài) thành ô rỗng.
   Ngoặc rỗng " ()" do giá trị mất (780 bài); số của bản mẫu nguồn dính sau quận lỵ ("Quận lỵ đóng ở Mount Ayr6.", "...Colby.6", ~1.200 bài)
   và sau toạ độ ("(45.40, -122.56)1.", 67 bài).
9. Khối bảng (>= 2 dòng bảng, giữa hai dòng trống) lặp y hệt một khối trước đó trong cùng bài: bỏ bản lặp (534 bài, 2,3 triệu ký tự; chủ yếu
   cây phân loại `{{clade}}` bung ra nhiều lần và bảng kết quả LMHT).
"""

import html
import re
from collections import Counter

# ---------------------------------------------------------------- 1. khối mã
_FENCE = re.compile(r"^```[^\n]*\n.*?^```[ \t]*$", re.M | re.S)
_CODE_SOURCE = re.compile(r"<(syntaxhighlight|source|pre|code|poem)\b[^>]*>(.*?)</\1>", re.S | re.I)
_CODE_PLACEHOLDER = "\x00C{}\x00"
_CODE_PLACEHOLDER_RE = re.compile("\x00C(\\d+)\x00")
_WHITESPACE = re.compile(r"\s+")
_MATHML_TREE = re.compile(r"\n {6}[ \t]*\n[ \t]*\n {8}")  # thụt lề tăng dần giữa các dòng trống: cây MathML bị trải thành chữ
_DISPLAY_OPEN = re.compile(r"\{\\(?:displaystyle|textstyle)\b")


def _mathml_formulas(body: str) -> list[str]:
    """Các công thức `{\\displaystyle ...}` ngoài cùng (ngoặc cân) của một khối MathML bị trải thành chữ."""
    out, pos = [], 0
    for m in _DISPLAY_OPEN.finditer(body):
        if m.start() < pos:
            continue
        depth, i = 0, m.start()
        while i < len(body):
            if body[i] == "\\":
                i += 2
                continue
            depth += {"{": 1, "}": -1}.get(body[i], 0)
            if depth == 0:
                out.append(body[m.start():i + 1])
                pos = i + 1
                break
            i += 1
    return out


def protect_code(text: str, wikitext: str | None, stats: Counter) -> tuple[str, list[str]]:
    """
    Thay mỗi khối mã ``` bằng chỗ giữ chỗ (để các luật làm sạch không sửa mã), khôi phục ngắt dòng của khối từ wikitext nếu khớp từng ký tự.

    Returns:
        (text có chỗ giữ chỗ, danh sách khối mã theo thứ tự chỗ giữ chỗ).
    """
    if "```" not in text:
        return text, []
    sources = {}
    for m in _CODE_SOURCE.finditer(wikitext or ""):
        body = m.group(2)
        for variant in (body, html.unescape(body)):
            sources.setdefault(_WHITESPACE.sub("", variant), variant)
    blocks: list[str] = []

    def keep(m: re.Match) -> str:
        """Giữ một khối mã, thay bằng bản wikitext khi trùng nội dung."""
        block = m.group(0)
        first, _, rest = block.partition("\n")
        body = rest[:rest.rfind("```")]
        if "displaystyle" in body and _MATHML_TREE.search(body) and (formulas := _mathml_formulas(body)):
            stats["mathml_blocks"] += 1
            return "\n".join(formulas)  # không giấu: convert_math đổi tiếp thành $$...$$
        original = sources.get(_WHITESPACE.sub("", body))
        if original is not None and original.strip("\n").rstrip() != body.rstrip():
            block = f"{first}\n{original.strip(chr(10)).rstrip()}\n```"
            stats["code_restored"] += 1
        blocks.append(block)
        return _CODE_PLACEHOLDER.format(len(blocks) - 1)

    return _FENCE.sub(keep, text), blocks


def restore_code(text: str, blocks: list[str]) -> str:
    """Thay chỗ giữ chỗ bằng khối mã."""
    return _CODE_PLACEHOLDER_RE.sub(lambda m: blocks[int(m.group(1))], text) if blocks else text


# ---------------------------------------------------------------- 5. mã wiki chưa dựng
_EMPTY_MATH = re.compile(r"\{\\(?:displaystyle|textstyle)\s*\}")
_TEMPLATE_OPEN = re.compile(r"^\{\{[^{}\n]*$")
_TEMPLATE_PARAM = re.compile(r"^\s*\||^\s*\}\}\s*$")
_YEAR_PARAM = re.compile(r"^\s*\|\s*(\d{4})\s*=\s*([\d.,]+)\s*$")
_LONE_CLOSE = re.compile(r"^[ \t]*(?:\}\}|\|\}|\{\|.*|[\w ]{1,30}(?:\|[^|\n{}]{0,40}){2,}\}\})[ \t]*(?:\n|$)", re.M)
_WIKI_HEADING = re.compile(r"^(={2,5})[ \t]*([^=\n]{1,120}?)[ \t]*(?:={2,5})?[ \t]*$", re.M)
_WIKI_LINK = re.compile(r"(?<![\w\]\[])\[\[(?:[^\[\]\n|]*\\?\|)*([^\[\]\n|]*[^\W\d_][^\[\]\n|]*)\]\]")
_CELL_ATTRS = re.compile(r"(?:\\\|[ \t]*)?(?:\b(?:style|class|align|valign|colspan|rowspan|bgcolor|width|data-sort-value|scope)[ \t]*=[ \t]*"
                         r"(?:\"[^\"\n]*\"|[#\w%-]+)[ \t]*;?[ \t]*)+(?:\\\|[ \t]*)?")
_TAG_MARK = r"(?:rel=\"mw:|id=\"mw|data-linkid|cx-link|about=\"#mwt|typeof=\"mw:)"
_PARSOID_PAIR = re.compile(rf"<(a|i|b|u|p|span|sup|sub|div|small|h[1-6])\b[^<>\n]*{_TAG_MARK}[^<>\n]*>(.*?)</\1>")
_PARSOID_SINGLE = re.compile(rf"<(?:br|img|link|meta)\b[^<>\n]*{_TAG_MARK}[^<>\n]*>")
_PLAIN_TAG_PAIR = re.compile(r"<(i|b)>([^<>\n]{1,200}?)</\1>")
_SPACED_LINK = re.compile(r"\[\[(?:[^\[\]\n|]*\\?\|)?([^\[\]\n|]*[^\W\d_][^\[\]\n|]*)\][ \t]\]")
_AMP = re.compile(r"(?<=[\w ])&amp;(?=[\w ])")
_NBSP_ENTITY = re.compile(r"(?<=\w)&nbsp;(?=\w)")


def drop_template_leaks(text: str, stats: Counter) -> str:
    """
    Bỏ khối bản mẫu chưa đóng bị dựng thành chữ: dòng "{{Tên" rồi các dòng "| khoá = giá trị" / "}}". Riêng "|1962 = 40" của {{Demography}} là
    số dân nên đổi thành "- 1962: 40".
    """
    if "{{" not in text:
        return text
    out, inside = [], False
    for line in text.split("\n"):
        if _TEMPLATE_OPEN.match(line):
            inside = True
            stats["template_leaks"] += 1
            continue
        if inside:
            if year := _YEAR_PARAM.match(line):
                out.append(f"- {year.group(1)}: {year.group(2)}")
                continue
            if _TEMPLATE_PARAM.match(line):
                continue
            inside = False
        out.append(line)
    return "\n".join(out)


def strip_wiki_markup(text: str, stats: Counter, ref_titles: frozenset[str] = frozenset()) -> str:
    """
    Dựng nốt mã wiki còn sót (xem docstring module, mục 5), chạy trên text đã giấu khối mã và công thức.

    `ref_titles`: tiêu đề mục tham khảo. "==Tham khảo==" còn sót chỉ bị bỏ DÒNG tiêu đề, không đổi thành "## ..." vì mục dạng mã wiki thường đặt sai chỗ
    (cả thân bài nằm dưới nó) và drop_sections sẽ xoá mất.
    """
    text, n = _EMPTY_MATH.subn("", text)
    stats["math_empty"] += n
    text = drop_template_leaks(text, stats)
    if "}}" in text or "|}" in text or "{|" in text:
        text, n = _LONE_CLOSE.subn("", text)
        stats["wiki_lines"] += n
    if "==" in text:
        text, n = _WIKI_HEADING.subn(
            lambda m: "" if m.group(2).strip(" :").lower() in ref_titles else f"{'#' * len(m.group(1))} {m.group(2)}", text)
        stats["wiki_headings"] += n
    if "[[" in text:
        text, n = _WIKI_LINK.subn(r"\1", text)
        stats["wiki_links"] += n
        text, n = _SPACED_LINK.subn(r"\1", text)  # "[[Hồ Teshekpuk] ]"
        stats["wiki_links"] += n
    if "'''" in text:
        stats["wiki_bold"] += text.count("'''")
        text = text.replace("'''", "")
    if "=\"" in text or "<" in text:
        for _ in range(3):  # thẻ lồng nhau
            text, n = _PARSOID_PAIR.subn(r"\2", text)
            stats["parsoid_tags"] += n
            if not n:
                break
        text, n = _PARSOID_SINGLE.subn(" ", text)
        stats["parsoid_tags"] += n
    if ("</i>" in text or "</b>" in text) and "HTML" not in text:
        text, n = _PLAIN_TAG_PAIR.subn(r"\2", text)
        stats["html_pairs"] += n
    if "&" in text and "HTML" not in text and "XML" not in text:  # bài về HTML nhắc thực thể như nội dung
        text, a = _AMP.subn("&", text)
        text, b = _NBSP_ENTITY.subn(" ", text)
        stats["html_entities"] += a + b
    return text


# ---------------------------------------------------------------- 4. chữ giao diện
_UI_PATTERNS = (
    ("wayback", "Wayback", re.compile(r"[ \t]?Lưu trữ(?: ngày \d{1,2} tháng \d{1,2} năm \d{4}| \d{4}-\d{2}-\d{2})? tại Wayback Machine\.?")),
    ("upload_image", "Upload image", re.compile(r"[ \t]?(?:·[ \t]*)?Upload image")),
    ("stub_notice", "Bạn có thể giúp Wikipedia", re.compile(
        r"(?:Bài(?: viết)? [^.\n|]{0,90}(?:sơ khai|chưa hoàn chỉnh)\.[ \t]*|Đây là một danh sách chưa hoàn chỉnh\.[ \t]*)?"
        r"Bạn có thể giúp Wikipedia[^.\n|]{0,90}\.")),
    ("edit_links", "[sửa", re.compile(r"[ \t]?\[sửa(?: \| sửa mã nguồn| mã nguồn)?\]")),
    ("lua_errors", "Lỗi Lua", re.compile(r"Lỗi Lua(?: trong [^\n|]*)?: [^\n|]*")),
    ("image_options", "liên_kết=", re.compile(r"liên_kết=[ \t]*(?:\\?\|)?[ \t]*(?:viền)?[ \t]*(?:\\?\|)?[ \t]*")),
    ("image_files", ":", re.compile(r"(?:\b(?:Tập tin|File|Image)|(?<![\w ])Hình):[^|\n\]\[:<>]{1,150}?\.(?:jpe?g|png|svg|gif|tiff?)\b", re.I)),
    ("sort_keys", "&0000", re.compile(r"&0{6,}\d+(?:\.\d+)?")),
    ("image_options", "không khung", re.compile(r"(?<=\| )không khung(?= \|)")),  # tuỳ chọn ảnh "frameless" bị dịch, ô chân dung (232 bài)
)


def strip_ui_text(text: str, stats: Counter) -> str:
    """Bỏ chữ của giao diện wiki (xem docstring module, mục 4). Mỗi mẫu chỉ chạy khi chuỗi neo có trong bài (đỡ tốn CPU)."""
    for key, anchor, pattern in _UI_PATTERNS:
        if anchor in text:
            text, n = pattern.subn("", text)
            if n:
                stats[key] += n
    return text


# ---------------------------------------------------------------- 2, 3, 6, 7. bảng
_CHESS_PIECE = re.compile(r"\b[a-h][1-8] (?:black|white) (?:king|queen|rook|bishop|knight|pawn)\b")
_CHESS_FILES = re.compile(r"^\|[ \t|]*a \| b \| c \| d \| e \| f \| g \| h[ \t|]*$")
_CHESS_EMPTY_RANK = re.compile(r"^\|[ \t]*[1-8][ \t]*\|[ \t|]*(?:[1-8][ \t]*\|)?[ \t]*$")
_CENSUS_NOTE = re.compile(r"^[ \t|]*(?:From the year \d{4} on: No double counting|Census count starting from \d{4}|Nombre retenu à partir de \d{4})")
_NESTED_PIPES = re.compile(r"[ \t]*(?:\\\|[ \t]*(?::?-{2,}:?[ \t]*)?)+")


def clean_table_residue(text: str, stats: Counter) -> str:
    """Bỏ dòng bàn cờ, dòng chú thích điều tra dân số, gộp ô của bảng lồng nhau (xem docstring module, mục 2, 3, 6)."""
    chess = " black " in text or " white " in text
    chess = chess and _CHESS_PIECE.search(text) is not None
    census = "No double counting" in text or "Census count" in text or "Nombre retenu" in text
    nested = "\\| " in text
    attrs = "=" in text
    if not (chess or census or nested or attrs):
        return text
    out = []
    for line in text.split("\n"):
        table = line.startswith("|")
        if chess and table and (_CHESS_FILES.match(line) or _CHESS_EMPTY_RANK.match(line) or _CHESS_PIECE.search(line)):
            stats["chess_rows"] += 1
            continue
        if census and _CENSUS_NOTE.match(line):
            stats["census_notes"] += 1
            continue
        if attrs and table and "=" in line:
            line, n = _CELL_ATTRS.subn("", line)
            stats["cell_attrs"] += n
        if nested and table and line.count("\\|") >= 4:
            line = _NESTED_PIPES.sub(" · ", line)
            line = re.sub(r"\| *· *", "| ", line)
            line = re.sub(r" *· *\|", " |", line)
            stats["nested_rows"] += 1
        out.append(line)
    return "\n".join(out)


_RATING_HEAD = re.compile(r"^\| Nguồn \| Đánh giá \|$")
_EMPTY_VALUE_ROW = re.compile(r"^\| [^|]+ \| *\|$")
_SEPARATOR_ROW = re.compile(r"^\|(?: *:?-+:? *\|)+$")
_RATING_TITLES = ("| Đánh giá chuyên môn | |", "| Nguồn đánh giá | |", "| Đánh giá chuyên môn |  |", "| Nguồn đánh giá |  |")


def drop_empty_ratings(text: str, stats: Counter) -> str:
    """
    Bỏ hộp đánh giá album mà không dòng nào có điểm (sao là ảnh nên mất, mục 7). Chạy SAU clean_tables (ô đã bỏ đệm).
    """
    if "| Nguồn | Đánh giá |" not in text:
        return text
    lines = text.split("\n")
    drop: set[int] = set()
    for i, line in enumerate(lines):
        if not _RATING_HEAD.match(line):
            continue
        j = i + 1
        while j < len(lines) and lines[j].startswith("|"):
            j += 1
        body = [ln for ln in lines[i + 1:j] if not _SEPARATOR_ROW.match(ln)]
        if not all(_EMPTY_VALUE_ROW.match(ln) for ln in body):
            continue
        start = i
        while start > 0 and lines[start - 1] in _RATING_TITLES:
            start -= 1
        drop.update(range(start, j))
        stats["empty_ratings"] += 1
    return "\n".join(ln for k, ln in enumerate(lines) if k not in drop)


# ---------------------------------------------------------------- 8. dòng lẻ
_EMPTY_PARENS = re.compile(r"(?<=[\w²³%.\]\"”’]) \([ \t]*[;,]?[ \t]*\)")  # sau chữ / đơn vị; "| () |" của bảng kết quả giữ
_EMPTY_SPEC = re.compile(r"^[ \t]*- [^:\n]{1,60}:[ \t]*\Z")
_COUNTY_REF = re.compile(r"([Qq]uận (?:lỵ|lị) (?:đóng ở|là|của)[^.\n]{0,60}?(?:[^\W\d_](?=6(?:[.,;]| và ))|[^\W\d_]\.))6(?!\w|[.,]\d)")
_COORD_REF = re.compile(r"(\(-?\d{1,3}\.\d{3,}, -?\d{1,3}\.\d{3,}\))\d{1,2}(?=\.(?!\d)|\s|$)", re.M)
_URL_LINE = re.compile(r"^[ \t]*(?:[-*][ \t]+)?https?://\S+[ \t]*(?:\n|$)", re.M)
_NESTED_BULLET = re.compile(r"^- (?:- )+(?=\S)", re.M)  # "- - Shuotherium": dấu đầu dòng của danh sách lồng nhau bị dồn (463 bài)
_EMPTY_ITEM = re.compile(r"^[ \t]*[-*•][ \t]*(?:\n|\Z)", re.M)


def clean_small_residue(text: str, stats: Counter) -> str:
    """Ngoặc rỗng, số dính sau quận lỵ, dòng chỉ có URL, dấu đầu dòng không có chữ (xem docstring module, mục 8)."""
    if "()" in text or "( " in text:
        lines = text.split("\n")
        kept = []
        for line in lines:
            if _EMPTY_SPEC.match(line.replace("()", "")):  # "- Chiều cao:  ()": thông số mất cả giá trị
                stats["empty_parens"] += 1
                continue
            new, n = _EMPTY_PARENS.subn("", line)
            if n:
                stats["empty_parens"] += n
                if _EMPTY_SPEC.match(new):  # "- Chiều cao: ()" không còn giá trị nào
                    continue
            kept.append(new)
        text = "\n".join(kept)
    if "uận l" in text:
        text, n = _COUNTY_REF.subn(r"\1", text)
        stats["county_refs"] += n
    if "(" in text:
        text, n = _COORD_REF.subn(r"\1", text)
        stats["coord_refs"] += n
    if "http" in text:
        text, n = _URL_LINE.subn("", text)
        stats["url_lines"] += n
    if "- - " in text:
        text, n = _NESTED_BULLET.subn("- ", text)
        stats["nested_bullets"] += n
    text, n = _EMPTY_ITEM.subn("", text)
    stats["empty_items"] += n
    return text


# ---------------------------------------------------------------- 9. khối bảng lặp
def drop_repeated_table_blocks(text: str, stats: Counter) -> str:
    """Bỏ khối bảng (>= 2 dòng, mọi dòng là dòng bảng) trùng y hệt một khối đứng trước trong cùng bài (xem docstring module, mục 9)."""
    if text.count("\n|") < 4:
        return text
    seen: set[str] = set()
    out = []
    for block in text.split("\n\n"):
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if len(lines) >= 2 and all(ln.startswith("|") for ln in lines):
            if block in seen:
                stats["repeated_table_blocks"] += 1
                continue
            seen.add(block)
        out.append(block)
    return "\n\n".join(out)
