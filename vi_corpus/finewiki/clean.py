"""
Làm sạch chữ của một bài FineWiki tiếng Việt (WK-05, WK-06, WK-07; số đo và ví dụ rác ở docs/sources/WIKI_SO_SANH.md mục 4.3, 7).

Chỉ xoá những gì chắc chắn là rác của bước dựng HTML -> markdown, không sửa chữ đúng. Thứ tự (clean_text):
1. Ký tự: `\\xa0` -> dấu cách, bỏ BOM `\\ufeff` (normalize của pipeline cũng làm, làm sớm để các luật dưới khớp được).
2. Công thức (WK-06): `{\\displaystyle ...}` / `{\\textstyle ...}` (ngoặc nhọn cân) -> `$$...$$` khi công thức đứng một mình trên dòng, `$...$` khi nằm
   trong câu, để vi_corpus.pipeline.spans.strip_math_code tách được công thức khỏi văn xuôi ở stage language / quality (dấu `}}`, `\\frac` không bị tính
   là ký hiệu rác). Ngoặc không cân thì giữ nguyên. Vùng công thức được thay bằng chỗ giữ chỗ trong lúc chạy các luật sau nên không luật nào sửa bên
   trong công thức (vd `Y=[0,1]`, `\\\\[6pt]`).
3. Dòng danh sách chú thích còn sót (`12. ↑  "..."`, `3. 1 2 3  ...`): là trích dẫn tài liệu (có "Truy cập", "Lưu trữ", ISBN, URL, "(2007)",
   tên bài trong ngoặc kép...) thì bỏ cả dòng; còn lại là ghi chú nội dung ("Bao gồm Cúp bóng đá Đức và Cúp FA.") nên chỉ bỏ dấu "12. ↑".
4. Mục tham khảo còn sót: mục có tiêu đề thuộc REF_HEADINGS bị bỏ cả mục (kể cả mục con); tiêu đề thuộc REF_HEADINGS_IF_LIST ("Liên kết", "Nguồn",
   "Chú giải", "Ghi chú"...) chỉ bị bỏ khi thân mục phần lớn là dòng danh sách / chú thích (vì "Liên kết" còn là liên kết hoá học, "Nguồn" là nguồn sông).
   Sau đó bỏ tiêu đề mục rỗng thật (không có chữ, không có mục con); tiêu đề cha có mục con là cấu trúc đúng nên giữ.
5. Dòng `Bản mẫu:X` đứng riêng (bản mẫu không tồn tại khi dựng trang) bị bỏ; ô bảng chỉ chứa `Bản mẫu:X` thành ô rỗng. `Bản mẫu:` nằm giữa câu
   (hiếm, ~0,07% bài) giữ nguyên vì chữ sau nó thường là nội dung thật ("Bản mẫu:Country data Philippine Carlos Santos").
6. Thông báo lỗi của MediaWiki: "Đã đưa tham số không hợp lệ vào hàm {{#coordinates:}}", lỗi trích dẫn CS1 ("{{Chú thích web}}: Kiểm tra giá trị
   ... (trợ giúp)", "Quản lý CS1: ... (liên kết)"), "Lỗi Lua trong Mô_đun:...", "Lỗi biểu thức: ...", "Lỗi kịch bản: ...", thẻ HTML sót
   (`<sup id=...>`, `</ref>`, `<br>`...), tham số bản mẫu trống `{{{33}}}`.
7. Số trang trích dẫn dính sau câu: `...Liên bang Đông Dương.:96`, `...Hercules.":53`, `...xe tải[31]:512` (chỉ sau dấu kết câu / ngoặc kép /
   chú thích, KHÔNG sau ")" vì `Journal 29(6):1047-1051` là tập (số):trang của tài liệu tham khảo).
8. Chú thích: `[12]`, `[ 18 ]` (1-3 chữ số; `[1859]` là năm xuất bản theo quy ước danh pháp, giữ), `[note 3]`, `[cần dẫn nguồn]`, `[liên kết hỏng]`...
   và mã liên kết liên ngôn ngữ dính sau tên (`Lưu Trinh\\xa0[zh]`, bỏ ở bước 1 trước khi đổi `\\xa0`). Không đụng `[a]` (ký hiệu ngữ âm [a], [e] trùng dạng với chú thích chữ cái),
   `[...]`, `[sic]`, `[10–7]` (tie-break quần vợt), `[HBR2]` (hoá học), IPA.
9. Bảng markdown (WK-07): bỏ khoảng trắng đệm trong ô và gạch kẻ dài (`| ---------- |` -> `| --- |`); dòng mà mọi ô giống hệt nhau và có chữ
   (ô gộp bị bung ra mọi cột: "| Dữ liệu khí hậu của Caen | Dữ liệu khí hậu của Caen | ...") chỉ giữ ô đầu, các ô sau để rỗng (giữ số cột).
   Dòng có chữ số giống nhau ở mọi ô ("| 0 | 0 | 0 |") là dữ liệu thật nên không gộp. Dòng mọi ô rỗng ("| | |", cây phân loại `{{clade}}` bung ra) bị bỏ.
10. `[[` / `]]` lẻ của liên kết wikitext hỏng ("loài thực vật]] thuộc họ") bị bỏ; ngoặc có cặp trên cùng dòng (mã "a[b[i]]") giữ.

11. Rác tìm được khi đọc tay mẫu (WK-12, CLEAN 6): khối mã vỡ, bàn cờ, chú thích dân số tiếng Anh, chữ giao diện, mã wiki chưa dựng,
   bảng lồng nhau, hộp đánh giá rỗng, ngoặc rỗng, số dính sau quận lỵ, mục tham khảo tiêu đề tiếng Anh: xem vi_corpus.finewiki.residue.
   Khối mã ``` được giấu đi trước mọi luật (trước đó `[1]` trong mã bị coi là chú thích, chú thích "#" của Python bị coi là tiêu đề rỗng).

Không xử lý (lỗi chấp nhận, NS-75): số mũ bị dẹp (`10⁶` thành `106`), infobox không có trong `text`. Lỗ số liệu do bản mẫu không dựng được
("quận có dân số người.") chỉ được đếm (`value_holes`), không sửa.
Nâng CLEAN_VERSION khi đổi một luật để stage ingest tự chạy lại (vân tay ingest, vi_corpus.pipeline.runner.stage_params).
"""

import re
from collections import Counter

from vi_corpus.finewiki import residue

CLEAN_VERSION = "8"  # 8 = "- - X" -> "- X", ô "không khung" rỗng;  7 = bỏ khối bảng lặp y hệt trong bài (cây {{clade}} bung);  6 = rác đọc tay WK-12 (vi_corpus.finewiki.residue): giữ / khôi phục khối mã, bàn cờ, chú thích dân số, mã wiki sót, chữ giao diện;  5 = bỏ "[[" / "]]" lẻ (liên kết wikitext hỏng: "loài thực vật]] thuộc", ~0,15% bài);  4 = rút cả dòng kẻ có ô "--";  3 = đếm lỗ số liệu (value_holes, chỉ đếm);  2 = bỏ dòng bảng mọi ô rỗng (cây phân loại `{{clade}}` bung thành "| | |", WK-08)

_MATH_OPEN = re.compile(r"\{\\(?:displaystyle|textstyle)\b\s*")
_PLACEHOLDER = "\x00M{}\x00"
_PLACEHOLDER_RE = re.compile("\x00M(\\d+)\x00")

_FOOTNOTE_LINE = re.compile(r"^[ \t]*(?:(?:\d+\.[ \t]+)?(?:↑|\^)[ \t]+(.*)|\d+\.[ \t]+(?:\d+[ \t]){2,}[ \t]+(.*))$(\n?)", re.M)
# Dấu hiệu dòng chú thích là trích dẫn tài liệu (bỏ cả dòng); không có dấu hiệu thì là ghi chú nội dung ("Bao gồm Cúp FA.") nên giữ chữ, bỏ dấu "1. ↑".
_BIBLIO = re.compile(r"Truy cập|Lưu trữ|ISBN|ISSN|\bdoi\b|DOI|Bản gốc|Retrieved|Archived|https?://|www\.|\(PDF\)|\b(?:tr|p|pp|tập|trang)\.\s?\d|"
                     r"Nhà xuất bản|NXB|Press\b|University|biên tập|[.,] \d{4}\.|\(\d{4}[a-z]?\)|\"[^\"]{3,}\"[.,]|“[^”]{3,}”[.,]|\bOCLC\b|\bPMID\b|"
                     r"\bJSTOR\b|tại Wayback")
_HEADING = re.compile(r"^(#{1,6}) +(.*?)\s*$")
REF_HEADINGS = frozenset({
    "tham khảo", "chú thích", "liên kết ngoài", "liên kết bên ngoài", "đọc thêm", "xem thêm", "sách tham khảo", "tài liệu tham khảo",
    "nguồn tham khảo", "thư mục tham khảo", "tham khảo và chú thích", "chú thích và tham khảo", "ghi chú và tham khảo",
    "tham khảo và ghi chú", "chú thích và nguồn", "tư liệu tham khảo", "nguồn và chú thích", "liên kết và tham khảo", "tham khảo và liên kết ngoài",
    "external links", "references", "further reading", "bibliography", "footnotes", "citations", "see also",  # mục chưa dịch (182 bài)
})
REF_HEADINGS_IF_LIST = frozenset({"liên kết", "nguồn", "chú giải", "ghi chú", "thư mục", "tài liệu", "đọc thêm và liên kết ngoài", "notes", "sources",
                                  "tìm hiểu thêm", "tác phẩm nguồn", "công trình được trích dẫn", "nguồn trích dẫn", "nguồn thứ cấp",
                                  "nghiên cứu thêm", "sách tham khảo chính"})
LIST_SHARE = 0.6  # mục REF_HEADINGS_IF_LIST bị bỏ khi >= tỷ lệ này số dòng có chữ của thân mục là dòng danh sách / chú thích
_LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+\.)\s|↑")

_TEMPLATE_LINE = re.compile(r"^[ \t]*Bản mẫu:\S[^\n]*(?:\n|$)", re.M)
_ERRORS = [  # không mở đầu bằng \s* (khớp lại ở từng dấu cách của dải đệm bảng dài là bậc hai)
    re.compile(r"Đã đưa tham số không hợp lệ vào hàm \{\{#coordinates:\}\}"),
    re.compile(r"[ \t]?\{\{Chú thích[^{}\n]*\}\}:[^\n]*?\((?:trợ giúp|liên kết)\)"),
    re.compile(r"[ \t]?(?:Kiểm tra giá trị|Đã bỏ qua tham số|Quản lý CS1|Lỗi chú thích|Chú thích có tham số trống)[^\n]*?\((?:trợ giúp|liên kết)\)"),
    re.compile(r";?[ \t]?\|[\w-]+= (?:trống hay bị thiếu|có tên chung)[^\n]*?\(trợ giúp\)"),
    re.compile(r"Lỗi Lua trong Mô_đun:\S+ tại dòng \d+:[^\n|]*"),
    re.compile(r"Lỗi (?:biểu thức|kịch bản):[^\n|]*"),
    re.compile(r"\{\{\{[^{}\n]*\}\}\}"),
    re.compile(r"Biểu đồ hiện đang tạm thời không khả dụng do vấn đề kĩ thuật\.|\[Bản đồ tương tác toàn màn hình\]"),
]
_HTML_TAG = re.compile(r"</?(?:ref|span|div|sup|sub|small|big|center|font|abbr|references)\b[^>\n]*>|<br\s*/?>|</br>", re.I)
_PAGE_REF = re.compile(r"(?<=[.!?\"”’»\]])(?:\[\d{1,3}\])?:\d{1,4}(?:[–-]\d{1,4})?(?:,\s?\d{1,4}(?:[–-]\d{1,4})?)*(?=[\s.,;]|$)")
_CITE = re.compile(r"[ \t]?\[\s?(?:\d{1,3}|note \d{1,3}|nb \d{1,3}|ghi chú \d{1,3}|chú thích \d{1,3}|cần dẫn nguồn|liên kết hỏng|liên kết chết|"
                   r"cần chú thích|cần nguồn|cần trích dẫn|cần số trang|cần giải thích|cần kiểm chứng|citation needed|dead link|"
                   r"ai\?|khi nào\?|ở đâu\?|như thế nào\?|nguồn không đáng tin cậy\?)\s?\]", re.I)
_INTERLANG = re.compile(r"\xa0\[\s?[a-z]{2,3}(?:-[a-z]+)?\s?\](?=[\s,.;:)|]|$)")  # chỉ khi dính sau \xa0 (dấu của bản mẫu liên kết liên ngôn ngữ), để không đụng ký hiệu ngữ âm [ts]
_TABLE_ROW = re.compile(r"^\|.*\|[ \t]*$")
_SEPARATOR_CELL = re.compile(r"^:?-+:?$")  # dòng kẻ: mọi ô chỉ gồm "-" (FineWiki có cả "| -- | -- |") và ít nhất một ô >= 3 dấu "-"
_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_BLANK_LINES = re.compile(r"\n{3,}")
# Lỗ số liệu: số do bản mẫu / Wikidata sinh ra bị mất khi FineWiki dựng trang ("quận có dân số người. Quận lỵ đóng ở.", "diện tích là ki-lô-mét vuông",
# đo 2026-12-08: ~0,3% số bài, chủ yếu bài quận Hoa Kỳ / đô thị Tây Ban Nha). Chỉ ĐẾM vào stats (meta.clean.value_holes), không sửa, không loại.
_VALUE_HOLE = re.compile(r"dân số(?: năm \d{4})?(?: là)? người\b|là người với mật độ|mật độ người/km|diện tích(?: là)? (?:km2|km²|ki-lô-mét vuông)|có km2 là|"
                         r"cự ly km|(?:đóng ở|đặt tên theo)\s?[.,]")


def _match_brace(text: str, start: int) -> int:
    """Vị trí ngay sau dấu "}" đóng cặp với "{" ở `start` (bỏ qua "\\{", "\\}"); -1 nếu không cân."""
    depth, i, n = 0, start, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def convert_math(text: str, stats: Counter) -> tuple[str, list[str]]:
    """
    Đổi `{\\displaystyle X}` thành công thức `$X$` / `$$X$$` và thay bằng chỗ giữ chỗ (WK-06).

    Returns:
        (text có chỗ giữ chỗ, danh sách công thức đã đổi theo thứ tự chỗ giữ chỗ). Ngoặc không cân thì giữ nguyên chữ (đếm `math_unbalanced`).
    """
    out, spans, pos = [], [], 0
    for m in _MATH_OPEN.finditer(text):
        if m.start() < pos:
            continue
        end = _match_brace(text, m.start())
        body = text[m.end():end - 1].strip() if end > 0 else ""
        if end < 0 or not body or "$" in body:
            stats["math_unbalanced" if end < 0 else "math_skipped"] += 1
            continue
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", end)
        line_end = len(text) if line_end < 0 else line_end
        alone = not text[line_start:m.start()].strip() and not text[end:line_end].strip()
        spans.append(f"$${body}$$" if alone else f"${body}$")
        stats["math_display" if alone else "math_inline"] += 1
        out.append(text[pos:m.start()])
        out.append(_PLACEHOLDER.format(len(spans) - 1))
        pos = end
    out.append(text[pos:])
    return "".join(out), spans


def restore_math(text: str, spans: list[str]) -> str:
    """Thay chỗ giữ chỗ bằng công thức đã đổi."""
    return _PLACEHOLDER_RE.sub(lambda m: spans[int(m.group(1))], text) if spans else text


def _footnote(m: re.Match, stats: Counter) -> str:
    """Một dòng danh sách chú thích (bước 3): trích dẫn tài liệu thì bỏ cả dòng, ghi chú nội dung thì chỉ bỏ dấu "1. ↑" / "2. 1 2"."""
    body = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
    if _BIBLIO.search(body):
        stats["footnote_refs"] += 1
        return ""
    stats["footnote_notes"] += 1
    return body + m.group(3)


def _is_list_body(lines: list[str]) -> bool:
    """Thân mục phần lớn là dòng danh sách / chú thích (>= LIST_SHARE số dòng có chữ)."""
    worded = [ln for ln in lines if ln.strip() and not _HEADING.match(ln)]
    return bool(worded) and sum(bool(_LIST_LINE.search(ln)) for ln in worded) >= LIST_SHARE * len(worded)


def drop_sections(text: str, stats: Counter) -> str:
    """
    Bỏ mục tham khảo còn sót (kể cả mục con) rồi bỏ tiêu đề rỗng thật (xem docstring module, bước 4).

    Tiêu đề cấp 1 (`# Tên bài`) không bao giờ bị bỏ.
    """
    lines = text.split("\n")
    heads = [(i, len(m.group(1)), m.group(2)) for i, ln in enumerate(lines) if (m := _HEADING.match(ln))]
    drop: set[int] = set()
    for k, (i, level, title) in enumerate(heads):
        if level == 1 or i in drop:
            continue
        end = next((j for j, lv, _ in heads[k + 1:] if lv <= level), len(lines))
        key = title.strip().strip(":").strip().lower()
        if key in REF_HEADINGS or (key in REF_HEADINGS_IF_LIST and _is_list_body(lines[i + 1:end])):
            drop.update(range(i, end))
            stats["ref_sections"] += 1
    lines = [ln for i, ln in enumerate(lines) if i not in drop]
    # tiêu đề rỗng: duyệt ngược để tiêu đề cha chỉ còn mục con rỗng cũng bị bỏ
    keep = [True] * len(lines)
    next_level = 0  # cấp của tiêu đề còn giữ gần nhất phía sau (0 = không còn tiêu đề nào / gặp chữ)
    for i in range(len(lines) - 1, -1, -1):
        m = _HEADING.match(lines[i])
        if not m:
            if lines[i].strip():
                next_level = 7  # có chữ: tiêu đề ngay trên nó không rỗng
            continue
        level = len(m.group(1))
        if level > 1 and next_level <= level:
            keep[i] = False
            stats["empty_headings"] += 1
            continue
        next_level = level
    return "\n".join(ln for ln, k in zip(lines, keep) if k)


def _clean_row(line: str, stats: Counter) -> str | None:
    """Một dòng bảng markdown: bỏ đệm ô, rút gạch kẻ, ô chỉ có `Bản mẫu:X` thành rỗng, gộp ô lặp ở mọi cột; None = dòng mọi ô rỗng, bỏ (bước 9)."""
    cells = [c.strip() for c in _CELL_SPLIT.split(line.strip()[1:-1])]
    if all(_SEPARATOR_CELL.match(c) for c in cells) and any(c.count("-") >= 3 for c in cells):  # dòng kẻ: giữ dấu căn lề ":" nếu có
        return "| " + " | ".join((":" if c.startswith(":") else "") + "---" + (":" if c.endswith(":") else "") for c in cells) + " |"
    for k, c in enumerate(cells):
        if c.startswith("Bản mẫu:"):
            cells[k] = ""
            stats["template_cells"] += 1
    if not any(cells):
        stats["table_rows_empty"] += 1
        return None
    if len(cells) >= 2 and cells[0] and len(set(cells)) == 1 and any(ch.isalpha() for ch in cells[0]):
        cells = [cells[0]] + [""] * (len(cells) - 1)
        stats["table_rows_merged"] += 1
    stats["table_rows"] += 1
    return "| " + " | ".join(cells) + " |"


def clean_tables(text: str, stats: Counter) -> str:
    """Áp _clean_row cho mọi dòng bảng markdown (dòng bắt đầu và kết thúc bằng "|")."""
    out = (_clean_row(ln, stats) if _TABLE_ROW.match(ln) else ln for ln in text.split("\n"))
    return "\n".join(ln for ln in out if ln is not None)


def _sub_count(pattern: re.Pattern, repl: str, text: str, stats: Counter, key: str) -> str:
    """re.sub có đếm số chỗ thay vào stats[key]."""
    text, n = pattern.subn(repl, text)
    if n:
        stats[key] += n
    return text


_STRAY_BRACKETS = re.compile(r"\[\[|\]\]")


def _drop_stray_brackets(line: str, stats: Counter) -> str:
    """
    Bỏ "]]" không có "[" nào đứng trước trên dòng và "[[" không có "]" nào đứng sau (sót của liên kết wikitext hỏng).

    Ngoặc có cặp trên cùng dòng (mã nguồn "a[b[i]]", chỉ số mảng) được giữ; công thức đã được thay bằng chỗ giữ chỗ từ trước.
    """
    if "[[" not in line and "]]" not in line:
        return line
    out, pos = [], 0
    for m in _STRAY_BRACKETS.finditer(line):
        before, after = line[:m.start()], line[m.end():]
        stray = ("[" not in before) if m.group() == "]]" else ("]" not in after)
        out.append(line[pos:m.start()] if stray else line[pos:m.end()])
        if stray:
            stats["stray_brackets"] += 1
        pos = m.end()
    out.append(line[pos:])
    return "".join(out)


def clean_text(text: str, wikitext: str | None = None) -> tuple[str, Counter]:
    """
    Làm sạch chữ của một bài (xem docstring module).

    Args:
        text:     Cột `text` của FineWiki.
        wikitext: Cột `wikitext` (tuỳ chọn), chỉ dùng để khôi phục ngắt dòng của khối mã bị vỡ.

    Returns:
        (chữ đã làm sạch, bộ đếm số chỗ đã sửa theo từng luật). Chữ rỗng thì trả ("", Counter()).
    """
    stats: Counter = Counter()
    if not text:
        return "", stats
    text = _sub_count(_INTERLANG, "", text, stats, "interlang_links")  # trước khi đổi \xa0
    text = text.replace("\xa0", " ").replace("\ufeff", "")
    text, code = residue.protect_code(text, wikitext, stats)
    text, spans = convert_math(text, stats)
    text = residue.strip_wiki_markup(text, stats, REF_HEADINGS | REF_HEADINGS_IF_LIST)
    text = _FOOTNOTE_LINE.sub(lambda m: _footnote(m, stats), text)
    text = _sub_count(_TEMPLATE_LINE, "", text, stats, "template_lines")
    for pattern in _ERRORS:
        text = _sub_count(pattern, "", text, stats, "error_messages")
    text = residue.strip_ui_text(text, stats)
    text = _sub_count(_HTML_TAG, " ", text, stats, "html_tags")
    text = _sub_count(_PAGE_REF, "", text, stats, "page_refs")
    text = _sub_count(_CITE, "", text, stats, "citations")
    text = residue.clean_table_residue(text, stats)
    text = clean_tables(text, stats)
    text = residue.drop_empty_ratings(text, stats)
    text = residue.drop_repeated_table_blocks(text, stats)
    text = "\n".join(_drop_stray_brackets(ln, stats) for ln in text.split("\n"))
    text = residue.clean_small_residue(text, stats)
    text = drop_sections(text, stats)  # sau cùng: mục chỉ còn rác đã bỏ ở trên trở thành tiêu đề rỗng
    text = restore_math(text, spans)
    text = "\n".join(ln.rstrip() for ln in text.split("\n"))
    text = _BLANK_LINES.sub("\n\n", text).strip()
    holes = len(_VALUE_HOLE.findall(text))
    if holes:
        stats["value_holes"] = holes
    return residue.restore_code(text, code), +stats
