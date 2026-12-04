"""
Dò lớp chữ PDF bị rơi chữ cái (AL-10, vòng 1 đọc tay): số "phụ âm đơn lẻ" mỗi 1.000 từ.

Lỗi: một số PDF bản án có font mất vài glyph nên lớp chữ rơi hẳn chữ ("sơ thẩm" thành "s thẩm", "hồ sơ" thành "hồ s", "Người" thành "gư i"). Bộ dò rơi chữ
của VJOL (vi_corpus.common.defects.dropped_letters_runs) chỉ bắt chuỗi toàn phụ âm nên bỏ lọt kiểu rơi nguyên âm giữa từ. Ở đây đếm các từ một chữ cái là phụ âm
thường (b c d g h k l m n p q r s t v x) đứng giữa hai từ chữ thường: tiếng Việt không có từ loại đó, còn nguyên nhân hợp pháp (điểm b khoản 2, a, b, c) được loại bằng
từ đứng trước (điểm, mục, phần, loại, nhóm, cột, bảng, hình, ...) và dấu phẩy / chấm phẩy / ngoặc đứng ngay sau; chữ cái đứng sau từ nối "và / hoặc / đến / hay" mà ngay trước từ nối
cũng là một chữ cái điểm ("điểm a và g khoản 1", "các điểm b, e và s khoản 1 Điều 51") cũng không tính (vòng 7: 4 bài sạch bị đẩy đi OCR vì câu viện dẫn Điều 51).

Tín hiệu thứ hai: tỷ lệ từ chữ thường (1-6 chữ cái) không có trong tập âm tiết ("c ng", "n i dung", "chuyê" ...). Chỉ tính sau khi chuẩn hoá NFC (nhiều PDF của toà ghi chữ
dạng tổ hợp NFD nên không NFC thì mọi từ có dấu đều "lạ").

Cũng tính là hỏng khi dòng quốc hiệu "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM" bị rơi chữ.

Một bài đi OCR cả bài (hook `doc_defect` của PaperLayout, reason defect_doc) khi: có một trang với >= LONE_PAGE_MIN từ phụ âm đơn lẻ, hoặc cả bài có tỷ lệ từ lạ >= UNKNOWN_RATE_MAX / 1.000 từ.
"""

import re
import unicodedata
from collections.abc import Sequence

LONE_PAGE_MIN = 2  # số từ phụ âm đơn lẻ tối thiểu trong MỘT trang để cả bài bị coi là hỏng (đọc tay: trang có >= 2 hầu hết là rơi chữ thật)
UNKNOWN_RATE_MAX = 2.0  # từ chữ thường lạ trên 1.000 từ; bình thường trung vị 0, đo trên 1.726 bài: 24 bài >= 2, 13 bài >= 4; lấy 2 vì đọc tay bài 2-4 vẫn rơi chữ ("phi n t a", "xem x t")
MIN_WORDS = 200  # văn bản ngắn hơn thì không đo tỷ lệ (nhiễu)
_LC = "a-zàáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ"  # chữ thường tiếng Việt (không dùng à-ỹ: dải đó lẫn chữ hoa như Đ)
_SHORT_LOWER = re.compile(rf"(?<![\w])[{_LC}]{{1,6}}(?![\w])")
_EXEMPT_BEFORE = frozenset("điểm đ mục phần loại nhóm cột bảng hình khoản điều chương tiết dòng ô phụ lục mẫu số dạng cấp hạng hệ gói tổ lô khu thửa tờ".split())
_LONE = re.compile(rf"(?<![\w])([{_LC}]+) ([b-df-hj-np-tv-xz])(?![\w,;:.)/\-–])(?= [{_LC}])")
_LIST_JOINERS = frozenset({"và", "hoặc", "đến", "hay"})  # "điểm a và g khoản 1", "các điểm b, e và s khoản 1": chữ cái điểm / khoản đứng sau từ nối, ngay sau một chữ cái điểm khác
_LETTER_BEFORE = re.compile(r"(?<![\w])[a-zđ][ ,]*$")
_QUOC_HIEU = re.compile(r"CỘNG\s+H(?:ÒA|OÀ)\s+XÃ\s+HỘI[^\n]{0,45}(?:\n[^\n]{0,10})?")
_QUOC_HIEU_OK = re.compile(r"CỘNG\s+H(?:ÒA|OÀ)\s+XÃ\s+HỘI\s+CHỦ\s+NGHĨA\s+VIỆT\s+NAM")
_WORD = re.compile(r"\w+")


def lone_consonant_count(text: str) -> int:
    """
    Số từ phụ âm đơn lẻ trong `text` (xem docstring module), không tính chỗ đứng sau từ trong _EXEMPT_BEFORE, và không tính chữ cái điểm đứng sau từ nối
    ("và", "hoặc", ...) khi ngay trước từ nối cũng là một chữ cái điểm ("điểm a và g khoản 1", "các điểm b, e và s khoản 1 Điều 51").
    """
    n = 0
    for m in _LONE.finditer(text):
        word = m.group(1)
        if word in _EXEMPT_BEFORE or (word in _LIST_JOINERS and _LETTER_BEFORE.search(text[max(0, m.start() - 6):m.start()])):
            continue
        n += 1
    return n


def unknown_rate(text: str, vocab: frozenset[str]) -> float:
    """Số từ chữ thường 1-6 chữ cái không có trong `vocab`, trên 1.000 từ (sau NFC); 0 nếu văn bản ngắn hơn MIN_WORDS từ."""
    text = unicodedata.normalize("NFC", text)
    words = len(_WORD.findall(text))
    if words < MIN_WORDS:
        return 0.0
    return 1000 * sum(t.islower() and t not in vocab for t in _SHORT_LOWER.findall(text)) / words


def doc_defect(layer: Sequence[str | None], vocab: frozenset[str] | None = None) -> str | None:
    """Hook `doc_defect` của PaperLayout: "defect_doc" nếu lớp chữ cả bài hỏng theo hai tín hiệu ở docstring module, không thì None (không có `vocab` thì chỉ dùng tín hiệu phụ âm đơn lẻ)."""
    from vi_corpus.common.garbled import REASON_DEFECT
    pages = [unicodedata.normalize("NFC", t) for t in layer if t]
    if any(lone_consonant_count(t) >= LONE_PAGE_MIN for t in pages):
        return REASON_DEFECT
    for t in pages:  # quốc hiệu viết hỏng ("CHỦ N VIỆT NAM", "VỆT NAM") là dấu hiệu rõ của lớp chữ rơi chữ ở phần chữ hoa mà hai tín hiệu trên không đo
        m = _QUOC_HIEU.search(t)
        if m and not _QUOC_HIEU_OK.match(t[m.start():m.start() + 80]):
            return REASON_DEFECT
    if vocab is not None and unknown_rate("\n".join(pages), vocab) >= UNKNOWN_RATE_MAX:
        return REASON_DEFECT
    return None
