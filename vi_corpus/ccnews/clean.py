"""
Làm sạch lúc ingest cho ccnews_vi (chỉ nguồn này, CCN-01).

`plain_text` của stanford-oval/ccnews là thân bài của trang tin (không có tiêu đề, phần lớn đã bị dẹt thành một dòng) lẫn rác của trang: nút chia sẻ,
biểu mẫu bình luận, dòng hotline / quảng cáo, lời từ chối trách nhiệm, danh sách tin cuối bài. Rác giống hệt nhau trong mọi bài của một báo và một thời kỳ,
nên bỏ bằng khuôn đầu / cuối bài học từ dữ liệu (`vi_corpus/ccnews/templates.py`, `configs/ccnews/templates.json`).
Sau khi bỏ khuôn: ghép tiêu đề (cột `title`, đã bỏ đuôi tên báo) làm đoạn đầu nếu thân bài chưa bắt đầu bằng nó, như bkai_news / tmnam20_news (tiêu đề + thân bài).

Không sửa chữ trong thân bài ngoài việc bỏ khuôn. `source_sha256` của bản ghi vẫn là băm của chữ gốc.
"""

import hashlib
import os
import json
import re
from functools import lru_cache
from pathlib import Path

from vi_corpus.hplt2 import pii
from vi_corpus.ccnews.templates import TEMPLATES_VERSION, strip_templates, templates_digest

CLEAN_VERSION = "15"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng ccnews_vi, cùng TEMPLATES_VERSION và băm file khuôn)
TITLE_MIN = 10  # tiêu đề ngắn hơn ngần này ký tự thì không ghép

# Đuôi tên báo / chuyên mục ở cuối tiêu đề ("... - VnExpress", "... | Bóng Đá"): chỉ bỏ khi khớp danh sách này (đọc từ ~2,4 triệu tiêu đề, 2026-12-17).
_TITLE_SUFFIX = re.compile(
    r"\s+[-|–—]\s+(?:Ngôi sao|(?:Báo )?VnExpress(?: [\wÀ-ỹ ]{1,20})?|Startup VnExpress|Đọc báo, tin tức online 24h|VTC News|Goal\.com|Tuổi Trẻ Online|Bóng Đá"
    r"|Nhật Báo Viễn Đông|PC World VN|Thời Báo Newspaper|NW Vietnamese News|Thanh Niên|BBC (?:News )?Tiếng Việt|Đài Phát thanh và Truyền hình [\wÀ-ỹ ]{2,25}"
    r"|Truyền hình Quảng Nam|Tin tức Sản phẩm công nghệ mới|Tin tức Xã hội số|www\.[\w.]+)\s*$")


# Luật cắt phần đuôi (khối cuối trang, sau đó chỉ còn tin liên quan / tag), đo trên 1/8 kho sau khi áp khuôn (2026-12-17): đều là khối widget có điểm bắt đầu rõ.
_TAIL_CUT = (
    re.compile(r"\s*Copy\s?link\s?Link bài gốc\s*Lấy\s?link.*\Z", re.S),  # afamily / soha: "Theo X Copy linkLink bài gốc Lấy link<URL> <tin khác> Chia sẻ Thích <tag>" (~3,6% bài)
    re.compile(r"\s+(?:\d+\s+)?(?:Đọc [^.]{0,100}tại Soha(?: News)?\.\s*)?Bạn đọc có thể báo tin, gửi bài viết, clip, ảnh về email\b.*\Z", re.S),  # soha: lời mời gửi tin + hotline + Tags + tên tác giả
    re.compile(r"\s*Từ khóa:\s*Nhập mã xác nhận.*\Z", re.S),  # nld: biểu mẫu mã xác nhận + chân trang báo
    re.compile(r"\s+(?:Tags|Từ khóa)\s*:\s*(?![^.!?]{0,300}[.!?]\s+[A-ZÀ-Ỵ])\S.{0,300}\Z", re.S),  # dòng tag cuối bài (thanhnien "Tags:MỹNhật Bản", nghean24h "Từ khóa: a ,b ,c"); phần sau có câu văn thì không phải tag
    re.compile(r"(?<=[.!?…”\"])\s+Tủ sách [^.!?]{0,60}\bgiúp độc giả\b.*\Z", re.S),  # znews: quảng cáo tủ sách ở cuối bài
    re.compile(r"\s*(?:\d{4}\s*)?©\s*BẢN QUYỀN THUỘC VỀ\b.*\Z", re.S),  # giadinh.net.vn / nld: chân trang bản quyền
    re.compile(r"\s*(?:Viết|Gửi) bình luận\s+.{0,600}\Z", re.S),  # nld (phunu, thitruong): nút bình luận + một khối quảng cáo nội dung cuối bài
    re.compile(r"\s*\(\*\)\s*Thông tin chỉ mang tính tham khảo\.\s*\*?\s*Tít bài đã được Dân Việt đặt lại\.?\s*\Z"),  # danviet
    re.compile(r"(?:\s+\d{4}-\d\d-\d\d \d\d:\d\d:\d\d){2,}\s*\Z"),  # baothanhhoa: dãy mốc thời gian cuối bài
    re.compile(r"\s*\{name\}\s*-\s*\{time\}\s*\Z"),  # baohatinh: khuôn bình luận chưa điền
    re.compile(r"\s+(?:Theo [\w .]{2,30}\s+)?VOV\.VN\s*-\s*\S[^|]{20,400}\Z"),  # vov.vn: dòng "VOV.VN - <sapô bài khác>" dính cuối bài (kể cả sau "PV/VOV.VN" hay "Theo Reuters"), chỉ khi phần sau ngắn
    re.compile(r"\s+(?:Theo [^.]{2,40}?\s+)?Đọc thêm về\s*:.*\Z", re.S),  # soha: "theo <Báo> Đọc thêm về: <tiêu đề bài khác>"
    re.compile(r"\s*Đường dây nóng\s*:.{0,200}?Soha\s+Tags.*\Z", re.S),  # soha: hotline + Tags
    re.compile(r"\s*Đường dây nóng\s*:\s*[\d .()-]{8,20}\s+Soha\b[^.!?]{0,80}\Z"),  # soha: hotline + tên tác giả, không có Tags
    re.compile(r"\s*(?:Liên hệ Tòa soạn\s+Thông tin Tòa soạn\s+)?(?:©\s*)?Copyright 1997 VnExpress\b.*\Z", re.S),  # vnexpress: chân trang bản quyền
    re.compile(r"\s*(?:Email:\s*)?toasoan@nld\.com\.vn\b.{0,800}\Z", re.S),  # nld: chân trang toà soạn
    re.compile(r"\s+(?:TỪ KHÓA\s+)?CÁC TIN KHÁC\s.*\Z", re.S),  # phunu.nld: khối "các tin khác" + bình luận + sapô bài khác + chân trang
    re.compile(r"\s+(?:Viết|Gửi) bình luận\s+(?:CHUYÊN TRANG|[A-ZÀ-Ỵ ]{6,30}\s\d\d\.\d\d\.\d{4}).*\Z", re.S),  # phunu.nld: nút bình luận + danh sách sapô bài khác
    re.compile(r"\s+[A-ZÀ-Ỵ ]{3,30}\s\d\d\.\d\d\.\d{4} \| \d\d:\d\d [AP]M\s.*\Z", re.S),  # phunu.nld: "<CHUYÊN MỤC> dd.mm.yyyy | hh:mm AM <sapô bài khác>" ở cuối
    re.compile(r"\s+Tags\s*:.{0,400}?Bạn đọc phản hồi\b.*\Z", re.S),  # thanhnien: Tags + khối bình luận độc giả (kèm email)
    re.compile(r"(?<=[.!?…”\"])\s+(?:Video News|Cái Gì Đang Hot\?|ShowLive|Showbiz|Xã hội|Thế giới|Thể thao|Pháp luật|Đời sống|Sức khỏe|Học đường|Quốc tế|Thị trường|Kinh doanh|Giải trí|Star|Sport) · .{0,1500}\Z", re.S),  # kenh14: "<Chuyên mục> · <sapô bài khác>" dính cuối bài
    re.compile(r"\s*\*?\s*\(?\*?\)?\s*(?:Bài viết|Thông tin(?: trong bài viết)?|Thông tin mang tính)\s*\Z"),  # phunuvagiadinh: mẩu dở "*Bài viết" còn lại sau khi khuôn học được đã cắt phần cuối ghi chú
    re.compile(r"\s*\*?\s*\(?\*?\)?\s*(?:Bài viết|Thông tin)[^.!?]{0,80}(?:chỉ )?mang tính (?:chất )?(?:chiêm nghiệm|tham khảo|kham khảo)[^.!?]{0,60}\s*[.!]?\s*\Z"),  # phunuvagiadinh: ghi chú "*Bài viết chỉ mang tính chất tham khảo, chiêm nghiệm."
    re.compile(r"\s*>>\s*(?:Bài viết không nhất thiết|Chia sẻ bài viết của bạn|Quan điểm của bạn thế nào)\b.*\Z", re.S),  # vnexpress: dòng mời gửi ý kiến cuối bài
    re.compile(r"\s*(?:Các tin khác\s+Chủ đề được quan tâm|(?:Copyright\s*©|©\s*Copyright)\s*20\d\d.{0,60}?VCCorp|Ban biên tập CafeF|Tầng 17, 19, 20, 21 Tòa nhà Center Building).*\Z", re.S),  # cafef / kenh14: chân trang VCCorp
    re.compile(r"(?<=[.!?…”\"])\s+[^.!?…]{0,140}?\bMục [\wÀ-ỹ -]{2,25} (?:xin )?giới thiệu\b.*\Z", re.S),  # zingnews: quảng cáo tủ sách "Mục Thế giới giới thiệu cuốn ..." (cả tiêu đề của nó)
)
_K14_BULLET = re.compile(r"(?<=[.!?…”\"])\s+·\s.{0,1500}\Z", re.S)  # kenh14: "· <sapô bài khác>" không có nhãn chuyên mục, dính cuối bài (chỉ áp cho kenh14.vn: báo khác dùng "·" làm gạch đầu dòng thật)
_VN_INVITE = re.compile(r"(?:Trân trọng mời|Mời|Hãy chia sẻ)[^.!?]{0,200}?Ban Ô tô xe máy(?:,| theo) email:\s*\S+@vietnamnet\.vn\.\s*Các nội dung phù hợp sẽ được đăng tải\.\s*Xin (?:trân trọng )?cảm ơn!?\s*")  # vietnamnet: lời mời gửi tin xen giữa bài
_RELATED = re.compile(r"\s*(?:Xem thêm\s*:\s*)?(?:Tin liên quan|Tin cùng chuyên mục)\s*(?=\S)")  # "Tin liên quan <tiêu đề> <tiêu đề> ..." ở cuối bài: tiêu đề không có dấu chấm câu
_LONG_SPACE = re.compile(r"\s{15,}")
_SENTENCE_END = re.compile(r"[.!?…][”\"')]?\s+[A-ZÀ-Ỵ]")
RELATED_TAIL_MAX = 600  # chỉ cắt khối "Tin liên quan" khi phần còn lại ngắn hơn ngần này ký tự và không có câu văn
# Byline sau tiêu đề của afamily: "<Tiêu đề> <Tác giả>, Theo <Nguồn> Chia sẻ <thân bài>"
_BYLINE = re.compile(r"\A\s*[^.!?]{0,90}?\sChia sẻ\s+(?=\S)")
_SHARE_HEAD = re.compile(r",\s*Theo\s+[^.!?]{2,60}?\s+Chia sẻ(?:\s+Thích)?(?:\s+\d+)?\s+|\sChia sẻ\s+Thích(?:\s+\d+)?\s+")  # "<Tiêu đề> <Tác giả>, Theo <Nguồn> Chia sẻ Thích 0 <thân bài>" (afamily)
_SOHA_HEAD = re.compile(r"\A(?P<pre>.{20,400}?)\s*\|\s*\d\d/\d\d/\d{4} \d\d:\d\d(?:\s+\d+)?(?:\s+Báo lỗi cho Soha)?\s+", re.S)  # soha: "<Tiêu đề> <Tác giả> | 07/04/2018 08:05 0 <Tiêu đề lặp lại> <thân bài>"
_SHARE_WIDGET = re.compile(r"\s*Facebook(?: Chia sẻ)? Google\+ Twitter Email\s*")  # nút chia sẻ của thanhnien, kể cả khi đứng sau chú thích ảnh


REPEAT_MIN_WORDS = 8  # câu từ ngần này từ trở lên mà lặp nguyên văn trong cùng bài thì bỏ các lần sau (chú thích ảnh, sapô chép lại, thân bài dán hai lần)
_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")
_AFAMILY_MENU = re.compile(r"Tiêu điểm Thực phẩm chữa bệnh.{0,2500}?Tư vấn giới tính\s*", re.S)  # afamily 2020-21: thực đơn của trang chen vào ngay sau tiêu đề (~0,06% bài)


RUN_K = 8  # độ dài (từ) của cụm dùng để tìm chỗ bắt đầu một khối lặp
RUN_MIN = 24  # khối lặp ngắn hơn ngần này từ thì giữ
_WORD = re.compile(r"\S+")


def drop_repeated_runs(text: str) -> str:
    """
    Bỏ khối chữ lặp liền nhau (ít nhất RUN_MIN từ, so theo từ không phân biệt hoa thường) ở lần xuất hiện sau, ví dụ cả bài / cả sapô bị chép hai lần
    mà giữa hai bản không có dấu chấm câu ("... Theo Russia Today TPO - Lời kêu gọi ... Theo Russia Today"). Luật lặp theo câu không bắt được dạng này.

    Duyệt từ trái sang phải: gặp cụm RUN_K từ đã thấy ở vị trí i < j thì đo đoạn khớp liên tục (không chồng lên chính nó); đủ RUN_MIN từ thì xoá đoạn ở j.
    Không đổi gì thì trả về đúng chuỗi cũ.
    """
    spans = [(m.start(), m.end()) for m in _WORD.finditer(text)]
    words = [text[a:b].lower() for a, b in spans]
    n = len(words)
    if n < RUN_K + RUN_MIN:
        return text
    first: dict[tuple, int] = {}
    cut: list[tuple[int, int]] = []
    j = 0
    while j <= n - RUN_K:
        g = tuple(words[j:j + RUN_K])
        i = first.get(g)
        if i is not None:
            length = 0
            while j + length < n and i + length < j and words[i + length] == words[j + length]:
                length += 1
            if length >= RUN_MIN:
                cut.append((j, j + length))
                j += length
                continue
        else:
            first[g] = j
        j += 1
    if not cut:
        return text
    out, pos = [], 0
    for a, b in cut:
        out.append(text[pos:spans[a][0]].rstrip())  # giữ khoảng trắng đứng SAU khối bị xoá để các phần nối lại đúng
        pos = spans[b - 1][1]
    out.append(text[pos:])
    return "".join(out)


def drop_repeated_sentences(text: str) -> str:
    """
    Bỏ các lần lặp sau của một câu dài (>= REPEAT_MIN_WORDS từ) trong cùng một bài; so khớp theo chữ và số, không phân biệt hoa thường.

    Đo trên 1/8 kho (514.117 bài): 2,7% bài có câu dài lặp, 0,46% bài có từ 30% chữ là câu lặp (mức lặp chung 0,32% số từ); nhiều nhất ở vov, phunuvagiadinh,
    vnexpress, 24h, afamily, zingnews. Không đổi gì thì trả về đúng chuỗi cũ (giữ nguyên khoảng trắng).
    """
    seen: set[str] = set()
    paras, changed = [], False
    for para in text.split("\n"):
        kept = []
        for sent in _SENT_SPLIT.split(para):
            k = _key(sent)
            if len(k.split()) >= REPEAT_MIN_WORDS:
                if k in seen:
                    changed = True
                    continue
                seen.add(k)
            kept.append(sent)
        paras.append(" ".join(kept) if len(kept) != len(_SENT_SPLIT.split(para)) else para)
    return "\n".join(paras) if changed else text


# Trang chủ / trang tổng hợp tiêu đề (không phải bài): thân bài chỉ là danh sách tiêu đề. Đo trên 1/4 kho (1.133.895 bài): 4.470 + 2.979 + 1.617 bài ≈ 0,8% số bài.
# Chỉ giữ tiêu đề (ngắn hơn min_words) để stage quality loại với mã too_short; không xoá im lặng để mọi lần loại đều có mã lý do.
_SPAM_TITLE = re.compile(r".:\s[^|:]+\sin\s[^|:]+\|\s*homify\s*$")  # homify.vn: hồ sơ doanh nghiệp quảng cáo nhà cái / forex ("X: Bể tự hoại in HCm | homify"), khác bài biên tập
_TAG_PAGE_TITLE = re.compile(r"\s*(?:Tổng hợp tin tức, video hình ảnh về|Tin tức sự kiện, hình ảnh mới nhất về)\b")  # dantri: trang thẻ ghép sapô nhiều bài, không phải bài báo
PORTAL_TITLES = frozenset({
    "Tin nhanh VnExpress - Đọc báo, tin tức online 24h",
    "VnExpress - Báo tiếng Việt nhiều người xem nhất",
    "Tin tức, hình ảnh, video clip, scandal sao Việt & thế giới - Ngôi Sao",
})


def clean_title(title: str | None) -> str:
    """Tiêu đề sạch: bỏ khoảng trắng thừa và đuôi tên báo; rỗng nếu không có."""
    t = " ".join((title or "").split())
    return _TITLE_SUFFIX.sub("", t).strip()


def _key(s: str) -> str:
    """Khoá so sánh: chữ và số, chữ thường."""
    return " ".join(re.findall(r"\w+", s.lower()))


def clean_ccnews(text: str, publisher: str | None = None, title: str | None = None) -> str:
    """
    Bỏ khuôn đầu / cuối bài của báo, rồi ghép tiêu đề nếu thân bài chưa bắt đầu bằng nó.

    Args:
        text:      `plain_text` gốc.
        publisher: Cột `publisher` (tên miền), chọn bộ khuôn.
        title:     Cột `title`.
    """
    if (title or "").strip() in PORTAL_TITLES or _TAG_PAGE_TITLE.match(title or "") or _SPAM_TITLE.search(title or "") or (publisher or "").lower() in blocked_publishers():
        return clean_title(title)
    text = _LONG_SPACE.sub(" ", text or "")  # chuỗi khoảng trắng rất dài làm các regex \s* chạy bậc hai; chữ thật không đổi
    body = strip_templates(text, publisher)
    if (publisher or "").lower() == "phunu.nld.com.vn":  # đầu trang là menu tiêu đề dài; bỏ tới chỗ tiêu đề bài xuất hiện (nếu có trong 1.500 ký tự đầu)
        t = clean_title(title)
        if len(t) >= TITLE_MIN and 0 < (i := body.find(t)) < 1500:
            body = body[i:]
    if "Ban Ô tô xe máy" in body:
        body = _VN_INVITE.sub("", body)
    for rx in _TAIL_CUT:
        body = rx.sub("", body)
    if (publisher or "").lower() == "kenh14.vn":
        body = _K14_BULLET.sub("", body)
    for m in _RELATED.finditer(body):  # khối tiêu đề liên quan nằm cuối bài
        rest = body[m.end():]
        if len(rest) <= RELATED_TAIL_MAX and not _SENTENCE_END.search(rest):
            body = body[: m.start()]
            break
    if "Tiêu điểm Thực phẩm chữa bệnh" in body:
        body = _AFAMILY_MENU.sub("", body)
    body = _SHARE_WIDGET.sub(" ", body).strip() if "Google+ Twitter Email" in body else body
    if (m := _SHARE_HEAD.search(body[:300])) and not _SENTENCE_END.search(body[: m.start()]):  # bỏ phần "tác giả, Theo nguồn, Chia sẻ" xen giữa tiêu đề và thân bài
        top = body[: m.start()]
        t_key = _key(clean_title(title))
        if t_key and _key(top).startswith(t_key[:40]) and top.startswith(clean_title(title)):
            top = clean_title(title)
        body = f"{top}\n\n{body[m.end():]}"
    body = drop_repeated_sentences(drop_repeated_runs(body))
    head = clean_title(title)
    if (publisher or "").lower() == "soha.vn" and (m := _SOHA_HEAD.match(body)):  # "<tiêu đề> <tác giả> | ngày giờ [0] <tiêu đề lặp> <thân bài>": bỏ phần trước + tiêu đề lặp
        rest = body[m.end():]
        n = len(os.path.commonprefix([m.group("pre"), rest]))
        body = rest[n:].lstrip() if n >= 20 else rest
    if head and body.startswith(head) and (m := _BYLINE.match(body[len(head):])):  # bỏ "Tác giả, Theo X Chia sẻ" xen giữa tiêu đề và thân bài
        body = f"{head}\n\n{body[len(head) + m.end():]}"
    if len(head) >= TITLE_MIN and body and not _key(body).startswith(_key(head)[:60]):
        body = f"{head}\n\n{body}"
    return pii.mask(body)  # che email / số điện thoại / số giấy tờ (chủ dự án chốt 2026-12-18), luật của hplt2_vi


BLOCKLIST_PATH = Path(__file__).resolve().parents[2] / "configs" / "ccnews" / "publisher_blocklist.json"


@lru_cache(maxsize=1)
def blocked_publishers() -> frozenset[str]:
    """Tên toà soạn bị chặn (cờ bạc, spam SEO) đọc từ `configs/ccnews/publisher_blocklist.json`; không có file thì rỗng."""
    if not BLOCKLIST_PATH.exists():
        return frozenset()
    data = json.loads(BLOCKLIST_PATH.read_text(encoding="utf-8"))
    return frozenset(p.lower() for g in data["groups"] for p in g["publishers"])


def blocklist_digest() -> str:
    """Mã băm ngắn của file danh sách chặn (đổi danh sách thì vân tay stage ingest đổi); rỗng nếu không có file."""
    return hashlib.sha256(BLOCKLIST_PATH.read_bytes()).hexdigest()[:12] if BLOCKLIST_PATH.exists() else ""


def clean_fingerprint() -> list[str]:
    """Phần của vân tay stage ingest riêng cho ccnews_vi: phiên bản luật, phiên bản thuật toán khuôn, băm file khuôn."""
    return [CLEAN_VERSION, TEMPLATES_VERSION, templates_digest(), blocklist_digest(), pii.version()]
