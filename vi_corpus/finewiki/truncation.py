"""
Dò bài FineWiki bị cụt (WK-04): mục có đoạn văn dài trong cột `wikitext` mà chữ không có trong cột `text`.

Hiện tượng (docs/sources/WIKI_SO_SANH.md mục 4.2): một số bài chỉ còn đoạn mở đầu ("Ikan bakar", "Thái Lý Phật") dù `wikitext` vẫn đủ các mục;
chưa rõ nguyên nhân. Theo đề xuất WK-Q1 (giữ phần còn lại, gắn cờ, không bù từ nguồn khác), module này chỉ ĐẾM, không sửa chữ.

Cách làm (heuristic, xấp xỉ):
1. Chia `wikitext` thành mục theo dòng tiêu đề `== X ==` (bỏ phần mở đầu và các mục không có văn xuôi trong `text` theo thiết kế của FineWiki:
   tham khảo, chú thích, liên kết ngoài, xem thêm, thư viện ảnh..., SKIP_SECTIONS).
2. Bỏ mã wiki của thân mục cho ra chữ thô: chú thích `<ref>`, chú giải `<!-- -->`, bảng `{| |}`, bản mẫu `{{...}}` (lồng nhau), tập tin / thể loại,
   liên kết `[[a|b]]` -> b, liên kết ngoài, in đậm / nghiêng, thẻ HTML. Đoạn văn = dòng không phải danh sách / bảng / định nghĩa / chú giải ảnh sót,
   dài >= LONG_PARA_CHARS ký tự sau khi bỏ mã.
   Có kiểm tay (2026-12-08): "Pixel 6" mục "Thiết kế" còn tiêu đề và bảng ảnh trong `text` nhưng mất đoạn văn, nên không dùng "tiêu đề còn" làm bằng chứng có mặt.
3. Mỗi đoạn văn dài lấy tối đa PROBES "mẫu dò" = PROBE_WORDS từ liền nhau không có chữ số (số do bản mẫu sinh ra có thể khác chữ hiển thị), rải đều
   trong đoạn. Đoạn "có mặt" khi ít nhất một mẫu dò nằm trong `text` (cả hai đều viết thường, chỉ giữ chữ cái / chữ số, cách nhau một dấu cách).
   Đoạn không lấy được mẫu dò nào thì không tính.
4. Mục "dài" = mục có ít nhất một đoạn văn dài tính được; mục "thiếu" = mục dài mà không đoạn nào có mặt.
Bài bị coi là cụt khi thiếu >= 1 mục dài (meta.truncated); `truncated_sections` / `long_sections` / `missing_chars` để xem mức độ.
"""

import re
from dataclasses import dataclass

TRUNC_VERSION = "1"
LONG_PARA_CHARS = 200
PROBE_WORDS = 6
PROBES = 5
SKIP_SECTIONS = frozenset({
    "tham khảo", "chú thích", "liên kết ngoài", "liên kết bên ngoài", "liên kết", "xem thêm", "đọc thêm", "ghi chú", "thư mục", "nguồn",
    "sách tham khảo", "tài liệu tham khảo", "nguồn tham khảo", "thư mục tham khảo", "chú giải", "thư viện ảnh", "hình ảnh", "thư viện hình ảnh",
    "tham khảo và chú thích", "chú thích và tham khảo", "ghi chú và tham khảo", "tham khảo và ghi chú", "tư liệu tham khảo", "references",
    "external links", "see also", "notes", "further reading",
})

_SECTION = re.compile(r"^(={2,6})\s*(.+?)\s*\1\s*$", re.M)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_REF = re.compile(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>", re.S | re.I)
_TABLE = re.compile(r"^\{\|.*?^\|\}", re.S | re.M)
_TEMPLATE = re.compile(r"\{\{[^{}]*\}\}")
_FILE_LINK = re.compile(r"\[\[(?:Tập[ _]tin|File|Hình|Image|Thể[ _]loại|Category):[^\[\]]*(?:\[\[[^\[\]]*\]\][^\[\]]*)*\]\]", re.I)
_LINK = re.compile(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]")
_EXT_LINK = re.compile(r"\[(?:https?:)?//[^\s\]]+(?:\s([^\]]*))?\]")
_HTML = re.compile(r"<[^>\n]+>")
_ENTITY = re.compile(r"&(?:nbsp|thinsp|ensp|emsp);")
_SKIP_LINE = re.compile(r"^\s*(?:[*#:;|!{}]|(?:Tập[ _]tin|File|Hình|Image):)|\|(?:thumb|nhỏ|phải|trái|giữa|frame)\|", re.I)  # danh sách, bảng, chú giải ảnh sót
_WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class Truncation:
    """Kết quả dò bài cụt: số mục dài, số mục thiếu, tổng ký tự (sau khi bỏ mã wiki) của các đoạn văn dài thiếu, tên các mục thiếu."""

    long_sections: int
    missing_sections: int
    missing_chars: int
    missing_titles: tuple[str, ...]

    @property
    def truncated(self) -> bool:
        """Bài cụt: thiếu ít nhất một mục dài."""
        return self.missing_sections > 0


def strip_wikitext(src: str) -> str:
    """Chữ thô xấp xỉ của một đoạn mã wiki (xem docstring module, bước 2)."""
    s = _COMMENT.sub("", src)
    s = _REF.sub("", s)
    s = _TABLE.sub("", s)
    for _ in range(10):  # bản mẫu lồng nhau: bỏ từ trong ra ngoài
        s, n = _TEMPLATE.subn("", s)
        if not n:
            break
    s = _FILE_LINK.sub("", s)
    s = _LINK.sub(r"\1", s)
    s = _EXT_LINK.sub(lambda m: m.group(1) or "", s)
    s = s.replace("'''", "").replace("''", "")
    s = _HTML.sub("", s)
    return _ENTITY.sub(" ", s)


def _norm(text: str) -> str:
    """Viết thường, chỉ giữ từ (chữ cái / chữ số), cách nhau một dấu cách, có dấu cách hai đầu để so cả từ."""
    return " " + " ".join(_WORD.findall(text.lower())) + " "


def probes(paragraph: str) -> list[str]:
    """Tối đa PROBES mẫu dò PROBE_WORDS từ liền nhau không chứa chữ số, rải đều trong đoạn."""
    words = _WORD.findall(paragraph.lower())
    windows = [i for i in range(len(words) - PROBE_WORDS + 1)
               if not any(any(c.isdigit() for c in w) for w in words[i:i + PROBE_WORDS])]
    if not windows:
        return []
    step = max(1, len(windows) // PROBES)
    return [" " + " ".join(words[i:i + PROBE_WORDS]) + " " for i in windows[::step][:PROBES]]


def sections(wikitext: str) -> list[tuple[str, str]]:
    """Các mục (tiêu đề, thân) của wikitext, bỏ phần mở đầu; thân mục cha không gồm mục con (mục con là phần tử riêng)."""
    heads = list(_SECTION.finditer(wikitext))
    return [(h.group(2), wikitext[h.end():heads[k + 1].start() if k + 1 < len(heads) else len(wikitext)]) for k, h in enumerate(heads)]


def detect(text: str, wikitext: str | None) -> Truncation:
    """Dò bài cụt (xem docstring module). Thiếu wikitext thì trả kết quả rỗng (không cụt)."""
    if not wikitext:
        return Truncation(0, 0, 0, ())
    norm = _norm(text or "")
    long_n = missing_n = missing_chars = 0
    missing_titles: list[str] = []
    for title, body in sections(wikitext):
        key = strip_wikitext(title).strip().strip(":").lower()
        if key in SKIP_SECTIONS:
            continue
        paras = [p.strip() for p in strip_wikitext(body).split("\n") if p.strip() and not _SKIP_LINE.match(p)]
        checked = []
        for p in paras:
            if len(p) < LONG_PARA_CHARS:
                continue
            ps = probes(p)
            if ps:
                checked.append((p, any(x in norm for x in ps)))
        if not checked:
            continue
        long_n += 1
        if not any(found for _, found in checked):
            missing_n += 1
            missing_chars += sum(len(p) for p, _ in checked)
            missing_titles.append(key)
    return Truncation(long_n, missing_n, missing_chars, tuple(missing_titles))
