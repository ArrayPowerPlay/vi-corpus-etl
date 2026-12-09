"""
Làm sạch một cuốn stbook từ kết quả OCR theo trang (thay cho vi_corpus.common.pdf_text.clean_pages).

Vì sao cần bộ riêng: đầu ra của chuỗi OCR VLM giữ ranh giới đoạn bằng dòng trống, còn clean_pages bỏ hết dòng trống nên tiêu đề,
đoạn văn, thơ bị dán thành một khối; chú thích cuối trang chen vào giữa câu vắt trang; câu "nói về chính ảnh" của VLM, trang bản
quyền, mục lục, quảng cáo sách lọt vào corpus (soát tay mẫu stbook_it0).

Các bước:
1. Từng trang: bỏ lời bình tiếng Anh của VLM (strip_page_noise).
2. Bỏ cả trang không phải nội dung (page_kind): bìa / trang tên sách, trang bản quyền, mục lục, quảng cáo sách.
   Mục cuối sách (SB-14): bỏ thư mục (back_sections, drop_ref_list); giữ "Chú thích" và "Chỉ dẫn tên người", cắt số trang tra cứu.
3. Bỏ số trang, tiêu đề chạy, logo "ST" ở mép trang (strip_edges): số in khớp độ lệch trang in - trang PDF của cuốn, hoặc dòng
   lặp ở nhiều trang.
4. Tách và BỎ chú thích cuối trang (SB-10): trang có gạch chú thích trên ảnh (vi_corpus.stbook.layout) thì cắt theo lượng chữ dưới
   gạch (split_by_rule); trang không thấy gạch thì chỉ bỏ khi chắc chắn (split_footnotes, luật chữ). Số đánh dấu chú thích trong
   thân bài cũng bị xoá (strip_note_refs).
5. Dòng -> đoạn (block_to_paragraph), nối đoạn vắt qua hai trang (assemble).

Chỉ sửa chữ trong câu để xoá số đánh dấu chú thích, số trang tra cứu, số thứ tự chú thích; còn lại chỉ bỏ dòng / trang và đổi chỗ ngắt dòng. Đổi quy tắc ở đây thì nâng CLEAN_VERSION để ingest chạy lại.
"""

import re
from collections import Counter
from difflib import SequenceMatcher

from vi_corpus.common.ocr_noise import strip_vlm_noise

CLEAN_VERSION = "18"  # 18 = cắt số trang cả ở mục chỉ dẫn ngắn, bỏ mục "xem ..."; 17 = bỏ thư mục cuối sách / cuối bài; cắt số trang tra cứu và số thứ tự ở "Chú thích", "Chỉ dẫn tên người" (SB-14); 16 = số mũ sau tên phiên âm kết thúc bằng một chữ cái, trích dẫn lạc thiếu dấu chấm; 15 = bỏ qua viền bảng (chữ dưới gạch ở quá xa; dấu chú lỏng không dùng với gạch dài); 14 = số mũ sau năm / sau số, "187 ST" giữa câu; 13 = dấu chú "44a)", "1 Khoảng", "I." dưới gạch; 12 = xoá số đánh dấu viết thành chữ số thường, chú thích trích dẫn lạc giữa trang, lùi điểm cắt; 11 = BỎ chú thích cuối trang theo gạch trên ảnh (SB-10, ST-01..ST-05), xoá số đánh dấu, chữ "ST" lạc; 2 = bỏ trang bảng tra cứu, giữ ngắt dòng của bảng; 3 = tiêu đề chạy bị cắt "...", lời bình VLM tiếng Việt; 4 = ảnh markdown, thẻ HTML, dãy chấm, trang lặp từ, chồng tiêu đề lặp; 5 = trang đặc dãy số trang; 6 = bỏ trang rác của OCR dự phòng (O-30); 7 = trang chụp bản thảo, chồng tiêu đề viết hoa; 8 = tiêu đề không bị coi là dòng dở câu trên chú thích; 9 = chỉ mục thư từ, mục lục không tiêu đề; 10 = trang bản quyền tiếng Anh

# ---------------------------------------------------------------- 1. lời bình của VLM
# VLM bịa lời giải thích tiếng Việt cho trang chụp bản viết tay: bỏ cả trang.
_META_PAGE = re.compile(r"Điều này không thể thực hiện được vì hình ảnh|Văn bản trên trang này được viết bằng chữ viết tay|"
                        r"Dưới đây là bản chụp lại chính xác nội dung")
# Trang chụp bản thảo viết tay (tiếng Nga / Đức, chữ tay): VLM hay BỊA ra văn xuôi tiếng Việt trôi chảy mà bộ chấm chất lượng không
# bắt được. Trang ít chữ mang chú thích bản chụp thì bỏ cả trang (mất mỗi dòng chú thích ảnh).
_FACSIMILE = re.compile(r"Ảnh thu nhỏ|^\s*Trang\b[^\n]{0,60}?(?:bản thảo|bản viết tay|bức thư)", re.IGNORECASE | re.MULTILINE)
FACSIMILE_MAX_WORDS = 150
_IMAGE_DESC = re.compile(r"^\s*\[(?:image|figure|picture|photo|logo|signature|stamp)\b[^\]\n]*\]\s*$", re.IGNORECASE)
# Dòng mở đầu một đoạn lời bình / suy luận tiếng Anh của VLM: bỏ từ dòng đó tới hết trang.
_META_TAIL = re.compile(r"^(?:note:.*(?:transcri|table structure|the image)|actually, re-reading|the image provided is|final decision: include|"
                        r"therefore, the transcription)", re.IGNORECASE)
_META_LINE = re.compile(r"^\W*there is no text (?:to transcribe|on the page|on this page|on the page image|on this page image|in the image)\W*$", re.IGNORECASE)


# VLM kẹt vòng lặp ("thị thị thị ..."): cả trang không dùng được.
_WORD_LOOP = re.compile(r"(?<!\S)([^\W\d_]{2,})(?:\s+\1){11,}(?!\S)")
_MD_IMAGE = re.compile(r"!\[([^\]]*)\](?:\([^)\n]*\))?")  # URL là do VLM bịa, chỉ giữ chú thích ảnh
_TAGS = re.compile(r"</?(?:sup|sub|br|u|b|i|center)\s*/?>", re.IGNORECASE)
_DOT_FILL = re.compile(r"(?:\.[ \t]?){6,}|…{3,}")  # dãy chấm dẫn của bảng / biểu mẫu


# Logo "ST" của Nhà xuất bản Sự thật đè lên dòng chữ, VLM đọc thành chữ "ST" lạc (ST-05): đứng riêng một dòng, cuối dòng sau chữ
# thường / dấu câu, hoặc giữa hai chữ thường. "ST" giữa chữ in hoa (viết tắt thật) giữ nguyên. Chữ bị logo che không đoán lại.
_STRAY_ST = re.compile(r"(?m)^[ \t]*ST[ \t]*$|(?<=[a-zà-ỹđ])[ \t]+\d{1,4}[ \t]+ST(?=[ \t]*$|[ \t]+[a-zà-ỹđ])|(?<=[.,;:!?…”\"’)])[ \t]+\d{1,4}[ \t]+ST[ \t]*$|(?<=[a-zà-ỹđ.,;:!?…”\"’)\]])[ \t]+ST(?=[ \t]*$|[ \t]+[a-zà-ỹđ])")


def strip_stray_logo(text: str) -> str:
    """Bỏ chữ "ST" lạc do logo đè lên dòng chữ (_STRAY_ST)."""
    return _STRAY_ST.sub("", text)


def strip_page_noise(text: str) -> str:
    """Bỏ câu / đoạn VLM tự nói về ảnh (tiếng Anh, mô tả ảnh trong ngoặc vuông; tiếng Việt thì bỏ cả trang) khỏi một trang."""
    if _META_PAGE.search(text) or _WORD_LOOP.search(text) or (_FACSIMILE.search(text) and len(text.split()) < FACSIMILE_MAX_WORDS):
        return ""
    lines = _TAGS.sub("", _MD_IMAGE.sub(r"\1", text)).split("\n")
    for k, line in enumerate(lines):
        if _META_TAIL.match(line.strip()):
            lines = lines[:k]
            break
    lines = [ln for ln in lines if not _META_LINE.match(ln) and not _IMAGE_DESC.match(ln)]
    return strip_stray_logo(strip_vlm_noise("\n".join(lines))[0])


# ---------------------------------------------------------------- 2. loại trang
_IMPRINT = ("chịu trách nhiệm xuất bản", "chịu trách nhiệm nội dung", "chịu trách nhiệm tổ chức", "biên tập nội dung", "trình bày bìa",
            "chế bản vi tính", "sửa bản in", "đọc sách mẫu", "số đăng ký", "quyết định xuất bản", "isbn", "nộp lưu chiểu", "in xong",
            "biên tập kỹ", "trình bày kỹ", "cuốn, khổ", "xưởng in", "giấy phép xuất bản",
            "publishing decision", "publication registration", "proof-reader", "legal deposit")
_ADS = re.compile(r"tìm đọc|mời (?:các )?bạn (?:tìm )?đọc|đón đọc", re.IGNORECASE)
_TOC_HEAD = re.compile(r"^(?:\d+\s*)?(?:mục lục|contents|table of contents|índice|table des matières)(?:\s*\d+)?$", re.IGNORECASE)
_LEADER = re.compile(r"(?:\.\s?){5,}|…{2,}")
_TRAILING_NUM = re.compile(r"(?:^|\s)(?:\d{1,4}|[ivxl]{1,6})$", re.IGNORECASE)
COVER_PAGES = 8  # trang đầu / cuối coi là bìa, trang tên sách, trang trắng nếu ít chữ
COVER_MAX_WORDS = 60
TOC_ZONE = 25  # trang đầu / cuối mà dãy chấm dẫn được coi là mục lục (giữa sách là bảng số liệu)


def _lines(page: str) -> list[str]:
    """Các dòng không trống (đã strip) của một trang."""
    return [ln.strip() for ln in page.split("\n") if ln.strip()]


def _toc_like(lines: list[str]) -> bool:
    """Trang giống mục lục: nhiều dòng kết thúc bằng số trang hoặc có dãy chấm dẫn."""
    hits = sum(bool(_LEADER.search(ln) or _TRAILING_NUM.search(ln)) for ln in lines)
    return hits >= 4 and hits >= 0.3 * len(lines)


INDEX_ENTRY_MAX = 100
_INDEX_ENTRY = re.compile(r"(?:[.\])]\s?[-–—]|[-–—]\s)\s*(?:[IVX]+, )?\d{1,4}(?:\s*[-–]\s*\d{1,4})?(?:\s*[,;]\s*(?:[IVX]+, )?\d{1,4}(?:\s*[-–]\s*\d{1,4})?)*\s*[.;]?$")


# Dãy từ 3 số trang trở lên ("23, 61, 73-75; 113"); đòi khoảng trắng sau dấu phẩy để số thập phân của bảng không khớp.
_REF_RUN = re.compile(r"(?:\b\d{1,4}(?:\s?[-–]\s?\d{1,4})?[,;]\s+){2,}\d{1,4}(?:\s?[-–]\s?\d{1,4})?")
REF_RUN_SHARE = 0.15  # trang có từ mức này ký tự là dãy số trang coi là bảng chỉ dẫn


# Mục chỉ dẫn thư từ / tác phẩm kết thúc bằng "– tập, trang." ("– 52, 355-356."); nội dung thường hầu như không có.
_VOL_PAGE = re.compile(r"[-–—]\s*\d{1,2}, \d{1,4}(?:\s?-\s?\d{1,4})?(?:, \d{1,4}(?:\s?-\s?\d{1,4})?)*\.")
VOL_PAGE_MIN = 10
_TITLE_PAGE = re.compile(r"(?<=\D)\s(\d{1,4})$")


def _numbered_titles(lines: list[str], total: int) -> bool:
    """
    Mục lục không có tiêu đề "Mục lục": nhiều dòng kết thúc bằng số trang TĂNG DẦN, trải >= 15 trang và không vượt quá độ dài cuốn
    (nên dòng biên niên kết thúc bằng ngày, tháng, năm không khớp).
    """
    nums = [int(m.group(1)) for ln in lines if (m := _TITLE_PAGE.search(ln))]
    if len(nums) < 5 or len(nums) < 0.2 * len(lines) or max(nums) > total + 40 or nums[-1] - nums[0] < 15:
        return False
    return sum(b > a for a, b in zip(nums, nums[1:])) >= 0.9 * (len(nums) - 1)


def _index_like(page: str) -> bool:
    """
    Trang bảng tra cứu (tên tác phẩm, chủ đề, địa danh): phần lớn mục NGẮN kết thúc bằng dãy số trang ("Ban-dắc. Kẻ mưu lợi. - 385.").
    Bảng chỉ dẫn tên người có tiểu sử dài không tính (đó là nội dung).
    """
    if any(ln.casefold().strip("0123456789 ").startswith("chú thích") for ln in _lines(page)[:3]):
        return False
    if len(_VOL_PAGE.findall(page)) >= VOL_PAGE_MIN:
        return True
    if len(_lines(page)) >= 8 and sum(len(m.group()) for m in _REF_RUN.finditer(page)) >= REF_RUN_SHARE * len(page):
        return True
    # Mỗi mục là một khối, hoặc (OCR không để dòng trống giữa các mục) mỗi mục là một dòng: xét cả hai cách.
    for entries, need, share in (([" ".join(b) for b in _blocks(page)], 5, 0.6), (_lines(page), 8, 0.55)):
        short = sum(1 for e in entries if len(e) < INDEX_ENTRY_MAX and _INDEX_ENTRY.search(e))
        if short >= need and short >= share * len(entries):
            return True
    return False


def page_kinds(pages: list[str]) -> list[str]:
    """
    Loại của từng trang: "body" (giữ) hoặc lý do bỏ cả trang: "empty", "cover", "imprint", "ads", "toc", "index".
    Trang mục lục nhận theo tiêu đề "Mục lục" / dãy chấm dẫn, các trang mục lục tiếp theo nhận theo hình dạng.
    """
    kinds: list[str] = []
    n = len(pages)
    in_toc = False
    for i, page in enumerate(pages):
        lines = _lines(page)
        words = sum(len(ln.split()) for ln in lines)
        low = page.lower()
        kind = "body"
        has_toc_head = any(_TOC_HEAD.match(ln) for ln in lines[:4])
        leaders = sum(bool(_LEADER.search(ln)) for ln in lines)
        if not words:
            kind = "empty"
        elif (i < COVER_PAGES or i >= n - 2) and words < COVER_MAX_WORDS:
            kind = "cover"
        elif sum(m in low for m in _IMPRINT) >= 2 and words < 400:
            kind = "imprint"
        elif words < 450 and (_ADS.search(page) or ("nhà xuất bản" in low and "giá:" in low)) and (i >= n - 6 or i < COVER_PAGES):
            kind = "ads"
        elif (has_toc_head and _toc_like(lines)) or (leaders >= 5 and leaders >= 0.4 * len(lines) and (i < TOC_ZONE or i >= n - TOC_ZONE)) or (
                in_toc and _toc_like(lines)) or ((i < 2 * TOC_ZONE or i >= n - 2 * TOC_ZONE) and _numbered_titles(lines, n)):
            kind = "toc"
        elif _index_like(page):
            kind = "index"
        in_toc = kind == "toc" or (in_toc and kind == "empty")
        kinds.append(kind)
    return kinds


# ---------------------------------------------------------------- 2b. mục cuối sách (SB-14)
# Thư mục ("Tài liệu tham khảo", "Bản chỉ dẫn các sách báo ...") là danh sách tên sách: BỎ. "Chú thích" cuối sách và "Bản chỉ dẫn tên
# người" là văn xuôi có kiến thức: GIỮ, chỉ cắt số trang tra cứu và số thứ tự đầu chú thích. Mục nhận theo tiêu đề ở đầu trang (sách in
# lặp tiêu đề này trên từng trang), hoặc dòng "Tài liệu tham khảo" giữa trang (cuối mỗi bài của kỷ yếu).
_REFS_TITLE = (r"(?:[ivx]+\s?[.\-]\s?)?(?:danh mục (?:các )?)?tài liệu (?:tham khảo|trích dẫn)(?: chính| và trích dẫn)?|references|bibliography|"
               r"thư mục(?: tài liệu.*)?|bản chỉ dẫn (?:tên )?(?:các |những )?(?:sách|tác phẩm|tài liệu).*")
_SECTION_TITLES = (("refs", re.compile(_REFS_TITLE)), ("names", re.compile(r"bản chỉ dẫn (?:tên người|các nhân vật|(?:tên )?(?:các )?xuất bản).*")),
                   ("notes", re.compile(r"chú thích(?: của ban biên tập.*| và.*|\. phần .*)?")))
_TITLE_TRIM = re.compile(r"^[#*\s]*(?:\d{1,4}[\s|]+)?|(?:[\s|]+\d{1,4})?[\s*:|#.,¹²³⁴\d]*$")
_REF_HEAD_LINE = re.compile(rf"^[#*\s]*(?:{_REFS_TITLE})\s*[:*]?$", re.IGNORECASE)
_REF_START = re.compile(r"^(?:\[\d{1,3}\]|\d{1,3}\s?[.)\]](?!\d)|[-–—•*]\s)")
_REF_MARK = re.compile(r"Nxb|NXB|Nhà xuất bản|[Tt]ạp chí|\bBáo |https?://|www\.|Press\b|Journal|Éditions|Verlag|стр\.|Спб|Luận (?:án|văn)|Toàn tập|"
                       r"\bpp?\. ?\d|\btr\. ?\d|\b(?:Hà Nội|London|Paris|New York|Berlin)\b")
_REF_END = re.compile(r"\b(?:1[6-9]|20)\d\d\b[^.]{0,40}\.?$|[-–—]\s?\d{1,4}(?:\s?[-–,;]\s?\d{1,4})*\.?$")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")
REF_ENTRY_MAX = 600
REF_PAGE_SHARE = 0.5  # trang mang tiêu đề thư mục mà từ mức này ký tự là mục thư mục thì bỏ cả trang


def section_of(page: str) -> str | None:
    """Mục cuối sách mà tiêu đề đầu trang cho biết: "refs" (thư mục), "names" (chỉ dẫn tên người), "notes" (chú thích), None."""
    lines = [ln for ln in _lines(page)[:7] if not _PAGE_NUM.match(ln)]
    if not lines or len(lines[0]) > 110:
        return None
    title = _TITLE_TRIM.sub("", lines[0]).casefold()
    if title == "bản chỉ dẫn":  # tiêu đề trang đầu của mục xuống nhiều dòng
        title = " ".join([title] + [ln.casefold() for ln in lines[1:4]])
    return next((name for name, pattern in _SECTION_TITLES if pattern.fullmatch(title)), None)


def is_ref_entry(text: str) -> bool:
    """Đoạn có dáng một mục thư mục: ngắn và mang nhà xuất bản / tạp chí / địa chỉ web / năm / số trang, hoặc mở đầu bằng số mục."""
    if len(_CYRILLIC.findall(text)) >= 0.15 * len(text):
        return True
    if len(text) <= REF_ENTRY_MAX and (_REF_MARK.search(text) or _REF_END.search(text)):
        return True
    return bool(_REF_START.match(text)) and (len(text) <= 400 or bool(_REF_END.search(text)))


def _ref_lines(block: list[str]) -> bool:
    """Khối nhiều mục không có dòng trống ngăn cách: phần lớn ký tự nằm ở các dòng là mục thư mục."""
    return sum(len(ln) for ln in block if is_ref_entry(ln)) >= 0.6 * sum(map(len, block))


def ref_share(page: str) -> float:
    """Phần ký tự của trang nằm trong các mục thư mục (không tính số trang, tiêu đề ngắn viết hoa)."""
    entries = [(" ".join(b), b) for b in _blocks(page)]
    entries = [(e, b) for e, b in entries if not _PAGE_NUM.match(e) and not (len(e) < 120 and (_is_caps(e) or _REF_HEAD_LINE.match(e)))]
    total = sum(len(e) for e, _ in entries)
    # Mục bị ngắt dòng cứng: khối có số trang tra cứu cuối dòng đủ dày cũng là thư mục.
    hits = sum(len(e) for e, b in entries
               if is_ref_entry(e) or _ref_lines(b) or len(_TAIL_REFS.findall("\n".join(b))) * REF_ENTRY_MAX >= len(e))
    return hits / total if total else 0.0


def back_sections(pages: list[str]) -> list[str | None]:
    """
    Mục cuối sách của từng trang. Trang không mang tiêu đề (sách in tiêu đề cách trang) vẫn thuộc mục đang mở nếu còn đúng dáng: thư mục
    thì phần lớn là mục thư mục, chú thích / tên người thì có đoạn kết thúc bằng số trang tra cứu.
    """
    out: list[str | None] = []
    current = None
    for page in pages:
        found = section_of(page)
        if found:
            current = found
        elif current and page.strip():
            if current == "refs":
                keeps = ref_share(page) >= 0.7
            else:
                keeps = any(_TAIL_REFS.search(" ".join(b)) for b in _blocks(page))
            current = current if keeps else None
        out.append(current if page.strip() else None)
    return out


def drop_ref_list(blocks: list[list[str]], active: bool = False) -> tuple[list[list[str]], int, bool]:
    """
    Bỏ danh mục tài liệu nằm giữa trang (cuối bài): dòng tiêu đề "Tài liệu tham khảo" và các mục ngay sau nó, tới đoạn đầu tiên không còn
    dáng mục thư mục. `active` = danh mục của trang trước chưa hết.

    Returns:
        (các khối còn lại, số ký tự bị bỏ, danh mục còn tiếp sang trang sau không).
    """
    out, removed = [], 0
    for block in blocks:
        head = next((k for k, ln in enumerate(block) if len(ln) < 90 and _REF_HEAD_LINE.match(ln) and (ln.isupper() or k == 0)), None)
        if head is not None:
            if head:
                out.append(block[:head])
            removed += _chars(block[head:head + 1])
            block, active = block[head + 1:], True
            if not block:
                continue
        text = " ".join(block)
        # Tiểu mục của danh mục ("I. Tiếng Việt") đi theo danh mục.
        subheading = len(text) < 60 and bool(re.search(r"(?i)tiếng|tài liệu|website|english", text))
        title = _is_caps(text) and not _REF_START.match(text)  # tiêu đề bài sau, kể cả khi kết thúc bằng năm
        if active and (subheading or not title and (is_ref_entry(text) or _ref_lines(block))):
            removed += _chars(block)
            continue
        active = False
        out.append(block)
    return out, removed, active


# Số trang tra cứu cuối mục ("... nhà báo Mỹ. -634, 755.") và số thứ tự đầu chú thích ("507 Mác có ý nói ...").
_TAIL_REFS = re.compile(r"(?m)(?<=[.…!?”\"’)\]])[ \t]*[-–—][ \t]?(?:[IVX]+, )?\d{1,4}(?:\s?[-–]\s?\d{1,4})?"
                        r"(?:\s?[,;]\s?(?:[IVX]+, )?\d{1,4}(?:\s?[-–]\s?\d{1,4})?)*\*?\.?[ \t]*$")
_REFS_ONLY = re.compile(r"^[-–—]\s?\d{1,4}(?:\s?[-–,;]\s?\d{1,4})*\.?$")
_NOTE_ORDINAL = re.compile(r"(?m)^(?:\*[ \t]?)?(?!(?:1[5-9]|20)\d\d\b)\d{1,4}[ \t]+(?=([^\W\d_]|[\"“«\[]))")
# Mục chỉ trỏ sang tên khác ("Ru-xan-ca - xem Li-a-đốp. - 7."): không có kiến thức, bỏ cả mục.
_SEE_ALSO = re.compile(r"(?m)^[^\n]{1,120}?\s[-–—]\s*xem\s[^\n]{1,120}$")


def strip_back_matter(paragraph: str, section: str) -> str:
    """Cắt số trang tra cứu cuối mục, bỏ mục "xem ..." và (mục chú thích) số thứ tự đầu chú thích; đoạn chỉ gồm số trang trả về rỗng."""
    if _REFS_ONLY.match(paragraph):
        return ""
    paragraph = _TAIL_REFS.sub("", paragraph)
    if section == "names":  # mỗi dòng là một mục; chú thích có câu "- xem ..." giữa đoạn nên không áp dụng
        paragraph = re.sub(r"\n{2,}", "\n", _SEE_ALSO.sub("", paragraph)).strip()
    if section == "notes":
        paragraph = _NOTE_ORDINAL.sub(lambda m: "" if m.group(1).isupper() or not m.group(1).isalpha() else m.group(), paragraph)
    return paragraph


# ---------------------------------------------------------------- 3. mép trang
_PAGE_NUM = re.compile(r"^(?:ST\s+)?[\s\-–—•·|►◄*\[\]()]*(\d{1,4})[\s\-–—•·|►◄*\[\]()]*(?:ST)?$")
_LEAD_NUM = re.compile(r"^(\d{1,4})[\s|\-–]+(?=\S)")
_TAIL_NUM = re.compile(r"(?<=\S)[\s|\-–]+(\d{1,4})$")
_LOGO = re.compile(r"^(?:ST|NB|ST\s*NHÀ XUẤT BẢN.*|NHÀ XUẤT BẢN CHÍNH TRỊ QUỐC GIA(?:\s*[-–—]?\s*SỰ THẬT)?)$")
_ELLIPSIS = ("...", "…")
_CHAPTER = re.compile(r"^(?:Chương|Phần)\s+(?:\d{1,2}|[IVXL]{1,6}\b|thứ\s)")
# Tiêu đề chạy bị cắt ngắn, số trang đứng một đầu: "148 VỮNG TIN VÀO ... ĐẢNG...", "23. Xác lập chế độ ... vĩ đại... 653".
_CUT_HEADER = re.compile(r"^\d{1,4}[\s|\-–]+.{8,}(?:\.\.\.|…)$|^.{8,}(?:\.\.\.|…)[\s|\-–]*\d{1,4}$")
EDGE_LINES = 3  # số dòng không trống ở đầu / cuối trang được xét là mép
HEADER_MIN_PAGES = 4


def _edge_indexes(lines: list[str]) -> list[int]:
    """Chỉ số (trong danh sách dòng của trang) của các dòng không trống ở mép trên và mép dưới."""
    filled = [i for i, ln in enumerate(lines) if ln.strip()]
    return sorted(set(filled[:EDGE_LINES]) | set(filled[-EDGE_LINES:]))


def page_offsets(pages: list[str]) -> set[int]:
    """
    Các độ lệch "số trang in - chỉ số trang PDF" của cuốn, lấy từ số đứng ở mép trang. Chỉ nhận độ lệch được ít nhất 5% số trang
    (và >= 4 trang) ủng hộ, nên sách không đánh số trang trả về tập rỗng.
    """
    seen: Counter = Counter()
    for i, page in enumerate(pages):
        lines = page.split("\n")
        found = set()
        for j in _edge_indexes(lines):
            line = lines[j].strip()
            for pattern in (_PAGE_NUM, _LEAD_NUM, _TAIL_NUM):
                m = pattern.search(line)
                if m:
                    found.add(int(m.group(1)) - i)
        seen.update(found)
    need = max(4, int(0.05 * len(pages)))
    return {off for off, c in seen.items() if c >= need}


def _header_key(line: str) -> str:
    """Khoá so tiêu đề chạy: chỉ giữ chữ cái, không phân biệt hoa thường (bỏ số trang, dấu câu, khoảng trắng do OCR)."""
    return "".join(c for c in line.casefold() if c.isalpha())


def _header_candidates(lines: list[str]) -> list[int]:
    """
    Chỉ số các dòng có dáng tiêu đề chạy: nằm trong 2 dòng không trống đầu trang, ngắn, không phải dấu chú / mục danh sách, không kết
    thúc bằng dấu câu (trừ "..." của tiêu đề bị cắt, ":" của "Chương 2:"); và viết hoa toàn bộ, hoặc mở đầu "Chương" / "Phần", hoặc
    (chữ thường) không chứa chữ số và đứng đầu trang / ngay sau số trang.
    Nhờ vậy dòng nội dung lặp nhiều lần ("Tháng 9, ngày 5", "Thưa các đồng chí,", "Báo Nhân dân, số 12,") không bị coi là tiêu đề.
    """
    out = []
    filled = [i for i, ln in enumerate(lines) if ln.strip()]
    for rank, j in enumerate(filled[:2]):
        line = lines[j].strip()
        chapter = bool(_CHAPTER.match(line))
        if len(line) > 120 or _FOOT_MARK.match(line) and not _LEAD_NUM.match(line) or line.startswith(("-", "–", "•", "+")):
            continue
        if line.endswith((".", ",", ";", ":", "!", "?")) and not line.endswith(_ELLIPSIS) and not (chapter and line.endswith(":")):
            continue
        core = _TAIL_NUM.sub("", _LEAD_NUM.sub("", line))  # số trang in cùng dòng không tính
        after_number = rank == 0 or bool(_PAGE_NUM.match(lines[filled[0]].strip()))
        if _is_caps(core) or chapter or (after_number and not any(c.isdigit() for c in core)):
            out.append(j)
    return out


def running_headers(pages: list[str]) -> set[str]:
    """Khoá của các dòng có dáng tiêu đề (_header_candidates) lặp ở >= HEADER_MIN_PAGES trang."""
    seen: Counter = Counter()
    for page in pages:
        lines = page.split("\n")
        seen.update({k for j in _header_candidates(lines) if len(k := _header_key(lines[j])) >= 4})
    return {k for k, c in seen.items() if c >= HEADER_MIN_PAGES}


def _is_lone_header(lines: list[str], j: int, expected: set[int]) -> bool:
    """Dòng đầu tiên của trang, đứng riêng (sau nó là dòng trống), mang đúng số trang ở một đầu: tiêu đề chạy mọi kiểu chữ."""
    line = lines[j].strip()
    if any(ln.strip() for ln in lines[:j]) or j + 1 >= len(lines) or lines[j + 1].strip() or len(line) > 120:
        return False
    if line.endswith((".", ";", ":", ",", "!", "?")) and not line.endswith(_ELLIPSIS):
        return False
    return any(m and int(m.group(1)) in expected for m in (_LEAD_NUM.search(line), _TAIL_NUM.search(line)))


STACK_LINES = 6  # số dòng đầu trang được xét khi tìm chồng tiêu đề / logo lặp
STACK_MIN_PAGES = 8


def _stack_key(line: str) -> str:
    """Khoá so dòng trong chồng tiêu đề: bỏ khoảng trắng, không phân biệt hoa thường, GIỮ chữ số ("10 - 9", "1945 - 2025")."""
    return "".join(line.casefold().split())


def stacked_headers(pages: list[str]) -> set[str]:
    """Khoá của các dòng nằm ở đầu >= 10% số trang (và >= STACK_MIN_PAGES): logo kỷ niệm, tên sách nhiều dòng trên mọi trang."""
    seen: Counter = Counter()
    for page in pages:
        seen.update({_stack_key(ln) for ln in _lines(page)[:STACK_LINES]
                     if ln.endswith(_ELLIPSIS) or _CHAPTER.match(ln) or not ln.endswith((".", ",", ";", ":", "!", "?"))})
    need = max(STACK_MIN_PAGES, int(0.1 * len(pages)))
    return {k for k, c in seen.items() if c >= need and any(ch.isalnum() for ch in k)}


def strip_stack(page: str, stack: set[str]) -> tuple[str, int]:
    """
    Bỏ chồng tiêu đề lặp tính liền từ dòng đầu trang (dòng thuộc `stack`, số trang đứng xen, hoặc dòng gần giống do OCR đọc lệch).
    Gặp dòng khác là dừng, nên chỉ phần trên cùng của trang bị bỏ. Chồng phải có ít nhất một dòng lặp đúng.

    Returns:
        (trang đã bỏ, số dòng bị bỏ).
    """
    lines = page.split("\n")
    drop, repeated = [], 0
    for j, line in enumerate(lines):
        if not line.strip():
            continue
        key = _stack_key(line)
        if key in stack:
            repeated += 1
        elif not (_PAGE_NUM.match(line.strip()) or len(key) >= 12 and any(
                SequenceMatcher(None, key, other).ratio() >= 0.8 for other in stack if len(other) >= 12)):
            break
        drop.append(j)
        if len(drop) >= STACK_LINES:
            break
    if not repeated:
        return page, 0
    for j in drop:
        lines[j] = ""
    return "\n".join(lines), len(drop)


def strip_edges(page: str, index: int, offsets: set[int], headers: set[str], total: int) -> tuple[str, int]:
    """
    Bỏ số trang, tiêu đề chạy, logo ở mép một trang. Lặp tới khi mép không còn gì để bỏ (số trang, tiêu đề, logo xếp chồng);
    tiêu đề chạy chỉ bỏ ở mép trên và nhiều nhất 2 dòng.

    Returns:
        (trang đã bỏ, số dòng bị bỏ).
    """
    lines = page.split("\n")
    removed = headers_removed = 0
    expected = {index + off + d for off in offsets for d in (-1, 0, 1)}
    while True:
        drop = None
        top = _header_candidates(lines) if headers_removed < 2 else []
        for j in _edge_indexes(lines):
            line = lines[j].strip()
            num = _PAGE_NUM.match(line)
            if num:
                value = int(num.group(1))
                if value in expected or (not offsets and value <= total + 40):
                    drop = j
            elif _LOGO.match(line):
                drop = j
            elif _CUT_HEADER.match(line) and any(
                    m and int(m.group(1)) in expected for m in (_LEAD_NUM.search(line), _TAIL_NUM.search(line))):
                drop = j
            elif _is_lone_header(lines, j, expected):
                drop = j
            elif j in top and _header_key(line) in headers:
                drop = j
                headers_removed += 1
            elif len(line) <= 120 and len(line.split()) <= 22 and any(
                    m and int(m.group(1)) in expected for m in (_LEAD_NUM.search(line), _TAIL_NUM.search(line))) and (
                    _is_caps(line) or _LEAD_NUM.match(line)) and not line.endswith((".", ";", ":", ",")) and not _FOOT_MARK.match(line):
                drop = j
            if drop is not None:
                break
        if drop is None:
            return "\n".join(lines), removed
        lines[drop] = ""
        removed += 1


# ---------------------------------------------------------------- 4. chú thích cuối trang
_SUPER = "¹²³⁴⁵⁶⁷⁸⁹⁰"
_FOOT_MARK = re.compile(rf"^(?:\d{{1,3}}(?:\s*,\s*\d{{1,3}})*\s?\*{{0,3}}[.)](?!\d)|\(\d{{1,3}}\)|[{_SUPER}]+[*)]?|\d{{1,3}}\*+|\d{{1,3}}[a-z]\)|\*{{1,3}}\)?)\s*(?=\S)")
_CITE = re.compile(r"Sđd|Sdd|Tlđd|Tldd|Ibid|Op\. ?cit|Nxb|NXB|\btr\. ?\d|\bpp?\. ?\d|Toàn tập|Xem (?:tập|Toàn|thêm|chú)|Ibidem|Résolution|Resolution|Documents|"
                   r"https?://|www\.|[Tt]ruy cập|Publish|University Press|\bVol\. ?\d|Journal of")
_REF_IN_BODY = re.compile(rf"[{_SUPER}]|\(\d{{1,2}}\)|[^\s\d(]\d{{1,2}}\)|[”\"’]\d{{1,2}}(?![\d.,/\-])|\*")
REFS_MIN_PARAGRAPH = 200
FOOT_PLAIN_MAX = 400  # chú thích không có dấu hiệu trích dẫn dài hơn mức này coi là thân bài


def _is_note(block: list[str], above: list[list[str]], strict: bool = False) -> bool:
    """
    Khối có phải chú thích cuối trang không (đã mở đầu bằng dấu chú): trông như trích dẫn, hoặc ngắn và thân bài phía trên có dấu tham
    chiếu mà không phải đang đếm một danh sách ("(7) ..." rồi "(8) ...").
    `strict` (trang không thấy gạch chú thích): chỉ nhận khối trông như trích dẫn.
    """
    text = " ".join(block)
    num = re.match(r"\(?(\d{1,3})", block[0])
    body = "\n".join(ln for b in above for ln in b)
    if num and int(num.group(1)) > 1:
        prev = int(num.group(1)) - 1
        if any(re.match(rf"\(?{prev}[.)]", ln) for b in above for ln in b):
            return False
    if _CITE.search(text):
        return True
    return not strict and len(text) <= FOOT_PLAIN_MAX and bool(_REF_IN_BODY.search(body))


def _blocks(page: str) -> list[list[str]]:
    """Các khối (ngăn bởi dòng trống) của trang, mỗi khối là danh sách dòng đã strip."""
    blocks, cur = [], []
    for line in page.split("\n"):
        if line.strip():
            cur.append(line.strip())
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    return blocks


def _starts_lower(line: str) -> bool:
    """Dòng mở đầu bằng chữ thường và không phải mục danh sách ("a) ..."): phần viết tiếp của một câu."""
    return line.lstrip("\"“(…. ")[:1].islower() and not _LIST_ITEM.match(line)


def drop_interrupting(blocks: list[list[str]]) -> tuple[list[list[str]], int]:
    """
    Bỏ khối ngắn ở đầu trang nằm trước một khối mở đầu bằng chữ thường: tiêu đề thật không bao giờ đứng ngay trước nửa sau của một
    câu, nên đó là tiêu đề chạy / số trang còn sót (loại ít lặp, strip_edges không nhận ra).

    Returns:
        (các khối còn lại, số dòng bị bỏ).
    """
    removed = 0
    # Chồng nhiều khối viết hoa (tên chương, tên mục lặp ở đầu trang) rồi tới nửa sau của câu: bỏ cả chồng, dù có dấu phẩy.
    caps = 0
    while caps < min(len(blocks), 8) and _is_caps(" ".join(blocks[caps])):
        caps += 1
    if 0 < caps < len(blocks) and _starts_lower(blocks[caps][0]):
        return blocks[caps:], sum(len(b) for b in blocks[:caps])
    for _ in range(3):
        if len(blocks) < 2 or not _starts_lower(blocks[1][0]):
            break
        head = " ".join(blocks[0])
        if len(blocks[0]) > 2 or len(head) > 150 or _starts_lower(head) or _LIST_ITEM.match(head) and not _TAIL_NUM.search(head):
            break
        if head.rstrip(_CLOSERS).endswith((".", "!", "?", ";", ",")) and not head.endswith(_ELLIPSIS):
            break
        removed += len(blocks[0])
        blocks = blocks[1:]
    return blocks, removed


def _is_dangling(block: list[str]) -> bool:
    """Khối văn xuôi bị ngắt giữa câu (không phải tiêu đề: tiêu đề viết hoa hoặc ngắn cũng không có dấu câu cuối)."""
    text = " ".join(block)
    heading = len(text) < 100 and (_LIST_ITEM.match(text) or _CHAPTER.match(text))  # "Điều 1. ...", "2.1. ..."
    return not ends_sentence(block[-1]) and not _is_caps(block[-1]) and len(text) >= 40 and not heading


CONTINUED_NOTES_MAX = 600  # trang không thấy gạch: phần cắt dưới câu dở không có trích dẫn phải ngắn hơn chừng này ký tự


def _sure_notes(body: list[list[str]], notes: list[list[str]]) -> bool:
    """
    Trang không thấy gạch: phần dưới câu dở chắc là chú thích khi thân bài phía trên có dấu tham chiếu và phần đó trông như trích dẫn
    hoặc ngắn (mục đánh số "2.3.1. ..." của thân bài dài, không có dấu tham chiếu, nên không bị cắt).
    """
    text = " ".join(ln for b in notes for ln in b)
    return bool(_REF_IN_BODY.search("\n".join(ln for b in body for ln in b))) and (
        bool(_CITE.search(text)) or len(text) <= CONTINUED_NOTES_MAX)


def split_footnotes(blocks: list[list[str]], continued: bool = False, strict: bool = False) -> tuple[list[list[str]], list[list[str]]]:
    """
    Tách (thân bài, chú thích cuối trang). Chú thích là các khối cuối trang mở đầu bằng dấu chú ("1.", "1)", "¹", "*", ...) và hoặc
    trông như trích dẫn (Sđd, Nxb, tr. ...) hoặc thân bài phía trên có dấu tham chiếu; hoặc phần đuôi trích dẫn dính liền khối cuối
    (OCR không để dòng trống). Cả trang là chú thích (mục "Chú thích" cuối sách) thì coi là thân bài.

    Args:
        continued: Trang sau mở đầu bằng chữ thường (câu còn viết tiếp). Khi đó khối mang dấu chú đứng ngay dưới một dòng dở câu chắc
            chắn là chú thích, dù dài và không có trích dẫn.
        strict: Trang không thấy gạch chú thích: khối cuối chỉ là chú thích khi trông như trích dẫn (_is_note strict).
    """
    if continued:
        for k in range(1, len(blocks)):
            if _FOOT_MARK.match(blocks[k][0]) and _is_dangling(blocks[k - 1]) and (not strict or _sure_notes(blocks[:k], blocks[k:])):
                return blocks[:k], blocks[k:]
        if blocks:
            last = blocks[-1]
            for j in range(1, len(last)):
                if _FOOT_MARK.match(last[j]) and not ends_sentence(last[j - 1]) and _REF_IN_BODY.search("\n".join(last[:j])):
                    return blocks[:-1] + [last[:j]], [last[j:]]
    k = len(blocks)
    while k > 1 and _FOOT_MARK.match(blocks[k - 1][0]) and _is_note(blocks[k - 1], blocks[:k - 1], strict):
        # danh sách đánh số trong thân bài ("1. Điều kiện") không có dấu tham chiếu phía trên nên không bị tách
        k -= 1
    body, notes = blocks[:k], blocks[k:]
    if body and not notes:
        last = body[-1]
        for j in range(1, len(last)):
            if _FOOT_MARK.match(last[j]) and _CITE.search(" ".join(last[j:])) and _REF_IN_BODY.search("\n".join(last[:j])):
                body, notes = body[:-1] + [last[:j]], [last[j:]]
                break
    return body, notes


# Chữ chú thích nhỏ hơn thân bài: cùng một bề rộng mực chứa nhiều ký tự hơn chừng này lần (trung vị đo trên 12.939 trang có gạch và
# đúng một chú thích "1.", 2026-12-08: tứ phân vị 1,09 - 1,24).
NOTE_DENSITY = 1.17
RULE_TOL_MARKED = 0.45  # sai lệch tương đối cho phép giữa số ký tự phần bị cắt và số ký tự ước từ ảnh, khi phần cắt mở đầu bằng dấu chú
RULE_TOL_FIRST = 0.6  # như trên khi phần cắt mở đầu bằng chú thích đầu tiên của trang ("1.", "¹", "*")
RULE_TOL_PLAIN = 0.2  # như trên khi phần cắt không mở đầu bằng dấu chú (đuôi chú thích từ trang trước)
RULE_SLACK = 25  # cộng thêm chừng này ký tự vào sai lệch cho phép: chú thích rất ngắn ("1. Già.") có sai lệch tương đối lớn
# Khoảng cách tối đa từ gạch tới dòng chữ đầu tiên dưới nó (điểm ảnh ở chiều cao 1400): 4.900 trang cắt đúng đều <= 51.
RULE_NEXT_LINE_MAX = 55
RULE_MIN_BODY_LINES = 1  # trên gạch phải có ít nhất chừng này dòng chữ


def _chars(lines: list[str]) -> int:
    """Số ký tự không phải khoảng trắng."""
    return sum(len("".join(ln.split())) for ln in lines)


FURNITURE_GAP = 2.2  # dòng ở mép trang cách dòng kế bên hơn chừng này lần khoảng cách dòng trung vị: tiêu đề chạy, số trang, logo


def _drop_furniture(lines: list[list[int]], rule_ys: list[int]) -> list[list[int]]:
    """
    Bỏ tối đa 2 dòng ở đầu và 2 dòng ở cuối trang nằm tách xa phần chữ (tiêu đề chạy, số trang, logo "ST"), như strip_edges bỏ chữ.
    Khoảng trống vắt qua một gạch chú thích (`rule_ys`) không tính: dòng chú thích duy nhất ngay dưới gạch không phải số trang.
    """
    def across(a: list[int], b: list[int]) -> bool:
        return any(a[1] <= y <= b[0] for y in rule_ys)

    lines = sorted(lines)
    if len(lines) < 4:
        return lines
    gaps = sorted(b[0] - a[1] for a, b in zip(lines, lines[1:]) if not across(a, b))
    limit = FURNITURE_GAP * max(gaps[len(gaps) // 2] if gaps else 0, 4)
    for _ in range(2):
        if len(lines) >= 3 and lines[1][0] - lines[0][1] > limit and not across(lines[0], lines[1]):
            lines = lines[1:]
        if len(lines) >= 3 and lines[-1][0] - lines[-2][1] > limit and not across(lines[-2], lines[-1]):
            lines = lines[:-1]
    return lines


def _rule_is_wide(layout: dict) -> bool:
    """Gạch dài hơn MAX_WIDTH bề ngang vùng chữ (trung vị lề trái / phải các dòng): gạch kiểu Toàn tập, dễ lẫn viền bảng."""
    from vi_corpus.stbook.layout import MAX_WIDTH

    lefts = sorted(ln[2] for ln in layout["lines"])
    rights = sorted(ln[3] for ln in layout["lines"])
    span = rights[len(rights) // 2] - lefts[len(lefts) // 2]
    return layout["rule"][2] - layout["rule"][1] > MAX_WIDTH * max(span, 1)


def note_chars_from_layout(layout: dict | None, body_chars: int) -> float | None:
    """
    Số ký tự chú thích ước từ ảnh: chia số ký tự của trang (đã bỏ số trang, tiêu đề chạy) theo bề rộng mực của các dòng trên và dưới
    gạch (đã bỏ dòng mép trang tách xa, _drop_furniture), dòng dưới gạch nhân NOTE_DENSITY. None nếu trang không có gạch hoặc trên /
    dưới gạch không có dòng chữ.
    """
    if not layout or not layout.get("rule"):
        return None
    y = layout["rule"][0]
    # Chữ chú thích bắt đầu ngay dưới gạch; viền dưới của bảng chỉ có số trang / logo ở xa bên dưới.
    if min((ln[0] - y for ln in layout["lines"] if ln[0] > y), default=RULE_NEXT_LINE_MAX + 1) > RULE_NEXT_LINE_MAX:
        return None
    lines = _drop_furniture(layout["lines"], [r[0] for r in layout.get("rules") or [layout["rule"]]])
    above = sum(ln[3] - ln[2] for ln in lines if ln[1] <= y)
    below = sum(ln[3] - ln[2] for ln in lines if ln[0] >= y)
    if sum(1 for ln in lines if ln[1] <= y) < RULE_MIN_BODY_LINES or not below:
        return None
    return body_chars * NOTE_DENSITY * below / (above + NOTE_DENSITY * below)


# Dấu chú OCR đọc thiếu dấu chấm ("1 Khoảng ...") hoặc đọc "1." thành "I.": chỉ nhận dưới gạch khi thân bài phía trên có dấu tham chiếu.
_LOOSE_MARK = re.compile(r"^(?:\d{1,2} (?=[A-ZÀ-ỸĐ“\"])|I\. )")


def split_by_rule(blocks: list[list[str]], target: float, note_open: bool, wide: bool = False) -> tuple[list[list[str]], list[list[str]]] | None:
    """
    Cắt phần chú thích (đuôi trang) theo số ký tự ước từ ảnh (`target`). Điểm cắt là đầu một dòng (mỗi dòng OCR thường là cả một đoạn)
    sao cho phần đuôi có số ký tự gần `target` nhất, và phần đuôi:
    - mở đầu bằng dấu chú ("1.", "¹", "(1)", "*"), sai lệch <= RULE_TOL_FIRST (chú thích đầu tiên: số 1 hoặc dấu sao) hoặc
      RULE_TOL_MARKED (số khác); hoặc
    - là đuôi chú thích viết tiếp từ trang trước (`note_open`: trang trước có chú thích chưa hết câu) không mang dấu chú, mở đầu bằng
      chữ thường hoặc ngay sau đó là các chú thích có dấu, sai lệch <= RULE_TOL_PLAIN.
    Sai lệch cho phép cộng thêm RULE_SLACK ký tự. Gạch dài cả bề ngang (`wide`, dễ là viền bảng) không nhận trường hợp này.
    Không có điểm cắt nào đạt thì trả None (giữ nguyên trang: thà sót chú thích còn hơn mất thân bài).
    """
    flat = [(b, j) for b, block in enumerate(blocks) for j in range(len(block))]
    if len(flat) < 2 or target <= 0:
        return None
    sizes = [_chars([blocks[b][j]]) for b, j in flat]
    best = None
    suffix = 0
    for k in range(len(flat) - 1, 0, -1):
        suffix += sizes[k]
        b, j = flat[k]
        line = blocks[b][j]
        marked = bool(_FOOT_MARK.match(line))
        if not marked and not wide and _LOOSE_MARK.match(line) and _REF_IN_BODY.search("\n".join(blocks[bb][jj] for bb, jj in flat[:k])):
            marked = True
        if marked:
            tol = RULE_TOL_FIRST if _mark_number(line) in (1, None) else RULE_TOL_MARKED
        elif note_open and not wide and (_starts_lower(line) or k == _first_after_body(flat, blocks, k)):
            tol = RULE_TOL_PLAIN
        else:
            # Phần không có dấu chú nào (VLM bỏ mất số chú thích) KHÔNG cắt: thử trên 40 cuốn, điểm cắt hay lẹm thêm một khối
            # thân bài ngay trên chú thích (khớp số ký tự gần hơn điểm cắt đúng).
            continue
        err = abs(suffix - target)
        if err <= tol * target + RULE_SLACK and (best is None or err < best[0]):
            best = (err, k)
    if best is None:
        return None
    k = best[1]
    # Các dòng chú thích đứng ngay trên điểm cắt (số ký tự ước lệch, hoặc VLM không để dòng trống): lấy luôn dòng trên khi nó mang số
    # n - 1 ("2, 3, 6, 7." rồi "4."), hoặc mang số <= n và trông như trích dẫn. Danh sách đánh số trong thân bài không bị nuốt vì chú
    # thích mỗi trang đánh lại từ 1.
    while k > 1 and (n := _mark_number(blocks[flat[k][0]][flat[k][1]])):
        above = blocks[flat[k - 1][0]][flat[k - 1][1]]
        numbers = _mark_numbers(above)
        if not numbers or not (n - 1 in numbers and n > 1 or min(numbers) <= n and _CITE.search(above)):
            break
        k -= 1
    b, j = flat[k]
    body = blocks[:b] + ([blocks[b][:j]] if j else [])
    notes = ([blocks[b][j:]] if j else [blocks[b]]) + blocks[b + 1:]
    return body, notes


def _mark_numbers(line: str) -> list[int]:
    """Các số của dấu chú đầu dòng ("3.", "3)", "(3)", "³", "3*", "2, 3, 6."), rỗng nếu dòng không mở đầu bằng dấu chú có số."""
    m = _FOOT_MARK.match(line)
    return [int(x) for x in re.findall(r"\d+", m.group().translate(_SUP_DIGITS))] if m else []


def _mark_number(line: str) -> int | None:
    """Số đầu tiên của dấu chú đầu dòng, None nếu không có."""
    numbers = _mark_numbers(line)
    return numbers[0] if numbers else None


def _first_after_body(flat: list[tuple[int, int]], blocks: list[list[str]], k: int) -> int:
    """Chỉ số dòng không mang dấu chú được phép làm điểm cắt: chính k nếu sau k có dòng mang dấu chú hoặc k là khối cuối trang."""
    b, j = flat[k]
    rest = [blocks[bb][jj] for bb, jj in flat[k + 1:]]
    return k if (not rest or any(_FOOT_MARK.match(r) for r in rest)) and j == 0 else -1


# Dòng chú thích trích dẫn nguyên vẹn: dấu chú + "Sđd" / "Tlđd" / "Ibid" + kết thúc bằng số trang.
_CITE_NOTE = re.compile(r"(?:Sđd|Sdd|Tlđd|Tldd|Ibid).*\b(?:tr|pp?)\.\s?\d[\d\-–, ]*(?:\s*\(B\.?\s?T\.?\))?\.?$")
CITE_NOTE_MAX = 300


def drop_stray_citations(blocks: list[list[str]]) -> tuple[list[list[str]], list[str]]:
    """
    Bỏ dòng chú thích trích dẫn nằm lạc giữa trang (VLM đọc khối trích dẫn nổi, tiêu đề chân trang... sau chú thích). Trang mà các dòng
    đó chiếm từ một nửa số ký tự trở lên (mục "Chú thích" cuối sách) giữ nguyên.

    Returns:
        (các khối còn lại, các dòng bị bỏ).
    """
    def is_note(line: str) -> bool:
        mark = _FOOT_MARK.match(line) or _LOOSE_MARK.match(line)
        return len(line) <= CITE_NOTE_MAX and bool(mark) and bool(_CITE_NOTE.search(line))

    stray = [ln for b in blocks for ln in b if is_note(ln)]
    if not stray or 2 * _chars(stray) >= sum(_chars(b) for b in blocks):
        return blocks, []
    kept = [[ln for ln in b if not is_note(ln)] for b in blocks]
    return [b for b in kept if b], stray


# Số đánh dấu chú thích trong thân bài. Số mũ đứng sau chữ số hoặc sau đơn vị / biến một chữ cái (m², km³, x²) được giữ.
# Số mũ kèm sao ("¹*") và số + sao dính sau chữ / ngoặc ("opus1*") luôn là dấu chú.
# Số mũ sau năm ("1866⁵⁰⁸"), hoặc từ 2 chữ số mũ sau một số khác 10 ("ch. 18¹⁸²"), cũng là dấu chú.
_SUP_REF = re.compile(rf"(?<=1[5-9]\d\d)[{_SUPER}]+|(?<=20\d\d)[{_SUPER}]+|(?<=\d)(?<!\b10)[{_SUPER}]{{2,}}|[{_SUPER}]+\*+|(?<=[^\W\d_])\d{{1,2}}\*+(?![\w*])|(?<=[”\"’)])\d{{1,2}}\*+(?![\w*])|"
                      rf"(?<![\d{_SUPER}])(?<!\b[kcdmμ]m)(?<!(?<![\w-])[a-z])[{_SUPER}]+\)?")  # "x²" là biến; "I-ta-li-a²²" là tên phiên âm kèm dấu chú
_SUP_DIGITS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")


def note_numbers(notes: list[list[str]]) -> set[str]:
    """Số / dấu sao mở đầu các chú thích đã bỏ ("1", "12", "*")."""
    out = set()
    for block in notes:
        for line in block:
            m = re.match(rf"^\(?([\d{_SUPER}]{{1,3}}|\*{{1,3}})", line)
            if m and _FOOT_MARK.match(line):
                out.add(m.group(1).translate(_SUP_DIGITS))
    return out


# Số đánh dấu VLM viết thành chữ số thường ("dân”2", "giáo78", "(mật)732", "Lúc-xăm-bua556"). Số đi trước đơn vị ("là25 km") giữ.
_UNIT_AHEAD = r"(?![ \t]*(?:%|km\b|kg\b|ha\b|m\b|triệu|tỷ|tỉ|nghìn|ngàn|vạn|đồng|người|ngày|tháng|năm|giờ|phút))"
_MARK_END = r"(?=[\s.,;:!?…”\"’)\]]|$)"
_PLAIN_AFTER_CLOSER = re.compile(rf"(?:(?<=[^\W\d_][”\"’])|(?<=[.,!?…][”\"’])|(?<=[^\W\d_]\))|(?<=[”\"’]\)))\d{{1,3}}{_MARK_END}{_UNIT_AHEAD}")
_PLAIN_AFTER_WORD = re.compile(rf"(?<![\w-])([^\W\d_]+(?:-[^\W\d_]+)*)(\d{{1,3}}){_MARK_END}{_UNIT_AHEAD}")
_LATIN_ACCENT = re.compile(r"[À-ɏḀ-ỿ]")


def _drop_word_mark(m: re.Match) -> str:
    """Bỏ số dính sau một từ khi từ đó có dấu (tiếng Việt, Latinh có dấu) hoặc là tên phiên âm có gạch nối; "CO2", "G20", "2đ50" giữ."""
    word = m.group(1)
    return word if len(word) >= 2 and (_LATIN_ACCENT.search(word) or "-" in word) else m.group()


def strip_note_refs(text: str, numbers: set[str]) -> str:
    """
    Xoá số đánh dấu chú thích trong thân bài. Luôn xoá: số mũ đứng sau chữ (trừ m², km³, x²), số / số mũ kèm sao, số thường dính sau
    ngoặc kép / ngoặc đơn đóng hoặc sau từ có dấu / tên phiên âm. Chỉ khi trang có chú thích mang đúng số / dấu đó bị bỏ: số dính sau
    từ không dấu, "(1)" dính liền chữ, "*" dính sau chữ. "(1)", "1)" đứng sau khoảng trắng (đánh số ý trong câu) giữ nguyên.
    """
    text = _SUP_REF.sub("", text)
    text = _PLAIN_AFTER_WORD.sub(_drop_word_mark, _PLAIN_AFTER_CLOSER.sub("", text))
    nums = {n for n in numbers if n.isdigit()}
    if nums:
        alt = "|".join(sorted(nums, key=len, reverse=True))
        text = re.sub(rf"(?<=[a-zà-ỹđ])(?:{alt})(?=[\s.,;:!?…”\"’)]|$)", "", text)
        text = re.sub(rf"(?<=[”\"’)])(?:{alt})(?![\d.,/\-:])", "", text)
        text = re.sub(rf"(?<=[^\W\d_]|[”\"’.,;:])\((?:{alt})\)", "", text)
    if any(n.startswith("*") for n in numbers):
        text = re.sub(r"(?<=[^\W\d_]|[”\"’.,;:)])\*{1,3}(?=[\s.,;:!?…”\"’)]|$)", "", text)
    return text


# ---------------------------------------------------------------- 5. dòng -> đoạn
_LIST_ITEM = re.compile(r"^(?:[-–—•+*▪●]\s|\(?[a-zđ]\)\s|\(?\d{1,3}[.)]\s|[IVX]{1,5}[.)\-]\s|(?:Điều|Khoản) \d)")
_CLOSERS = "”\"’')]}»" + _SUPER + "*"
_TERMINAL = (".", "!", "?", "…", ":", ";")
_TRAIL_REF = re.compile(r"(?:\(\d{1,3}\)|\d{1,2}\)|(?<=[.”\"])\d{1,2})$")
_PAGE_REFS = re.compile(r"\s*[–—-]\s*\d{1,4}(?:\s*[-–]\s*\d{1,4})?(?:\s*,\s*\d{1,4}(?:\s*[-–]\s*\d{1,4})?){2,}\s*\.?$")


def strip_page_refs(paragraph: str) -> str:
    """
    Bỏ dãy số trang tham chiếu cuối mục từ DÀI ("... — nhà lý luận ... – 29, 31, 350."). Mục tra cứu ngắn giữ nguyên số, để cả đoạn
    tra cứu vẫn bị tầng chất lượng loại (digit_heavy) thay vì lọt vào corpus thành danh sách tên trơ trọi.
    """
    return _PAGE_REFS.sub("", paragraph) if len(paragraph) >= REFS_MIN_PARAGRAPH else paragraph


def ends_sentence(text: str) -> bool:
    """Đoạn đã kết thúc câu (bỏ qua ngoặc đóng, số chú thích đứng sau dấu câu)."""
    t = _TRAIL_REF.sub("", text.rstrip()).rstrip(_CLOSERS + " ")
    return t.endswith(_TERMINAL) or not t


def _is_caps(line: str) -> bool:
    """Dòng viết hoa toàn bộ (tiêu đề)."""
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) >= 0.9 * len(letters)


def _is_verse(lines: list[str]) -> bool:
    """Khối thơ / danh sách tên: nhiều dòng ngắn, hầu hết mở đầu bằng chữ hoa; giữ nguyên ngắt dòng."""
    if len(lines) < 4 or max(map(len, lines)) >= 60:
        return False
    upper = sum(1 for ln in lines if ln.lstrip("\"“-– ")[:1].isupper())
    return upper >= 0.8 * len(lines)


def _is_table(lines: list[str]) -> bool:
    """Khối là bảng trải mỗi ô một dòng (đầu ra OCR của bảng): nhiều dòng, phần lớn rất ngắn; giữ nguyên ngắt dòng."""
    return len(lines) >= 6 and sum(len(ln) < 25 for ln in lines) >= 0.6 * len(lines)


def _join(prev: str, line: str, english: bool) -> str:
    """Nối hai mảnh của một câu. Dấu gạch cuối dòng: tiếng Anh bỏ gạch ("exam-ple"), còn lại giữ ("Lê-nin", "Mát-xcơ-va")."""
    if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha() and line[:1].islower():
        return (prev[:-1] if english else prev) + line
    return f"{prev} {line}"


def block_to_paragraph(lines: list[str], english: bool = False) -> str:
    """
    Một khối dòng thành một đoạn: nối các dòng bị ngắt cứng, giữ xuống dòng trước mục danh sách, sau ":" , giữa tiêu đề viết hoa và
    chữ thường, sau dòng ngắn đã hết câu; khối thơ và khối bảng giữ nguyên.
    """
    if _is_verse(lines) or _is_table(lines):
        return "\n".join(lines)
    width = max(map(len, lines))
    out = [lines[0]]
    for prev_line, line in zip(lines, lines[1:]):
        new_line = bool(_LIST_ITEM.match(line)) or prev_line.endswith(":") or _is_caps(prev_line) != _is_caps(line) or (
            ends_sentence(prev_line) and line.lstrip("\"“")[:1].isupper() and len(prev_line) < 0.75 * width)
        if new_line:
            out.append(line)
        else:
            out[-1] = _join(out[-1], line, english)
    return "\n".join(out)


def continues(prev: str, nxt: str) -> bool:
    """Đoạn đầu trang `nxt` có phải phần viết tiếp của đoạn cuối trang trước `prev` không."""
    if ends_sentence(prev) or _LIST_ITEM.match(nxt):
        return False
    first = nxt.lstrip("\"“(")[:1]
    if first.islower():
        return True
    last = prev.rsplit("\n", 1)[-1]
    return len(last) >= 150 and not _is_caps(nxt.split("\n", 1)[0]) and not _is_caps(last)


def _is_english(pages: list[str]) -> bool:
    """Sách tiếng Anh (hoặc ngoại ngữ Latinh): rất ít chữ có dấu tiếng Việt."""
    sample = "".join(pages[len(pages) // 3: len(pages) // 3 + 10])
    letters = sum(c.isalpha() for c in sample)
    marked = sum(c.isalpha() and ord(c) > 0x7F for c in sample)
    return bool(letters) and marked < 0.08 * letters


def clean_book(pages: list[str], stats: dict | None = None, layout: list[dict | None] | None = None) -> str:
    """
    Văn bản sạch của một cuốn (đoạn cách nhau bằng dòng trống) từ danh sách văn bản từng trang.

    Args:
        pages:  Văn bản OCR từng trang (trang bị loại ở bước OCR là chuỗi rỗng).
        stats:  Nếu có, cộng "lines_removed" (số trang, tiêu đề, logo), "pages_<loại>" (trang bị bỏ cả trang), "ref_chars", "footnote_blocks",
                "footnote_chars", "footnote_pages_rule" / "footnote_pages_text" (trang bỏ chú thích theo gạch / theo luật chữ),
                "rule_pages_unmatched" (trang có gạch mà không cắt được).
        layout: Bố cục từng trang (vi_corpus.stbook.layout), None = chỉ dùng luật chữ.
    """
    stats = stats if stats is not None else {}
    pages = [strip_page_noise(p or "") for p in pages]
    kinds = page_kinds(pages)
    sections = back_sections(pages)
    kinds = ["refs" if k == "body" and sec == "refs" and ref_share(p) >= REF_PAGE_SHARE else k for p, k, sec in zip(pages, kinds, sections)]
    offsets = page_offsets(pages)
    headers = running_headers(pages)
    stack = stacked_headers(pages)
    english = _is_english(pages)
    # Lượt 1: bỏ mép trang, chia khối (cần biết trang sau mở đầu thế nào trước khi tách chú thích).
    cut: list[list[list[str]] | None] = []  # None = trang bị bỏ cả trang
    for i, (page, kind) in enumerate(zip(pages, kinds)):
        if kind != "body":
            if kind != "empty":
                stats[f"pages_{kind}"] = stats.get(f"pages_{kind}", 0) + 1
            cut.append([] if kind == "empty" else None)
            continue
        page, stacked = strip_stack(page, stack)
        page, removed = strip_edges(page, i, offsets, headers, len(pages))
        removed += stacked
        blocks, interrupting = drop_interrupting(_blocks(page))
        stats["lines_removed"] = stats.get("lines_removed", 0) + removed + interrupting
        cut.append(blocks)
    # Lượt 2: tách và bỏ chú thích, xoá số đánh dấu, ghép đoạn.
    out: list[str] = []
    open_para = False  # đoạn cuối của out thuộc thân bài (có thể được viết tiếp ở trang sau)
    note_open = False  # chú thích cuối trang trước chưa hết câu (đuôi của nó nằm dưới gạch trang này)
    refs_open = False  # danh mục tài liệu giữa trang còn tiếp sang trang sau
    for i, blocks in enumerate(cut):
        if blocks is None:
            open_para = note_open = False
            refs_open = refs_open and kinds[i] == "refs"
            continue
        page_layout = layout[i] if layout and i < len(layout) else None
        split, target = None, None
        # Thử từng gạch từ trên xuống (sách hai tầng chú thích); gạch đầu tiên cắt khớp được thì dùng.
        for rule in (page_layout or {}).get("rules") or ([page_layout["rule"]] if page_layout and page_layout.get("rule") else []):
            one = {**page_layout, "rule": rule}
            guess = note_chars_from_layout(one, sum(_chars(b) for b in blocks))
            target = target or guess
            split = split_by_rule(blocks, guess, note_open, _rule_is_wide(one)) if guess else None
            if split:
                break
        if split:
            body, notes = split
            stats["footnote_pages_rule"] = stats.get("footnote_pages_rule", 0) + 1
        else:
            if target:
                stats["rule_pages_unmatched"] = stats.get("rule_pages_unmatched", 0) + 1
            following = next((b for b in cut[i + 1:i + 3] if b != []), None)  # bỏ qua một trang trắng
            body, notes = split_footnotes(blocks, continued=bool(following) and _starts_lower(following[0][0]), strict=True)
            if notes:
                stats["footnote_pages_text"] = stats.get("footnote_pages_text", 0) + 1
        if notes:
            stats["footnote_blocks"] = stats.get("footnote_blocks", 0) + len(notes)
            stats["footnote_chars"] = stats.get("footnote_chars", 0) + sum(_chars(b) for b in notes)
            note_open = not ends_sentence(notes[-1][-1])
        elif blocks:
            note_open = False
        body, stray = drop_stray_citations(body)
        if stray:
            stats["footnote_chars"] = stats.get("footnote_chars", 0) + _chars(stray)
        numbers = note_numbers(notes + [stray])
        body, ref_chars, refs_open = drop_ref_list(body, refs_open)
        if ref_chars:
            stats["ref_chars"] = stats.get("ref_chars", 0) + ref_chars
        paras = [strip_note_refs(strip_page_refs(block_to_paragraph(b, english)), numbers) for b in body]
        if sections[i] in ("notes", "names"):
            paras = [strip_back_matter(p, sections[i]) for p in paras]
        paras = [p for p in paras if any(c.isalnum() for c in p)]
        if paras and open_para and continues(out[-1], paras[0]):
            out[-1] = _join(out[-1], paras.pop(0), english)
        if paras:
            out += paras
            open_para = True
        if open_para and ends_sentence(out[-1]):
            open_para = False
    return _DOT_FILL.sub("... ", "\n\n".join(out)).replace("... \n", "...\n")
