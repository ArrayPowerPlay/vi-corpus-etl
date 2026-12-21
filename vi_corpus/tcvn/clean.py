"""
Làm sạch chữ `vn_text` của tiêu chuẩn / quy chuẩn kỹ thuật (TV-01), áp dụng lúc sinh bản ghi, không ghi vào raw.

`vn_text` là chữ trích từ PDF / Word của tiêu chuẩn (ngắt dòng cứng theo khổ giấy, dòng "..." thay cho hình / bảng, chữ cái bị tách khỏi âm tiết) và, ở ~2% văn bản,
còn dính chữ của khung trang web thuvienphapluat.vn (hộp đăng nhập, "Văn bản liên quan", nút bấm). Các bước theo thứ tự, mỗi bước đếm vào `stats`:
1. Chuẩn hoá NFC, đổi khoảng trắng lạ, bỏ ký tự điều khiển.
2. TV-D1 khung web: cắt từ dấu hiệu khung web ĐẦU TIÊN tới hết (`_FURNITURE`); phần sau thường là khối bản sao của chính văn bản kèm khung lặp lại.
3. TV-D2 câu mời đăng nhập chen giữa thân bài ("Hãy đăng nhập ... xem toàn bộ văn bản tiếng Anh", "Bạn phải đăng nhập ... TVPL Pro ... ĐT ..."), kể cả số điện thoại của trang.
4. TV-D3 dòng "..." (chỗ hình / bảng bị mất), dòng chấm dẫn của mục lục.
5. TV-D4 mục lục: tiêu đề "MỤC LỤC" và các mục liền sau.
6. TV-D5 chữ tách: ghép "v ớ i" -> "với", "Ph ươ ng" -> "Phương" khi phần ghép là âm tiết thật còn ít nhất một mảnh không phải âm tiết.
7. TV-D6 ghép dòng ngắt cứng thành đoạn; dòng giống ô bảng (chỉ số / ngắn) đứng riêng.
   Ô bảng liền nhau (số / ký hiệu ngắn) nối bằng một "\n" (không dòng trống) để bước `prepare` nhận ra là bảng và không xoá dòng số trơn (A2 của soát lại).
8. TV-D7 font hỏng: văn bản có nhiều chữ "ð" (font cũ giải mã sai "đ", kéo theo "ý" / "õ" lệch) bị bỏ cả văn bản (`eth_garbled`).
"""

import re
import unicodedata

CLEAN_VERSION = "7"  # đổi khi sửa luật ở file này để ingest chạy lại

ETH_MIN, ETH_RATE = 20, 0.002  # chữ "ð" (Ả Rập / Iceland) chỉ là nội dung thật khi hiếm: văn bản có >= 20 chữ và > 0,2% số ký tự là font hỏng
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u00ad\u200b-\u200f\u2060\ufeff]")
_SPACES = re.compile(r"[ \t\xa0\u2000-\u200a\u202f]+")
_FURNITURE = re.compile(
    r"Lưu trữ\s+Ghi chú\s+Ý kiến|Bạn Chưa Đăng Nhập Thành Viên|Bạn Đang Đăng Nhập Thành Viên|FILE ĐƯỢC ĐÍNH KÈM THEO VĂN BẢN|FILE ATTACHED TO DOCUMENT"
    r"|MỤC LỤC VĂN BẢN\s+In mục lục|Hỏi đáp pháp luật\s+Pháp Luật Thuế")
_LOGIN = re.compile(
    r"(?:Hãy\s+)?đăng\s+nhập\s+hoặc\s+đăng\s+ký\s+Thành\s+[Vv]iên[^.\n]*\.?"
    r"|Bạn\s+phải\s+đăng\s+nhập\s+hoặc\s+đăng\s+ký\s+Thành\s+Viên[^.\n]*\.(?:\s*Mọi\s+chi\s+tiết\s+xin\s+liên\s+hệ:?\s*ĐT:?\s*[\d() .]+(?:DĐ:?\s*[\d() .]+)?)?"
    r"|Mọi\s+chi\s+tiết\s+xin\s+liên\s+hệ:?\s*ĐT:?\s*[\d() .]+(?:DĐ:?\s*[\d() .]+)?(?=\s|$)", re.IGNORECASE)
_INLINE_DOTS = re.compile(r"(?:(?<=\s)|^)(?:\.\.\.|…)(?:\s+(?:\.\.\.|…))+(?=\s|$)")  # chuỗi "... ... ..." giữa dòng (chỗ bảng bị mất)
_DOTS_LINE = re.compile(r"^[\s.…·_\-–—]{2,}$")  # "...", ". . .", "……", "-----"
_LEADER = re.compile(r"\.{4,}|…{2,}|(?:\. ){5,}")  # chấm dẫn của mục lục / chỗ điền
_LEADER_TAIL = re.compile(r"(?:\.{4,}|…{2,}|(?:\. ){5,})\s*\d{0,4}\s*$")
_TOC_HEAD = re.compile(r"^(?:MỤC\s+LỤC|Mục\s+lục|NỘI\s+DUNG|CONTENTS|TABLE\s+OF\s+CONTENTS)\s*$")
_TOC_ENTRY = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s|[IVXL]+[.)]?\s|Phụ\s+lục|PHỤ\s+LỤC|Lời\s+(?:nói\s+đầu|giới\s+thiệu)|Thư\s+mục|Tài\s+liệu|PHẦN|Phần|CHƯƠNG|Chương|Mục\s|Bảng|Hình|Annex|Foreword|Introduction|[A-Z]\.\d)", re.IGNORECASE)
_VOWELS = frozenset("aăâeêioôơuưyáàảãạắằẳẵặấầẩẫậéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")
_TOKEN = re.compile(r"([^\w]*)([^\W\d_]+)([^\w]*)")
_LIST_START = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?\s|[a-zđ]\)\s|[-•+*−–]\s|[IVX]+[.)]\s|Phụ lục|CHÚ THÍCH|CHÚ DẪN|Ví dụ|VÍ DỤ|Bảng\s|Hình\s|[A-Z]\.\d)")
_SENTENCE_END = (".", ":", ";", "?", "!", "”", '"')
_CELL = re.compile(r"^[\d\s.,;:%±+\-−–/()^=<>≤≥×*°]{1,24}$|^\S{1,3}$")  # ô số liệu / ký hiệu ngắn của bảng bị rã


def _is_caps(line: str) -> bool:
    """Dòng chữ hoa (>= 2 chữ cái, không có chữ thường): tiêu đề / số hiệu."""
    letters = [c for c in line if c.isalpha()]
    return len(letters) >= 2 and not any(c.islower() for c in letters)


def cut_furniture(text: str) -> tuple[str, int]:
    """TV-D1: cắt từ dấu hiệu khung web đầu tiên tới hết; trả (chữ còn lại, số ký tự bị cắt)."""
    m = _FURNITURE.search(text)
    return (text[:m.start()], len(text) - m.start()) if m else (text, 0)


_SYLLABLE = re.compile(r"^(?:ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdđghklmnpqrstvx])?[aăâeêioôơuưy]{1,3}(?:ch|ng|nh|[cmnpt])?$")


def is_syllable(token: str) -> bool:
    """Chữ có đúng cấu trúc một âm tiết tiếng Việt (phụ âm đầu + nguyên âm + phụ âm cuối, bỏ dấu thanh); chặn các ghép nhầm ("cóthể", "sửdụng", "giant") mà tập âm tiết tham chiếu (có nhiễu từ web) lọt."""
    base = "".join(c for c in unicodedata.normalize("NFD", token.lower()) if unicodedata.category(c) != "Mn")  # bỏ dấu thanh và nốt mũ / móc: đủ để kiểm cấu trúc
    return bool(_SYLLABLE.match(base.replace("đ", "d")))


def _bad(token: str, vocab: frozenset[str]) -> bool:
    """Mảnh không thể là một âm tiết: không có nguyên âm hoặc không có trong tập âm tiết."""
    low = token.lower()
    return low not in vocab or not (_VOWELS & set(low))


def _merge_ok(ms: list, vocab: frozenset[str]) -> bool:
    """Các token liền nhau `ms` (kết quả của `_TOKEN`) có ghép được thành một âm tiết không: dấu câu chỉ ở đầu mảnh đầu / đuôi mảnh cuối, kết quả có trong `vocab` và đúng cấu trúc
    âm tiết, ít nhất một mảnh không phải âm tiết, và mảnh cuối viết hoa không dính vào mảnh trước viết thường ("o C" = độ C)."""
    if any(m is None for m in ms) or any(m.group(1) for m in ms[1:]) or any(m.group(3) for m in ms[:-1]):
        return False
    pieces = [m.group(2) for m in ms]
    merged = "".join(pieces)
    low = merged.lower()
    return (low in vocab and is_syllable(merged) and bool(_VOWELS & set(low)) and any(_bad(p, vocab) for p in pieces)
            and not (pieces[-1][0].isupper() and pieces[0][-1].islower()))


def _stray(tok: str, m, vocab: frozenset[str]) -> bool:
    """Token đứng riêng mà trông như mảnh âm tiết còn sót (chữ cái, <= 3 ký tự, không phải âm tiết có nghĩa): bị phạt khi chọn cách ghép."""
    return m is not None and len(m.group(2)) <= 3 and _bad(m.group(2), vocab)


def join_split_letters(line: str, vocab: frozenset[str], max_pieces: int = 4) -> tuple[str, int]:
    """
    TV-D5: ghép các mảnh âm tiết bị tách bởi dấu cách ("v ớ i" -> "với", "ti ê u" -> "tiêu"). Quy hoạch động trên các token của dòng: mỗi cách chia là dãy token đứng riêng hoặc nhóm
    2..`max_pieces` token liền nhau ghép được (`_merge_ok`); chọn cách chia ít mảnh sót nhất (`_stray`), hoà thì ít lần ghép hơn. Nhờ vậy "đ ộ t í nh" thành "độ tính" chứ không phải "đột í nh"
    như khi ghép tham lam nhóm dài trước.

    Returns:
        (dòng đã ghép, số lần ghép).
    """
    toks = line.split(" ")
    n = len(toks)
    parsed = [_TOKEN.fullmatch(t) for t in toks]
    if not any(p is not None and _bad(p.group(2), vocab) and len(p.group(2)) <= 2 for p in parsed):
        return line, 0  # không có mảnh nghi ngờ: khỏi quy hoạch
    inf = float("inf")
    best = [inf] * (n + 1)
    back: list[int] = [0] * (n + 1)
    best[0] = 0.0
    for i in range(n):
        if best[i] == inf:
            continue
        cost = best[i] + (1.0 if _stray(toks[i], parsed[i], vocab) else 0.0)
        if cost < best[i + 1]:
            best[i + 1], back[i + 1] = cost, i
        if parsed[i] is None:
            continue
        for j in range(i + 2, min(n, i + max_pieces) + 1):
            if _merge_ok(parsed[i:j], vocab):
                cost = best[i] + 0.01
                if cost < best[j]:
                    best[j], back[j] = cost, i
    pieces_idx, k = [], n
    while k > 0:
        pieces_idx.append((back[k], k))
        k = back[k]
    out, joined = [], 0
    for a, b in reversed(pieces_idx):
        if b - a == 1:
            out.append(toks[a])
        else:
            ms = parsed[a:b]
            out.append(ms[0].group(1) + "".join(m.group(2) for m in ms) + ms[-1].group(3))
            joined += 1
    return " ".join(out), joined


def drop_toc(lines: list[str], stats: dict) -> list[str]:
    """TV-D4: bỏ tiêu đề mục lục và các dòng giống mục (số thứ tự / Phụ lục / ... hoặc dòng ngắn tiếp nối) liền sau, cho tới dòng đầu tiên không giống mục."""
    out, i = [], 0
    while i < len(lines):
        if _TOC_HEAD.match(lines[i]):
            j = i + 1
            while j < len(lines) and (_TOC_ENTRY.match(lines[j]) or (len(lines[j]) <= 70 and lines[j][:1].islower())):
                j += 1
            stats["toc_lines"] = stats.get("toc_lines", 0) + (j - i)
            i = j
            continue
        out.append(lines[i])
        i += 1
    return out


def join_paragraphs(lines: list[str]) -> str:
    """TV-D6: ghép dòng ngắt cứng thành đoạn (đoạn cách nhau một dòng trống); dòng giống ô bảng và dòng bắt đầu mục / danh sách đứng riêng; dòng chữ hoa liền nhau (tiêu đề) ghép với nhau."""
    paras: list[str] = []
    for line in lines:
        if not paras:
            paras.append(line)
            continue
        prev = paras[-1]
        last = prev.rsplit("\n", 1)[-1]
        if _is_caps(line) and _is_caps(last) and not prev.endswith(_SENTENCE_END):
            paras[-1] = prev + " " + line
        elif _CELL.match(line) and _CELL.match(last):
            paras[-1] = prev + "\n" + line  # ô bảng liền nhau: một khối, không dòng trống (để nhận ra bảng)
        elif (_LIST_START.match(line) or _is_caps(line) or _is_caps(last) or _CELL.match(line) or _CELL.match(last)
              or (prev.endswith(_SENTENCE_END) and line[0].isupper())):
            paras.append(line)
        else:
            paras[-1] = prev + " " + line
    return "\n\n".join(paras)


def clean_tcvn(text: str, vocab: frozenset[str] | None) -> tuple[str, dict]:
    """
    Làm sạch một tiêu chuẩn (bước 1-7 ở docstring module).

    Args:
        text:  Cột `vn_text`.
        vocab: Tập âm tiết tham chiếu (vi_corpus.common.garbled.load_vocab); None thì bỏ bước ghép chữ tách.

    Returns:
        (chữ sạch, stats làm sạch).
    """
    stats: dict = {}
    text = _CTRL.sub("", unicodedata.normalize("NFC", text or ""))
    text = text.replace("Ð", "Đ")  # font cũ dùng "Ð" (U+00D0) thay cho "Đ" ("Ðiều", "QÐ"): đổi trước khi đếm font hỏng
    eth = text.count("ð")
    if eth >= ETH_MIN and eth / max(1, len(text)) > ETH_RATE:  # TV-D7: font cũ giải mã sai ("ð ýờ ng" = "đường"): cả văn bản hỏng, bỏ
        return "", {"eth_garbled": eth}
    text, cut = cut_furniture(text)
    if cut:
        stats["web_cut_chars"] = cut
    text, n_login = _LOGIN.subn("", text)
    text = _INLINE_DOTS.sub(" ", text)
    if n_login:
        stats["login_removed"] = n_login
    lines = []
    for ln in text.split("\n"):
        ln = _SPACES.sub(" ", ln).strip()
        if not ln:
            continue
        if _DOTS_LINE.match(ln):
            stats["dots_lines"] = stats.get("dots_lines", 0) + 1
            continue
        if _LEADER.search(ln):
            if _LEADER_TAIL.search(ln):  # mục của mục lục: "1. Phạm vi ........ 5"
                stats["leader_lines"] = stats.get("leader_lines", 0) + 1
                continue
            ln = _LEADER.sub(" … ", ln)  # chỗ điền của biểu mẫu: giữ phần chữ
            ln = _SPACES.sub(" ", ln).strip()
        lines.append(ln)
    lines = drop_toc(lines, stats)
    if vocab:
        fixed = []
        for ln in lines:
            new, n = join_split_letters(ln, vocab)
            stats["joined"] = stats.get("joined", 0) + n
            fixed.append(new)
        lines = fixed
    return join_paragraphs(lines), stats
