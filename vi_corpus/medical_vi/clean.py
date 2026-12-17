"""
Làm sạch chữ lúc ingest cho medical_vi (chỉ nguồn này). Không ghi vào raw; `source_sha256` của bản ghi vẫn là băm của chữ gốc.

Bộ `quannguyen204/vietnamese_medical_corpus_dataset` có hai cột: `title` và `content`. Đo toàn bộ (2026-12-16): `title` là một CÂU HỎI gắn với bài (không phải tiêu đề
bài) và cùng một `content` lặp với nhiều câu hỏi khác nhau (tới 38 lần; 87.574 nội dung khác nhau trong 151.622 dòng), nên chữ của bản ghi chỉ lấy `content`;
`title` giữ trong `meta`. Chữ đã bỏ HTML nhưng còn các lỗi sau (đọc tay + đếm trên 87.574 nội dung):
- bài của BookingCare bị ngắt dòng quanh chữ có link ("...như \\nviêm họng\\n, \\nviêm tai giữa\\n, ho..."): nối lại thành câu liền;
- chân trang Nhà thuốc Long Châu (khối "Đã kiểm duyệt nội dung", "Các bài viết liên quan" + danh sách tiêu đề + menu chính sách + địa chỉ công ty) ở ~3.400 bài: cắt từ đó đến hết;
- đuôi "XEM THÊM" + tiêu đề các bài khác (~1.560 bài) và dòng "Xem thêm: <tiêu đề>": bỏ;
- lời mời đặt lịch của Vinmec ("Để đặt lịch khám tại viện, Quý khách vui lòng bấm số...HOTLINE... Tải và đặt lịch khám tự động trên ứng dụng MyVinmec..."), ~18.500 bài:
  bỏ NGUYÊN CÂU có dấu hiệu chắc chắn của khuôn đó; câu thường của bài không bị đụng;
- câu bị lặp liền nhau (chú thích ảnh, thẻ chuyên gia in hai lần): chỉ giữ một;
- tên người hỏi kèm năm sinh ở bài hỏi đáp ("Trần Hằng(1986) Trả lời ...") và thông tin cá nhân (số điện thoại, email, số giấy tờ; luật của hplt2_vi): che / bỏ.
Chữ dính do bỏ thẻ link ("bịrung nhĩ", "nhiềucaffeinevà", ~3,6 chỗ / 1.000 từ) được tách bằng cấu trúc âm tiết tiếng Việt (vi_corpus/medical_vi/glue.py); chỗ không chắc chắn giữ nguyên.
Ngoài ra `page_kind` (hồ sơ bác sĩ / giới thiệu phòng khám, trang quảng cáo cơ sở y tế) được tính từ chữ GỐC và đưa vào `meta` để stage content loại.
"""

import re
import unicodedata

from vi_corpus.hplt2 import pii
from vi_corpus.medical_vi.glue import GLUE_VERSION, split_glued

CLEAN_VERSION = "9"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng medical_vi)

# --- 1. nối dòng bị ngắt quanh link -------------------------------------------------------------------------------------------------------------
_END_PUNCT = (".", "!", "?", "…", ":", ";", "\"", "”")
_CONNECT_WORDS = frozenset({"nên", "mà", "tại", "như", "và", "của", "với", "là", "bởi", "cho", "các", "những", "từ", "về", "theo", "khi", "để", "trong", "hoặc", "ở", "bằng", "do"})
_OPEN_PUNCT = ",.;:)!?"
_VOWELS = "aăâeêioôơuưyàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
_NUMBERED = re.compile(r"\d{1,2}[.)]\s")  # dòng mở đầu mục đánh số ("5. Viêm họng giả mạc"): không nối vào dòng trước
_LONE_CONSONANT = re.compile(r"(?:^|\s)[bcdđghklmnpqrstvx]$")  # chữ phụ âm đứng một mình cuối dòng: "m" + "áy" (chữ đầu từ bị tách sang dòng riêng)


def reflow(text: str) -> str:
    """
    Nối lại các dòng bị ngắt quanh chữ có link (HTML -> chữ đặt mỗi thẻ <a> trên một dòng).

    Dòng sau được nối vào dòng trước khi: nó mở đầu bằng khoảng trắng hoặc dấu câu "," "." ";" ":" ")" "!" "?"; hoặc dòng trước kết thúc bằng khoảng trắng, không kết thúc bằng
    dấu hết câu, và dòng sau mở đầu bằng chữ thường / chữ số (hoặc chữ hoa nhưng dòng trước kết thúc bằng một từ nối "nên", "mà", "tại"...). Dòng trống không bị nối;
    tiêu đề mục có khoảng trắng cuối đi trước một câu mở đầu bằng chữ hoa thì giữ nguyên.
    """
    if "\n" not in text:
        return text
    out: list[str] = []
    for line in text.split("\n"):
        if out and out[-1].strip() and line.strip():
            prev = out[-1]
            head = line[0]
            tail = prev.rstrip()
            if line[0] in _VOWELS and _LONE_CONSONANT.search(tail) and not re.search(r"\d\s*\w$", tail):
                out[-1] = tail + line  # nối liền không dấu cách: "m" + "áy chụp" -> "máy chụp"
                continue
            join = head == " " or line[0] in _OPEN_PUNCT
            if not join and prev.endswith(" ") and not tail.endswith(_END_PUNCT):
                first = line.lstrip()[0]
                last_word = tail.rsplit(None, 1)[-1].lower() if tail else ""
                join = first.islower() or (first.isdigit() and not _NUMBERED.match(line.lstrip())) or last_word in _CONNECT_WORDS
            if join:
                out[-1] = prev + line if (prev.endswith(" ") or head == " ") else prev + (line if line[0] in _OPEN_PUNCT else " " + line)
                continue
        out.append(line)
    return "\n".join(out)


# --- 2. chân trang Nhà thuốc Long Châu ----------------------------------------------------------------------------------------------------------
_FOOTER_MARK = "Chính sách đổi trả thuốc"  # chỉ cắt khi bài có menu chân trang này (3.379 / 3.379 bài có "Số ĐKKD" đi kèm)
_TAIL_STARTS = ("Đã kiểm duyệt nội dung", "Các bài viết liên quan", "nhà thuốc trên toàn quốc", "Xem danh sách nhà thuốc", _FOOTER_MARK)


def cut_longchau_footer(text: str) -> str:
    """Cắt từ dấu hiệu sớm nhất trong (khối kiểm duyệt, "Các bài viết liên quan", menu chân trang) đến hết, khi bài có menu chân trang của Long Châu."""
    if _FOOTER_MARK not in text:
        return text
    cut = min((i for i in (text.find(m) for m in _TAIL_STARTS) if i >= 0), default=len(text))
    return text[:cut].rstrip()


# --- 3. lời mời đặt lịch (cắt theo câu) ---------------------------------------------------------------------------------------------------------
# Hai khuôn mời đặt lịch của Vinmec, xoá thẳng bằng biểu thức chính quy (nhiều bài thiếu dấu chấm trước khuôn nên cắt theo câu không đủ)
_CTA_BOOK = re.compile(r"Để (?:đặt lịch khám tại viện|được tư vấn trực tiếp|đặt lịch)[, ]{1,3}Quý [Kk]hách (?:vui lòng )?bấm số.{0,120}?(?:TẠI ĐÂY|tại đây)\s*\.?")
_CTA_APP = re.compile(r"Tải và đặt lịch khám tự động trên.{0,40}?MyVinmec.{0,10}?để quản lý, theo dõi lịch và đặt hẹn mọi lúc mọi nơi ngay trên ứng dụng\s*\.?")
# Câu còn sót có dấu hiệu chắc chắn của khuôn mời; "Quý khách (hàng)" KHÔNG nằm trong danh sách vì có mặt trong đoạn quảng cáo dịch vụ giữa bài (không phải câu mời)
_CTA = re.compile(r"HOTLINE|MyVinmec|TẠI ĐÂY|hotlinetại|đặt lịch trực tiếp|đặt lịch khám tự động|bấm số|tải ứng dụng|ngay trên ứng dụng|[Qq]uý [Kk]hách (?:có thể )?liên hệ|[Qq]uý [Kk]hách vui lòng (?:đặt lịch|liên hệ|gọi)")
_SENT_END = re.compile(r"[.!?…][\"”)]*(?:\s+|$)")
CTA_MAX_CHARS = 450  # câu dài hơn không phải khuôn mời: giữ


def split_sentences(text: str) -> list[str]:
    """
    Tách chữ thành các đoạn câu, mỗi đoạn gồm cả khoảng trắng đứng sau; nối lại bằng "".join cho đúng văn bản cũ.

    Ranh giới = dấu hết câu + khoảng trắng + chữ HOA (hoặc hết chuỗi), hoặc xuống dòng.
    """
    parts: list[str] = []
    start = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        nxt = text[end:end + 1]
        if end >= len(text) or nxt.isupper() or "\n" in m.group():
            parts.append(text[start:end])
            start = end
    if start < len(text):
        parts.append(text[start:])
    out: list[str] = []
    for p in parts:  # tách tiếp ở chỗ xuống dòng giữa đoạn
        pieces = p.split("\n")
        for i, piece in enumerate(pieces):
            out.append(piece + ("\n" if i < len(pieces) - 1 else ""))
    return [p for p in out if p]


def drop_cta_and_repeats(text: str) -> str:
    """Xoá hai khuôn mời đặt lịch của Vinmec, bỏ các câu còn sót có dấu hiệu chắc chắn của khuôn mời (<= CTA_MAX_CHARS) và câu lặp liền nhau (>= 25 ký tự)."""
    text = _CTA_APP.sub("", _CTA_BOOK.sub("", text))
    kept: list[str] = []
    prev = ""
    for s in split_sentences(text):
        core = s.strip()
        if core and len(core) <= CTA_MAX_CHARS and _CTA.search(core):
            continue
        if core and len(core) >= 25 and core == prev:
            continue
        kept.append(s)
        if core:
            prev = core
    return "".join(kept)


# --- 3b. dòng dẫn "Xem thêm" -----------------------------------------------------------------------------------------------------------------
_SEE_ALONE = re.compile(r"\s*(?:xem thêm|đọc thêm|xem tiếp)(?: bài viết| bài)?\s*:?\s*", re.IGNORECASE)
_SEE_INLINE = re.compile(r"\s*(?:xem thêm|đọc thêm)(?: bài viết)?\s*:\s*\S.{0,160}", re.IGNORECASE)
_SEE_TAIL_MAX = 600  # đuôi "XEM THÊM <tiêu đề bài khác> ..." (Vinmec): cắt đến hết nếu phần sau ngắn và không có câu văn


_SEE_MID = re.compile(r"\s*XEM THÊM\s*:\s*[^\n]{3,200}?(?=\s\d{1,2}\.\s+[A-ZÀ-Ỵ])")  # "XEM THÊM:<tiêu đề bài khác> 2. Mục tiếp" chen giữa thân bài, ngay trước tiêu đề mục đánh số


_SEE_GLUED = re.compile(r"\s*\(?Xem thêm:(?=[A-ZÀ-Ỵ])[^\n]{3,160}?(?:\.(?=\s+[A-ZÀ-Ỵ])|(?=\s\d{1,2}\.\s+[A-ZÀ-Ỵ])|(?=\n)|\)|$)")  # "Xem thêm:<Tiêu đề>" dính liền (không dấu cách sau ':') chen giữa đoạn hoặc ở cuối bài (Vinmec)


def drop_see_more(text: str) -> str:
    """
    Bỏ khối dẫn sang bài khác.

    - đuôi viết hoa "XEM THÊM" (+ danh sách tiêu đề bài khác không dấu chấm) ở cuối bài: cắt đến hết, khi phần sau tối đa _SEE_TAIL_MAX ký tự và không có dấu ". ";
    - "XEM THÊM:<tiêu đề>" chen giữa thân bài, ngay trước tiêu đề mục đánh số ("2. ..."): bỏ phần chen;
    - dòng chỉ có "Xem thêm" / "Xem thêm bài viết:": bỏ dòng đó và dòng ngắn không kết thúc bằng dấu chấm đứng ngay sau (tiêu đề bài);
    - dòng "Xem thêm: <tiêu đề>" ngắn: bỏ cả dòng.
    """
    if "XEM THÊM" in text:
        text = _SEE_MID.sub("", text)
    if "Xem thêm:" in text:
        text = _SEE_GLUED.sub("", text)
    k = text.rfind("XEM THÊM")
    if k >= 0 and len(text) - k <= _SEE_TAIL_MAX and ". " not in text[k:]:
        text = text[:k].rstrip()
    if "\n" not in text:
        return text
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if _SEE_ALONE.fullmatch(line):
            i += 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            if i < len(lines) and len(lines[i].strip()) <= 160 and not lines[i].rstrip().endswith((".", "!", "…")):
                i += 1
            continue
        if _SEE_INLINE.fullmatch(line) and len(line) <= 200:
            i += 1
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


# --- 4. tên người hỏi + năm sinh ------------------------------------------------------------------------------------------------------------------
_YEAR_BEFORE_REPLY = re.compile(r"\(\s*(?:19|20)\d\d\s*\)\s*(?=Trả lời)")
ASKER_MAX_WORDS = 6


_VINMEC_SITES = "Đà Nẵng|Hải Phòng|Nha Trang|Hạ Long|Phú Quốc|Central Park|Times City|Smart City|Ocean Park|Hà Nội|TP\\.? ?HCM|Cần Thơ"
_CREDIT_LEAD = re.compile(r"Bài viết được (?:tư vấn|tham vấn) chuyên môn (?:bởi|cùng)\s[^\n.]{5,220}?Vinmec(?: (?:" + _VINMEC_SITES + r"))?\s*")  # "Bài viết được tư vấn chuyên môn bởi <học vị, tên, khoa, bệnh viện Vinmec ...>"
_CREDIT_ANS = re.compile(r"\s*Được giải đáp bởi (?:(?:Thạc sĩ|Tiến sĩ|Bác sĩ|BS|Chuyên khoa [I12]+|CKI+|PGS|GS)[., -]*)+(?:[A-ZĐ][a-zà-ỹ]+ ){1,2}[A-ZĐ][a-zà-ỹ]+\.?")  # "Được giải đáp bởi Bác sĩ Chuyên khoa 1 - Nguyễn Thu Hà"


def drop_credits(text: str) -> str:
    """Bỏ dòng ghi tên bác sĩ tư vấn / giải đáp (không giúp việc huấn luyện, NS-112): "Bài viết được tư vấn chuyên môn bởi ... Vinmec ..." và "Được giải đáp bởi Bác sĩ ..."."""
    if "chuyên môn" in text:
        text = _CREDIT_LEAD.sub("", text)
    if "Được giải đáp bởi" in text:
        text = _CREDIT_ANS.sub("", text)
    return text


def drop_asker(text: str) -> str:
    """
    Bỏ "Tên Người Hỏi(năm sinh)" đứng ngay trước "Trả lời" ở bài hỏi đáp: dãy từ viết hoa liền trước "(năm)" (tối đa ASKER_MAX_WORDS từ) và chính "(năm)".

    Tìm "(năm) Trả lời" rồi lùi từng từ (tránh biểu thức chính quy lùi vô hạn trên bài dài).
    """
    out: list[str] = []
    last = 0
    for m in _YEAR_BEFORE_REPLY.finditer(text):
        start = max(last, m.start() - 80)
        tokens = re.findall(r"\S+|\s+", text[start:m.start()])
        k, taken = len(tokens), 0
        while k > 0 and taken < ASKER_MAX_WORDS:
            tok = tokens[k - 1]
            if tok.isspace():
                if "\n" in tok:
                    break
                k -= 1
                continue
            if not tok[0].isupper() or tok.endswith(_END_PUNCT):
                break
            k -= 1
            taken += 1
        kept = "".join(tokens[:k])
        out.append(text[last:start] + kept + (" " if kept and not kept[-1].isspace() else ""))
        last = m.end()
    out.append(text[last:])
    return "".join(out)


# --- 5. loại trang (hồ sơ bác sĩ / giới thiệu cơ sở) ------------------------------------------------------------------------------------------------
_PROFILE_HEADS = frozenset({"quá trình công tác", "quá trình đào tạo", "khám và điều trị", "chứng chỉ trong nước hoặc nước ngoài", "thế mạnh chuyên môn",
                            "thành viên các hội khoa học, tổ chức chuyên môn", "sách và các công trình nghiên cứu, báo cáo khoa học"})
_CLINIC_HEADS = frozenset({"địa chỉ", "thời gian làm việc", "thời gian hoạt động", "giới thiệu chung", "giới thiệu", "dịch vụ", "chi phí", "hình thức thanh toán", "thời gian thăm khám"})
PROFILE_MIN_HEADS = 2
CLINIC_MIN_HEADS = 3
LISTICLE_MIN_ADDR = 2  # bài liệt kê cơ sở ("Top 7 nha khoa uy tín"): có từ 2 dòng "Địa chỉ: / Giờ làm việc: / Chi phí: ..." trở lên
_ADDR_LINE = re.compile(r"(?mi)^\s*(?:địa chỉ|giờ làm việc|thời gian làm việc|thời gian hoạt động|thời gian thăm khám|giá khám|chi phí)\s*:")


_PACKAGE_LINE = re.compile(r"(?m)^Gói (?:xét nghiệm|khám|tầm soát) (?:tại|bao gồm)")  # trang bán gói khám / xét nghiệm của một cơ sở
_REMOTE_PRO = re.compile(r"\((?:Tư vấn|Bác sĩ|Chuyên gia) từ xa\)")  # hồ sơ chuyên gia tâm lý trên nền tảng đặt lịch
_BOOK_PLATFORM = "trên Nền tảng Y tế Chăm sóc sức khỏe toàn diện BookingCare"  # trang cơ sở kèm lời mời đặt lịch


def page_kind(text: str) -> str:
    """
    "profile" (hồ sơ bác sĩ), "clinic" (giới thiệu cơ sở khám, hoặc bài liệt kê nhiều cơ sở kèm địa chỉ / giờ / giá) hoặc "" (bài kiến thức / hỏi đáp), nhận theo các dòng tiêu đề mục và dòng "Địa chỉ:" của chữ GỐC.
    """
    heads = {unicodedata.normalize("NFC", ln).strip().rstrip(":").strip().lower() for ln in text.split("\n") if 0 < len(ln.strip()) <= 60}
    if len(heads & _PROFILE_HEADS) >= PROFILE_MIN_HEADS or _REMOTE_PRO.search(text[:200]):
        return "profile"
    if (len(heads & _CLINIC_HEADS) >= CLINIC_MIN_HEADS or len(_ADDR_LINE.findall(text)) >= LISTICLE_MIN_ADDR
            or _BOOK_PLATFORM in text or len(_PACKAGE_LINE.findall(text)) >= 1):
        return "clinic"
    return ""


def version() -> list[str]:
    """Phần vân tay ingest của medical_vi: phiên bản luật riêng và băm luật che thông tin cá nhân."""
    return [CLEAN_VERSION, GLUE_VERSION, pii.version()]


def clean_medical(text: str) -> str:
    """Chữ đã làm sạch của một bài (NFC; nối dòng; cắt chân trang Long Châu; bỏ câu mời đặt lịch và câu lặp liền; bỏ tên người hỏi; tách chữ dính; che thông tin cá nhân)."""
    text = unicodedata.normalize("NFC", text)
    text = cut_longchau_footer(reflow(text))
    text = drop_see_more(drop_cta_and_repeats(text))
    text = split_glued(drop_asker(drop_credits(text)))
    return pii.mask(text).strip()
