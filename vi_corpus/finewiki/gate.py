"""
Cứu bài / đoạn `finewiki_vi` bị stage quality loại vì bảng và danh sách (WK-13, đọc tay mẫu 2026-12-08).

Hiện tượng (mẫu 5.000 bài: 417 / 6.035 đoạn bị loại, ~9,6% token không kể một bài rác): luật hình dạng viết cho văn bản web loại nội dung bách khoa thật:
- `lang_not_allowed`: tiểu sử tiếng Việt có bảng phim tên tiếng Anh ("Kevin Costner"), chi sinh vật có danh sách loài tên Latinh, xã Pháp có bảng dân số;
- `low_alpha`: bài sơ khai kèm bảng số (dân số, khí hậu, tỷ số);
- `repeated_ngrams`: bảng lịch thi đấu, bảng giải thưởng lặp tên giải.
Chủ dự án đã chốt giữ hết bảng (NS-80) và giữ bài sơ khai.

Cách làm: CHỈ xét đoạn đã bị band D (không bao giờ làm một đoạn đang được giữ thành bị loại). Chấm lại với các số đo hình dạng tính trên PHẦN VĂN XUÔI
(bỏ dòng bảng, tiêu đề, mục danh sách ngắn, khối mã); văn xuôi dưới PROSE_MIN_WORDS từ thì các số đo hình dạng không áp dụng. Ngôn ngữ ngoài
`allowed_langs` chỉ bị giữ nguyên (loại) khi đoạn có >= FOREIGN_MIN_WORDS từ văn xuôi không phải tiếng Việt và nhiều hơn số từ văn xuôi tiếng Việt
(bài chưa dịch). Văn xuôi ngoại ngữ = dòng không phải mục danh sách, có hư từ của tiếng Âu ("the", "of", "de", "und"...) hoặc phần lớn chữ không
phải Latinh; danh sách đơn vị phân loại / địa danh / tài liệu viết liền một đoạn không có hư từ nên không bị coi là chưa dịch. Số từ tối thiểu / tối đa, ký tự thay thế, ký tự vùng riêng vẫn tính trên cả đoạn.
Không cứu đoạn rác lặp ô: >= JUNK_DUP_SHARE số ký tự là ô giống hệt ô liền trước (ô gộp bung ra hàng loạt, vd bài kết quả giải LMHT) và văn xuôi
dưới JUNK_PROSE_WORDS từ (bài có phần mở đầu thật kèm một bảng ô gộp thì vẫn cứu).
Khi chấm lại, ngưỡng cứng rep_trigram nới lên PROSE_REP_HARD (danh sách hành chính lặp khuôn là nội dung; rep_trigram_raw >= 0,8 vẫn loại).
Đoạn được cứu mang reason code `structured_content` (không trừ điểm) để đếm và cân lại ở bước trộn.
"""

import re

from vi_corpus.pipeline.language import vi_diacritic_ratio

GATE_VERSION = "4"  # 4 = bỏ mã dò lỗi font PDF (lost_letters, reversed_text) khi chấm lại: Wikipedia không qua PDF ("tiền tố x- hoặc" bị coi là mất chữ ư / ơ);  3 = ngưỡng lặp trigram của văn xuôi khi chấm lại nới lên PROSE_REP_HARD;  2 = 2 = mục danh sách chỉ là dãy năm / số không tính vào văn xuôi
PROSE_REP_HARD = 0.7  # khi chấm lại: văn xuôi lặp khuôn thật ("16. Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của xã X và xã Y...", chú thích "^a Hãng X gửi và lấy hành lý ở nhà ga A...") có rep_trigram 0,5-0,6
PROSE_MIN_WORDS = 30  # văn xuôi ngắn hơn thì không đủ để đo hình dạng
FOREIGN_MIN_WORDS = 50  # số từ văn xuôi ngoại ngữ tối thiểu để coi là đoạn chưa dịch
FOREIGN_LINE_WORDS = 8  # dòng văn xuôi ngắn hơn không đủ để đoán tiếng
VI_LINE_DIACRITIC = 0.06  # tiếng Việt bình thường ~0,2-0,3 chữ có dấu / chữ cái; câu nhiều tên riêng vẫn trên 0,06
LIST_PROSE_WORDS = 15  # mục danh sách có từ ngần này từ có chữ cái là câu văn, tính vào văn xuôi
JUNK_DUP_SHARE = 0.4
JUNK_PROSE_WORDS = 80
DUP_CELL_CHARS = 4  # ô ngắn hơn ("0", "—", "Có") lặp là dữ liệu bình thường

_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s")
_CELL_SPLIT = re.compile(r"(?<!\\)\|")
_SHAPE_NEUTRAL = {"alpha": 1.0, "digit": 0.0, "symbol": 0.0, "upper": 0.0, "mean_word_len": 4.0, "rep_trigram": 0.0, "rep_trigram_raw": 0.0,
                  "dup_line": 0.0, "vi_diacritic": 1.0, "reversed_gain": 0.0}  # reversed_gain đo trên bảng tỷ số ("Ret", "DNS") báo nhầm
_FOREIGN_FUNCTION_WORDS = frozenset(
    "the of and to is was are were with that this which from his her their has have been for by as at on it its they he she "
    "le les des et est une du dans qui pour par sur avec el los las que con para por una del der die das und ist von mit ein eine den "
    "il lo gli che di è".split())
FOREIGN_WORD_SHARE = 0.12  # văn xuôi Anh / Pháp / Đức thường > 0,25 từ là hư từ


def prose_lines(text: str) -> list[str]:
    """Các dòng văn xuôi: không phải dòng bảng, tiêu đề, mục danh sách ngắn hay dòng trong khối mã."""
    out, in_code = [], False
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not stripped or stripped.startswith(("|", "#")):
            continue
        if _LIST_ITEM.match(line) and sum(any(c.isalpha() for c in w) for w in stripped.split()) < LIST_PROSE_WORDS:
            continue  # mục danh sách ngắn, hoặc dãy năm / số ("- Vô địch (23): 1951, 1952, ...")
        out.append(stripped)
    return out


def duplicate_cell_share(text: str) -> float:
    """Tỷ lệ ký tự của đoạn nằm trong ô bảng giống hệt ô liền trước trên cùng dòng (ô gộp bị bung ra)."""
    dup = 0
    for line in text.split("\n"):
        if not line.startswith("|"):
            continue
        prev = None
        for cell in _CELL_SPLIT.split(line)[1:-1]:
            cell = cell.strip()
            if cell == prev and len(cell) >= DUP_CELL_CHARS:
                dup += len(cell) + 3
            prev = cell
    return dup / len(text) if text else 0.0


def _is_running_text(line: str) -> bool:
    """Dòng là câu văn (đủ hư từ tiếng Âu) hoặc phần lớn chữ không phải Latinh, không phải một dãy tên riêng."""
    words = [w.strip(".,;:()\"'").lower() for w in line.split()]
    if sum(w in _FOREIGN_FUNCTION_WORDS for w in words) >= FOREIGN_WORD_SHARE * len(words):
        return True
    letters = [c for c in line if c.isalpha()]
    return bool(letters) and sum(ord(c) > 0x370 and not 0x1E00 <= ord(c) <= 0x1EFF for c in letters) > 0.5 * len(letters)


def is_foreign(lines: list[str]) -> bool:
    """Đoạn có văn xuôi ngoại ngữ đáng kể (>= FOREIGN_MIN_WORDS từ và nhiều hơn văn xuôi tiếng Việt)."""
    vi = foreign = 0
    for line in lines:
        n = len(line.split())
        if vi_diacritic_ratio(line) >= VI_LINE_DIACRITIC:
            vi += n
        elif n >= FOREIGN_LINE_WORDS and not _LIST_ITEM.match(line) and _is_running_text(line):
            foreign += n
    return foreign >= FOREIGN_MIN_WORDS and foreign > vi


def gated_view(text: str, metrics: dict, lang: str | None, allowed: tuple[str, ...], measure) -> tuple[dict, str | None] | None:
    """
    Số đo và ngôn ngữ để chấm lại một đoạn đã bị loại (xem docstring module).

    Args:
        text:    Văn bản của đoạn.
        metrics: Số đo thô của cả đoạn.
        lang:    Ngôn ngữ của stage language.
        allowed: Ngôn ngữ hồ sơ cho phép.
        measure: Hàm tính số đo thô của một văn bản (quality.compute_metrics).

    Returns:
        (số đo thay thế, ngôn ngữ thay thế), hoặc None nếu đoạn không được cứu (rác lặp ô).
    """
    lines = prose_lines(text)
    prose = "\n".join(lines)
    if len(prose.split()) < JUNK_PROSE_WORDS and duplicate_cell_share(text) >= JUNK_DUP_SHARE:
        return None
    if len(prose.split()) >= PROSE_MIN_WORDS:
        shape = measure(prose)
        view = {**metrics, **{k: shape[k] for k in _SHAPE_NEUTRAL}}
    else:
        view = {**metrics, **_SHAPE_NEUTRAL}
    view.update(hyphen_lost=0, reversed_gain=0.0)  # dò lỗi font PDF / OCR: Wikipedia không qua PDF ("tiền tố x- hoặc" bị coi là mất ư / ơ)
    if lang not in allowed and lang != "und" and not is_foreign(lines):
        lang = allowed[0]
    return view, lang
