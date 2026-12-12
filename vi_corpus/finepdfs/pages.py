"""
Chẻ `text` của FinePDFs thành trang theo `page_ends` và làm sạch theo trang (docs/design/FinePDFs.md mục 3.3, 6.3).

Số đo trên dữ liệu thật (2026-12-03) quyết định thiết kế:
- `page_ends` là vị trí ký tự GẦN ĐÚNG (lệch tới vài trăm ký tự, có khi vượt `len(text)`): kẹp vào [0, len], giữ không giảm, đẩy ranh giới về đầu dòng
  gần nhất trong cửa sổ nhỏ, trang cuối kéo tới hết văn bản. Mọi trang ghép lại (khi chưa bỏ gì) cho đúng `text` gốc.
- `per_page_languages` thẳng hàng với `page_ends`; `fw_edu_scores` thì KHÔNG theo trang (1 điểm / nhiều trang), nên không dùng làm điểm trang;
  ba cột `ocr_quality_scores` / `dclm_scores` / `fw_edu_v2_scores` của bộ đầy đủ rỗng hoàn toàn, nên không có điểm OCR theo trang.
- Văn bản docling đã có dòng trống phân đoạn, rolmOCR có bảng markdown và LaTeX: `vi_corpus.common.pdf_text.clean_pages` (xoá dòng trống rồi ghép
  dòng theo dấu câu) sẽ phá cấu trúc đó, nên ở đây chỉ bỏ trang sai ngôn ngữ / trống, tiêu đề - chân trang chạy và số trang, không ghép dòng.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from vi_corpus.common.pdf_text import is_tcvn3, tcvn3_to_unicode

# Ngôn ngữ trang được giữ (NS-28: giữ tiếng Anh / song ngữ). "unknown" là trang quá ngắn để nhận diện (tiêu đề, mục lục): giữ, để stage language
# chấm lại theo đoạn. Trang mang nhãn khác (san_Latn, nan_Latn, cmn_Hani ... thường là chữ Việt hỏng hoặc rác OCR) bị bỏ.
ALLOWED_PAGE_LANGS = frozenset({"vie_Latn", "eng_Latn", "unknown"})
SNAP_WINDOW = 200  # ký tự: ranh giới trang được đẩy về đầu dòng gần nhất trong ±cửa sổ này
MIN_PAGE_LETTERS = 3  # trang có ít chữ cái hơn mức này coi là trống
HEADER_MIN_PAGES = 3  # dòng ở mép trang lặp (sau khi đổi chữ số thành #) từ ngần này trang trở lên là tiêu đề / chân trang chạy
HEADER_MIN_FRACTION = 0.2  # ...và từ ngần này tỉ lệ số trang giữ lại (tiêu đề chạy thật xuất hiện ở phần lớn trang; chỉ 3 trong 100 trang là trùng hợp)
HEADER_MAX_CHARS = 120  # dòng dài hơn mức này không phải tiêu đề chạy
EDGE_LINES = 2  # số dòng không trống đầu / cuối trang được xét là mép trang
# FP-A (NS-60, vòng A đọc tay mẫu Edu 10.000 đoạn): font cũ (VNI / VISCII) cho chữ như "löôïng phieàn", "Nhö naøy" lọt qua stage quality (chỉ dò dấu thanh), nên
# bỏ NGUYÊN TRANG khi chữ ö ï ø å chiếm >= VNI_MIN_SHARE chữ cái (và >= VNI_MIN_COUNT chữ). Ngưỡng 0,5% để tên riêng ("Köhler") không kích hoạt; ñ không tính
# vì tiếng Pali / Tây Ban Nha có ñ thật.
VNI_LETTERS = frozenset("öïøåÖÏØÅ")
VNI_MIN_COUNT = 5
VNI_MIN_SHARE = 0.005
# VNI-Windows gõ dấu bằng một chữ cái đứng sau ("nguyeân ruûa", "caûnh", "moû"): các cặp dưới đây không có trong tiếng Việt Unicode. Đọc mẫu Edu 2026-12-04 thấy
# vài đoạn kinh sách loại này lọt qua cả hai bộ dò. Bỏ trang khi số từ mang cặp đó >= VNI_PAIR_MIN_SHARE số từ và có >= VNI_PAIR_MIN_TYPES kiểu từ khác nhau
# (một tên Pháp lặp lại như "Raïssa" không kích hoạt).
_VNI_PAIRS = re.compile(r"aù|aø|aû|aï|aâ|aê|oâ|eâ|uû|uø|uï|oø|oû|ôù|ôø|õõ|ôõ", re.I)
VNI_PAIR_MIN_SHARE = 0.02
VNI_PAIR_MIN_TYPES = 5
# Trang font TCVN3 ("Néi dung", "häc lùc"; nhận bằng is_tcvn3): đổi sang Unicode nếu kết quả đọc được (>= TCVN3_MIN_SYLLABLES số từ có dạng âm tiết Việt và
# không còn ð / ß của font VPS); ngược lại bỏ trang.
TCVN3_MIN_SYLLABLES = 0.75
_VPS_LETTERS = re.compile(r"[ðß]")
# Font cũ khác dùng ñ thay đ ("ñược", "ñịnh") mà phần còn lại là Unicode đúng: sửa ñ -> đ (Ñ -> Đ) khi trang rõ ràng là tiếng Việt (nhiều chữ có dấu Việt, không có
# dấu Pali ṇ ḍ ṭ ...) và ñ nhiều gấp đôi đ.
ENYE_MIN_COUNT = 3
_VI_MARKS = re.compile(r"[ạảãàáấầẩẫậắằẳẵặẹẻẽèéếềểễệịỉĩìíọỏõòóốồổỗộớờởỡợụủũùúưứừửữựỳỵỷỹý]")
_PALI_MARKS = re.compile(r"[ṇḍṭṃḷṅṣśṛ]")
VI_MARKS_MIN = 20
_DIGITS = re.compile(r"\d+")
# Dòng đánh số có cấu trúc ("Câu 1.", "Bài 2:", "Điều 3", "1)", "Chapter 4"): sau khi đổi số thành '#' chúng giống nhau ở mọi trang nhưng là nội dung
# (đề thi, bài tập, luật), không phải tiêu đề chạy.
_STRUCTURAL = re.compile(r"^(câu|bài|điều|chương|mục|phần|phụ lục|khoản|question|problem|part|chapter|section|exercise|ex|figure|table|hình|bảng)\s*#"
                         r"|^#\s*[.):\-]|^#\s*$", re.I)
_BLANKS = re.compile(r"\n{3,}")
# Dòng chỉ chứa chỗ giữ ảnh của docling (`![Hình 4-10](image)`, `![Hình vẽ]`, `![a](image1.png) ![b](image2.png)`): không có nội dung, chỉ là nhiễu (~4% đoạn mẫu 2026-12-10).
_IMAGE_ITEM = r"!\[[^\n]*?\](?:\([^)\n]*\))?"
_IMAGE_LINE = re.compile(rf"^[ \t]*{_IMAGE_ITEM}(?:[ \t]*{_IMAGE_ITEM})*[ \t]*$\n?", re.M)


@dataclass
class PageStats:
    """Số đếm của một văn bản: tổng số trang, trang bỏ vì ngôn ngữ / trống, dòng bỏ vì là tiêu đề chạy hoặc số trang."""

    pages: int = 0
    dropped_lang: int = 0
    dropped_empty: int = 0
    dropped_vni: int = 0
    enye_fixed: int = 0
    lines_removed: int = 0
    fused_fixed: int = 0
    tcvn3_fixed: int = 0


def is_vni_page(page: str) -> bool:
    """True nếu trang dùng font cũ VNI / VISCII (chữ ö ï ø å thay cho ư ị ờ ...): >= VNI_MIN_COUNT chữ và >= VNI_MIN_SHARE chữ cái; hoặc kiểu VNI-Windows (cặp chữ _VNI_PAIRS)."""
    words = page.split()
    hit = [w for w in words if _VNI_PAIRS.search(w)]
    if len(hit) >= VNI_PAIR_MIN_SHARE * len(words) and len({w.lower() for w in hit}) >= VNI_PAIR_MIN_TYPES:
        return True
    n = sum(c in VNI_LETTERS for c in page)
    return n >= VNI_MIN_COUNT and n >= VNI_MIN_SHARE * max(_letters(page), 1)


def fix_enye(page: str) -> str:
    """Đổi ñ -> đ, Ñ -> Đ khi trang rõ là tiếng Việt dùng ñ thay đ (xem ENYE_MIN_COUNT); ngược lại trả nguyên."""
    n = page.count("ñ") + page.count("Ñ")
    if n < ENYE_MIN_COUNT or n < 2 * (page.count("đ") + page.count("Đ")):
        return page
    if len(_VI_MARKS.findall(page.lower())) < VI_MARKS_MIN or _PALI_MARKS.search(page.lower()):
        return page
    return page.replace("ñ", "đ").replace("Ñ", "Đ")


# Chữ dính (docling): font của một số PDF làm mất khoảng trắng NGAY SAU một nguyên âm có dấu ("vềcác", "TừHải", "thểđược"). Đo mẫu 5.000 đoạn 2026-12-04:
# 0,5% (finepdfs_vi) / 1,4% (Edu) số đoạn có >= 3% từ bị dính. Chỉ sửa ở văn bản có nhiều KIỂU dính khác nhau, và chỉ tách khi cả hai nửa cũng đứng riêng
# ở chỗ khác trong chính văn bản đó (nên tên phiên âm "Giêsu", "Môsê" không bị tách).
FUSED_MIN_TYPES = 8
FUSED_MIN_SHARE = 0.003
_VOWELS = "aàáảãạăằắẳẵặâầấẩẫậeèéẻẽẹêềếểễệiìíỉĩịoòóỏõọôồốổỗộơờớởỡợuùúủũụưừứửữựyỳýỷỹỵ"
_TONED = frozenset("àáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")
_BREAK_AFTER = _TONED | frozenset("ăâêôơư")
_SYLLABLE = re.compile(rf"(?:ngh|ng|nh|ch|gh|gi|kh|ph|th|tr|qu|[bcdđghklmnpqrstvx])?[{_VOWELS}]{{1,3}}(?:ch|ng|nh|[cmnpt])?")
_WORD = re.compile(r"[^\W\d_]+")


def _is_syllable(w: str) -> bool:
    """`w` (chữ thường) có dạng một âm tiết tiếng Việt (tối đa một dấu thanh)."""
    return bool(_SYLLABLE.fullmatch(w)) and sum(c in _TONED for c in w) <= 1


def _split_fused(word: str, known: set[str]) -> list[str] | None:
    """Tách `word` thành các âm tiết đã gặp (`known`), chỉ cắt ngay sau nguyên âm có dấu; None nếu không tách được."""
    low = word.lower()
    for i in range(1, len(word)):
        if low[i - 1] not in _BREAK_AFTER or low[:i] not in known:
            continue
        if low[i:] in known:
            return [word[:i], word[i:]]
        rest = _split_fused(word[i:], known)
        if rest:
            return [word[:i], *rest]
    return None


def fix_fused(text: str) -> tuple[str, int]:
    """Chèn lại khoảng trắng bị mất trong chữ dính của cả văn bản; trả về (văn bản, số từ đã tách). Văn bản ít chữ dính thì trả nguyên."""
    words = _WORD.findall(text)
    counts = Counter(w for w in words if not w.isupper())
    known = {w.lower() for w in counts if _is_syllable(w.lower())}
    plan: dict[str, str] = {}
    for w in counts:
        if len(w) < 3 or _is_syllable(w.lower()):
            continue
        parts = _split_fused(w, known)
        if parts:
            plan[w] = " ".join(parts)
    n = sum(counts[w] for w in plan)
    if len(plan) < FUSED_MIN_TYPES or n < FUSED_MIN_SHARE * len(words):
        return text, 0
    return _WORD.sub(lambda m: plan.get(m.group(0), m.group(0)), text), n


def _snap(text: str, pos: int, lo: int) -> int:
    """Đẩy vị trí `pos` về đầu dòng (ngay sau '\\n') gần nhất trong ±SNAP_WINDOW, không lùi quá `lo`; không có '\\n' gần thì giữ nguyên."""
    n = len(text)
    if pos <= lo or pos >= n or text[pos - 1] == "\n":
        return max(pos, lo)
    left = text.rfind("\n", max(lo, pos - SNAP_WINDOW), pos)
    right = text.find("\n", pos, min(n, pos + SNAP_WINDOW))
    cands = []
    if left != -1:
        cands.append((pos - left - 1, left + 1))
    if right != -1:
        cands.append((right - pos, right + 1))
    return min(cands)[1] if cands else pos


def page_bounds(text: str, page_ends: list[int] | None) -> list[tuple[int, int]]:
    """
    Ranh giới (đầu, cuối) của từng trang trong `text`, liền nhau, phủ kín [0, len(text)].

    `page_ends` rỗng / None: cả văn bản là một trang. Trang cuối luôn kéo tới hết văn bản (số đo: `page_ends[-1]` lệch `len(text)` từ -209 đến +65).
    """
    n = len(text)
    ends = [int(e) for e in (page_ends or [])]
    if not ends:
        return [(0, n)]
    bounds: list[tuple[int, int]] = []
    prev = 0
    last = len(ends) - 1
    for i, e in enumerate(ends):
        e = n if i == last else _snap(text, min(max(e, prev), n), prev)
        bounds.append((prev, e))
        prev = e
    return bounds


def split_pages(text: str, page_ends: list[int] | None) -> list[str]:
    """Các trang của `text` (xem page_bounds); `"".join(split_pages(t, e)) == t` với mọi `e`."""
    return [text[a:b] for a, b in page_bounds(text, page_ends)]


def _letters(page: str) -> int:
    """Số chữ cái của một trang."""
    return sum(ch.isalpha() for ch in page)


def _edge_indices(lines: list[str]) -> set[int]:
    """Chỉ số (trong `lines`) của EDGE_LINES dòng không trống đầu và EDGE_LINES dòng không trống cuối."""
    idx = [i for i, ln in enumerate(lines) if ln.strip()]
    return set(idx[:EDGE_LINES]) | set(idx[-EDGE_LINES:])


def _is_chrome_candidate(line: str) -> bool:
    """Dòng mép trang có thể là tiêu đề / chân trang chạy: ngắn, không phải dòng bảng ('|') hay tiêu đề markdown ('#')."""
    s = line.strip()
    return bool(s) and len(s) <= HEADER_MAX_CHARS and not s.startswith(("|", "#"))


def _key(line: str) -> str:
    """Khoá so sánh tiêu đề chạy: chữ số thành '#', bỏ khoảng trắng thừa."""
    return " ".join(_DIGITS.sub("#", line).split())


def _is_running(line: str, seen: dict[str, int], min_pages: int) -> bool:
    """Dòng mép trang là tiêu đề / chân trang chạy: khoá lặp đủ `min_pages` trang và không phải dòng đánh số có cấu trúc."""
    k = _key(line)
    return seen.get(k, 0) >= min_pages and not _STRUCTURAL.match(k)


def fix_tcvn3(page: str) -> str | None:
    """Trang TCVN3 đổi được sang Unicode đọc được: trả bản đã đổi; đổi ra rác: None; trang không phải TCVN3: trả nguyên."""
    if not is_tcvn3(page):
        return page
    if _VPS_LETTERS.search(page):
        return None
    out = tcvn3_to_unicode(page)
    words = [w.lower() for w in _WORD.findall(out)]
    ok = sum(_is_syllable(w) for w in words)
    return out if words and ok >= TCVN3_MIN_SYLLABLES * len(words) else None


def clean_doc(text: str, page_ends: list[int] | None, page_langs: list[str] | None = None) -> tuple[str, PageStats]:
    """
    Chẻ trang, bỏ trang sai ngôn ngữ / trống, bỏ tiêu đề - chân trang chạy và số trang, rồi ghép lại.

    Chỉ bỏ nguyên dòng ở mép trang; dòng trống, bảng markdown, LaTeX và ngắt dòng của văn bản còn nguyên. Hai trang giữ liền nhau được nối đúng như
    trong văn bản gốc; chỗ có trang bị bỏ ở giữa được nối bằng một dòng trống. `page_langs` lệch số trang thì bỏ qua bước lọc ngôn ngữ.

    Returns:
        (văn bản sau làm sạch, số đếm). Văn bản rỗng nếu mọi trang bị bỏ.
    """
    pages = split_pages(text, page_ends)
    stats = PageStats(pages=len(pages))
    use_lang = page_langs is not None and len(page_langs) == len(pages)
    kept: list[tuple[int, str]] = []
    for i, page in enumerate(pages):
        if use_lang and page_langs[i] not in ALLOWED_PAGE_LANGS:
            stats.dropped_lang += 1
        elif _letters(page) < MIN_PAGE_LETTERS:
            stats.dropped_empty += 1
        elif is_vni_page(page) or (uni := fix_tcvn3(page)) is None:
            stats.dropped_vni += 1
        else:
            stats.tcvn3_fixed += uni != page
            page = uni
            fixed = fix_enye(page)
            stats.enye_fixed += fixed != page
            kept.append((i, fixed))
    if not kept:
        return "", stats

    # Tiêu đề / chân trang chạy: khoá của dòng mép trang xuất hiện ở >= HEADER_MIN_PAGES trang (mỗi trang tính một lần).
    split = [(i, page.splitlines(keepends=True)) for i, page in kept]
    seen: dict[str, int] = {}
    if len(kept) >= HEADER_MIN_PAGES:
        for _, lines in split:
            for k in {_key(lines[j]) for j in _edge_indices(lines) if _is_chrome_candidate(lines[j])}:
                seen[k] = seen.get(k, 0) + 1
    min_pages = max(HEADER_MIN_PAGES, math.ceil(HEADER_MIN_FRACTION * len(kept)))
    out: list[str] = []
    prev_idx = -2
    for i, lines in split:
        edges = _edge_indices(lines)
        body = []
        for j, line in enumerate(lines):
            if j in edges and _is_chrome_candidate(line) and (line.strip().isdigit() or _is_running(line, seen, min_pages)):
                stats.lines_removed += 1
                continue
            body.append(line)
        piece = "".join(body)
        if not piece.strip():
            continue
        if out and i != prev_idx + 1:
            out.append("\n\n")
        out.append(piece)
        prev_idx = i
    joined, stats.fused_fixed = fix_fused(_BLANKS.sub("\n\n", _IMAGE_LINE.sub("", "".join(out))).strip())
    return joined, stats
