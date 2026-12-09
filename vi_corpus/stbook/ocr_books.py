"""
Nguồn sách stbook.vn (NXB Chính trị quốc gia Sự thật), dữ liệu do repo stbook-crawler tải về.

Cấu trúc thư mục gốc do stbook-crawler tạo (chép nguyên thư mục data/ của nó vào
<data-root>/raw/stbook/, không sửa gì):

    raw/stbook/<danh-mục>/books.json            # metadata mọi sách của danh mục
    raw/stbook/<danh-mục>/content/<product_id>.pdf   # PDF dạng ảnh, chỉ sách miễn phí
    raw/stbook/<danh-mục>/content/<product_id>_pages/ # sách đang tải dở, bỏ qua

Vì PDF không có lớp chữ, xử lý qua 2 bước:
1. run_ocr: OCR từng cuốn, ghi interim/stbook_ocr/<danh-mục>/<product_id>.json (text từng
   trang + metadata sách). Checkpoint theo cuốn: file đã có và khớp kích thước PDF thì bỏ qua.
2. iter_records: đọc kết quả OCR, sinh bản ghi theo schema chung (mỗi cuốn một bản ghi).
"""

import hashlib
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from tqdm import tqdm

from vi_corpus.common.state import read_json, write_json_atomic
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.common.registry import SourceSpec
from vi_corpus.stbook.clean import clean_book
from vi_corpus.stbook.layout import load_layout

logger = logging.getLogger("vi_corpus")

OCR_DIR = "interim/stbook_ocr"


def find_books(stbook_root: Path) -> Iterator[tuple[str, dict, Path]]:
    """
    Sinh (slug danh mục, metadata sách, đường dẫn PDF) cho mọi sách đã có PDF hoàn chỉnh.

    Sách chưa tải PDF (có giá, hoặc đang tải dở) bị bỏ qua. books.json hỏng thì ghi cảnh báo
    và bỏ qua cả danh mục đó.
    """
    for books_json in sorted(stbook_root.glob("*/books.json")):
        payload = read_json(books_json)
        if payload is None:
            logger.warning("Bỏ qua %s: không đọc được", books_json)
            continue
        for book in payload.get("books", []):
            pdf = books_json.parent / "content" / f"{book['product_id']}.pdf"
            if pdf.exists():
                yield books_json.parent.name, book, pdf


def _ocr_path(data_root: Path, slug: str, product_id: str) -> Path:
    """Đường dẫn file kết quả OCR của một cuốn."""
    return data_root / OCR_DIR / slug / f"{product_id}.json"


def ocr_status(stbook_root: Path, data_root: Path) -> tuple[int, int]:
    """Trả về (số cuốn đã OCR xong, tổng số cuốn có PDF)."""
    books = list(find_books(stbook_root))
    done = sum(_ocr_path(data_root, slug, b["product_id"]).exists() for slug, b, _ in books)
    return done, len(books)


def books_to_ocr(stbook_root: Path, data_root: Path, limit_books: int | None = None) -> list[tuple[str, dict, Path]]:
    """
    Các cuốn cần OCR: chưa có kết quả, hoặc kích thước PDF đã đổi so với lúc OCR (PDF tải lại thì OCR lại).

    Returns:
        Danh sách (slug danh mục, metadata sách, đường dẫn PDF), tối đa limit_books cuốn.
    """
    todo = []
    for slug, book, pdf in find_books(stbook_root):
        done = read_json(_ocr_path(data_root, slug, book["product_id"]))
        if not (done and done.get("pdf_size") == pdf.stat().st_size):
            todo.append((slug, book, pdf))
    return todo[:limit_books]


def ocr_one_book(ocr, slug: str, book: dict, pdf: Path, data_root: Path) -> None:
    """
    OCR một cuốn bằng bộ OCR `ocr` (vi_corpus.common.ocr.PageOcr) và ghi kết quả nguyên tử ngay khi xong.

    Dùng chung cho chạy tuần tự (run_ocr) và chạy song song nhiều GPU (vi_corpus.stbook.ocr_parallel).

    Raises:
        ValueError: PDF hỏng / bị cắt cụt (xem pdf_page_images). Các lỗi OCR khác cũng được ném lên cho nơi gọi xử lý.
    """
    from vi_corpus.common.ocr import pdf_page_images

    pages = [ocr.page_text(img) for img in pdf_page_images(pdf)]
    write_json_atomic(_ocr_path(data_root, slug, book["product_id"]), {
        "category_slug": slug,
        "book": book,
        "pdf_path": str(pdf.relative_to(data_root)) if pdf.is_relative_to(data_root) else str(pdf),
        "pdf_size": pdf.stat().st_size,
        "ocr": {"det": "PP-OCRv5_mobile_det", "rec": "vietocr/vgg_transformer"},
        "created_at": datetime.now(timezone.utc).isoformat(),
        "pages": pages,
    })


def run_ocr(stbook_root: Path, data_root: Path, device: str, limit_books: int | None = None) -> int:
    """
    OCR mọi sách chưa làm trên MỘT thiết bị, ghi kết quả từng cuốn ngay khi xong (chạy lại để làm tiếp).

    Lỗi ở một cuốn (PDF hỏng do crawler bị kill giữa lúc ghi, ...) chỉ ghi log rồi làm cuốn khác.
    Muốn dùng nhiều GPU thì dùng vi_corpus.stbook.ocr_parallel.run_ocr_parallel (cùng checkpoint, cùng kết quả).
    ponytail: checkpoint theo cuốn, crash mất tối đa 1 cuốn (~15 phút với sách 900 trang);
    chuyển sang checkpoint theo trang nếu thấy lãng phí.

    Returns:
        Số cuốn bị lỗi.
    """
    from vi_corpus.common.ocr import PageOcr

    todo = books_to_ocr(stbook_root, data_root, limit_books)
    logger.info("Cần OCR %d cuốn", len(todo))
    if not todo:
        return 0

    ocr = PageOcr(device)
    failed = 0
    for slug, book, pdf in tqdm(todo, desc="OCR stbook", unit="cuốn"):
        try:
            ocr_one_book(ocr, slug, book, pdf, data_root)
        except Exception as exc:  # noqa: BLE001 — một cuốn lỗi không được dừng cả lượt
            failed += 1
            logger.warning("Lỗi OCR %s: %s", pdf, exc)
    logger.info("Xong OCR: %d cuốn thành công, %d lỗi", len(todo) - failed, failed)
    return failed


def _drop_junk_baseline(done: dict, vocab: frozenset[str]) -> tuple[list[str], int]:
    """
    Luật O-30 mục 2 áp trong bộ nhớ (không sửa file OCR): trang của tầng dự phòng (baseline) có tỷ lệ âm tiết thật dưới ngưỡng là
    chữ rác (đọc chữ Lào, Khmer, ảnh thành chuỗi Latinh) nên để trống. Đã chạy filter_ocr_pages.py thì trang đó vốn đã trống.

    Returns:
        (văn bản từng trang, số trang bị để trống).
    """
    # import tại chỗ: ocr_check / ocr_filter import ngược lại module này
    from vi_corpus.ocr_bakeoff.syllables import unknown_rate
    from vi_corpus.stbook.ocr_check import SYL_MIN_WORDS
    from vi_corpus.stbook.ocr_filter import BASELINE_MIN_REAL_RATE, BASELINE_TIER

    pages, dropped = list(done["pages"]), 0
    for i, info in enumerate(done.get("page_info") or []):
        if info.get("tier") != BASELINE_TIER or not pages[i]:
            continue
        unknown, words = unknown_rate(pages[i], vocab)
        if words >= SYL_MIN_WORDS and 1 - unknown / words < BASELINE_MIN_REAL_RATE:
            pages[i] = ""
            dropped += 1
    return pages, dropped


def in_shard(ocr_path: Path, shard: tuple[int, int] | None) -> bool:
    """
    True nếu cuốn có file OCR này thuộc phần `shard` = (I, N): băm sha256 của "<slug>/<product_id>.json" (8 ký tự hex đầu) chia dư N.
    Không phụ thuộc thư mục gốc dữ liệu, nên chuyển đĩa vẫn chia y như cũ. shard None thì mọi cuốn đều thuộc.
    """
    if shard is None:
        return True
    key = f"{ocr_path.parent.name}/{ocr_path.name}"
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) % shard[1] == shard[0]


def ocr_files(data_root: Path, shard: tuple[int, int] | None = None) -> list[Path]:
    """Các file kết quả OCR (interim/stbook_ocr/<slug>/<product_id>.json) thuộc phần `shard`, sắp xếp cố định."""
    return [p for p in sorted((data_root / OCR_DIR).glob("*/*.json")) if in_shard(p, shard)]


def iter_records(spec: SourceSpec, data_root: Path, limit_files: int | None = None,
                 clean: bool = False, with_meta: bool = False, shard: tuple[int, int] | None = None) -> Iterator[dict]:
    """
    Sinh bản ghi schema chung (vi_corpus.common.schema.CORPUS_SCHEMA) từ kết quả OCR, mỗi cuốn một bản ghi.

    Mặc định text là các trang nối bằng dòng trống, giữ nguyên kết quả OCR. Với clean=True thì bỏ trang chữ rác của tầng dự phòng
    (_drop_junk_baseline, khi có processed/ocr_bakeoff/syllables.json) rồi làm sạch cả cuốn bằng
    vi_corpus.stbook.clean.clean_book (bỏ trang không phải nội dung, số trang / tiêu đề chạy, bỏ chú thích cuối trang theo bố cục
    trang interim/stbook_layout/ nếu có, ghép đoạn).
    source_path trỏ về PDF gốc. Chỉ đọc sách đã OCR xong; chạy run_ocr trước.

    Args:
        spec:        Nguồn stbook trong registry.
        data_root:   Thư mục gốc dữ liệu.
        limit_files: Chỉ đọc N cuốn đầu (chạy thử).
        clean:       Làm sạch theo trang (xem trên).
        with_meta:   Thêm khoá "meta" (JSON: tên sách, danh mục, số trang, số dòng tiêu đề / số trang bị clean_pages bỏ).
        shard:       (I, N): chỉ lấy các cuốn thuộc phần I trong N phần (in_shard). None = lấy hết.
    """
    syllables = data_root / "processed" / "ocr_bakeoff" / "syllables.json"
    vocab = None
    if clean and syllables.is_file():
        from vi_corpus.ocr_bakeoff.syllables import load_syllables
        vocab = load_syllables(syllables)
    for path in ocr_files(data_root, shard)[:limit_files]:
        done = read_json(path)
        if done is None:
            continue
        page_stats: dict = {}
        pages, junk = _drop_junk_baseline(done, vocab) if vocab else (done["pages"], 0)
        if junk:
            page_stats["pages_junk_ocr"] = junk
        layout = load_layout(data_root, path.parent.name, path.stem, len(pages)) if clean else None
        text = clean_book(pages, stats=page_stats, layout=layout) if clean else "\n\n".join(done["pages"])
        if not text.strip():
            continue
        rec = {
            "doc_id": make_doc_id(spec.key, done["pdf_path"], 0),
            "source_key": spec.key,
            "source_path": done["pdf_path"],
            "source_sha256": text_sha256(text),
            "text": text,
            "language": None,
            "domain": spec.domain,
            "license": spec.license,
            "owner": spec.owner,
            "rights_status": spec.rights_status,
            "quality_band": None,
            "reason_codes": [],
            "token_count": None,
            "dedup_family_id": None,
        }
        if with_meta:
            book = done.get("book") or {}
            rec["meta"] = json.dumps({"title": book.get("title"), "category": done.get("category_slug"),
                                      "pages": len(done["pages"]),
                                      "page_lines_removed": page_stats.get("lines_removed", 0),
                                      "footnote_blocks": page_stats.get("footnote_blocks", 0),
                                      "footnote_chars": page_stats.get("footnote_chars", 0),
                                      "layout": layout is not None,
                                      "pages_dropped": {k[6:]: v for k, v in page_stats.items() if k.startswith("pages_")}},
                                     ensure_ascii=False)
        yield rec
