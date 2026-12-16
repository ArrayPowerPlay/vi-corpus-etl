"""
Tách chữ dính ("bịrung nhĩ", "trong đótắc mạch nãolà") do bỏ thẻ link khi đổi HTML sang chữ (chỉ dùng cho medical_vi).

Tiếng Việt viết rời từng âm tiết, nên một từ chữ cái liền mạch KHÔNG phải âm tiết hợp lệ mà ghép được đúng từ các âm tiết hợp lệ là hai (ba) từ bị dính. Âm tiết hợp lệ do `is_syllable`
kiểm theo cấu trúc (phụ âm đầu + vần + phụ âm cuối + thanh; âm tắc c / ch / p / t chỉ đi với thanh sắc / nặng), KHÔNG dùng danh sách từ (danh sách rút từ web lẫn tên nước ngoài, nên cho tách
sai). Để tránh tách nhầm từ nước ngoài ("tango" = "tan" + "go"), chỉ tách khi ít nhất một mảnh mang dấu tiếng Việt (dấu thanh hoặc ă â ê ô ơ ư đ) và chỉ khi cách tách là DUY NHẤT.
Thêm một trường hợp: từ nước ngoài / tên cơ sở (chữ Latinh không dấu, >= 4 chữ) viết liền với âm tiết Việt ("Vinmecđể", "virusviêm", "giàuvitamin"): tách khi cách tách là duy nhất.
Chỉ chèn một dấu cách, không đổi chữ nào khác.
"""

import re
import unicodedata
from functools import lru_cache

GLUE_VERSION = "5"  # đổi luật thì nâng số này (vào CLEAN_VERSION của medical_vi)
MIN_TOKEN = 4  # token ngắn hơn không xét
MAX_PIECES = 3
MIN_FOREIGN = 4  # độ dài tối thiểu của mảnh chữ Latinh không dấu (từ nước ngoài, tên cơ sở) đứng cạnh âm tiết tiếng Việt

_ONSETS = ("ngh", "ng", "nh", "ph", "th", "tr", "gh", "gi", "kh", "ch", "qu", "b", "c", "d", "đ", "g", "h", "k", "l", "m", "n", "p", "r", "s", "t", "v", "x")
_STOP_CODAS = frozenset({"c", "ch", "p", "t"})  # chỉ đi với thanh sắc / nặng
_TONE_MARKS = {"\u0300": "huyền", "\u0301": "sắc", "\u0303": "ngã", "\u0309": "hỏi", "\u0323": "nặng"}
_SHAPE_MARKS = "\u0306\u0302\u031b"  # ă â ê ô (mũ), ơ ư (móc)
# vần (đã bỏ dấu thanh) -> các phụ âm cuối cho phép; vần không có trong bảng này nhưng có trong _OPEN_ONLY chỉ đi một mình
_RHYMES: dict[str, str] = {
    "a": "c ch m n ng nh p t", "ă": "c m n ng p t", "â": "c m n ng p t", "e": "c m n ng p t", "ê": "ch m n nh p t", "i": "ch m n nh p t",
    "o": "c m n ng p t", "ô": "c m n ng p t", "ơ": "m n p t", "u": "c m n ng p t", "ư": "c m n ng t", "y": "ch n nh p t",
    "oa": "c ch m n ng nh p t", "oă": "c m n ng t", "oe": "n t", "uâ": "n ng t", "uê": "ch nh", "uy": "ch n nh p t",
    "iê": "c m n ng p t", "yê": "m n t", "uô": "c m n ng t", "ươ": "c m n ng p t", "uyê": "n t",
}
_NEEDS_CODA = frozenset({"iê", "yê", "uô", "ươ", "uyê", "oă", "uâ"})  # các vần này không đứng một mình (mở): "tiê", "thuô" không phải âm tiết
_OPEN_ONLY = frozenset("ai ao au ay âu ây eo êu ia iu oi ôi ơi ua ui ưa ưi ưu oai oay oeo uây uôi ươi ươu iêu yêu uya uyu uơ".split())
_RHYME_CODAS = {k: frozenset(v.split()) for k, v in _RHYMES.items()}
_FRONT = frozenset("eêiy")  # k, gh, ngh chỉ đứng trước các nguyên âm này; c, g, ng thì không
_LETTERS = re.compile(r"[^\W\d_]+", re.UNICODE)


def _decompose(s: str) -> tuple[str, str]:
    """(chữ không dấu thanh, thanh) của một chuỗi chữ thường; chữ đ giữ nguyên, ă â ê ô ơ ư giữ dạng tổ hợp."""
    nfd = unicodedata.normalize("NFD", s.lower())
    tone = ""
    base = []
    for ch in nfd:
        if ch in _TONE_MARKS:
            tone = _TONE_MARKS[ch]
        else:
            base.append(ch)
    return unicodedata.normalize("NFC", "".join(base)), tone


@lru_cache(maxsize=200_000)
def is_syllable(s: str) -> bool:
    """Chuỗi chữ cái có là một âm tiết tiếng Việt hợp lệ không (theo phụ âm đầu, vần, phụ âm cuối và thanh)."""
    if not s or not s.isalpha():
        return False
    base, tone = _decompose(s)
    if base == "gi":
        return True  # "gì", "gi"
    for onset in ("",) + _ONSETS:
        if not base.startswith(onset) or len(base) == len(onset):
            continue
        if _rhyme_ok(base[len(onset):], tone, onset):
            return True
        if onset == "gi" and _rhyme_ok("i" + base[len(onset):], tone, ""):  # "gìn", "giữ gìn": chữ i của "gi" cũng là nguyên âm
            return True
    return False


def _rhyme_ok(rest: str, tone: str, onset: str) -> bool:
    """`rest` (phần sau phụ âm đầu) có là vần + phụ âm cuối hợp lệ, hợp với phụ âm đầu và thanh không."""
    for coda in ("ng", "nh", "ch", "c", "m", "n", "p", "t", ""):
        if coda and not rest.endswith(coda):
            continue
        nucleus = rest[: len(rest) - len(coda)] if coda else rest
        allowed = _RHYME_CODAS.get(nucleus)
        if allowed is None:
            if nucleus not in _OPEN_ONLY or coda:
                continue
        elif coda and coda not in allowed:
            continue
        elif not coda and nucleus in _NEEDS_CODA:
            continue
        if coda in _STOP_CODAS and tone not in ("sắc", "nặng"):
            continue
        first = nucleus[0]
        if onset in ("k", "gh", "ngh") and first not in _FRONT:
            continue
        if onset in ("c", "g", "ng") and first in _FRONT and not (onset == "g" and nucleus in ("iê",)):
            continue
        if onset == "qu" and first == "u":
            continue
        if onset == "gi" and first == "i":
            continue
        if onset == "" and False:
            continue
        return True
    return False


def has_vi_mark(s: str) -> bool:
    """Chuỗi có dấu thanh hoặc chữ ă â ê ô ơ ư đ không."""
    nfd = unicodedata.normalize("NFD", s.lower())
    return "đ" in s.lower() or any(ch in _TONE_MARKS or ch in _SHAPE_MARKS for ch in nfd)


def _segmentations(tok: str, min_pieces: int = 2) -> list[list[str]]:
    """Mọi cách tách `tok` thành min_pieces..MAX_PIECES âm tiết hợp lệ."""
    out: list[list[str]] = []

    def go(start: int, acc: list[str]) -> None:
        """Duyệt tiếp từ vị trí `start` với các mảnh đã chọn."""
        if start == len(tok):
            if len(acc) >= min_pieces:
                out.append(list(acc))
            return
        if len(acc) >= MAX_PIECES:
            return
        for end in range(start + 1, len(tok) + 1):
            piece = tok[start:end]
            if is_syllable(piece):
                acc.append(piece)
                go(end, acc)
                acc.pop()

    go(0, [])
    return out


def _unique_segmentation(tok: str, min_pieces: int) -> list[str] | None:
    """Cách tách duy nhất (ít mảnh nhất) của `tok` thành âm tiết hợp lệ, trong đó có mảnh mang dấu và không có chữ lẻ không dấu; None nếu không có hoặc không duy nhất."""
    segs = [s for s in _segmentations(tok, min_pieces) if any(has_vi_mark(p) for p in s) and all(len(p) > 1 or has_vi_mark(p) for p in s)]
    if not segs:
        return None
    fewest = min(len(s) for s in segs)
    best = [s for s in segs if len(s) == fewest]
    return best[0] if len(best) == 1 else None


SHORT_TAILS = frozenset({"và", "là", "có", "ở", "đã", "để", "cả", "bị", "mà", "như", "tự"})  # âm tiết 2 chữ đủ chắc để tách khỏi từ nước ngoài đứng trước


# Thuật ngữ / tên nước ngoài hay gặp nhất trong bộ (đếm độc lập trên 40.000 bài, tần suất từ ~700 trở lên). Chỉ tách chữ dính quanh các từ này: đoán "từ nước ngoài" bằng
# hình dạng chữ sai nhiều ("vàinsulin" -> "vài nsulin"), nên dùng danh sách đóng. Thêm từ thì nâng GLUE_VERSION.
FOREIGN_TERMS = frozenset(
    "virus vinmec bookingcare hormone protein axit implant cholesterol review polyp laser acid glucose stress test estrogen covid lipid kali lympho zona gout steroid stent collagen "
    "enzyme invisalign website uric medlatec lupus rubella crohn parkinson triglyceride corticoid corticosteroid hormon bilirubin massage webmd caffeine clinic vaccine aspirin "
    "carbohydrate doppler progesterone herpes testosterone alzheimer ibuprofen folic hemoglobin enzym filler catheter lactose paracetamol albumin serotonin creatinin cortisol "
    "histamin chlamydia gluten prolactin thalassemia globulin helicobacter botox lasik plasma insulin vitamin omega melanin lysine zinc calci keratin".split()
)


def _is_foreign(piece: str) -> bool:
    """Mảnh là một thuật ngữ / tên nước ngoài trong FOREIGN_TERMS (không phân biệt hoa thường)."""
    return piece.lower() in FOREIGN_TERMS


def _viet_syllable(piece: str) -> bool:
    """Mảnh là MỘT âm tiết Việt mang dấu, dài ít nhất 3 chữ hoặc thuộc SHORT_TAILS."""
    return is_syllable(piece) and has_vi_mark(piece) and (len(piece) >= 3 or piece.lower() in SHORT_TAILS)


# Từ phiên âm / tên riêng viết liền hợp lệ mà bộ tách sẽ cắt nhầm ("magiê" -> "ma giê"): giữ nguyên.
KEEP_WHOLE = frozenset(
    "magiê nitơ nơron sôcôla hoóc papilôm phaco mêxico pitié charité caribê canxi mêtan etan metyl etyl axetyl phênol benzen clo flo brom iốt natri kali kẽm".split()
)


def _clean_pieces(seg: list[str]) -> bool:
    """Cách tách chỉ nhận 2 mảnh, mảnh không dấu dài >= 3 chữ, không lẫn hoa thường giữa mảnh ("aM", "nE")."""
    if len(seg) != 2:
        return False
    for p in seg:
        if p != p.lower() and p != p[0].upper() + p[1:].lower():
            return False
        if not has_vi_mark(p) and len(p) < 3:
            return False
    return True


@lru_cache(maxsize=200_000)
def split_token(tok: str) -> str:
    """Token đã tách (các mảnh nối bằng một dấu cách), hoặc chính token nếu không dính / không chắc chắn."""
    if len(tok) < MIN_TOKEN or is_syllable(tok) or not has_vi_mark(tok):
        return tok
    if tok.lower() in KEEP_WHOLE:
        return tok
    if _segmentations(tok, 2):  # ghép được từ các âm tiết Việt: chỉ tách khi cách tách duy nhất, còn mơ hồ thì giữ nguyên (không thử hướng "từ nước ngoài")
        seg = _unique_segmentation(tok, 2)
        return " ".join(seg) if seg and _clean_pieces(seg) else tok
    found: set[str] = set()
    for i in range(1, len(tok) - 1):  # từ nước ngoài + âm tiết Việt ("virusviêm", "Vinmecđể") hoặc ngược lại ("giàuvitamin")
        head, tail = tok[:i], tok[i:]
        if _is_foreign(head) and _viet_syllable(tail):
            found.add(head + " " + tail)
        elif _is_foreign(tail) and _viet_syllable(head):
            found.add(head + " " + tail)
    return found.pop() if len(found) == 1 else tok


def split_glued(text: str) -> str:
    """Tách mọi token dính trong văn bản (chỉ token chữ cái liền mạch; số, dấu câu giữ nguyên)."""
    return _LETTERS.sub(lambda m: split_token(m.group(0)), text)
