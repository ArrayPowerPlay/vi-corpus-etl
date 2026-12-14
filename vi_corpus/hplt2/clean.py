"""
Làm sạch chữ lúc ingest cho hplt2_vi (chỉ nguồn này). Không ghi vào raw; `source_sha256` của bản ghi vẫn là băm của chữ gốc.

Đo trên mẫu 17.717 bài (vòng 1): chữ của bản HPLT cleaned không còn thẻ HTML, lỗi mã ~0,03%; rác còn lại là dòng giao diện của trang, rải trên nhiều mẫu.
Chỉ xoá NGUYÊN DÒNG, không sửa chữ trong dòng:
- dòng gạch đầu rỗng "-" (8,7% số bài có; là ô danh sách mất nội dung);
- dòng chỉ có chữ của nút / khối giao diện (đăng ký feed, đăng nhập để bình luận, khối quyền viết bài của diễn đàn...).
- khối "Tin liên quan" / "Bài viết cùng chuyên mục"... (tiêu đề khối ở ~6% bài thô): bỏ tiêu đề và chuỗi dòng tiêu đề bài khác ngay sau, dừng ở câu văn đầu tiên;
- dòng dẫn "Xem thêm: <tiêu đề>", ">> <tiêu đề>" và dòng nút "Xem thêm" đứng riêng.
Ngoài ra đổi chữ giả về chữ Latinh (dùng chung luật của fineweb2_vi) và che thông tin cá nhân (chủ dự án chốt 2026-12-14, `vi_corpus/hplt2/pii.py`).
"""

import re
import unicodedata

from vi_corpus.fineweb2.clean import CLEAN_VERSION as LOOKALIKE_VERSION
from vi_corpus.fineweb2.clean import restore_lookalikes
from vi_corpus.hplt2 import pii

CLEAN_VERSION = "6"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng hplt2_vi)

# Cả dòng (bỏ dấu "- " đầu dòng, không phân biệt hoa thường) phải khớp một trong các mẫu này
_UI_LINES = (
    r"(?:đăng ký|subscribe to): ?(?:đăng nhận xét|bài đăng|post comments|posts) ?\(atom\)",
    r"bình luận ?\(\d+\) đăng nhập để gửi bình luận!?",
    r"có thể bạn muốn download",
    r"ghi danh hoặc đăng nhập",
    r"việc ghi danh là hoàn toàn miễn phí và tự nguyện\.?",
    r"bạn không (?:có )?thể (?:gửi chủ đề mới|gửi trả lời|gửi file đính kèm|sửa bài viết của mình|xóa bài viết của mình)",
    r"bạn không (?:có )?thể (?:đăng chủ đề mới|đăng bài mới|gửi đính kèm|đính kèm file|sửa bài|xóa bài|xoá bài|tạo đề tài mới|gắn kèm file|trả lời bài viết)",
    r"you may not (?:post new threads|post replies|post attachments|edit your posts)",
    r"quyền (?:viết|hạn của) bài(?: viết)?",
    r"nội quy - quy định",
    r"view more (?:random|latest) threads(?: same category)?:?",
    r"nhập bình luận tại đây\.*",
    r"đang tải\.{2,}|loading\.{2,}",
    r"\[ad_\d+\]",
)
_UI = re.compile(r"(?:- *)?(?:" + "|".join(_UI_LINES) + r")", re.IGNORECASE)
_EMPTY_BULLET = re.compile(r"- *")

# Tiêu đề khối bài / sản phẩm liên quan (cả dòng); sau nó là tiêu đề các bài khác
_RELATED = re.compile(
    r"\W*(?:(?:các |những )?(?:tin|bài viết|bài|chủ đề|sản phẩm|video|tin bài|tin tức)(?: bài viết)?"
    r" (?:liên quan|cùng loại|cùng chuyên mục|cùng danh mục|cùng mục|khác|mới nhất|mới hơn|cũ hơn|mới cùng mục|đã đăng|xem nhiều(?: nhất)?|nổi bật(?: khác)?|mới)(?: cùng chuyên mục)?"
    r"|tin mới|bài mới|có thể bạn (?:quan tâm|thích)|cùng chuyên mục|đọc nhiều|xem nhiều|related posts?|similar threads)\W*"
    # cùng cụm có đuôi ("... cùng chuyên mục rao vặt", "Tin liên quan - vay tiền"); không kết thúc bằng dấu chấm / phẩy
    r"|\W*(?:(?:các |những )?(?:tin|bài viết|bài|chủ đề|tin bài|tin tức|tin đăng)(?: bài viết| có thể)? (?:liên quan|cùng chuyên mục|cùng danh mục|cùng chủ đề)|tin tức khác về)"
    r"(?:[ :\-–(\"].{0,45})?(?<![.,])",
    re.IGNORECASE,
)
_MORE = re.compile(r"\W*(?:xem thêm|đọc thêm)\W*", re.IGNORECASE)  # hay là nút "xem thêm" giữa trang: chỉ cắt khi phần còn lại ngắn
_MORE_LINK = re.compile(r"\W*(?:xem thêm|đọc thêm)\s*(?::|>)\s*\S.*", re.IGNORECASE)
HEADLINE_MAX_CHARS = 150  # dòng dài hơn là thân bài
RELATED_MAX_LINES = 40  # một khối liên quan bỏ tối đa ngần này dòng
MORE_TAIL_MAX_LINES = 10
LINK_MAX_CHARS = 220
_ARROW = re.compile(r">{2,}\s*(?=[^\W\d_]|[\"'“‘\[]).*")  # ">> <tiêu đề bài khác>"; một dấu ">" là trích dẫn diễn đàn, không đụng


def version() -> list[str]:
    """Phần vân tay ingest của hplt2_vi: phiên bản luật riêng, phiên bản luật đổi chữ giả và băm luật che PII."""
    return [CLEAN_VERSION, LOOKALIKE_VERSION, pii.version()]


def _is_noise(line: str) -> bool:
    """Cả dòng là gạch đầu rỗng hoặc chữ giao diện."""
    s = line.strip()
    if not s or len(s) > 90:  # dòng dài hơn mọi mẫu giao diện: giữ, khỏi chuẩn hoá
        return False
    return bool(_EMPTY_BULLET.fullmatch(s) or _UI.fullmatch(unicodedata.normalize("NFC", s)))


def _is_headline(line: str) -> bool:
    """Dòng giống tiêu đề bài khác (hoặc dòng trống): ngắn và không kết thúc bằng một dấu chấm câu ("..." thì vẫn là tiêu đề bị cắt)."""
    s = line.strip()
    return len(s) <= HEADLINE_MAX_CHARS and (not s.endswith(".") or s.endswith("..."))


def drop_related(lines: list[str]) -> list[str]:
    """
    Bỏ khối bài / sản phẩm liên quan, dòng dẫn "Xem thêm: <tiêu đề>" / ">> <tiêu đề>" và dòng nút "Xem thêm".

    Sau tiêu đề khối, bỏ các dòng giống tiêu đề liền nhau (tối đa RELATED_MAX_LINES), dừng ở câu văn đầu tiên nên thân bài phía sau được giữ.
    Dòng "Xem thêm" đứng riêng: bỏ dòng đó; cắt cả phần sau chỉ khi phần còn lại tối đa MORE_TAIL_MAX_LINES dòng và đều giống tiêu đề.
    """
    out: list[str] = []
    i, n = 0, len(lines)
    while i < n:
        s = unicodedata.normalize("NFC", lines[i].strip())
        if s and len(s) <= LINK_MAX_CHARS and (_MORE_LINK.fullmatch(s) or _ARROW.fullmatch(s)):
            i += 1
            continue
        if s and len(s) <= 70 and _RELATED.fullmatch(s):
            i += 1
            end = min(n, i + RELATED_MAX_LINES)
            while i < end and _is_headline(lines[i]):
                i += 1
            continue
        if s and len(s) <= 70 and _MORE.fullmatch(s):
            rest = [x for x in lines[i + 1:] if x.strip()]
            if len(rest) <= MORE_TAIL_MAX_LINES and all(_is_headline(x) for x in rest):
                break
            i += 1
            continue
        out.append(lines[i])
        i += 1
    return out


def clean_hplt2(text: str) -> str:
    """Chữ đã làm sạch và đã che thông tin cá nhân của một bài HPLT 2.0."""
    text, _ = restore_lookalikes(text)
    text = "\n".join(drop_related([line for line in text.split("\n") if not _is_noise(line)]))
    return pii.mask(text)
