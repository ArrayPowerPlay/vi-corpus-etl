"""
Làm sạch ký tự lúc ingest cho fineweb2_vi (chỉ nguồn này).

Một số trang web thay vài chữ Latinh bằng chữ trông giống hệt của bảng chữ khác để qua mặt bộ dò chép bài: "ᴠà", "ѕố", "ngaу", "ᴄhơi" (đọc tay vòng 1,
2026-12-08). Chữ như vậy làm hỏng token hoá mà mắt người không thấy. Văn bản có từ `MIN_OBFUSCATED` từ bị thay trở lên thì đổi các chữ trong bảng
`LOOKALIKE` về chữ Latinh; chỉ đổi trong từ có chữ Latinh và mọi chữ lạ của từ đó đều nằm trong bảng (từ thuần Nga / Hy Lạp, công thức giữ nguyên).
Chỉ đổi ký tự trông giống hệt, không sửa chính tả hay nội dung. Trang bị thay dày hơn (chữ Armenia, Cherokee...) không khôi phục được chắc chắn nên
để stage content loại (vi_corpus/fineweb2/junk.py). `source_sha256` của bản ghi vẫn là băm của chữ gốc.
"""

import re
import unicodedata

CLEAN_VERSION = "1"  # đổi bảng / luật thì nâng số này (vào vân tay stage ingest của riêng fineweb2_vi)
MIN_OBFUSCATED = 3  # số từ bị thay chữ tối thiểu mới đổi lại (một từ lẻ có thể là gõ nhầm hay ký hiệu)

# chữ giả -> chữ Latinh: chỉ những chữ thấy thật trong mẫu đọc tay và không thể nhầm
LOOKALIKE = {"ѕ": "s", "у": "y", "х": "x", "ᴠ": "v", "ᴡ": "w", "ᴄ": "c", "ᴢ": "z", "ɑ": "a", "ρ": "p"}

_VI_ACCENTED = "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
# Chữ "lạ" có thể được dùng để giả chữ Latinh: Latinh mở rộng (trừ ơ ư, Đ, pinyin), IPA, Hy Lạp, Kirin, Armenia, Thái, Gruzia, Cherokee, chữ ngữ âm,
# Latinh mở rộng thêm không phải tiếng Việt, ký hiệu dạng chữ, Coptic, chữ toán học.
_CONFUSABLE = (
    "ƀ-ƈƊ-ƟƤ-ƮƱ-ƿǀ-ǌǝ-ǷǺ-ɏ"
    "ɐ-ʯͰ-ϿЀ-ԯ԰-֏฀-๿Ⴀ-ჿᎠ-᏿"
    "ᴀ-ᶿḀ-ẟἀ-῿℀-⅏Ⱡ-ⱿⲀ-⳿"
    "꜠-ꟿꬰ-ꭿ\U0001d400-\U0001d7ff"
)
_WORD = re.compile(r"[^\W\d_]+")
_HAS_CONFUSABLE = re.compile(f"[{_CONFUSABLE}]")
_HAS_VI = re.compile(f"[{_VI_ACCENTED}]", re.IGNORECASE)
_HAS_LATIN = re.compile(f"[a-z{_VI_ACCENTED}]", re.IGNORECASE)
_TABLE = str.maketrans(LOOKALIKE)


def obfuscated_words(text: str) -> int:
    """
    Số từ bị giả chữ: từ vừa có chữ lạ (_CONFUSABLE) vừa có chữ có dấu tiếng Việt. Đòi chữ Việt trong cùng từ để không đếm phiên âm IPA, ký hiệu
    "βcaroten", "μmol", tên Nga / Hy Lạp.
    """
    if not _HAS_CONFUSABLE.search(text):
        return 0
    return sum(1 for w in _WORD.findall(text) if _HAS_CONFUSABLE.search(w) and _HAS_VI.search(w))


def _restore(match: re.Match) -> str:
    """Đổi một từ về chữ Latinh khi mọi chữ lạ của nó nằm trong LOOKALIKE và nó có chữ Latinh; ngược lại giữ nguyên."""
    word = match.group(0)
    if not _HAS_CONFUSABLE.search(word):
        return word
    new = word.translate(_TABLE)
    return new if _HAS_LATIN.search(word) and not _HAS_CONFUSABLE.search(new) else word


def restore_lookalikes(text: str) -> tuple[str, int]:
    """
    Đổi chữ giả về chữ Latinh khi văn bản có >= MIN_OBFUSCATED từ bị giả.

    Returns:
        (văn bản mới, số từ đã đổi).
    """
    if not _HAS_CONFUSABLE.search(text):  # đường nhanh: phần lớn văn bản không có chữ lạ nào
        return text, 0
    nfc = unicodedata.normalize("NFC", text)  # chữ gốc có thể ở dạng tách dấu; stage prepare cũng đưa về NFC
    if obfuscated_words(nfc) < MIN_OBFUSCATED:
        return text, 0
    changed = 0

    def sub(match: re.Match) -> str:
        """Đổi một từ và đếm."""
        nonlocal changed
        new = _restore(match)
        changed += new != match.group(0)
        return new

    return _WORD.sub(sub, nfc), changed
