"""
Đổi chữ mã VNI-Windows (đọc như Latin-1 / cp1252) sang Unicode tiếng Việt (GB-12).

Văn bản soạn bằng font VNI (VNI-Times ...) mà font bị mất thì hiện ra như "cuûa daân, nöôùc, ñaûng": mỗi chữ có dấu là một
nguyên âm Latinh trơn rồi một hay hai ký tự Latin-1 làm dấu. Khác chữ hỏng do font PDF (vi_corpus.common.garbled), kiểu này có
bảng mã cố định nên đổi lại được chính xác, không cần OCR. Dùng cho docx / doc (không OCR được); PDF có chữ VNI thì vẫn đi OCR.

- Ký tự đứng riêng: ñ/Ñ -> đ/Đ, ö/Ö -> ư/Ư, ô/Ô -> ơ/Ơ, ò/Ò -> ị/Ị, æ/Æ -> ỉ/Ỉ, ó/Ó -> ĩ/Ĩ (í, ì giữ nguyên vì trùng Unicode). Bảng đối chiếu
  trên các trang VNI thật của giao_trinh_bo_sung_v1 ("chæ" = chỉ 449 lần, "nghóa" = nghĩa 118 lần, "ñònh" = định 622 lần).
- Ký tự dấu đứng SAU nguyên âm: thanh (ù sắc, ø huyền, û hỏi, õ ngã, ï nặng), mũ kèm thanh (â, á, à, å, ã, ä: chỉ sau a / e / o),
  trăng kèm thanh (ê, é, è, ú, ü, ë: chỉ sau a). Ký tự dấu không đứng sau nguyên âm phù hợp thì giữ nguyên.

convert_vni_lines chỉ đổi những dòng có dấu hiệu VNI. Có tập âm tiết thì đổi THEO TỪNG TỪ: một từ chỉ được đổi khi bản đổi là âm tiết hợp lệ còn
bản gốc thì không, vì dòng VNI hay lẫn chữ Unicode đúng ("có", "phóng" mà đổi thì thành "cĩ", "phĩng"). Không có tập âm tiết thì đổi cả dòng.
"""

import re
import unicodedata

_ACUTE, _GRAVE, _HOOK, _TILDE, _DOT = "́", "̀", "̉", "̃", "̣"
_CIRC, _BREVE = "̂", "̆"

STANDALONE = {"ñ": "đ", "Ñ": "Đ", "ö": "ư", "Ö": "Ư", "ô": "ơ", "Ô": "Ơ", "ò": "ị", "Ò": "Ị", "æ": "ỉ", "Æ": "Ỉ", "ó": "ĩ", "Ó": "Ĩ"}
# ký tự dấu -> (dấu phụ mũ / trăng hoặc "", dấu thanh hoặc "")
MODIFIERS = {
    "ù": ("", _ACUTE), "ø": ("", _GRAVE), "û": ("", _HOOK), "õ": ("", _TILDE), "ï": ("", _DOT),
    "â": (_CIRC, ""), "á": (_CIRC, _ACUTE), "à": (_CIRC, _GRAVE), "å": (_CIRC, _HOOK), "ã": (_CIRC, _TILDE), "ä": (_CIRC, _DOT),
    "ê": (_BREVE, ""), "é": (_BREVE, _ACUTE), "è": (_BREVE, _GRAVE), "ú": (_BREVE, _HOOK), "ü": (_BREVE, _TILDE), "ë": (_BREVE, _DOT),
}
MODIFIERS.update({k.upper(): v for k, v in list(MODIFIERS.items())})
_VOWELS = frozenset("aeiouyAEIOUY")
_CIRC_BASES = frozenset("aeoAEO")
_BREVE_BASES = frozenset("aA")
_TONES = frozenset((_ACUTE, _GRAVE, _HOOK, _TILDE, _DOT))
# Dấu hiệu dòng VNI: ñ / ö / ø / ï / å / ä / ë / ü (không có trong tiếng Việt Unicode), hoặc nguyên âm trơn liền sau là ký tự dấu VNI.
_VNI_HINT = re.compile(r"[ñÑöÖøØïÏåÅäÄëËüÜæÆ]|[aeiouyAEIOUY][ùÙûÛõÕâÂáÁàÀãÃêÊéÉèÈúÚ]")
_WORD = re.compile(r"[^\W\d_]+")


def _base_and_marks(ch: str) -> tuple[str, str, str]:
    """Tách một chữ thành (chữ gốc, dấu phụ mũ / trăng / móc, dấu thanh) theo NFD."""
    d = unicodedata.normalize("NFD", ch)
    tone = "".join(c for c in d[1:] if c in _TONES)
    shape = "".join(c for c in d[1:] if c not in _TONES)
    return d[0], shape, tone


def vni_to_unicode(text: str) -> str:
    """Đổi toàn bộ `text` từ VNI-Windows sang Unicode NFC (không kiểm tra văn bản có phải VNI; xem convert_vni_lines)."""
    out: list[str] = []
    for ch in text:
        if ch in MODIFIERS and out:
            shape_add, tone_add = MODIFIERS[ch]
            base, shape, tone = _base_and_marks(out[-1])
            ok = base in _VOWELS and not (tone and tone_add) and not (shape_add and shape)
            if ok and shape_add == _CIRC:
                ok = base in _CIRC_BASES
            elif ok and shape_add == _BREVE:
                ok = base in _BREVE_BASES
            if ok:
                out[-1] = unicodedata.normalize("NFC", base + (shape or shape_add) + (tone or tone_add))
                continue
        out.append(STANDALONE.get(ch, ch))
    return unicodedata.normalize("NFC", "".join(out))


def known_syllables(text: str, vocab: frozenset[str]) -> int:
    """Số từ (chữ thường, NFC) của `text` có trong tập âm tiết `vocab`."""
    return sum(w in vocab for w in _WORD.findall(unicodedata.normalize("NFC", text).lower()))


MIN_LINE_WORDS = 2  # dòng phải có ít nhất ngần này từ đổi được thì mới đổi (một từ lẻ thường là lỗi gõ của chữ Unicode: "goài", "Aê")
MIN_LINE_SHARE = 0.5  # ... và số từ đó phải chiếm ít nhất ngần này phần số từ có dấu (Latin-1, không ASCII) của dòng: dòng VNI thật gần như toàn từ lạ


def _latin1(word: str) -> bool:
    """True nếu mọi ký tự của từ nằm trong Latin-1 (chữ VNI đọc theo cp1252 chỉ ra ký tự Latin-1; từ có ư / ơ / đ ... là chữ Unicode)."""
    return all(ord(c) <= 0xFF for c in word)


def convert_vni_lines(text: str, vocab: frozenset[str] | None = None) -> tuple[str, int]:
    """
    Đổi các dòng có dấu hiệu VNI (_VNI_HINT) sang Unicode.

    Có `vocab`: dòng là VNI khi có ít nhất MIN_LINE_WORDS từ "chắc chắn VNI" (toàn ký tự Latin-1, bản gốc không phải âm tiết trong `vocab`, bản đổi
    là âm tiết) và các từ đó chiếm ít nhất MIN_LINE_SHARE số từ có dấu Latin-1 của dòng. Trong dòng VNI, mọi từ Latin-1 có bản đổi là âm tiết đều được
    đổi, kể cả từ mà bản gốc cũng là âm tiết hợp lệ ("bò" = bị, "trò" = trị, "vò" = vị vì VNI dùng ò cho ị). Dòng khác giữ nguyên.
    Không có `vocab`: đổi cả dòng.

    Returns:
        (văn bản sau khi đổi, đã chuẩn hoá NFC từng dòng; số từ đã đổi, không có vocab thì là số dòng đã đổi).
    """
    lines = text.split("\n")
    changed = 0

    def converted(word: str) -> str | None:
        """Bản đổi của một từ Latin-1 nếu khác bản gốc và là âm tiết trong `vocab`; None nếu không."""
        if not _latin1(word):
            return None
        new = vni_to_unicode(word)
        return new if new != word and new.lower() in vocab else None

    for i, line in enumerate(lines):
        line = unicodedata.normalize("NFC", line)  # docx hay lưu chữ tách dấu (NFD): "quô" + dấu sắc + "c" mà tách từ trước thì "quô" bị đổi nhầm thành "quơ"
        lines[i] = line
        if not _VNI_HINT.search(line):
            continue
        if vocab is None:
            new_line = vni_to_unicode(line)
            changed += new_line != line
            lines[i] = new_line
            continue
        words = _WORD.findall(line)
        accented = [w for w in words if not w.isascii() and _latin1(w)]
        conv = {w: c for w in set(words) if (c := converted(w)) is not None}
        sure = sum(1 for w in words if w in conv and w.lower() not in vocab)
        if sure >= MIN_LINE_WORDS and sure >= MIN_LINE_SHARE * len(accented):
            lines[i] = _WORD.sub(lambda m: conv.get(m.group(0), m.group(0)), line)
            changed += sum(1 for w in words if w in conv)
    return "\n".join(lines), changed
