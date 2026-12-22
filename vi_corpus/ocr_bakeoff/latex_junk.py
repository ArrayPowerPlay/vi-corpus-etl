"""
Nhận diện đầu ra OCR VLM bị hỏng ở "chế độ LaTeX" (GB-20): dòng chữ thường bọc trong $$\\text{...}$$, chữ giãn từng ký tự trong \\mathrm{} (thường mất dấu),
công thức bịa thay cho cả trang (vd \\frac{1}{\\sqrt{x}}). Dùng chung cho bộ chặn trang lúc chạy (vi_corpus.ocr_bakeoff.guard) và lượt kiểm tra
sau OCR của giáo trình (vi_corpus.giao_trinh.page_audit). Chỉ dựa vào chữ, không cần ảnh.
"""

import re
import unicodedata

from vi_corpus.pipeline.spans import strip_math_code

_DISPLAY = re.compile(r"\$\$(.*?)\$\$", re.DOTALL)
_TEXT_CMD = re.compile(r"\\(?:text|mathrm|mathbf|textbf|textit|operatorname|mbox)\s*\{")
_MATH_SIGN = re.compile(
    r"\\(?:frac|dfrac|sum|prod|int|oint|sqrt|lim|log|ln|exp|sin|cos|tan|alpha|beta|gamma|delta|Delta|epsilon|varepsilon|theta|lambda|mu|pi|"
    r"rho|sigma|Sigma|tau|phi|varphi|omega|Omega|cdot|times|div|pm|mp|le|ge|leq|geq|neq|approx|equiv|sim|infty|partial|nabla|to|rightarrow|"
    r"leftarrow|Rightarrow|Leftarrow|leftrightarrow|rightleftharpoons|longrightarrow|left|right|begin|end|overline|underline|vec|hat|bar|dot|"
    r"forall|exists|in|notin|subset|cup|cap|circ|degree|prime|ldots|cdots)\b|[=^_+<>|/*]|\d\s*[-−]\s*\d")
_MATHRM_SPACED = re.compile(r"\\(?:mathrm|text)\s*\{([^{}]{12,})\}")
_FAKE_FORMULA = re.compile(r"\\frac\s*\{\s*1\s*\}\s*\{\s*\\sqrt\s*\{\s*x\s*\}\s*\}")
TEXTWRAP_MIN_WORDS = 3  # khối $$ chỉ chữ phải có >= ngần này từ mới tính là "bọc chữ" (khối 1-2 từ như $$\text{kg}$$ bỏ qua)
TEXTWRAP_HARD_BLOCKS = 2  # >= ngần này khối bọc chữ trên một trang = hard
TEXTWRAP_HARD_SHARE = 0.2  # hoặc khối bọc chữ chiếm >= tỷ lệ này ký tự của trang
SPACED_MIN_TOKENS, SPACED_SINGLE_SHARE = 10, 0.8  # chữ giãn: >= 10 token trong một \mathrm{} và >= 80% là một ký tự
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def plain_text(text: str) -> str:
    """Bỏ lệnh LaTeX (\\frac, \\text...) và ký hiệu $ { } ~ ^ _ \\ khỏi chữ trang."""
    t = re.sub(r"\\[a-zA-Z]+", " ", text)
    return unicodedata.normalize("NFC", re.sub(r"[${}~^_\\&]", " ", t))


def plain_words(text: str) -> list[str]:
    """Các từ (cụm chữ cái) của trang sau khi bỏ lệnh LaTeX."""
    return WORD.findall(plain_text(text))


def is_math_block(inner: str) -> bool:
    """True nếu nội dung một khối $$ có lệnh / ký hiệu toán thật (bỏ \\text{}, \\mathrm{} trước khi xét)."""
    return bool(_MATH_SIGN.search(_TEXT_CMD.sub("{", inner)))


def latex_measures(text: str) -> dict:
    """
    Số đo cấu trúc LaTeX của một trang.

    Returns:
        dict: n_display (số khối $$), n_textwrap (khối $$ không có ký hiệu toán và >= TEXTWRAP_MIN_WORDS từ), textwrap_share (tỷ lệ ký tự
        của các khối đó), spaced (có \\mathrm / \\text chữ giãn từng ký tự), fake (có công thức bịa \\frac{1}{\\sqrt{x}}),
        latex_share (tỷ lệ ký tự không trắng nằm trong công thức, theo strip_math_code của pipeline).
    """
    n_display = n_wrap = wrap_chars = 0
    for m in _DISPLAY.finditer(text):
        n_display += 1
        inner = m.group(1)
        if not is_math_block(inner) and len(plain_words(inner)) >= TEXTWRAP_MIN_WORDS:
            n_wrap += 1
            wrap_chars += len(m.group(0))
    spaced = False
    for m in _MATHRM_SPACED.finditer(text):
        toks = m.group(1).replace("~", " ").replace("\\ ", " ").split()
        if len(toks) >= SPACED_MIN_TOKENS and sum(len(x) == 1 for x in toks) / len(toks) >= SPACED_SINGLE_SHARE:
            spaced = True
            break
    nonspace = len(re.sub(r"\s", "", text)) or 1
    prose = strip_math_code(text)
    return {"n_display": n_display, "n_textwrap": n_wrap, "textwrap_share": wrap_chars / max(len(text), 1), "spaced": spaced,
            "fake": bool(_FAKE_FORMULA.search(text)), "latex_share": 1 - len(re.sub(r"\s", "", prose)) / nonspace}


MATH_ONLY_MAX_WORDS = 3  # đầu ra có khối $$ mà phần chữ ngoài công thức < ngần này từ = cả trang thành công thức (thường là bịa)
FAKE_MAX_PROSE_WORDS = 30  # công thức bịa quen thuộc (\frac{1}{\sqrt{x}}) kèm < ngần này từ chữ thường = bịa


def latex_junk_reasons(text: str) -> list[str]:
    """
    Lý do bộ chặn trang (guard_page) cho đầu ra hỏng ở chế độ LaTeX, rỗng nếu không có.

    latex_text: >= TEXTWRAP_HARD_BLOCKS khối $$ chỉ chứa chữ thường (hoặc chiếm >= TEXTWRAP_HARD_SHARE ký tự); latex_spaced: chữ giãn từng ký tự
    trong \\mathrm{} / \\text{}; math_only: có khối $$ mà ngoài công thức gần như không có chữ; fake_formula: công thức bịa quen thuộc kèm rất ít chữ.
    Trang công thức thật bị bắt nhầm chỉ phải chạy lại ở tầng sau (prompt không LaTeX), không mất trang.
    """
    if "$" not in text and "\\" not in text:
        return []
    m = latex_measures(text)
    prose_words = len(plain_words(strip_math_code(text)))
    r = []
    if m["n_textwrap"] >= TEXTWRAP_HARD_BLOCKS or (m["n_textwrap"] and m["textwrap_share"] >= TEXTWRAP_HARD_SHARE):
        r.append("latex_text")
    if m["spaced"]:
        r.append("latex_spaced")
    if m["n_display"] and prose_words < MATH_ONLY_MAX_WORDS:
        r.append("math_only")
    if m["fake"] and prose_words < FAKE_MAX_PROSE_WORDS:
        r.append("fake_formula")
    return r
