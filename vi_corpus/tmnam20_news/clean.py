"""
Làm sạch lúc ingest cho tmnam20_news (chỉ nguồn này, TM-01).

Cột `text` của tmnam20/Vietnamese-News là tiêu đề + sapô + thân bài của 8 báo (baochinhphu, dantri, laodong, qdnd, vietnamnet, vnexpress, vtc, zingnews),
chữ báo thật, sạch. Rác là phần của trang tin lẫn vào bài. Mỗi báo một kiểu, tìm trên mẫu 6.000 bài mỗi báo rải đều (2026-12-12):
- vnexpress: widget "Hope" / "End Hope" (79% số bài), thẻ `<div id="_detail_topic" ...>`, lời mời gửi bài + địa chỉ thư của chuyên mục;
- vtc: dòng "(VTC News) -" đầu thân bài (76% số bài);
- dantri: hai đoạn khuôn cuối bài của chuyên mục "Chuyện của tôi" (mời bình luận, giới thiệu chuyên mục);
- qdnd: dòng "* Mời bạn đọc vào chuyên mục ... xem các tin, bài liên quan" cuối bài (~9%);
- vietnamnet: dòng "Play", "VIDEO NỔI BẬT", "Video liên quan nhất", "Xem bài khác trên Vef.vn"; vài tiêu đề bài liên quan đứng ngay trên dòng "Play";
  sapô bị ngắt thành nhiều dòng ngắn rồi lặp lại nguyên đoạn đầu thân bài (bài cũ);
- laodong: dòng "Xem bài viết về ... tại đây";
- vietnamnet (thêm): khối điều kiện của Word `[if gte mso 9]><xml>…<![endif]` dán vào thân bài (làm hỏng cả đoạn chứa nó);
- zingnews: khối cuối bài bắt đầu bằng "Đọc được sách hay, hãy gửi review cho ZNews ..." (kèm đoạn giới thiệu các bài khác dính liền tiêu đề), dòng giờ cuối bài.
Luật chung của tin báo (khối "Tin liên quan", dòng ">>", "Xem thêm:", HTML, sapô lặp...) lấy từ `vi_corpus.bkai_news.clean.clean_news`, chạy sau luật riêng.

Raw KHÔNG ở dạng NFC (chữ có dấu tách rời, 98–99,9% bài), nên `clean_tmnam20` chuẩn hoá NFC trước mọi luật (stage prepare cũng chuẩn hoá NFC nên các stage sau không đổi).

Luật thận trọng, chỉ bỏ khi chắc: dòng bỏ phải khớp nguyên dòng với mẫu riêng của trang; câu của thân bài chỉ nhắc tới các cụm đó thì không khớp.
Giữ lại (không chắc là rác): tên tác giả, dòng "Theo <báo>", chú thích ảnh, bảng số liệu. Không sửa chữ trong dòng khác.
`source_sha256` của bản ghi vẫn là băm của chữ gốc.
"""

import re
import unicodedata

from vi_corpus.bkai_news.clean import clean_news

CLEAN_VERSION = "8"  # đổi luật thì nâng số này (vào vân tay stage ingest của riêng tmnam20_news, kèm CLEAN_VERSION của bkai_news vì clean_news dùng chung)
LEAD_MAX_FRAGMENTS = 6  # sapô bị ngắt dòng dài tối đa ngần này dòng
LEAD_MIN_KEY = 30  # sapô ngắt dòng ngắn hơn ngần này ký tự (chữ + số) thì không so
RELATED_MAX = 4  # tối đa ngần này tiêu đề bài liên quan ngay trên dòng "Play"
RELATED_MAX_CHARS = 150
PLAY_MAX_LINE = 14  # dòng "Play" chỉ xét khi nằm trong ngần này dòng đầu
ZING_TAIL_MAX_LINES = 15  # khối cuối bài của zingnews dài tối đa ngần này dòng
DUP_LINE_MIN = 80  # dòng dài từ ngần này ký tự mà trùng nguyên văn dòng trước trong cùng bài thì bỏ (giữ lần đầu)
FLAT_MIN = 600  # dòng dài từ ngần này ký tự mới xét là "bản dán liền" của thân bài
FLAT_COVER = 0.75  # tỷ lệ cụm 6 từ của dòng dài đã có ở các dòng khác để coi là bản chép (chỗ nối hai đoạn trong bản dán liền không có ở bản chia đoạn: ~5 cụm mỗi chỗ nối, đoạn thật ~40 từ nên mất ~12%)
SOURCE_TAIL_MAX = 8  # sau dòng nguồn "Theo X" còn tối đa ngần này dòng thì xét cắt
WRAP_MIN_PREV = 30  # chỉ nối vào dòng trước dài từ ngần này ký tự (dòng ngắt cứng thường dài 60–80)
RELATED_BEFORE_INVITE = 6  # tối đa ngần này tiêu đề liên quan ngay trên câu mời gửi bài của vnexpress

# Dòng bỏ nguyên dòng (so cả dòng sau khi cắt khoảng trắng).
_DROP_LINE = re.compile(
    r"^(?:end hope"
    r"|\(vtc news\)\s*-"
    r"|video nổi bật|video liên quan nhất|xem bài khác trên vef\.vn.*"
    r"|<div id=\"_detail_topic\"[^>]*></div>"
    r"|liên hệ: 084 666 0123 hoặc podcast@vnexpress\.net\.?"
    r"|mời độc giả gửi bài, câu hỏi tại đây hoặc về \w+@vnexpress\.net\.?"
    r"|mời bạn tham gia bình luận gỡ rối cho các bài viết trong chuyên mục .{0,10}chuyện của tôi.*"
    r"|góc .{0,10}chuyện của tôi.{0,10} ghi lại .*"
    r"|\*?\s*mời bạn đọc vào chuyên mục .{1,80}(?:xem các tin, bài liên quan|để tiếp tục cập nhật).{0,200}"
    r"|>>+\s*\S.{0,1500}|>>+|(?:bài|tin) liên quan\s*:?\s*>>.{0,1500}|xem thêm tại\s*:?\s*\S{3,80}"  # dòng dẫn ">> <tiêu đề bài khác>", kể cả khi tiêu đề mở bằng chữ số (luật của bkai_news bỏ sót ca này)
    r"|mời độc giả đón đọc .{0,150}"  # zingnews: lời mời đọc tiếp cuối bài (Tủ sách)
    r"|đọc thêm[\"“'‘].*|xem (?:thêm|tiếp)(?: [^.\n]{0,100})? tại đây\.?|xem thêm các (?:tin|bài).{0,120}"
    r"|xem bài viết về .{3,100}(?:tại đây|ở đây)\.?"
    r"|tham khảo thêm.*"  # baochinhphu: tiêu đề các bài liên quan dính liền, luôn ở cuối bài (522 / 522 bài có)
    r"|\d{1,2}:\d{2} \d{1,2}/\d{1,2}/\d{4})$",
    re.IGNORECASE,
)
_WIDGET = re.compile(r"GMT\+0\d00 \(|newsrelation")  # widget script của baochinhphu: "bonewsrelation eonewsrelation Mon Mar 21 2022 18:32:44 GMT+0700 (Giờ Chuẩn Hovd) -- ..."
_RELATED_UPPER = re.compile(r"^TIN LIÊN QUAN(?:\s*:)?\S")  # baochinhphu: "TIN LIÊN QUAN‘Vinh quang Việt Nam’ 2022 khẳng định…" tiêu đề dính liền (chỉ dạng VIẾT HOA: "Tin liên quan đến vụ việc…" là câu thường)
_WORD_JUNK = re.compile(r"(?s)(?:<|&lt;)?(?:!--)?\[if [^\]\n]{1,40}\].{0,6000}?(?:<|&lt;)?!?\[endif\](?:--)?(?:>|&gt;)?")  # khối điều kiện kiểu IE / Word dán vào bài (vietnamnet): [if gte mso 9]>…<![endif]
_CSS_MARK = ("MsoNormal", "mso-style", "Style Definitions", "Font Definitions", "List Definitions", "HTML clipboard")  # có một trong các dấu này thì mới xét dòng CSS
_CSS_LINE = re.compile(r"^(?:/\*.*\*/|HTML clipboard|<!--|-->|</?style[^>]*>|@[\w-]+.*|\{.*|\}|[\w.\\:*#-]+\s*\{.*|[a-z]*\d?\.[A-Z][\w-]*(?:,\s*[\w.-]+)*|(?:mso-|font-|margin|panose|page|line-height|text-|color|width|height|border|padding|tab-|layout-|punctuation-)[\w-]*\s*:.*;?\}?)$")
_DONATION_TITLE = re.compile(r"^danh sách (?:bạn đọc )?(?:ủng hộ|quyên góp)", re.IGNORECASE)  # dantri: "Danh sách ủng hộ tuần 04 tháng 03 năm 2021": bảng tên người + số tiền dài 160–213 đoạn
_WS = re.compile(r"[ \t\xa0\u2007\u202f]+")  # như stage prepare (gộp [ \t]+ thành một dấu cách), thêm NBSP: raw có "Mời  bạn đọc" (hai dấu cách) và "Mời\xa0 bạn"
_QDND_INVITE = re.compile(r"\s*\*?\s*mời\s+bạn\s+đọc\s+vào\s+chuyên\s+mục(?P<cat>[\s\S]{0,80}?)\s*xem\s+các\s+tin,\s+bài\s+liên\s+quan\.?(?P<tail>[ \t]*\n[^\n.]{3,40}(?=\n|$))?", re.IGNORECASE)  # kể cả khi câu bị ngắt dòng, dính cuối dòng khác, hoặc tên chuyên mục nằm ở dòng sau
_WORD_LINE = re.compile(r"^(?:<|&lt;)/?(?:w|o):[A-Za-z]")
_SOURCE_LINE = re.compile(r"^\(?theo\s+[^\n.]{2,40}\)?$", re.IGNORECASE)  # chỉ "Theo X"; "Nguồn: X" hay đứng đầu bài (nguồn video / ảnh), cắt theo nó mất thân bài (qdnd, đo vòng 1)
_CHARITY_FOOTER = re.compile(r"^VietNamNet sẽ là cầu nối để bạn đọc", re.IGNORECASE)
_INVITE_VNX = re.compile(r"^mời độc giả gửi bài, câu hỏi tại đây hoặc về \w+@vnexpress\.net\.?$", re.IGNORECASE)
_SENT_END = re.compile(r"[.!?…:;”\"')\]»]$")  # dòng kết thúc câu: dòng sau là đoạn mới
_LIST_ITEM = re.compile(r"^[a-zà-ỹđ][.)]\s")  # "b. Giải thích vấn đề:", "a) …": mục liệt kê mở bằng chữ thường
_CAMEL = re.compile(r"^[a-zà-ỹđ]+[A-ZĐ]")  # tên riêng mở bằng chữ thường: iPhone, eBay, iOS
_ZING_TAIL = re.compile(r"^đọc được sách hay, hãy gửi review cho z", re.IGNORECASE)


def _qdnd_repl(m: re.Match) -> str:
    """Bỏ câu mời; nếu câu không có tên chuyên mục thì tên đó nằm ở dòng kế (đã bắt vào `tail`) nên bỏ luôn, còn không thì trả lại dòng kế."""
    if m.group("tail") and m.group("cat").strip():
        return m.group("tail")
    return ""


def _key(line: str) -> str:
    """Khoá so lặp: chỉ giữ chữ và số, chữ thường."""
    return " ".join(re.findall(r"\w+", line.lower()))


def _is_headline(line: str) -> bool:
    """Dòng giống tiêu đề bài khác: ngắn, không kết thúc bằng dấu chấm, không mở bằng gạch đầu dòng."""
    return bool(line) and len(line) <= RELATED_MAX_CHARS and not line.endswith((".", "…", ":")) and not line.startswith("-")


def _is_title_like(line: str) -> bool:
    """Giống tiêu đề bài khác: từ 5 từ, ngắn, không kết thúc bằng dấu câu."""
    return len(line.split()) >= 5 and len(line) <= RELATED_MAX_CHARS and not line.endswith((".", ":", "?", "!", "”", "…", ")"))


def join_wrapped_lines(lines: list[str]) -> list[str]:
    """
    Nối các dòng bị ngắt cứng giữa câu (bài cũ của vietnamnet, ~10% bài ngắt từ ba chỗ trở lên; các báo khác ≤ 2%).

    Nối dòng vào dòng trước khi: dòng trước dài từ WRAP_MIN_PREV ký tự và KHÔNG kết thúc bằng dấu câu, và dòng sau mở bằng CHỮ THƯỜNG. Tiêu đề, đoạn mới và chú thích ảnh
    đều mở bằng chữ hoa nên không bị dính. Loại trừ mục liệt kê mở bằng chữ thường ("b. …") và tên riêng kiểu `iPhone` / `eBay`. Dùng `str.islower()`, không dùng
    khoảng `[a-zà-ỹ]` vì khoảng đó khớp cả `Đ`, `Ạ`, `Ế`.

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống).
    """
    out: list[str] = []
    for x in lines:
        if (out and len(out[-1]) >= WRAP_MIN_PREV and not _SENT_END.search(out[-1]) and x[:1].islower()
                and not _LIST_ITEM.match(x) and not _CAMEL.match(x)):
            out[-1] = out[-1] + " " + x
        else:
            out.append(x)
    return out


def drop_repeated_lines(lines: list[str]) -> list[str]:
    """
    Bỏ dòng dài (từ DUP_LINE_MIN ký tự) trùng nguyên văn một dòng đứng trước trong cùng bài; giữ lần đầu. Không mất thông tin: dòng bỏ còn nguyên ở lần đầu.
    Gốc lỗi: bài ảnh du lịch của vnexpress chép lặp từng khối mô tả ảnh (15% số bài), vietnamnet 6%.

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống).
    """
    seen: set[str] = set()
    out = []
    for x in lines:
        if len(x) >= DUP_LINE_MIN:
            if x in seen:
                continue
            seen.add(x)
        out.append(x)
    return out


def _shingles(line: str) -> set[str]:
    """Tập cụm 6 từ liên tiếp (chỉ chữ và số, chữ thường) của một dòng."""
    w = re.findall(r"\w+", line.lower())
    return {" ".join(w[i:i + 6]) for i in range(len(w) - 5)}


def drop_flattened_copy(lines: list[str]) -> list[str]:
    """
    Bỏ dòng rất dài (từ FLAT_MIN ký tự) mà gần như toàn bộ chữ đã có ở các dòng khác (vtc: thân bài bị chép hai lần, một bản dán liền thành một dòng, câu dính nhau kiểu
    "(BHYT).Ngày 19/9", một bản chia đoạn đúng). Giữ bản chia đoạn.

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống).
    """
    keep = list(range(len(lines)))
    for i in sorted((i for i, x in enumerate(lines) if len(x) >= FLAT_MIN), key=lambda i: -len(lines[i])):
        mine = _shingles(lines[i])
        if not mine:
            continue
        rest: set[str] = set()
        for j in keep:
            if j != i:
                rest |= _shingles(lines[j])
        if len(mine & rest) / len(mine) >= FLAT_COVER:
            keep.remove(i)
    return [lines[i] for i in keep]


def _is_related_count_line(line: str) -> bool:
    """Dòng "tiêu đề bài liên quan + số bình luận" của vtc: "Thêm thông tin ... 0 Có được ... 0 Cảnh báo ... 0" (nhiều số 0 xen giữa các tiêu đề)."""
    words = line.split()
    zeros = sum(1 for w in words if w == "0")
    if line.startswith("Thêm thông tin ") and zeros >= 1:  # dấu hiệu riêng của vtc: cả khối là tiêu đề bài + số bình luận
        return True
    return len(words) >= 12 and len(line) <= 900 and zeros >= 3 and zeros / len(words) <= 0.2 and ". " not in line


def cut_after_source(lines: list[str]) -> list[str]:
    """
    Cắt phần đứng sau dòng nguồn "Theo X" khi dòng đó nằm ở nửa sau của bài, phần sau ngắn (tối đa SOURCE_TAIL_MAX dòng) và dòng đầu của nó giống tiêu đề bài khác
    (từ 5 từ, không kết thúc bằng dấu câu): đó là danh sách bài liên quan dán sau bài (vietnamnet, vnexpress). Thân bài thật kết thúc bằng dấu chấm nên không bị cắt.
    Cũng cắt từ lời kêu gọi ủng hộ của quỹ từ thiện VietNamNet tới hết bài (còn tối đa 30 dòng).

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống).
    """
    for i, x in enumerate(lines):
        if _CHARITY_FOOTER.match(x) and len(lines) - i <= 30:
            return lines[:i]
    for i in range(len(lines) - 2, 0, -1):
        if _SOURCE_LINE.match(lines[i]) and i >= len(lines) / 2 and 2 <= len(lines) - 1 - i <= SOURCE_TAIL_MAX and _is_title_like(lines[i + 1]):
            return lines[:i + 1]
    return lines


def drop_wrapped_lead(lines: list[str]) -> list[str]:
    """
    Bỏ sapô bị ngắt thành nhiều dòng ngắn khi đoạn đầu thân bài lặp lại nguyên sapô đó (vietnamnet, bài cũ).

    Dòng 0 là tiêu đề. Thử gộp k dòng liền sau (k từ 2 tới LEAD_MAX_FRAGMENTS): nếu chữ gộp lại (chỉ tính chữ và số) đủ dài và là phần đầu của dòng đứng ngay sau k dòng đó
    thì bỏ k dòng. Không tìm thấy thì giữ nguyên.

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống).
    """
    for k in range(2, LEAD_MAX_FRAGMENTS + 1):
        if len(lines) <= 1 + k:
            break
        frags = lines[1:1 + k]
        if any(len(x) > 80 for x in frags):
            break
        joined = _key(" ".join(frags))
        if len(joined) >= LEAD_MIN_KEY and _key(lines[1 + k]).startswith(joined):
            return lines[:1] + lines[1 + k:]
    return lines


def drop_related_before_play(lines: list[str]) -> list[str]:
    """
    Bỏ tiêu đề các bài liên quan đứng ngay trên dòng "Play" (vietnamnet): tiêu đề bài + sapô (dòng 0, 1) giữ nguyên, chỉ bỏ các dòng giống tiêu đề liền kề phía trên "Play"
    từ dòng thứ 3 trở đi, tối đa RELATED_MAX dòng.

    Args:
        lines: Các dòng của bài (đã bỏ dòng trống), còn dòng "Play".
    """
    try:
        at = next(i for i, x in enumerate(lines[:PLAY_MAX_LINE]) if x == "Play")
    except StopIteration:
        return lines
    start = at
    while start - 1 >= 3 and at - start < RELATED_MAX and _is_headline(lines[start - 1]):
        start -= 1
    return lines[:start] + lines[at:]


def clean_tmnam20(text: str) -> str:
    """
    Bỏ rác của 8 báo khỏi một bài tin rồi áp luật chung của tin báo (clean_news); không đổi gì thì trả về đúng chuỗi cũ.

    Args:
        text: Cột `text` gốc (tiêu đề, sapô, thân bài, ngăn bằng "\\n").
    """
    if not text:
        return text
    text = unicodedata.normalize("NFC", text)  # raw của tmnam20 KHÔNG phải NFC (98–99,9% bài, đo 2026-12-12): không chuẩn hoá thì mọi luật có chữ có dấu không khớp
    text = _WS.sub(" ", text)
    qdnd_invite = re.search(r"(?i)mời bạn đọc vào chuyên mục", text) is not None
    if qdnd_invite:
        text = _QDND_INVITE.sub(_qdnd_repl, text)
    word_junk = "[if " in text and "[endif" in text
    if word_junk:
        text = _WORD_JUNK.sub("", text)
    css_doc = any(m in text for m in _CSS_MARK)
    lines = [x.strip() for x in text.split("\n")]
    out: list[str] = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "Hope" and i + 1 < len(lines) and lines[i + 1].strip().lower() == "end hope":  # widget vnexpress: cả cặp
            continue
        if stripped and _INVITE_VNX.match(stripped):  # câu mời gửi bài + các tiêu đề bài liên quan ngay trên nó
            n = 0
            while out and out[-1].strip() and _is_title_like(out[-1].strip()) and n < RELATED_BEFORE_INVITE:
                out.pop()
                n += 1
            continue
        if stripped and (_DROP_LINE.match(stripped) or _WIDGET.search(stripped) or _is_related_count_line(stripped)
                         or _RELATED_UPPER.match(stripped) or _WORD_LINE.match(stripped) or (css_doc and _CSS_LINE.match(stripped))):
            continue
        out.append(line)
    body = [x for x in out if x.strip()]
    if body and _DONATION_TITLE.match(body[0]):  # bảng danh sách ủng hộ: giữ tiêu đề + câu giới thiệu tổng số tiền, bỏ bảng
        body = body[:2]
    tail = next((i for i, x in enumerate(body) if _ZING_TAIL.match(x.strip())), None)
    if tail is not None and len(body) - tail <= ZING_TAIL_MAX_LINES:
        body = body[:tail]
    body = join_wrapped_lines(body)
    pod = next((i for i in range(len(body) - 1) if body[i] == "Podcast Team" and body[i + 1] == "Podcast TLDR"), None)
    if pod is not None:  # widget danh sách podcast của zingnews: các trang chung một khối, chỉ có tiêu đề + 1 câu riêng
        body = body[:pod]
    body = drop_repeated_lines(body)
    body = drop_flattened_copy(body)
    body = cut_after_source(body)
    body = drop_related_before_play(body)
    body = [x for x in body if x.strip() != "Play"]  # widget video của vietnamnet, còn sót ở chỗ khác ngoài đầu bài
    body = drop_wrapped_lead(body)
    if not word_junk and not qdnd_invite and len(body) == sum(1 for x in lines if x.strip()) and not any(x != y for x, y in zip(body, [x for x in lines if x.strip()])):  # không luật riêng nào khớp: chỉ luật chung, giữ nguyên cả dòng trống
        return clean_news(text)
    return clean_news("\n".join(body))
