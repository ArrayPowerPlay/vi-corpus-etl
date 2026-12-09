"""
Bố cục trang sách stbook đọc từ ẢNH trang (ST-01, ST-02 trong docs/project/TASKS.md mục M): vị trí gạch ngang ngăn thân bài với chú
thích cuối trang và các dòng chữ (toạ độ, bề rộng). Pipeline không mở PDF: bố cục được tính một lần cho mỗi cuốn bằng
scripts/stbook/build_layout.py, ghi vào interim/stbook_layout/<danh-mục>/<product_id>.json, ingest chỉ đọc file đó.

Ảnh trang: PDF stbook mỗi trang là một ảnh JPEG; lấy thẳng ảnh đó và giải mã thu nhỏ (nhanh hơn dựng trang nhiều lần), đưa về chiều
cao HEIGHT điểm ảnh để mọi ngưỡng tính theo điểm ảnh dùng chung được cho mọi khổ sách. Trang không phải một ảnh thì dựng trang.

Toạ độ trong file bố cục là số nguyên điểm ảnh của ảnh đã đưa về chiều cao HEIGHT (bề ngang ghi ở khoá "w").
"""

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

LAYOUT_VERSION = "5"  # 5 = lề theo phân vị, gạch thẳng lề các dòng dưới nó; 4 = ghi mọi gạch ("rules"); 2 = gạch dài cả bề ngang (_wide_rule_ok), viền gạch mờ; 3 = viền mờ ngay trên / dưới gạch; đổi cách dò gạch / dòng thì tăng, file cũ bị tính lại và ingest chạy lại
LAYOUT_DIR = "interim/stbook_layout"
HEIGHT = 1400  # chiều cao ảnh trang khi phân tích
DARK = 150  # độ xám dưới mức này coi là mực (chữ)
FAINT = 205  # gạch chú thích in mờ (xám nhạt) vẫn tính là mực khi dò gạch
MIN_WIDTH, MAX_WIDTH = 0.08, 0.55  # bề dài gạch so với bề ngang vùng chữ
RULE_MAX_THICK = 4  # gạch dày tối đa (điểm ảnh, ở HEIGHT)
RULE_GAP = 3  # số hàng trống tối thiểu ngay trên và ngay dưới gạch
LINE_MIN_ROWS = 4  # một dòng chữ cao tối thiểu chừng này hàng điểm ảnh


def page_image(doc, index: int) -> Image.Image:
    """Ảnh xám của một trang PDF, chiều cao HEIGHT. Trang là đúng một ảnh JPEG thì giải mã thu nhỏ ảnh đó, không dựng trang."""
    page = doc[index]
    images = page.get_images()
    if len(images) == 1 and images[0][-1] == "DCTDecode":
        data = doc.extract_image(images[0][0])["image"]
        img = Image.open(io.BytesIO(data))
        img.draft("L", (img.width * HEIGHT // max(img.height, 1) + 1, HEIGHT))
        img = img.convert("L")
        # ảnh có thể xoay so với trang; đúng chiều nếu tỷ lệ khớp khổ trang
        rect = page.rect
        if (img.width > img.height) != (rect.width > rect.height):
            img = img.rotate(-page.rotation or 90, expand=True)
    else:
        zoom = HEIGHT / max(page.rect.height, 1)
        import pymupdf

        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    if img.height != HEIGHT:
        img = img.resize((max(1, round(img.width * HEIGHT / img.height)), HEIGHT), Image.BILINEAR)
    return img


def text_lines(ink: np.ndarray) -> list[list[int]]:
    """
    Các dòng chữ của trang: dải hàng liền có mực (>= LINE_MIN_ROWS hàng), mỗi dòng [y0, y1, x0, x1] (y1, x1 không tính).
    Hàng chỉ có vài điểm mực (bụi, mép ảnh) không tính.
    """
    height, width = ink.shape
    counts = ink.sum(1)
    has = counts > max(2, width * 0.004)
    lines, y = [], 0
    while y < height:
        if not has[y]:
            y += 1
            continue
        y0 = y
        while y < height and has[y]:
            y += 1
        if y - y0 >= LINE_MIN_ROWS:
            cols = np.where(ink[y0:y].any(0))[0]
            lines.append([int(y0), int(y), int(cols[0]), int(cols[-1]) + 1])
    return lines


WIDE_MIN_Y = 0.4  # gạch dài gần cả bề ngang vùng chữ chỉ xét ở phần dưới trang


def _wide_rule_ok(lines: list[list[int]], y: int, height: int) -> bool:
    """
    Gạch dài gần hết bề ngang (kiểu sách Mác - Ăngghen Toàn tập) dễ nhầm với viền bảng / gạch chân tiêu đề, nên chỉ nhận khi nằm ở
    phần dưới trang và trên gạch có ít nhất 3 dòng chữ. Phần ghép chữ (vi_corpus.stbook.clean.split_by_rule) đòi chặt hơn với gạch dài
    (phần cắt phải mở đầu bằng dấu chú). Cỡ chữ (chiều cao dòng) không phân biệt được: dấu tiếng Việt làm dòng chú thích cao gần bằng
    dòng thân bài.
    """
    return y >= height * WIDE_MIN_Y and sum(1 for ln in lines if ln[1] <= y) >= 3


def _aligned(start: int, left: int, lines: list[list[int]], y: int, span: int) -> bool:
    """Gạch bắt đầu sát lề trái vùng chữ, hoặc sát lề trái của các dòng ngay dưới nó (trang thân bài là khối trích dẫn thụt lề)."""
    below = [ln[2] for ln in lines if ln[0] > y][:3]
    return abs(start - left) <= span * 0.06 or bool(below) and abs(start - min(below)) <= span * 0.06


def find_rules(gray: np.ndarray, lines: list[list[int]]) -> list[list[int]]:
    """
    Gạch chú thích thấp nhất của trang: đoạn mực liền, mảnh, dài MIN_WIDTH..MAX_WIDTH bề ngang vùng chữ (hoặc gần cả bề ngang khi
    _wide_rule_ok), bắt đầu sát lề trái vùng chữ, phần còn lại của hàng trống, trên dưới trống, và có ít nhất một dòng chữ phía dưới (gạch dưới cùng trang không tính).

    Returns:
        Mọi gạch đạt điều kiện, từ trên xuống, mỗi gạch [y, x0, x1] (sách có hai tầng chú thích, như Lênin Toàn tập: chú thích của
        tác giả dưới gạch ngắn, chú thích của người dịch dưới gạch dài).
    """
    ink = gray < FAINT
    height, width = ink.shape
    body = [ln for ln in lines if ln[1] - ln[0] >= LINE_MIN_ROWS + 2]
    if not body:
        return []
    # lề vùng chữ: phân vị 10 / 90 (trung vị lệch khi trang có nhiều dòng ngắn căn giữa hoặc khối trích dẫn thụt lề)
    left = int(np.percentile([ln[2] for ln in body], 10))
    right = int(np.percentile([ln[3] for ln in body], 90))
    span = max(right - left, width // 3)
    found: list[list[int]] = []
    y = int(height * 0.12)
    while y < int(height * 0.96):
        row = ink[y]
        if row.sum() < span * MIN_WIDTH:
            y += 1
            continue
        edges = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
        starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
        k = (ends - starts).argmax()
        start, end = int(starts[k]), int(ends[k])
        thick = 1
        while thick <= RULE_MAX_THICK and y + thick < height and ink[y + thick, start:end].mean() > 0.25:  # cả hàng viền mờ (khử răng cưa)
            thick += 1
        size = end - start
        ok = ((span * MIN_WIDTH <= size <= span * MAX_WIDTH or (size <= span * 1.1 and _wide_rule_ok(lines, y, height)))
              and _aligned(start, left, lines, y, span) and thick <= RULE_MAX_THICK
              and row[end + 4:].sum() + row[:max(0, start - 4)].sum() < span * 0.01
              # hàng sát trên / dưới gạch có thể là viền mờ (khử răng cưa): bỏ qua một hàng rồi mới đòi trống
              and ink[max(0, y - RULE_GAP - 1):y - 1, start:end].mean() < 0.03
              and ink[y + thick + 1:y + thick + RULE_GAP + 1, start:end].mean() < 0.03
              and any(ln[0] >= y + thick and ln[1] - ln[0] >= LINE_MIN_ROWS for ln in lines))
        if ok:
            found.append([y, start, end])
        y += thick if ok else 1  # hàng đầu của gạch có thể đứt quãng (khử răng cưa): xét tiếp hàng ngay dưới
    return found


def analyze(img: Image.Image) -> dict:
    """
    Bố cục một trang: bề ngang ảnh, "rule" = gạch chú thích thấp nhất (hoặc None), "rules" = mọi gạch từ trên xuống, và các dòng chữ
    (dòng chính là gạch bị bỏ).
    """
    gray = np.asarray(img.convert("L"))
    lines = text_lines(gray < DARK)
    rules = find_rules(gray, lines)
    for y, _, _ in rules:
        lines = [ln for ln in lines if not (ln[0] <= y < ln[1] and ln[1] - ln[0] <= RULE_MAX_THICK + 2)]
    return {"w": int(gray.shape[1]), "rule": rules[-1] if rules else None, "rules": rules, "lines": lines}


def analyze_pdf(pdf_path: Path, pages: list[int] | None = None) -> list[dict | None]:
    """Bố cục mọi trang (hoặc các trang chỉ định, các trang khác None) của một PDF; trang lỗi ghi None."""
    import pymupdf

    out: list[dict | None] = []
    with pymupdf.open(pdf_path) as doc:
        wanted = set(range(len(doc)) if pages is None else pages)
        for i in range(len(doc)):
            if i not in wanted:
                out.append(None)
                continue
            try:
                out.append(analyze(page_image(doc, i)))
            except Exception:  # noqa: BLE001 - một trang hỏng không làm hỏng cả cuốn
                out.append(None)
    return out


def render_page(pdf_path: str, index: int, dpi: int = 100) -> Image.Image:
    """Ảnh màu một trang PDF (index tính từ 0) để soát bằng mắt (scripts/stbook/review_run.py render)."""
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        return Image.open(io.BytesIO(doc[index].get_pixmap(dpi=dpi).tobytes("png")))


def layout_path(data_root: Path, slug: str, product_id: str) -> Path:
    """Đường dẫn file bố cục của một cuốn."""
    return data_root / LAYOUT_DIR / slug / f"{product_id}.json"


def load_layout(data_root: Path, slug: str, product_id: str, n_pages: int) -> list[dict | None] | None:
    """Bố cục từng trang của một cuốn nếu file có, đúng LAYOUT_VERSION và đúng số trang; không thì None (ingest dùng luật chữ)."""
    path = layout_path(data_root, slug, product_id)
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != LAYOUT_VERSION or len(data.get("pages", [])) != n_pages:
        return None
    return data["pages"]
