"""
Làm sạch chữ lúc ingest cho hplt3_vi (chỉ nguồn này). Không ghi vào raw; `source_sha256` của bản ghi vẫn là băm của chữ gốc.

HPLT 3.0 trích chữ bằng Trafilatura 2.0, rác cùng kiểu với HPLT 2.0 nên dùng lại cả luật của `vi_corpus.hplt2.clean` (đổi chữ giả, dòng giao diện,
khối liên quan, che thông tin cá nhân); không sửa file đó để không đổi vân tay hplt2_vi. Luật thêm cho 3.0 (đọc tay vòng 1, 2026-12-15):
- bỏ NGUYÊN DÒNG là chữ của khung bình luận / đánh giá ("Chưa có đánh giá nào.", "Đăng nhận xét", "Leave a Reply"...);
- bỏ NGUYÊN DÒNG chỉ gồm chỗ trống chưa điền của khuôn trang ("{{item.Content}}");
- "[email protected]" (Cloudflare che email trên trang) đổi thành thẻ [EMAIL] như email thật;
- chữ giả dày hơn luật của fineweb2_vi ("ɡ", "ɳ", "ᥒ"...) đổi về chữ Latinh khi văn bản có nhiều từ bị thay.
"""

import re
import unicodedata

from vi_corpus.anle.pii import EMAIL_TAG
from vi_corpus.fineweb2.clean import MIN_OBFUSCATED
from vi_corpus.hplt2.clean import clean_hplt2
from vi_corpus.hplt2.clean import version as hplt2_version

CLEAN_VERSION = "2"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng hplt3_vi)


# chữ giả -> chữ Latinh, thêm cho 3.0: chỉ chữ thấy thật trong mẫu (truyện, báo chép lại) và không dùng trong tiếng Việt
_LOOKALIKE = {"ɡ": "g", "ɳ": "n", "ᥒ": "n", "ɦ": "h", "Ꭵ": "i", "ɑ": "a", "զ": "q", "ո": "n"}
_LOOKALIKE_TABLE = str.maketrans(_LOOKALIKE)
_WORD = re.compile(r"\S+")
_VI_ACCENTED = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.IGNORECASE)
_LATIN = re.compile(r"[a-z]", re.IGNORECASE)

# Cả dòng (bỏ "- " đầu dòng, không phân biệt hoa thường) phải khớp một mẫu
_UI = re.compile(
    r"(?:- *)?(?:(?:hiện )?chưa có (?:đánh giá|bình luận|nhận xét|câu hỏi)(?: cho sản phẩm này| nào)?(?:, hãy là người đầu tiên (?:bình luận|đánh giá))?\.?"
    r"|\d+ nhận xét:?|không có nhận xét nào:?|đăng nhận xét|post a comment|leave a (?:reply|comment)|trả lời ?xóa|(?:gửi|viết) bình luận(?: của bạn)?"
    r"|bình luận facebook|bình luận ?\(\d+\)|xem thêm bình luận|tối đa: ?\d+ ký tự|end of content\.?|-+ ?bài (?:cũ|mới) hơn ?-+)",
    re.IGNORECASE,
)
_TEMPLATE = re.compile(r"(?:- *)?(?:\{\{[^{}]{0,60}\}\}[\s|:,\-]*)+")
_CF_EMAIL = "[email\u00a0protected]"


def _is_noise(line: str) -> bool:
    """Cả dòng là chữ khung bình luận / đánh giá hoặc chỗ trống chưa điền của khuôn trang."""
    s = line.strip()
    if not s or len(s) > 90:
        return False
    s = unicodedata.normalize("NFC", s)
    return bool(_UI.fullmatch(s) or _TEMPLATE.fullmatch(s))


def _restore_dense(text: str) -> str:
    """Đổi chữ giả trong từ có chữ Latinh khi văn bản có từ MIN_OBFUSCATED từ như vậy; từ thuần ký hiệu phiên âm (không chữ Latinh) giữ nguyên."""
    if not any(c in text for c in _LOOKALIKE):
        return text
    nfc = unicodedata.normalize("NFC", text)

    def obfuscated(word: str) -> bool:
        """Từ có chữ giả và có chữ Latinh hoặc chữ Việt có dấu."""
        return any(c in _LOOKALIKE for c in word) and bool(_LATIN.search(word) or _VI_ACCENTED.search(word))

    # đòi có từ mang dấu tiếng Việt trộn chữ giả, để phiên âm IPA trong bài ngoại ngữ không bị đổi
    words = [w for w in _WORD.findall(nfc) if obfuscated(w)]
    if len(words) < MIN_OBFUSCATED or not any(_VI_ACCENTED.search(w) for w in words):
        return text
    return _WORD.sub(lambda m: m.group().translate(_LOOKALIKE_TABLE) if obfuscated(m.group()) else m.group(), nfc)


def version() -> list[str]:
    """Phần vân tay ingest của hplt3_vi: phiên bản luật riêng và các phiên bản luật dùng chung với hplt2_vi."""
    return [CLEAN_VERSION, *hplt2_version()]


def clean_hplt3(text: str) -> str:
    """Chữ đã làm sạch và đã che thông tin cá nhân của một bài HPLT 3.0."""
    text = _restore_dense(text).replace(_CF_EMAIL, EMAIL_TAG).replace("[email protected]", EMAIL_TAG)
    return clean_hplt2("\n".join(line for line in text.split("\n") if not _is_noise(line)))
