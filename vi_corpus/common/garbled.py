"""
Phát hiện chữ hỏng do font PDF (J-10): lớp chữ của PDF toàn chữ Latinh có dấu nhưng sai ("Baỷng, hieọu, ủoọ, ngửụứi").

Khác TCVN3 (vi_corpus.common.pdf_text.is_tcvn3: đổi được sang Unicode), kiểu hỏng này không có bảng chuyển mã đã biết; chữ vẫn
trông như tiếng Việt nên fastText nhận là tiếng Việt và bộ chấm điểm không bắt được. Tín hiệu dùng ở đây: tiếng Việt đúng chỉ có
tối đa MỘT dấu thanh (huyền, sắc, ngã, hỏi, nặng) trên mỗi âm tiết, còn chữ hỏng hay có từ mang từ hai dấu thanh trở lên.

- garbled_ratio: tỷ lệ từ (>= 2 chữ cái) có >= 2 dấu thanh; độc lập ngôn ngữ, không dùng fastText.
- is_garbled: tỷ lệ đó >= GARBLED_RATIO và văn bản đủ GARBLED_MIN_WORDS từ để kết luận.
- plan_garbled: từ text lớp chữ của các trang một PDF, quyết định trang nào phải OCR lại và vì lý do gì. Trang bị nghi thì OCR;
  nếu >= GARBLED_DOC_SHARE số trang có chữ của bài bị nghi thì CẢ BÀI đi OCR (lỗi font thường theo font nên theo cả bài, trang
  ngắn như chú thích hình dễ lọt).
- Ba tín hiệu bổ sung (J-15, J-16) cho các họ chữ hỏng ít dấu thanh mà tín hiệu dấu thanh bỏ sót: case_mix_ratio (chữ hoa chen
  giữa từ viết thường: "xuAáT", "TRoNg", "7K{QJWLQYjJLảLSKiSNKRDKọFF" của chữ lệch mã ASCII), foreign_letter_ratio (chữ cái Latin-1 không có
  trong tiếng Việt: ñ ö ï ø å, họ VNI "Thöïc TRAïNg"; ngưỡng 0,3% và phải có ít nhất 5 chữ cái lạ để tên riêng không kích hoạt, J-18), unknown_syllable_rate (tỷ lệ âm tiết không có trong tập âm tiết tham chiếu
  processed/ocr_bakeoff/syllables.json: bắt thêm họ sai dấu kiểu Windows-1258 "Phỏt triển trờn"; chỉ tính từ Latinh nên trang chữ Hán không
  bị phạt; thiếu file thì bỏ tín hiệu này). page_signals trả tên các tín hiệu vượt ngưỡng của một trang; ngưỡng nằm trong Thresholds.
- Tín hiệu thứ năm "nodiac" (J-22 (2), J-23): mất dấu tiếng Việt từng phần (nhiều từ chức năng không dấu như "cua", "nhung", "duoc"
  trong khi chữ có dấu khác vẫn còn); lớp chữ kiểu này là chữ Latinh hợp lệ nên bốn tín hiệu trên không bắt. Tập từ chức năng nằm ở
  UNACCENTED_WORDS; trang bị nghi thì đi OCR VLM như lỗi font. Không khôi phục dấu bằng mô hình (dễ bịa chữ).
- reversed_gain (J-22 (1), J-23): chữ đảo ngược (trang xoay 180 độ): tỷ lệ âm tiết hợp lệ của từng từ viết ngược trừ tỷ lệ của văn bản gốc.
  Chỉ dùng ở stage quality (mã reversed_text), chưa là tín hiệu OCR lại vì nguồn gốc lỗi (lớp chữ nhúng hay OCR VLM) chưa xác định.
- Tín hiệu thứ sáu "hyphen" (J-25 B): font đời cũ mất ư / ơ thành dấu gạch nối ("đ-ợc", "ng-ời", "th- viện"); trang nghi đi OCR VLM
  như lỗi font. Cùng bộ dò dùng ở stage quality (mã lost_letters) làm lưới an toàn.
- Danh sách từ không dấu (nodiac) lấy từ file sinh bằng scripts/build_unaccented.py (J-25 A): từ mà chữ đúng gần như không bao giờ viết
  trần, lập từ kho chữ sạch thay cho danh sách viết tay (vốn có "doanh", "cung" là từ đúng không dấu nên loại oan). Thiếu file thì dùng
  UNACCENTED_WORDS (danh sách tối thiểu đã bỏ hai từ đó).
- Tín hiệu thứ tám "script" (GT-07): chữ Kirin / Armenia lẫn vào trang Latinh ("Ĉӕi vӟi trѭӡng hӧp", font tiếng Việt đời cũ ánh xạ sai sang vùng Unicode khác); tiếng
  Việt và tiếng Anh đúng không có chữ Kirin. Mặc định TẮT (Thresholds.script > 1) để VJOL / VISTA không đổi hành vi; giáo trình bật (vi_corpus.giao_trinh.extract).
- Tín hiệu thứ chín "oov" (GT-15): trên trang tiếng Việt, tỷ lệ từ CÓ DẤU không có trong tập âm tiết ("cỏc trờn liờn" của họ Windows-1258, "dáiih ciâii"
  của lớp chữ OCR đời cũ). Khác "unknown" (mọi từ Latinh, nên mã nguồn / tiếng Anh cũng bị tính): từ ASCII không được đếm, từ chỉ có "đ" ngoài ASCII
  (viết tắt Uđm, ĐKTĐ) cũng không. Trước khi đo, đổi "ƣ" -> "ư" và "ñ" đầu từ -> "đ" như bước chuẩn hoá của pipeline (lỗi đó đã được sửa tất định).
  Số đo GT-15: trang đã OCR có p99 0,028; trang lớp chữ p99 0,054. Mặc định TẮT (Thresholds.oov > 1); giáo trình đặt 0,03.
- Tín hiệu thứ mười "oddchar" (GT-15): ký tự không thuộc "từ điển ký tự" của văn bản thường: vùng riêng (PUA) còn lại sau khi đổi font Symbol, chữ
  Ả Rập / Ấn Độ / Thái (rác của font toán, "ௗ௠ ௉"), ký tự chưa gán mã, U+FFFD. Chủ yếu ở trang công thức mà lớp chữ đã vỡ (OCR ra LaTeX đọc được);
  một loại đạt Thresholds.oddchar ký tự thì trang bị nghi. Mặc định TẮT (oddchar = 0); giáo trình đặt 5.
- Tín hiệu thứ mười một "spaced" (GB-11): lớp chữ giãn từng ký tự ("t ồ n t ạ i v ĩ n h v iễ n", OCR đời cũ ghi mỗi chữ cái một ô): mọi tín hiệu đếm
  từ đều bỏ sót vì "từ" chỉ còn một chữ cái. Số đo là min(tỷ lệ token một chữ cái, 4 x tỷ lệ token là một chữ Latinh có dấu): vế thứ hai loại trang
  công thức (biến x, y, ρ, ω đứng riêng) vì công thức hiếm có chữ Latinh có dấu đứng một mình. Mặc định TẮT (spaced > 1); giáo trình đặt 0,5
  (đo trên 79.221 trang lớp chữ của giáo trình: 74 trang / 10 file vượt, đều là trang công thức vỡ font; sách giãn chữ của mẫu bổ sung: 115 / 115 trang).
- single_letter_ratio: tín hiệu thứ hai (chữ bị mất kiểu "đ u"), chỉ để đo (scripts/vjol/check_garbled.py), chưa dùng để quyết.
Ngưỡng chỉnh bằng số liệu của scripts/vjol/check_garbled.py (J-13: trang 5%, cấp bài 30%, cứng ở quality 8%).
"""

import hashlib
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import NamedTuple

# Ngưỡng theo trang (J-10 (1), (2)); J-13: đo trên 2.937 bài thấy 5% bắt thêm kiểu chữ hỏng sát ngưỡng ("Trữớng Ôi hồc" ở 8,1%) với giá
# 39 trang OCR thêm; OCR một trang sạch gần như vô hại, bỏ sót trang hỏng thì chữ rác vào kho.
GARBLED_RATIO = 0.05
# Ngưỡng cứng của stage quality (mã garbled_font, band D) trên đoạn văn: giữ 8% vì loại bỏ nặng tay hơn là OCR lại.
GARBLED_HARD_RATIO = 0.08
GARBLED_MIN_WORDS = 10
GARBLED_DOC_SHARE = 0.30
FOREIGN_LETTERS = frozenset("ñöïøåæÑÖÏØÅÆ")  # chữ cái Latin-1 không có trong tiếng Việt; trong chữ VNI chúng thay cho ư, ị, ờ, ả ...
SIGNALS = ("tone", "case", "foreign", "unknown", "nodiac", "hyphen", "control", "script", "oov", "oddchar", "spaced")  # tên các tín hiệu, theo thứ tự page_signals trả về


class Thresholds(NamedTuple):
    """Ngưỡng của các tín hiệu chữ hỏng theo trang (điểm khởi đầu, chỉnh bằng scripts/vjol/check_garbled.py)."""

    tone: float = GARBLED_RATIO  # tỷ lệ từ >= 2 dấu thanh
    case: float = 0.05  # tỷ lệ từ >= 4 chữ cái có chữ hoa đứng sau chữ thường (J-16)
    foreign: float = 0.003  # tỷ lệ chữ cái thuộc FOREIGN_LETTERS (J-18: hạ từ 0,01 để bắt tiêu đề / đầu trang VNI)
    unknown: float = 0.30  # tỷ lệ từ Latinh không có trong tập âm tiết (J-18: hạ từ 0,40; trang tiếng Anh thường 0,20-0,27, trang hỏng đo được >= 0,30)
    min_words: int = GARBLED_MIN_WORDS  # số từ tối thiểu để xét tín hiệu tone và case
    unknown_min_words: int = 30  # số từ Latinh tối thiểu để xét tín hiệu unknown
    foreign_min_letters: int = 100  # số chữ cái tối thiểu để xét tín hiệu foreign
    foreign_min_count: int = 5  # số chữ cái thuộc FOREIGN_LETTERS tối thiểu (J-18: tên riêng có 1-2 chữ ñ / ö không kích hoạt)
    nodiac: float = 0.02  # tỷ lệ từ Latinh thuộc UNACCENTED_WORDS (J-23: tiếng Việt có dấu đúng gần như 0, mất dấu hoàn toàn khoảng 5-6%)
    nodiac_min_words: int = 50  # số từ Latinh tối thiểu để xét tín hiệu nodiac
    hyphen: float = 0.004  # tỷ lệ từ Latinh có dạng "đ-ợc" / "th- viện" (J-25 B, điểm khởi đầu chưa đo trên bài thật)
    hyphen_min_count: int = 4  # số chỗ gạch nối thay ư / ơ tối thiểu (một vài "x-ray", "N-acetyl" không kích hoạt)
    hyphen_min_words: int = 50  # số từ Latinh tối thiểu để xét tín hiệu hyphen
    control: float = 0.10  # tỷ lệ ký tự điều khiển C0 trên ký tự khác khoảng trắng (J-56: 13.904/14.015 trang `text` dưới 0,1; kiểu hỏng nặng 0,14-1,0; không dựa min_words vì ký tự điều khiển cắt vụn từ)
    control_min_count: int = 5  # số ký tự điều khiển tối thiểu (trang cực ngắn có 1-2 ký tự lạ không kích hoạt)
    script: float = 2.0  # tỷ lệ chữ cái Kirin / Armenia (GT-07); > 1 = tín hiệu TẮT (VJOL / VISTA không dùng), giáo trình đặt 0,01
    script_min_count: int = 5  # số chữ cái Kirin / Armenia tối thiểu (một vài chữ trong tên riêng, công thức không kích hoạt)
    oov: float = 2.0  # tỷ lệ từ có dấu ngoài tập âm tiết trên trang tiếng Việt (GT-15); > 1 = TẮT, giáo trình đặt 0,03
    oov_min_words: int = 30  # số từ Latinh tối thiểu để xét tín hiệu oov
    oddchar: int = 0  # số ký tự lạ tối thiểu của một loại (PUA / chữ rác font toán / chưa gán mã / U+FFFD) (GT-15); 0 = TẮT, giáo trình đặt 5
    spaced: float = 2.0  # số đo chữ giãn từng ký tự (spaced_letter_ratio, GB-11); > 1 = TẮT, giáo trình đặt 0,5
    spaced_min_tokens: int = 100  # số token có chữ cái tối thiểu để xét tín hiệu spaced (trang ngắn, bảng biểu không kết luận)


DEFAULT_THRESHOLDS = Thresholds()
# Mã lý do ghi trên trang bị đưa đi OCR vì lỗi font.
REASON_PAGE = "garbled_text_layer"  # chính trang này bị nghi
REASON_DOC = "garbled_doc"  # trang bình thường nhưng bài có >= GARBLED_DOC_SHARE số trang bị nghi
REASON_PRODUCER = "old_ocr_producer"  # J-29 (D2): PDF do phần mềm OCR đời cũ tạo, lớp chữ không đáng tin dù không trúng tín hiệu nào
REASON_DEFECT = "defect_doc"  # J-42 (3), P1: lớp chữ lệch dấu / rơi chữ / dính liền ở đủ nhiều trang (vi_corpus.vjol.reocr): cả bài đi OCR thay vì vá bằng quy tắc
REASON_FONT_GROUP = "font_group_bad"  # J-42 (4), P2: bài thuộc nhóm (producer, creator) mà phép thử OCR so với lớp chữ cho độ giống thấp (scripts/vjol/font_canary.py): cả bài đi OCR
REASON_NO_TEXT = "no_text_layer"  # J-33 B: trang không có lớp chữ và không có ảnh nhúng nhưng vẽ ra nội dung (ảnh trong form XObject, nét vẽ): OCR vẽ lại cả trang
REASON_BLANK = "blank_page"  # J-33 B: trang không có chữ và vẽ ra trang trắng (method "empty"): ghi lý do để bài rỗng không mất im lặng
REASON_HIDDEN_SCAN = "hidden_scan"  # GT-08: ảnh phủ phần lớn trang mà lớp chữ (bỏ dòng lặp như watermark) gần như rỗng: nội dung nằm trong ảnh, OCR vẽ lại cả trang
REASON_FORCED = "forced_doc"  # GT-08: tài liệu được chỉ định OCR lại cả bài theo sha256 (lớp chữ hỏng kiểu bộ dò chưa bắt, vd dấu rời kiểu TeX)
GARBLED_REASONS = frozenset({REASON_PAGE, REASON_DOC, REASON_PRODUCER, REASON_DEFECT, REASON_FONT_GROUP})  # lý do thuộc lỗi lớp chữ (khác REASON_NO_TEXT / REASON_BLANK: trang không có lớp chữ)

# Từ chức năng / thông dụng của tiếng Việt viết KHÔNG dấu ("của" -> "cua") mà tiếng Anh gần như không dùng; chữ có dấu đúng thì hầu như không
# có từ nào trong tập này (J-23, điểm khởi đầu chưa đo trên bài thật). Không đưa tên riêng hay tên đệm (Thanh, Hien, Cong, Quoc, Gia ...) vào
# để danh mục tham khảo "Tran Thanh Hien" không kích hoạt.
# J-25 A: đã bỏ "doanh" ("doanh nghiệp") và "cung" ("cung cấp") vì đó là từ đúng không dấu, làm loại oan 102 đoạn kinh tế của vjol_10k_v3.
UNACCENTED_WORDS = frozenset("cua nhung duoc khong nguoi nhieu mot voi hoac nghien cuu viec hoat thuc trien".split())

# J-28: từ chức năng tiếng Anh mà tiếng Việt viết trần gần như không có ("the", "in", "to", "can", "may", "be", "that" bị loại vì trùng "thế", "ín", "tô", "căn",
# "máy", "bé", "thật"). Văn bản có >= ENGLISH_SHARE từ loại này là tiếng Anh, không đo mất dấu (điểm khởi đầu: tiếng Anh thường 10-15%, chưa đo trên bài thật).
ENGLISH_WORDS = frozenset("of and is are was were with for from which by have has been not or as this these those their also will".split())
ENGLISH_SHARE = 0.04
# J-28: mỗi từ trong danh sách chỉ tính tối đa UNACCENTED_CAP lần mỗi đoạn. Chữ trần thật mất dấu có hàng chục từ khác nhau; còn thuật ngữ đúng như "dở dang"
# (kế toán), "cao su", "axit lactic toan" lặp một từ hàng chục lần thì không thể làm đoạn bị loại.
UNACCENTED_CAP = 3
# Đường dẫn, email, DOI và "slug" nối bằng >= 3 dấu gạch ("Trung-Quoc-dang-tranh-chap" của URL bị ngắt dòng): bỏ khỏi phép đo mất dấu.
_URL_SPAN = re.compile(r"(?:https?://|www\.)\S+|\S+@\S+\.\S+|\bdoi:\s*\S+|\w+(?:-\w+){3,}", re.IGNORECASE)

# Font mất ư / ơ: phụ âm đầu + "-" + nguyên âm có móc (đ-ợc, ng-ời, tr-ờng) hoặc + khoảng trắng (th- viện, h- ớng). Chỉ nhận phụ âm đầu thật của
# tiếng Việt đứng đầu từ để "e-mail", "x-ray", "k-means", "co-operate" không khớp; "N-acetyl" (chữ đơn + nguyên âm thường) không khớp vì nhánh
# nguyên âm chỉ nhận ơ ờ ớ ở ỡ ợ ư ừ ứ ử ữ ự.
# J-28: nhánh "khoảng trắng + chữ thường" chỉ nhận phụ âm đơn viết THƯỜNG ("c- dân", "h- ớng"), vì "C- section", "N- TiO2" (chữ hoa đơn + gạch nối) là tiếng Anh / hoá học đúng.
_HYPHEN_MULTI = r"(?:ngh|ng|nh|ch|kh|th|tr|gh|gi|ph|qu)"
_HYPHEN_SINGLE = r"[bcdđghklmnpqrstvx]"
_HYPHEN_LOST = re.compile(
    rf"(?<![\w-])(?:(?:{_HYPHEN_MULTI}|{_HYPHEN_SINGLE})-(?=[ơờớởỡợưừứửữự])|{_HYPHEN_MULTI}-(?=\s+[a-zà-ỹ])|(?-i:{_HYPHEN_SINGLE})-(?=\s+[a-zà-ỹ]))", re.IGNORECASE)

# Dấu thanh (NFD): huyền, sắc, ngã, hỏi, nặng. Dấu mũ / trăng / râu không phải dấu thanh.
_TONES = frozenset("̣̀́̃̉")
_WORD = re.compile(r"[^\W\d_]{2,}")
_LETTERS = re.compile(r"[^\W\d_]+")
_LONG_WORD = re.compile(r"[^\W\d_]{4,}")
_LATIN_WORD = re.compile(r"[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]+")


def _words(text: str) -> list[str]:
    """Các từ gồm >= 2 chữ cái của văn bản (đã đưa về NFC)."""
    return _WORD.findall(unicodedata.normalize("NFC", text))


def _tone_count(word: str) -> int:
    """Số dấu thanh của một từ (0 nếu toàn chữ ASCII)."""
    if word.isascii():
        return 0
    return sum(c in _TONES for c in unicodedata.normalize("NFD", word))


def control_char_ratio(text: str) -> tuple[float, int]:
    """
    Tỷ lệ ký tự điều khiển C0 (`\\x00`-`\\x1f`, trừ `\\n \\t \\r`) trên số ký tự không phải khoảng trắng của trang (J-52, J-53 bước 1).

    Font ghi mã glyph thay vì Unicode (Ghostscript + PScript5) cho lớp chữ gần như toàn ký tự điều khiển. Các ký tự này cắt vụn mọi từ nên các tín hiệu đếm từ không đủ mẫu để kết luận; tỷ lệ này không dựa vào đếm từ. Là tín hiệu "control" của page_signals (J-56); scripts/vjol/check_control_chars.py đo phân bố.

    Returns:
        (tỷ lệ, số ký tự điều khiển); (0.0, 0) với trang không có ký tự nào ngoài khoảng trắng.
    """
    # str.isspace() coi \x1c-\x1f là khoảng trắng, nên ký tự điều khiển phải được đếm trước khi xét khoảng trắng
    ctrl = total = 0
    for c in text:
        is_ctrl = c < "\x20" and c not in "\n\t\r"
        if is_ctrl or not c.isspace():
            total += 1
            ctrl += is_ctrl
    return (ctrl / total if total else 0.0), ctrl


def script_letter_ratio(text: str) -> tuple[float, int, int]:
    """
    Tỷ lệ chữ cái Kirin / Armenia (U+0400-U+058F) trên mọi chữ cái (GT-07): font tiếng Việt đời cũ ánh xạ sai sang các vùng này ("vӟi", "trѭӡng").

    Returns:
        (tỷ lệ, số chữ cái, số chữ cái Kirin / Armenia); tỷ lệ là 0.0 khi không có chữ cái nào.
    """
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0, 0, 0
    n = sum("\u0400" <= c <= "\u058f" for c in letters)
    return n / len(letters), len(letters), n


def garbled_ratio(text: str) -> tuple[float, int]:
    """
    Tỷ lệ từ có >= 2 dấu thanh trong các từ >= 2 chữ cái.

    Returns:
        (tỷ lệ, số từ >= 2 chữ cái); tỷ lệ là 0.0 khi không có từ nào.
    """
    words = _words(text)
    if not words:
        return 0.0, 0
    return sum(_tone_count(w) >= 2 for w in words) / len(words), len(words)


def is_garbled(text: str, min_ratio: float = GARBLED_RATIO, min_words: int = GARBLED_MIN_WORDS) -> bool:
    """True nếu text có >= min_words từ và tỷ lệ từ nhiều dấu thanh >= min_ratio (văn bản ngắn không kết luận, trả False)."""
    ratio, n = garbled_ratio(text)
    return n >= min_words and ratio >= min_ratio


def single_letter_ratio(text: str) -> float:
    """
    Tỷ lệ "từ" một chữ cái trên mọi cụm chữ cái (tín hiệu thứ hai, chữ bị mất kiểu "đ u"); tiếng Việt đúng có ít từ một chữ cái.

    Chỉ để đo trên trang tiếng Việt; chưa dùng để quyết định (J-10 (5)).
    """
    runs = _LETTERS.findall(unicodedata.normalize("NFC", text))
    return sum(len(r) == 1 for r in runs) / len(runs) if runs else 0.0


def spaced_letter_ratio(text: str) -> tuple[float, int]:
    """
    Số đo chữ giãn từng ký tự (tín hiệu "spaced", GB-11): (min(tỷ lệ token một chữ cái, 4 x tỷ lệ token là một chữ Latinh có dấu), số token có chữ cái).

    Token tách theo khoảng trắng, chỉ tính token có ít nhất một chữ cái. "t ồ n t ạ i" cho cả hai tỷ lệ cao; trang công thức ("x y ρ ω") có nhiều token một
    chữ cái nhưng hầu như không có chữ Latinh có dấu đứng riêng nên vế thứ hai giữ số đo thấp.
    """
    toks = [t for t in unicodedata.normalize("NFC", text).split() if any(c.isalpha() for c in t)]
    if not toks:
        return 0.0, 0
    single = [t for t in toks if len(t) == 1]
    accented = sum(not t.isascii() and unicodedata.name(t, "").startswith("LATIN") for t in single)
    return min(len(single) / len(toks), 4 * accented / len(toks)), len(toks)


def case_mix_ratio(text: str) -> tuple[float, int]:
    """
    Tỷ lệ từ >= 4 chữ cái có chữ hoa đứng ngay sau chữ thường ("xuAáT", "TRoNg", "iPhone"); chữ hoa đầu từ hay cả từ viết hoa không tính.

    Returns:
        (tỷ lệ, số từ >= 4 chữ cái); tỷ lệ là 0.0 khi không có từ nào.
    """
    words = _LONG_WORD.findall(unicodedata.normalize("NFC", text))
    if not words:
        return 0.0, 0
    return sum(any(a.islower() and b.isupper() for a, b in zip(w, w[1:])) for w in words) / len(words), len(words)


def foreign_letter_ratio(text: str) -> tuple[float, int, int]:
    """
    Tỷ lệ chữ cái thuộc FOREIGN_LETTERS (ñ ö ï ø å ...) trên mọi chữ cái.

    Returns:
        (tỷ lệ, số chữ cái, số chữ cái lạ); tỷ lệ là 0.0 khi không có chữ cái nào.
    """
    letters = [c for c in unicodedata.normalize("NFC", text) if c.isalpha()]
    if not letters:
        return 0.0, 0, 0
    n_foreign = sum(c in FOREIGN_LETTERS for c in letters)
    return n_foreign / len(letters), len(letters), n_foreign


def load_vocab(path: Path) -> frozenset[str] | None:
    """Đọc tập âm tiết tham chiếu (processed/ocr_bakeoff/syllables.json, khoá "syllables"); None nếu file không tồn tại."""
    path = Path(path)
    if not path.is_file():
        return None
    return frozenset(json.loads(path.read_text(encoding="utf-8"))["syllables"])


def latin_tokens(text: str) -> list[str]:
    """Các cụm chữ cái Latinh (NFC, giữ nguyên chữ hoa / thường) của văn bản; cụm có chữ Hán, Kirin... bị bỏ."""
    return [w for w in _LETTERS.findall(unicodedata.normalize("NFC", text)) if _LATIN_WORD.fullmatch(w)]


def unknown_syllable_rate(text: str, vocab: frozenset[str]) -> tuple[float, int]:
    """
    Tỷ lệ từ Latinh (chữ thường, NFC) không có trong `vocab`; từ có chữ Hán, Kirin... bị bỏ nên trang chữ Hán không bị phạt.

    Returns:
        (tỷ lệ, số từ Latinh); tỷ lệ là 0.0 khi không có từ nào.
    """
    words = [w for w in _LETTERS.findall(unicodedata.normalize("NFC", text).lower()) if _LATIN_WORD.fullmatch(w)]
    if not words:
        return 0.0, 0
    return sum(w not in vocab for w in words) / len(words), len(words)


def load_unaccented(path: Path) -> frozenset[str] | None:
    """Đọc danh sách từ không dấu do scripts/build_unaccented.py sinh (khoá "words"); None nếu file không tồn tại."""
    path = Path(path)
    if not path.is_file():
        return None
    return frozenset(json.loads(path.read_text(encoding="utf-8"))["words"])


def unaccented_tag(words: frozenset[str] | None) -> str:
    """Dấu nhận dạng ngắn (băm nội dung) của danh sách từ không dấu, ghi vào extract_version để đổi danh sách thì checkpoint cũ bị làm lại; "" nếu None."""
    return hashlib.sha1("\n".join(sorted(words)).encode("utf-8")).hexdigest()[:6] if words else ""


def unaccented_ratio(text: str, words: frozenset[str] | None = None) -> tuple[float, int]:
    """
    Tỷ lệ từ Latinh (chữ thường, NFC) thuộc `words` (mặc định UNACCENTED_WORDS): tiếng Việt bị mất dấu ("cua", "nhung", "duoc" thay cho "của", "những", "được").

    J-28: đường dẫn / email / DOI được bỏ trước khi đếm (tên bài trong URL báo "Trung-Quoc-dang-tranh-chap" không phải chữ mất dấu), và văn bản tiếng Anh
    (tỷ lệ từ chức năng tiếng Anh >= ENGLISH_SHARE) trả về tỷ lệ 0 vì "day", "mat", "hon" ... trùng chữ trần của tiếng Việt nhưng là tiếng Anh đúng. Trên
    vjol_10k_v4a hai nguyên nhân này làm loại oan khoảng hai phần ba trong 476 đoạn bị mã lost_diacritics.

    Returns:
        (tỷ lệ, số từ Latinh); tỷ lệ là 0.0 khi không có từ nào hoặc văn bản là tiếng Anh. Số từ Latinh tính sau khi bỏ đường dẫn.
    """
    lexicon = UNACCENTED_WORDS if words is None else words
    text = _URL_SPAN.sub(" ", unicodedata.normalize("NFC", text))
    toks = [w for w in _LETTERS.findall(text.lower()) if _LATIN_WORD.fullmatch(w)]
    if not toks:
        return 0.0, 0
    if sum(w in ENGLISH_WORDS for w in toks) / len(toks) >= ENGLISH_SHARE:
        return 0.0, len(toks)
    hits = Counter(w for w in toks if w in lexicon)
    return sum(min(c, UNACCENTED_CAP) for c in hits.values()) / len(toks), len(toks)


def hyphen_lost(text: str) -> tuple[float, int, int]:
    """
    Đo chỗ font mất ư / ơ thành dấu gạch nối ("đ-ợc", "ng-ời", "th- viện"; J-25 B).

    Returns:
        (tỷ lệ chỗ lỗi trên số từ Latinh, số từ Latinh, số chỗ lỗi); (0.0, 0, 0) khi không có từ nào.
    """
    nfc = unicodedata.normalize("NFC", text)
    n = len(latin_tokens(nfc))
    if not n:
        return 0.0, 0, 0
    hits = len(_HYPHEN_LOST.findall(nfc))
    return hits / n, n, hits


def reversed_gain(text: str, vocab: frozenset[str], min_len: int = 3) -> tuple[float, float, int]:
    """
    Đo chữ đảo ngược (trang xoay 180 độ): so tỷ lệ từ nằm trong tập âm tiết `vocab` của văn bản với tỷ lệ của từng từ viết NGƯỢC.

    Chỉ xét từ Latinh >= min_len chữ cái (từ ngắn dễ là đối xứng / trùng hợp). Văn bản đúng chiều có tỷ lệ gốc cao và tỷ lệ ngược thấp
    (độ lợi âm); văn bản bị đảo thì ngược lại.

    Returns:
        (độ lợi = tỷ lệ ngược - tỷ lệ gốc, tỷ lệ ngược, số từ xét); (0.0, 0.0, 0) khi không có từ nào.
    """
    words = [w for w in _LETTERS.findall(unicodedata.normalize("NFC", text).lower()) if len(w) >= min_len and _LATIN_WORD.fullmatch(w)]
    if not words:
        return 0.0, 0.0, 0
    fwd = sum(w in vocab for w in words) / len(words)
    rev = sum(w[::-1] in vocab for w in words) / len(words)
    return rev - fwd, rev, len(words)


_JUNK_SCRIPTS = ((0x0600, 0x06FF), (0x0900, 0x0DFF), (0x0E00, 0x0E7F))  # Ả Rập, Ấn Độ (Devanagari ... Sinhala), Thái: rác của font toán (J-22 (5))
VI_PAGE_MIN_LETTERS = 20  # số chữ chỉ có trong tiếng Việt tối thiểu để coi trang là tiếng Việt (tín hiệu oov), như fix_n_tilde
VI_PAGE_MIN_SHARE = 0.01  # và chúng chiếm ít nhất ngần này số ký tự của trang


def odd_char_counts(text: str) -> tuple[int, int, int, int, int]:
    """
    Đếm ký tự lạ của một trang (tín hiệu "oddchar", GT-15). Ký tự vùng riêng của font Symbol mà bước chuẩn hoá đổi được về Unicode
    (vi_corpus.pipeline.symbol_font) không bị đếm.

    Returns:
        (số lớn nhất trong bốn loại, vùng riêng (PUA) còn lại, chữ Ả Rập / Ấn Độ / Thái, ký tự chưa gán mã, U+FFFD).
    """
    from vi_corpus.pipeline.symbol_font import map_symbol_font  # nạp muộn: vi_corpus.common không phụ thuộc pipeline lúc nạp module

    t = map_symbol_font(text)[0]
    pua = junk = unassigned = 0
    for c in t:
        cat = unicodedata.category(c)
        pua += cat == "Co"
        unassigned += cat == "Cn"
        junk += any(a <= ord(c) <= b for a, b in _JUNK_SCRIPTS)
    fffd = t.count("�")
    return max(pua, junk, unassigned, fffd), pua, junk, unassigned, fffd


def vi_oov_rate(text: str, vocab: frozenset[str]) -> tuple[float, int]:
    """
    Tỷ lệ từ có dấu (có chữ ngoài ASCII khác "đ", >= 2 chữ cái) không có trong `vocab`, trên số từ Latinh của trang (tín hiệu "oov", GT-15).

    Chỉ đo trang tiếng Việt (>= VI_PAGE_MIN_LETTERS chữ chỉ có trong tiếng Việt và >= VI_PAGE_MIN_SHARE số ký tự); trang khác trả (0.0, 0) nên tên riêng
    tiếng Đức / Pháp trong sách tiếng Anh không kích hoạt. Trước khi đo đổi "ƣ" -> "ư" và "ñ" đầu từ -> "đ" như vi_corpus.pipeline.normalize.

    Returns:
        (tỷ lệ, số từ Latinh); (0.0, 0) với trang không phải tiếng Việt hoặc không có từ Latinh.
    """
    from vi_corpus.pipeline.normalize import _OI_TO_U, _VI_ONLY, fix_n_tilde  # nạp muộn, xem odd_char_counts

    t = fix_n_tilde(unicodedata.normalize("NFC", text.translate(_OI_TO_U)))[0]
    n_vi = sum(c in _VI_ONLY for c in t)
    if n_vi < VI_PAGE_MIN_LETTERS or n_vi < VI_PAGE_MIN_SHARE * len(t):
        return 0.0, 0
    words = [w for w in _LETTERS.findall(t.lower()) if _LATIN_WORD.fullmatch(w)]
    if not words:
        return 0.0, 0
    bad = sum(len(w) >= 2 and not w.replace("đ", "d").isascii() and w not in vocab for w in words)
    return bad / len(words), len(words)


def page_measures(text: str, vocab: frozenset[str] | None = None, unaccented: frozenset[str] | None = None) -> dict:
    """
    Số đo thô của mười một tín hiệu cho một trang: {"tone" | "case" | "foreign" | "unknown" | "nodiac" | "hyphen" | "control" | "script" | "oov" | "oddchar" | "spaced": (tỷ lệ, số mẫu[, số chữ cái lạ / số chỗ lỗi])}; "unknown" và "oov" là None khi không có vocab.

    Số mẫu là số từ (tone), số từ >= 4 chữ cái (case), số chữ cái (foreign, kèm số chữ cái lạ ở phần tử thứ ba), số từ Latinh (unknown, nodiac,
    hyphen; hyphen kèm số chỗ lỗi ở phần tử thứ ba; control: (tỷ lệ, số ký tự điều khiển); script: (tỷ lệ, số chữ cái, số chữ cái Kirin / Armenia); oov: vi_oov_rate; oddchar: odd_char_counts; spaced: spaced_letter_ratio). Tách khỏi page_signals để script đo tính một lần rồi thử nhiều ngưỡng.
    `unaccented`: danh sách từ không dấu (None = UNACCENTED_WORDS).
    """
    return {"tone": garbled_ratio(text), "case": case_mix_ratio(text), "foreign": foreign_letter_ratio(text),
            "unknown": unknown_syllable_rate(text, vocab) if vocab is not None else None, "nodiac": unaccented_ratio(text, unaccented),
            "hyphen": hyphen_lost(text), "control": control_char_ratio(text), "script": script_letter_ratio(text),
            "oov": vi_oov_rate(text, vocab) if vocab is not None else None, "oddchar": odd_char_counts(text),
            "spaced": spaced_letter_ratio(text)}


def signals_from_measures(m: dict, th: Thresholds = DEFAULT_THRESHOLDS) -> list[str]:
    """Các tín hiệu (tên trong SIGNALS) vượt ngưỡng `th`, từ số đo của page_measures."""
    out = []
    if m["tone"][1] >= th.min_words and m["tone"][0] >= th.tone:
        out.append("tone")
    if m["case"][1] >= th.min_words and m["case"][0] >= th.case:
        out.append("case")
    if m["foreign"][1] >= th.foreign_min_letters and m["foreign"][2] >= th.foreign_min_count and m["foreign"][0] >= th.foreign:
        out.append("foreign")
    if m["unknown"] is not None and m["unknown"][1] >= th.unknown_min_words and m["unknown"][0] >= th.unknown:
        out.append("unknown")
    if m["nodiac"][1] >= th.nodiac_min_words and m["nodiac"][0] >= th.nodiac:
        out.append("nodiac")
    if m["hyphen"][1] >= th.hyphen_min_words and m["hyphen"][2] >= th.hyphen_min_count and m["hyphen"][0] >= th.hyphen:
        out.append("hyphen")
    if m["control"][1] >= th.control_min_count and m["control"][0] >= th.control:
        out.append("control")
    if m["script"][2] >= th.script_min_count and m["script"][0] >= th.script:
        out.append("script")
    if m.get("oov") is not None and m["oov"][1] >= th.oov_min_words and m["oov"][0] >= th.oov:
        out.append("oov")
    if th.oddchar > 0 and m.get("oddchar") is not None and m["oddchar"][0] >= th.oddchar:
        out.append("oddchar")
    if m.get("spaced") is not None and m["spaced"][1] >= th.spaced_min_tokens and m["spaced"][0] >= th.spaced:
        out.append("spaced")
    return out


def page_signals(text: str, th: Thresholds = DEFAULT_THRESHOLDS, vocab: frozenset[str] | None = None,
                 unaccented: frozenset[str] | None = None) -> list[str]:
    """
    Các tín hiệu chữ hỏng vượt ngưỡng của một trang (tên trong SIGNALS); rỗng nghĩa là trang không bị nghi.

    Args:
        text:       Lớp chữ của trang.
        th:         Ngưỡng.
        vocab:      Tập âm tiết tham chiếu cho tín hiệu "unknown"; None thì bỏ tín hiệu này.
        unaccented: Danh sách từ không dấu cho tín hiệu "nodiac" (None = UNACCENTED_WORDS).
    """
    return signals_from_measures(page_measures(text, vocab, unaccented), th)


def plan_from_flags(has_text: Sequence[bool], suspect: Sequence[bool], doc_share: float = GARBLED_DOC_SHARE) -> list[str | None]:
    """
    Từ cờ "có lớp chữ" và "bị nghi" của từng trang, quyết định lý do OCR lại (xem plan_garbled): trang nghi -> REASON_PAGE; nếu
    >= doc_share số trang có chữ bị nghi thì mọi trang có chữ còn lại -> REASON_DOC; còn lại None.
    """
    n_text, n_suspect = sum(has_text), sum(suspect)
    whole_doc = n_text > 0 and n_suspect / n_text >= doc_share
    return [REASON_PAGE if s else REASON_DOC if whole_doc and ok else None for s, ok in zip(suspect, has_text)]


def plan_garbled(texts: Sequence[str | None], th: Thresholds = DEFAULT_THRESHOLDS, doc_share: float = GARBLED_DOC_SHARE,
                 vocab: frozenset[str] | None = None, unaccented: frozenset[str] | None = None) -> list[str | None]:
    """
    Quyết định trang nào của một PDF phải OCR lại vì lớp chữ hỏng.

    Args:
        texts:      Text lớp chữ từng trang; None cho trang không phải trang chữ (trang scan đã đi OCR, trang trắng).
                    Trang chữ có text rỗng sau strip cũng không được tính.
        th:         Ngưỡng các tín hiệu (page_signals); trang bị nghi nếu có ít nhất một tín hiệu vượt ngưỡng.
        doc_share:  Tỷ lệ trang bị nghi trên số trang có chữ mà từ đó cả bài bị coi là hỏng.
        vocab:      Tập âm tiết cho tín hiệu "unknown" (None = bỏ tín hiệu này).
        unaccented: Danh sách từ không dấu cho tín hiệu "nodiac" (None = UNACCENTED_WORDS).

    Returns:
        Danh sách cùng độ dài `texts`: REASON_PAGE cho trang bị nghi, REASON_DOC cho trang còn lại của bài bị nâng lên cấp bài, None
        cho trang không cần OCR lại.
    """
    has_text = [t is not None and bool(t.strip()) for t in texts]
    suspect = [ok and bool(page_signals(t, th, vocab, unaccented)) for t, ok in zip(texts, has_text)]
    return plan_from_flags(has_text, suspect, doc_share)
