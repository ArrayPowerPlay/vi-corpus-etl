"""
Làm sạch lúc ingest cho bkai_news (chỉ nguồn này, BKAI-01).

Bài của BKAINewsCorpus là tin báo thật, chữ sạch (đọc tay 30/30, khảo sát CC_C4_KHAO_SAT); rác đáng kể là phần của trang tin lẫn vào thân bài và đoạn bị lặp,
đo trên mẫu 87.000 bài (2026-12-11):
- sapô hoặc tiêu đề lặp lại thêm một lần trong thân bài (~3,3% bài);
- khối "Tin liên quan" / "Có thể bạn quan tâm" / "Tin mới" ... (~0,6% bài): tiêu đề các bài khác, hầu hết nằm ở cuối bài;
- dòng dẫn sang bài / video khác: ">> <tiêu đề>", "Xem thêm: ...", "Đọc thêm: ...", "Xem clip: ...", "Mời quý độc giả xem video ..." (~2% bài);
- dòng khuôn của trang ("Gửi cho bạn bè", "Gửi bình luận", "Nguồn: ... | Copy Link"), mã JavaScript, thẻ HTML sót, dòng "Từ khóa:" / "Tags:" cuối bài;
- biểu mẫu bình luận / đăng ký tài khoản ở cuối bài ("Ý KIẾN PHẢN HỒI CỦA BẠN"; "Đăng nhập để ý kiến của bạn ...");
- chân trang: "Nguồn: http://...", khối "Xem thêm chủ đề ...", khối mời gửi tin kèm địa chỉ toà soạn, chuỗi tiêu đề video sau "Truyền hình giao thông:";
- dòng giờ của tường thuật trực tiếp ("• 2017-12-16 22:02"), "Bạn cài Flash Player ...", "Nhấp chuột để xem kích thước chuẩn";
- widget dòng sự kiện hỏng "Sự kiện / <tên> / Cập nhật NaN-NaN-NaN NaN:NaN:NaN / N tin bài" (49 bài trên cả kho 16,76 triệu).

Luật thận trọng, chỉ bỏ khi chắc:
- Đoạn lặp: chỉ so tiêu đề (đoạn 1) và sapô (đoạn 2) với vài đoạn ngay sau; chỉ bỏ đoạn mà toàn bộ chữ của nó còn nguyên trong đoạn giữ lại.
- Dòng tiêu đề khối ("Tin liên quan" đứng riêng một dòng) mà phần còn lại của bài chỉ gồm tối đa `TAIL_MAX_LINES` dòng giống tiêu đề (ngắn, không kết thúc bằng
  dấu chấm) thì cắt từ dòng tiêu đề tới hết bài. Nếu sau nó còn thân bài thì chỉ bỏ dòng tiêu đề, giữ các dòng sau (không phân biệt chắc được đâu là tiêu đề,
  đâu là câu của bài).
- Các dòng dẫn / dòng khuôn bị bỏ khi dòng ngắn và bắt đầu bằng cụm dấu hiệu; câu của thân bài chỉ nhắc tới các cụm đó thì không khớp.
Giữ lại (không chắc là rác): chú thích ảnh, "Clip: ..." / "Video: ..." (thường là tiêu đề), dòng chỉ có URL (bài khoa học dẫn nguồn), địa chỉ / hotline, tên tác giả.
Không sửa chữ trong dòng khác. `source_sha256` của bản ghi vẫn là băm của chữ gốc.
"""

import re

CLEAN_VERSION = "4"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng bkai_news)
TAIL_MAX_LINES = 10  # khối "tin liên quan" ở cuối bài dài tối đa ngần này dòng
HEADLINE_MAX_CHARS = 250  # dòng dài hơn thế không phải tiêu đề
LINK_MAX_CHARS = 220  # dòng dẫn sang bài khác dài tối đa ngần này
REPEAT_MIN_SAPO = 60  # sapô ngắn hơn (sau khi bỏ dấu câu) thì không so lặp
REPEAT_MIN_TITLE = 20
REPEAT_WINDOW = 4  # so với ngần này đoạn đứng sau sapô

_HEADER_WORDS = r"(?:tin liên quan|tin bài liên quan|bài liên quan|bài viết liên quan|có thể bạn quan tâm|tin mới|tin khác|xem nhiều|đọc nhiều|xem thêm|truyền hình giao thông)"
_HEADER = re.compile(rf"^\W*{_HEADER_WORDS}\s*:?\W*$", re.IGNORECASE)
_HEADER_INLINE = re.compile(r"^\W*(?:tin liên quan|tin bài liên quan|bài liên quan|bài viết liên quan)\s*:?\s+\S", re.IGNORECASE)
_FORM_START = re.compile(r"^\W*ý kiến phản hồi của bạn\W*$", re.IGNORECASE)
# Chân trang: từ dòng này trở đi (còn ít dòng) là danh sách chủ đề / lời mời gửi tin / địa chỉ toà soạn
_FOOTER_START = re.compile(r"^(?:xem thêm chủ đề\b|mọi (?:phản ánh|ý kiến đóng góp)\b.{0,200}(?:địa chỉ|gửi về)[^.]{0,40}:$)", re.IGNORECASE)
FOOTER_MAX_LINES = 12
# Form đăng nhập / bình luận của một trang: dài ~20 dòng, nhận ra bằng câu báo lỗi của form, cắt từ dòng đầu form
_LOGIN_MARK = "Bạn chưa nhập nội dung bình luận."
_LOGIN_START = re.compile(r"(?m)^(?:https?://\S+/callback\.aspx|Đăng nhập để ý kiến của bạn)")
# Cả khối widget; dòng "Sự kiện" + tên ở trên và "N tin bài" ở dưới có thể thiếu.
_NAN_WIDGET = re.compile(r"(?m)^(?:Sự kiện\n[^\n]*\n)?Cập nhật NaN-NaN-NaN[^\n]*(?:\n\d+ tin bài(?=\n|$))?\n?")
_BOILERPLATE = re.compile(
    r"^\W*(?:gửi cho bạn bè|gửi bình luận|thích và chia sẻ bài viết:?|>+\s*quý độc giả bấm vào đây để gửi bình luận"
    r"|nguồn:\s*\S+\s*\|\s*copy link|nguồn:\s*https?://.*|đọc báo pháp luật đời sống trong ngày.*|báo gia đình và xã hội cập nhật tin tức.*"
    r"|đọc tiếp tại đây|bạn cài flash player để xem được clip này|nhấp chuột(?: vào ảnh)? để xem kích thước chuẩn|xem thêm các chủ đề hot khác"
    r"|•\s*\d{4}-\d\d-\d\d \d\d:\d\d|\(\*\) xem báo người lao động từ số ra ngày.*|đừng quên theo dõi saostar.*)\W*$",
    re.IGNORECASE,
)
_SCRIPT = re.compile(r"^(?:\{\{.*\}\}|\$\(function|window\.addEventListener\(|if \(!NREUMQ|googletag\.)")
# ">> Tiêu đề bài khác" (sau dấu ">" phải là chữ hoặc dấu nháy, để không bỏ "> 10 triệu")
_ARROW = re.compile(r"^>+\s*(?=[^\W\d_]|[\"'“‘])")
_SEE_MORE = re.compile(r"^\W*(?:xem thêm|đọc thêm)(?:\s+(?:video|clip|video clip|ảnh))?\s*(?::|>|\|)", re.IGNORECASE)
_SEE_MEDIA = re.compile(r"^\W*(?:(?:xem|đọc) thêm|xem)\s+(?:video|clip)\b", re.IGNORECASE)
_INVITE = re.compile(r"^\W*(?:mời|đón)\s+(?:quý\s+)?(?:vị\s+)?(?:độc giả|bạn đọc|khán giả|các bạn|bạn|quý vị)?.{0,20}?\b(?:xem|theo dõi)\b.{0,40}?\b(?:video|clip|phóng sự|bản tin)\b", re.IGNORECASE)
_CLICK_HERE = re.compile(r"^\W*(?:bấm|click|nhấn|nhấp)\s+(?:chuột\s+)?vào đây\b|bạn đọc đã đăng nhập, nhấn vào đây", re.IGNORECASE)
_TAGS = re.compile(r"^(?:từ khóa|từ khoá|tags)\s*:", re.IGNORECASE)
_HTML_TAG = re.compile(r"</?(?:p|br|span|div|a|strong|em|b|i|u|img|iframe|figure|figcaption|table|tbody|tr|td|ul|ol|li|h[1-6])(?:\s[^<>]*)?/?>", re.IGNORECASE)
_WIDGET_HINT = re.compile(r"<[a-zA-Z/]|&nbsp;")


def _is_headline(line: str) -> bool:
    """Dòng giống tiêu đề bài khác: ngắn và không kết thúc bằng dấu chấm."""
    return len(line) <= HEADLINE_MAX_CHARS and not line.endswith(".")


def _is_link_line(line: str) -> bool:
    """Dòng chỉ để dẫn người đọc sang bài / video khác, hoặc dòng khuôn / mã của trang."""
    if _BOILERPLATE.match(line) or _SCRIPT.match(line):
        return True
    if len(line) > 300:
        return False
    if _INVITE.match(line) or _CLICK_HERE.search(line):
        return True
    if len(line) > LINK_MAX_CHARS:
        return False
    return bool(_ARROW.match(line) or _SEE_MORE.match(line) or (_SEE_MEDIA.match(line) and not line.endswith(".")))


def _key(line: str) -> str:
    """Khoá so lặp: chỉ giữ chữ và số, chữ thường."""
    return " ".join(re.findall(r"\w+", line.lower()))


def drop_repeats(lines: list[str]) -> list[str]:
    """
    Bỏ sapô / tiêu đề bị lặp trong thân bài.

    Đoạn 1 là tiêu đề, đoạn 2 là sapô. Trong `REPEAT_WINDOW` đoạn sau sapô: đoạn giống hệt hoặc nằm trọn ở đầu / cuối sapô thì bỏ đoạn đó; đoạn chứa trọn sapô
    (ở đầu hoặc cuối đoạn) thì bỏ sapô. Đoạn sau đó giống hệt tiêu đề cũng bỏ.

    Args:
        lines: Các dòng của bài (kể cả dòng trống).
    """
    full = [i for i, x in enumerate(lines) if x.strip()]
    if len(full) < 3:
        return lines
    drop: set[int] = set()
    title, sapo_at = lines[full[0]].strip(), full[1]
    sapo = _key(lines[sapo_at])
    for i in full[2:2 + REPEAT_WINDOW]:
        other = _key(lines[i])
        if len(title) >= REPEAT_MIN_TITLE and lines[i].strip() == title:  # đúng từng ký tự: câu thơ mở đầu bằng dấu nháy không tính
            drop.add(i)
        elif len(sapo) < REPEAT_MIN_SAPO or sapo_at in drop:
            continue
        elif other == sapo:
            drop.add(i)
        elif f"{other} ".startswith(f"{sapo} ") or f" {other}".endswith(f" {sapo}"):
            drop.add(sapo_at)
        elif len(other) >= 0.7 * len(sapo) and (f"{sapo} ".startswith(f"{other} ") or f" {sapo}".endswith(f" {other}")):
            drop.add(i)
    if not drop:
        return lines
    out: list[str] = []
    for i, line in enumerate(lines):
        if i in drop or (not line.strip() and out and not out[-1].strip()):
            continue
        out.append(line)
    return out


def clean_news(text: str) -> str:
    """
    Bỏ đoạn lặp, khối "tin liên quan", dòng dẫn bài khác, biểu mẫu bình luận và rác của trang khỏi một bài tin; không đổi gì thì trả về đúng chuỗi cũ.

    Args:
        text: Thân bài gốc (tiêu đề, dòng trống, các đoạn, ngăn bằng "\\n").
    """
    if not text:
        return text
    original = text
    if "NaN-NaN" in text:
        text = _NAN_WIDGET.sub("", text)
    if _LOGIN_MARK in text and (form_at := _LOGIN_START.search(text)):
        text = text[:form_at.start()]
    if _WIDGET_HINT.search(text):
        text = _HTML_TAG.sub("", text).replace("&nbsp;", " ")
    lines = text.split("\n")
    out: list[str] = []
    cut = False
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and _FOOTER_START.match(stripped) and sum(1 for x in lines[i + 1:] if x.strip()) <= FOOTER_MAX_LINES:
            cut = True
            break
        if stripped and _is_link_line(stripped):
            continue
        header = _HEADER.match(stripped) if stripped else None
        form = _FORM_START.match(stripped) if stripped else None
        tags = _TAGS.match(stripped) if stripped else None
        if header or form or tags or _HEADER_INLINE.match(stripped):
            rest = [x.strip() for x in lines[i + 1:] if x.strip()]
            if form and len(rest) <= 12:
                cut = True
            elif header:
                if len(rest) <= TAIL_MAX_LINES and all(_is_headline(x) for x in rest):
                    cut = True
                else:
                    continue
            elif tags and len(rest) <= 2:
                continue
            elif not rest and len(stripped) <= 600:
                cut = True
        if cut:
            break
        out.append(line)
    result = drop_repeats(out)
    if not cut and result is out and len(out) == len(lines):
        return original if text == original else text.rstrip()
    return "\n".join(result).rstrip()
