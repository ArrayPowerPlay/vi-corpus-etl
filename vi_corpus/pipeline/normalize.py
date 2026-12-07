"""
Stage prepare, bước 1 (normalize) và đếm từ / token: chỉ chuẩn hóa Unicode và khoảng trắng, không sửa nội dung.

Theo nguyên tắc "không sửa nội dung" của docs/design/PIPELINE.md: không paraphrase, không sửa số liệu / tên / chính tả.
Việc làm: NFC, bỏ ký tự điều khiển và ký tự vô hình (zero-width, BOM, soft hyphen), đổi mọi loại khoảng trắng Unicode
về dấu cách, gộp dấu cách thừa, gộp dòng trống thừa. Vị trí dấu thanh (hòa / hoà) giữ nguyên.
Chữ "ƣ" / "Ƣ" (U+01A3 / U+01A2, chữ OI của bảng chữ Latinh mở rộng) mà phông Việt cũ dùng thay cho "ư" / "Ư" ("đƣợc", "Hƣng Yên") đổi về "ư" / "Ư" (J-37 E1): chữ này không có trong tiếng Việt;
đo trên 10.000 đoạn VJOL (79 bài, 1.230 chỗ), mọi từ đổi ra đều là âm tiết thật trong syllables.json.
Chữ "ñ" / "Ñ" đứng đầu từ, kế sau là nguyên âm, trong văn bản tiếng Việt, đổi về "đ" / "Đ" (GT-10, font VNI ánh xạ đ sang ñ:
"Nồng ñộ" -> "Nồng độ"); xem fix_n_tilde. Tên riêng có ñ giữa từ (Peña) và văn bản không phải tiếng Việt giữ nguyên.
Ký tự vùng riêng của font Symbol (U+F020-U+F0FE) đổi về Unicode bằng vi_corpus.pipeline.symbol_font (J-22 (4)): "" -> "±", "" -> "α".
Văn bản có code (vi_corpus.pipeline.lines.has_code, chạy trên text CÒN thụt lề) giữ khoảng trắng đầu dòng (C-09): thụt lề
là cú pháp của Python; chỉ gộp khoảng trắng giữa dòng và bỏ khoảng trắng cuối dòng. Văn bản khác bỏ cả khoảng trắng đầu dòng.
Việc bỏ tiêu đề / số trang của sách đã làm ở ingest (clean_pages); xoá dòng lặp ở vi_corpus.pipeline.lines.
Đếm token bằng vi_corpus.pipeline.tokens (tokenizer Qwen3 mặc định, D-01); word_count là số từ tách bằng khoảng trắng.
"""

import re
import unicodedata

from vi_corpus.pipeline.lines import has_code
from vi_corpus.pipeline.symbol_font import map_symbol_font
from vi_corpus.pipeline.tokens import TokenCounter

NORMALIZER_VERSION = "5"  # 2 = giữ thụt lề cho văn bản có code (C-09); 3 = đổi ký tự font Symbol về Unicode (J-22 (4)); 4 = đổi "ƣ" thành "ư" (J-37 E1); 5 = đổi "ñ" đầu từ thành "đ" trong văn bản tiếng Việt (GT-10)
_OI_TO_U = str.maketrans({"ƣ": "ư", "Ƣ": "Ư"})  # U+01A3 / U+01A2 -> ư / Ư
_SPACES = re.compile(r"[ \t]+")
_INDENT = re.compile(r"^[ \t]*")
_BLANK_LINES = re.compile(r"\n{3,}")


def _viet_chars() -> tuple[frozenset[str], str]:
    """
    Dựng hai tập chữ từ bảng Unicode (một lần lúc nạp module).

    Returns:
        (chữ chỉ có trong tiếng Việt, chuỗi nguyên âm tiếng Việt dùng trong lớp ký tự regex). Chữ "chỉ có trong tiếng Việt":
        đ / Đ và chữ mang dấu móc (ơ ư), dấu mũ ngược (ă), dấu chấm dưới (ạ), dấu hỏi (ả); tiếng Tây Ban Nha, Pháp, Bồ Đào Nha
        không dùng các dấu này, nên đếm chúng để nhận ra văn bản tiếng Việt mà không nhầm với tên riêng có ñ.
    """
    only, vowels = set("đĐ"), set()
    for cp in range(0xC0, 0x1EFA):
        ch = chr(cp)
        decomposed = unicodedata.normalize("NFD", ch)
        if decomposed[0] in "aeiouyAEIOUY":
            vowels.add(ch)
            if any(m in decomposed[1:] for m in ("̛", "̆", "̣", "̉")):
                only.add(ch)
    vowels.update("aeiouyAEIOUY")
    return frozenset(only), "".join(sorted(vowels))


_VI_ONLY, _VI_VOWELS = _viet_chars()
_N_TILDE_START = re.compile(r"(?<![^\W\d_])([ñÑ])(?=[" + _VI_VOWELS + "])")  # ñ đứng đầu từ (không sau chữ cái), kế sau là nguyên âm
_N_TILDE_MIN_VI = 20  # số chữ chỉ-có-trong-tiếng-Việt tối thiểu để coi cả văn bản là tiếng Việt
_N_TILDE_MIN_RATIO = 0.01  # và chúng chiếm ít nhất 1% số ký tự của văn bản


def fix_n_tilde(text: str) -> tuple[str, int]:
    """
    Đổi "ñ" / "Ñ" thành "đ" / "Đ" khi font Việt cũ (VNI) ánh xạ đ sang ñ ("Nồng ñộ hạt dẫn" -> "Nồng độ hạt dẫn").

    Ba điều kiện cùng lúc để không đụng tên riêng (Peña, España, señor): (1) cả văn bản là tiếng Việt, nhận bằng số chữ
    chỉ có trong tiếng Việt (>= 20 và >= 1% ký tự); (2) ñ đứng đầu từ, vì đ chỉ là phụ âm đầu của âm tiết, "ñ" giữa
    từ (Peña) giữ nguyên; (3) kế sau là một nguyên âm. Văn bản không có ñ thì trả về ngay.

    Returns:
        (text mới, số chữ đã đổi).
    """
    if "ñ" not in text and "Ñ" not in text:
        return text, 0
    n_vi = sum(1 for ch in text if ch in _VI_ONLY)
    if n_vi < _N_TILDE_MIN_VI or n_vi < _N_TILDE_MIN_RATIO * len(text):
        return text, 0
    return _N_TILDE_START.subn(lambda m: "đ" if m.group(1) == "ñ" else "Đ", text)


def _normalize(text: str) -> tuple[str, bool, int]:
    """Chuẩn hóa một văn bản (xem docstring module). Returns (text mới, có giữ thụt lề vì là code không, số chữ ñ đã đổi thành đ)."""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n").translate(_OI_TO_U))
    text, n_tilde = fix_n_tilde(text)
    text = map_symbol_font(text)[0]
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch in "\n\t":
            out.append(ch)
        elif cat in ("Cc", "Cf"):  # điều khiển, zero-width, BOM, soft hyphen
            continue
        elif cat in ("Zs", "Zl", "Zp"):
            out.append(" ")
        else:
            out.append(ch)
    text = "".join(out)
    keep_indent = has_code(text)  # C-09: nhận diện trên text còn thụt lề, trước khi gộp khoảng trắng
    lines = []
    for line in text.split("\n"):
        indent = _INDENT.match(line).group() if keep_indent else ""
        body = _SPACES.sub(" ", line).strip()
        lines.append(indent + body if body else "")
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip("\n"), keep_indent, n_tilde


def normalize_text(text: str) -> str:
    """
    Chuẩn hóa một văn bản (xem docstring module). Giữ ngắt dòng; kết quả không có khoảng trắng cuối dòng, không có dòng
    trống đầu / cuối, và không có khoảng trắng đầu dòng trừ khi văn bản có code (C-09).

    Ví dụ: "Việt" (chữ + dấu rời) -> "Việt" (NFC); "a​b" -> "ab"; "a  b" -> "a b".
    """
    return _normalize(text)[0]  # phần tử đầu của bộ ba (text, giữ thụt lề, số ñ đã đổi)


def set_counts(rows: list[dict], counter: TokenCounter) -> None:
    """Điền char_count, word_count, token_count của các bản ghi từ text hiện tại (sửa tại chỗ, đếm token theo lô)."""
    tokens = counter.count_batch([row["text"] or "" for row in rows])
    for row, n in zip(rows, tokens):
        text = row["text"] or ""
        row["char_count"] = len(text)
        row["word_count"] = len(text.split())
        row["token_count"] = n


def normalize_rows(rows: list[dict]) -> tuple[list[dict], dict]:
    """
    Chuẩn hóa text của mọi bản ghi (sửa tại chỗ, source_sha256 vẫn là của text gốc để truy vết).

    Returns:
        (rows, thống kê: số ký tự trước / sau, số bản ghi bị đổi, số bản ghi giữ thụt lề vì có code).
    """
    before = after = changed = indented = symbols = n_tilde = 0
    for row in rows:
        old = row["text"] or ""
        symbols += map_symbol_font(old)[1]
        row["text"], keep_indent, fixed = _normalize(old)
        before, after = before + len(old), after + len(row["text"])
        changed += old != row["text"]
        indented += keep_indent
        n_tilde += fixed
    return rows, {"chars_before": before, "chars_after": after, "rows_changed": changed,
                  "indent_kept_docs": indented, "symbol_chars": symbols, "n_tilde_fixed": n_tilde,
                  "normalizer_version": NORMALIZER_VERSION}
