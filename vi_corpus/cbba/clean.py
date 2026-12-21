"""
Làm sạch chữ `markdown` của bản án cbba (CB-01), áp dụng lúc sinh bản ghi, không ghi vào raw.

`markdown` của ViLA là chữ trích từ lớp chữ của PDF, chia trang bằng dòng `## Page N`, ngắt dòng cứng theo khổ giấy, và mang lỗi riêng của lớp chữ.
Các bước, theo thứ tự (mỗi bước đếm vào `stats`):
1. Cắt theo dòng `## Page N` thành từng trang (dòng này không đi vào chữ huấn luyện).
2. CB-D2 font cũ, theo từng trang: font TCVN3 ("Tßa ¸n nh©n d©n") đổi sang Unicode nếu đọc được, không thì bỏ trang; font VNI / VISCII ("TOØA AÙN") bỏ trang
   (vi_corpus.finepdfs.pages); ñ thay đ đổi lại.
3. CB-D3 lớp chữ rơi chữ / lệch dấu ("Quảng nh", "ph c thẩm"; `dropped_letters`, `tone_shift` của vi_corpus.vjol.reocr): trang trúng tín hiệu bị bỏ, như `anle`
   (chữ sai nằm trong kho còn hại hơn chỗ thủng). Đo trên chữ gốc, trước bước 4.
4. CB-D1 chữ tách: PDF xuất từ Word hay tách chữ cái ra khỏi âm tiết ("Biên b ản", "đ ịnh", "s ự", "Q uyết"). Ghép lại khi hai mảnh liền nhau cùng tạo thành một âm tiết
   có trong tập âm tiết tham chiếu VÀ ít nhất một mảnh không phải âm tiết (không có nguyên âm, hoặc không có trong tập); xem `_mergeable` cho các ca loại trừ (tên người ẩn danh).
5. Các bước của bản án (vi_corpus.anle.clean): ký tự private-use, đường kẻ, số trang / đầu chân trang lặp, quốc hiệu, khối "Nơi nhận" + chữ ký, ghép dòng cứng thành đoạn.
6. Che thông tin cá nhân còn sót (vi_corpus.anle.pii): số điện thoại, email, số giấy tờ, số tài khoản, biển số xe.
"""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from vi_corpus.anle.clean import clean_anle_pages
from vi_corpus.anle.pii import ID_TAG, mask_pii
from vi_corpus.common.pdf_text import _TCVN3, is_tcvn3, tcvn3_to_unicode
from vi_corpus.finepdfs.pages import fix_enye, fix_tcvn3, is_vni_page
from vi_corpus.vjol.reocr import page_defects, page_flags

CLEAN_VERSION = "9"  # 9 = không ghép "UBND TP" / "THÀNH PHỐ T", che "Định danh cá nhân số: …"; che thêm "số định danh cá nhân", "Căn cư ớc" (chữ tách làm hỏng từ khoá), "Số … , hạng FC"; nối lại ngày / điều SAU khi gộp khoảng trắng (raw có hai dấu cách), thêm ngày viết bằng gạch ngang ("ngày 2 5-02-2013"); 8 = bỏ số hiệu của văn bản luật khỏi meta.so_hieu (so_hieu_raw giữ nguyên), không ghép mảnh sau viết hoa / tên ẩn danh / từ viết tắt ("Thị Ch", "A S", "TAND TP"), che thêm số giấy tờ (GPLX hạng B2, số có dấu chấm, số ở dòng dưới, lần nhắc lại), nối số ngày / năm / số hiệu còn tách, nối dấu nặng tách rời; 7 = nối số điều luật bị tách ("Điều 2 17", "Điều 4 7"); 6 = mảnh sau có dấu câu / chữ dính phía sau ("đ ồng/tháng") vẫn ghép, tách "Nơi nhận:" dính cùng dòng; 5 = đổi đoạn TCVN3 lẫn trong trang Unicode theo từng từ; 4 = ghép số năm / ngày bị tách ("năm 20 21"), RARE_RATIO 3; 3 = thêm bảng tần suất token (configs/cbba/token_freq.json) cho bước ghép chữ tách; dựng lại bảng thì tăng số này  # đổi khi sửa luật ở file này (hoặc anle.clean / anle.pii, được gọi lại ở đây) để ingest chạy lại
_PAGE_MARK = re.compile(r"^## Page \d+[ \t]*$", re.MULTILINE)
_VOWELS = frozenset("aăâeêioôơuưyáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")
_WORD = re.compile(r"[^\W\d_]+")  # chuỗi chỉ gồm chữ cái
_TCVN3_STRONG = frozenset("¸µ¶·¹¨¾»¼½Æ©ÇËÏÑÎª«¬®¡¢£¤¥¦§ÖØÜÞß×Ð")  # ký tự TCVN3 không bao giờ là chữ Việt Unicode (chữ Latin-1 như ó, ô, é còn nhập nhằng nên không nằm đây)
_TCVN3_KEYS = frozenset(k for k in _TCVN3 if not k.isascii())
_EDGE = ".,;:()[]\"'“”"
_TOKEN = re.compile(r"([^\w]*)([^\W\d_]+)(.*)", re.DOTALL)  # (dấu đầu, dãy chữ cái đầu tiên, phần còn lại) của một token
_TONE_GAP = re.compile(r"(\w) ([\u0300-\u036f])")  # dấu nặng / sắc... bị tách khỏi nguyên âm bằng một dấu cách ("viê ̣c")
_ID_MORE = re.compile(
    r"(?i)((?:CMND|CCCD|CMT|căn cư ?ớc(?: công dân)?|căn cước(?: công dân)?|(?:(?:số|mã) )?định danh(?: các? nhân)?(?: số)?|chứng minh (?:nhân dân|thư)|hộ chiếu|giấy phép lái xe|GPLX)(?:\bhạng\s+[A-E]\d?\b|\b[A-E]\d\b|[^\d]){0,60}?)"
    r"(?<![\d.])(\d{3}[. ]\d{3}[. ]\d{3}(?:[. ]\d{3})?|\d{9}|\d{12})(?![\d]|[.,]\d)(?! ?(?:đồng|VNĐ|VND|đ\b))")  # số giấy tờ mà luật chung chưa che (hạng B2, dấu chấm, dòng dưới)
_ID_HANG = re.compile(r"(?i)(\bsố\s+)(?<![\d.])(\d{9}|\d{12})(?!\d)(?=\s*,\s*hạng\s+[A-F]\d?\b)")  # giấy phép lái xe: "Số 310153018455, hạng FC" (từ khoá nằm xa số)
_ID_AFTER_TAG = re.compile(r"(\[SỐ GIẤY TỜ\][^\d\n]{0,40}?)(?<![\d.])(\d{9}|\d{12})(?!\d)")  # lần nhắc lại sau thẻ đã che
_RECIPIENTS_INLINE = re.compile(r"(?m)^([^\w\n]*Nơi nhận[ \t]*:?)[ \t]+(?=\S)")  # "Nơi nhận: - VKSND ..." dính một dòng
_RECIPIENTS_MID = re.compile(r"(?<=[.;/])[ \t]+(Nơi nhận\s*:)")  # "... niêm yết./. Nơi nhận: ..." dính cuối câu
FREQ_PATH = Path(__file__).resolve().parents[2] / "configs" / "cbba" / "token_freq.json"
RARE_RATIO = 3  # mảnh có tần suất đứng riêng nhỏ hơn 1/RARE_RATIO tần suất từ ghép thì coi là mảnh bị tách (mảnh tách cũng hay gặp nên không đặt cao: "đư" có 7.912 so với "đưa" 55.681)
MIN_MERGED_FREQ = 50  # từ ghép ngoài tập âm tiết tham chiếu phải đủ phổ biến trong bảng tần suất mới được ghép
DEFECT_SIGNALS = ("dropped_letters", "tone_shift")  # như vi_corpus.anle.records.DEFECT_SIGNALS


def split_pages(markdown: str) -> list[str]:
    """Các trang của `markdown` (bỏ dòng `## Page N`); văn bản không có dấu trang thì là một trang."""
    parts = [p for p in _PAGE_MARK.split(unicodedata.normalize("NFC", _TONE_GAP.sub(r"\1\2", markdown)))]
    return parts if len(parts) > 1 or parts[0].strip() else []


def _bad(token: str, vocab: frozenset[str]) -> bool:
    """Mảnh không thể là một âm tiết: không có nguyên âm hoặc không có trong tập âm tiết."""
    low = token.lower()
    return low not in vocab or not (_VOWELS & set(low))


@lru_cache(maxsize=1)
def token_freq() -> dict[str, int]:
    """Bảng tần suất token (configs/cbba/token_freq.json, scripts/cbba/build_token_freq.py); rỗng nếu thiếu file."""
    if not FREQ_PATH.is_file():
        return {}
    return json.loads(FREQ_PATH.read_text(encoding="utf-8"))["freq"]


def _mergeable(prev: str, tok: str, vocab: frozenset[str], freq: dict[str, int] | None = None) -> bool:
    """
    Hai mảnh liền nhau có phải một âm tiết bị tách không: ghép lại là âm tiết có nguyên âm (trong tập âm tiết, hoặc đủ phổ biến trong bảng tần suất), và ít nhất một mảnh
    không phải âm tiết: không có nguyên âm, không có trong tập, hoặc hiếm hơn hẳn từ ghép ("ản" so với "khoản"; tập âm tiết có lẫn nhiễu nên "ản" vẫn nằm trong đó).
    Loại hai ca nhập nhằng với tên người đã ẩn danh ("Nguyễn Thị T", "bà N"): mảnh sau là MỘT chữ hoa đứng sau từ không viết hoa hết;
    mảnh trước là MỘT chữ hoa đứng trước một âm tiết thật ("C ác" giữ nguyên, mất vài chỗ chữ tách thật để không ghép nhầm "ông C" + "ở").
    """
    freq = token_freq() if freq is None else freq
    low = (prev + tok).lower()
    merged_n = freq.get(low, 0)
    if not (_VOWELS & set(low)) or not (low in vocab or merged_n >= MIN_MERGED_FREQ):
        return False

    def bad(piece: str) -> bool:
        """Mảnh không thể đứng riêng: không phải âm tiết có nguyên âm trong tập, hoặc hiếm hơn hẳn từ ghép."""
        return _bad(piece, vocab) or freq.get(piece.lower(), 0) * RARE_RATIO < merged_n

    if not (bad(prev) or bad(tok)):
        return False
    if len(prev) == 1 and prev.isupper() and not bad(tok) or len(tok) == 1 and tok.isupper() and not (prev.isupper() and len(prev) >= 3):
        return False  # chữ hoa đơn lẻ: tên ẩn danh ("ông C", "A S", "Thị T"); "THẨ M" (tiêu đề hoa) vẫn ghép
    if tok[0].isupper() and not (prev.isupper() and tok.isupper() and len(prev) >= 3):
        return False  # mảnh tách thật luôn viết thường ("Thị Ch", "bà Ng" là tên / từ đúng)
    if tok[0].isupper() and (not (_VOWELS & set(prev.lower())) or not _bad(prev, vocab)):
        return False  # hai mảnh hoa: mảnh trước phải là đoạn dở của âm tiết ("THẨ M"); từ viết tắt ("UBND TP") hoặc âm tiết trọn vẹn ("THÀNH PHỐ T") thì giữ
    if low not in vocab and not tok.islower():
        return False  # từ ghép chỉ có trong bảng tần suất (nhiễm từ chính văn bản dính chữ: "tandtp") thì mảnh sau phải viết thường
    return True


def join_split_letters(line: str, vocab: frozenset[str], freq: dict[str, int] | None = None) -> tuple[str, int]:
    """
    CB-D1: ghép các mảnh âm tiết bị tách bởi dấu cách ("Biên b ản" -> "Biên bản", "“Đánh b ạc”." -> "“Đánh bạc”."). Chỉ ghép hai token liền nhau cách đúng một dấu cách;
    mảnh trước không được có dấu câu ở đuôi, mảnh sau không được có dấu câu ở đầu (dấu câu đầu mảnh trước và đuôi mảnh sau được giữ).

    Returns:
        (dòng đã ghép, số lần ghép).
    """
    out: list[list[str]] = []  # mỗi phần tử: [dấu đầu, chữ, dấu cuối] hoặc [token nguyên, "", ""] khi không phải chữ
    joined = 0
    for tok in line.split(" "):
        m = _TOKEN.fullmatch(tok)
        if m and out and out[-1][1] and not out[-1][2] and not m.group(1) and _mergeable(out[-1][1], m.group(2), vocab, freq):
            out[-1][1] += m.group(2)
            out[-1][2] = m.group(3)
            joined += 1
        else:
            out.append(list(m.groups()) if m else [tok, "", ""])
    return " ".join("".join(p) for p in out), joined


_SPLIT_DATE = [
    (re.compile(r"((?<!\w)[Nn]ăm |/)(19|20) (\d{2})(?=[/\s,.;:)\-]|$)"), r"\1\2\3"),  # "năm 20 21", "/20 21"
    (re.compile(r"((?<!\w)[Nn]ăm |/)(19|20)(\d) (\d)(?=[/\s,.;:)\-]|$)"), r"\1\2\3\4"),  # "năm 201 8", "/202 2"
    (re.compile(r"\b([Nn]gày|tháng) ([0-3]) (\d)(?= (?:tháng|năm)\b)"), r"\1 \2\3"),  # "ngày 0 6 tháng", "tháng 1 1 năm"
    (re.compile(r"\b([Nn]gày) ([0-3]) (\d)(?=/\d)"), r"\1 \2\3"),  # "ngày 3 0/12/2016"
    (re.compile(r"(/\d{1,2}/)([12]) ([09]\d{2})\b"), r"\1\2\3"),  # "30/12/2 016"
    (re.compile(r"(/)([12]) ([09]\d{2})\b"), r"\1\2\3"),  # "326/2 016"
    (re.compile(r"\b([Nn]ăm) ([12]) ([09]\d{2})\b"), r"\1 \2\3"),  # "năm 2 018"
    (re.compile(r"\b([Nn]gày) ([0-3]) (\d)(?=\s?-\s?\d)"), r"\1 \2\3"),  # "ngày 2 5-02-2013"
    (re.compile(r"\b(tháng) ([0-3]) (\d)(?= (?:\(|ngày\b))"), r"\1 \2\3"),  # "16 tuổi 01 tháng 1 4 ngày"
    (re.compile(r"\b([0-3]) (\d)(?= tuổi\b)"), r"\1\2"),  # "1 3 tuổi"
    (re.compile(r"\b(\d{1,2}) (\d)(/(?:19|20)\d\d)"), r"\1\2\3"),  # "32 6/2016" (số hiệu)
    (re.compile(r"\b(\d{1,2}/\d) (\d)(?=/(?:19|20)\d\d)"), r"\1\2"),  # "25/1 2/2017"
]


_SPLIT_ARTICLE = re.compile(r"\b([Đđ]iều) (\d{1,2}) (\d{1,2})(?![\d/])(?! (?:tháng|ngày|năm|người|bị|lần|giờ|phút|tuổi|đồng|%))")


def fix_split_articles(text: str) -> tuple[str, int]:
    """CB-D6: nối số điều luật bị tách đôi ("Điều 2 17" -> "Điều 217", "điều 5 1" -> "điều 51"); trả (văn bản, số chỗ sửa)."""
    return _SPLIT_ARTICLE.subn(lambda m: f"{m.group(1)} {m.group(2)}{m.group(3)}", text)


def fix_split_dates(text: str) -> tuple[str, int]:
    """CB-D4: ghép số năm / ngày / tháng bị tách chữ số ("năm 20 21" -> "năm 2021", "ngày 0 6 tháng" -> "ngày 06 tháng"); trả (chữ, số chỗ sửa)."""
    n = 0
    for pat, repl in _SPLIT_DATE:
        text, k = pat.subn(repl, text)
        n += k
    return text, n


def fix_tcvn3_fragments(line: str, vocab: frozenset[str]) -> tuple[str, int]:
    """
    CB-D5: đoạn chữ font TCVN3 lẫn trong dòng Unicode ("Toµ ¸n nh©n d©n huyÖn yªn Thµnh", "c¬ së cai nghiÖn"): đổi từng từ sang Unicode.
    Từ có ký tự TCVN3 chắc chắn (_TCVN3_STRONG) đổi khi kết quả là âm tiết có trong tập; từ chỉ có ký tự nhập nhằng (ë, õ, Ó, kể cả chữ Việt Unicode như "đã") chỉ đổi khi
    đứng sát (trong 2 từ) một từ đã đổi và bản gốc KHÔNG phải âm tiết còn bản đổi là âm tiết. Trả (dòng, số từ đã đổi).
    """
    if not (_TCVN3_STRONG & set(line)):
        return line, 0
    toks = line.split(" ")
    done = [None] * len(toks)

    def convert(tok: str) -> str | None:
        """Bản Unicode của từ nếu là âm tiết trong tập, ngược lại None."""
        core = tok.strip(_EDGE)
        if not core:
            return None
        new = tcvn3_to_unicode(core)
        return tok.replace(core, new, 1) if new != core and new.lower() in vocab else None

    for i, tok in enumerate(toks):
        if _TCVN3_STRONG & set(tok):
            done[i] = convert(tok)
    for _ in range(2):  # lan sang từ kế bên (lặp hai lượt để phủ khoảng cách 2 từ)
        for i, tok in enumerate(toks):
            if done[i] is None and _TCVN3_KEYS & set(tok) and any(done[j] for j in range(max(0, i - 1), min(len(toks), i + 2))) \
                    and tok.strip(_EDGE).lower() not in vocab:
                done[i] = convert(tok)
    n = sum(d is not None for d in done)
    return " ".join(d if d is not None else t for d, t in zip(done, toks)), n


def clean_page(page: str, vocab: frozenset[str] | None, stats: dict) -> str:
    """Làm sạch một trang (bước 2-4): trả "" nếu trang bị bỏ (font cũ không đọc được, lớp chữ rơi chữ / lệch dấu); đếm vào stats."""
    if is_tcvn3(page):
        fixed = fix_tcvn3(page)
        if fixed is None:
            stats["tcvn3_dropped"] = stats.get("tcvn3_dropped", 0) + 1
            return ""
        stats["tcvn3_fixed"] = stats.get("tcvn3_fixed", 0) + 1
        page = fixed
    elif is_vni_page(page):
        stats["vni_dropped"] = stats.get("vni_dropped", 0) + 1
        return ""
    page = fix_enye(page)
    if page.strip() and any(f in DEFECT_SIGNALS for f in page_flags(page_defects(page, vocab))):
        stats["defect_pages_dropped"] = stats.get("defect_pages_dropped", 0) + 1
        return ""
    if vocab:
        lines = []
        for ln in page.split("\n"):
            ln, k = fix_tcvn3_fragments(ln, vocab)
            stats["tcvn3_tokens"] = stats.get("tcvn3_tokens", 0) + k
            new, n = join_split_letters(ln, vocab)
            stats["joined"] = stats.get("joined", 0) + n
            lines.append(new)
        page = "\n".join(lines)
    page = _RECIPIENTS_INLINE.sub(r"\1\n", _RECIPIENTS_MID.sub(r"\n\1", page))
    page, n_art = fix_split_articles(page)
    stats["articles_fixed"] = stats.get("articles_fixed", 0) + n_art
    page, n = fix_split_dates(page)
    stats["dates_fixed"] = stats.get("dates_fixed", 0) + n
    return page


def clean_cbba(markdown: str, vocab: frozenset[str] | None) -> tuple[str, dict, dict]:
    """
    Làm sạch một bản án (bước 1-6 ở docstring module).

    Args:
        markdown: Cột `markdown` của ViLA.
        vocab:    Tập âm tiết tham chiếu (vi_corpus.common.garbled.load_vocab); None thì bỏ bước chữ tách và đo lệch dấu.

    Returns:
        (chữ sạch, stats làm sạch, đếm PII đã che).
    """
    pages = split_pages(markdown)
    stats: dict = {"pages": len(pages)}
    pages = [clean_page(p, vocab, stats) for p in pages]
    text, clean_stats = clean_anle_pages(pages)
    text, n_art2 = fix_split_articles(text)  # lượt hai: bước gộp khoảng trắng của anle làm lộ thêm chỗ tách ("năm  20 20" -> "năm 20 20")
    text, n_date2 = fix_split_dates(text)
    stats["articles_fixed"] = stats.get("articles_fixed", 0) + n_art2
    stats["dates_fixed"] = stats.get("dates_fixed", 0) + n_date2
    text, pii = mask_pii(text)
    text, n_more = _ID_MORE.subn(lambda m: m.group(1) + ID_TAG, text)
    text, n_hang = _ID_HANG.subn(lambda m: m.group(1) + ID_TAG, text)
    text, n_after = _ID_AFTER_TAG.subn(lambda m: m.group(1) + ID_TAG, text)
    if n_more + n_after + n_hang:
        pii["id"] = pii.get("id", 0) + n_more + n_after + n_hang
    return text, {**stats, **clean_stats}, pii
