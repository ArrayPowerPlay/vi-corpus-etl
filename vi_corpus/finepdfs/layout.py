"""
Bố cục dữ liệu FinePDFs: đường dẫn, danh sách file parquet, "đơn vị" row group, chia phần và các tập id dùng chung.

Mỗi file parquet của HF có row group 1.000 dòng (đã đo: Edu 132, bộ đầy đủ 1.229 + 1 row group). Đơn vị công việc của mọi bước
(ingest chia phần, quét catalog, embedding 4 GPU) là một row group: đọc riêng được, không phải quét lại cả file 4,4 GB, nên chia phần
`--shard I/N` không tốn I/O thừa (khác chia theo băm `id`, vốn bắt mọi phần đọc lại mọi row group).
"""

import logging
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES, SourceSpec
from vi_corpus.sea.reader import source_files

logger = logging.getLogger("vi_corpus")

EDU_KEY = "finepdfs_edu_vi"
FULL_KEY = "finepdfs_vi"
SOURCE_KEYS = (EDU_KEY, FULL_KEY)

FILTER_DIR = "processed/finepdfs_filter"  # kết quả F2 (docs/design/FinePDFs.md mục 5.9)
SELECTED_REL = f"{FILTER_DIR}/selected_ids.parquet"  # id của finepdfs_vi được giữ (nhóm giáo dục + nghiên cứu), trừ id đã có trong Edu
TOPICS_REL = f"{FILTER_DIR}/topics.parquet"  # id, topic, topic_prob, tier: nhãn chủ đề của mọi văn bản Edu và của phần được chọn của bộ đầy đủ

# Cột đọc khi ingest (không đọc cột điểm của HF không dùng: ba cột ocr_quality / dclm / fw_edu_v2 của bộ đầy đủ rỗng hoàn toàn, đã đo 2026-12-03).
READ_COLUMNS = ("text", "id", "dump", "url", "date", "token_count", "per_page_languages", "is_truncated", "extractor",
                "page_ends", "fw_edu_scores", "duplicate_count")
LIGHT_COLUMNS = ("id", "dump", "url", "token_count", "per_page_languages", "is_truncated", "extractor", "page_ends", "fw_edu_scores")

Unit = tuple[int, int]  # (chỉ số file trong danh sách đã sắp xếp, chỉ số row group trong file)


def normalize_id(raw: str | None) -> str:
    """
    Đưa `id` của HF về dạng uuid trần: Edu có dòng "<urn:uuid:abc...>" (docling) và dòng "abc..." (rolmOCR), bộ đầy đủ cũng vậy.

    Khoá nối giữa Edu và bộ đầy đủ phải dùng dạng này, nếu không cùng một văn bản bị coi là hai id khác nhau.
    """
    s = (raw or "").strip()
    if s.startswith("<") and s.endswith(">"):
        s = s[1:-1]
    if s.lower().startswith("urn:uuid:"):
        s = s[9:]
    return s.lower()


def parquet_files(spec: SourceSpec, data_root: Path) -> list[Path]:
    """File parquet của một nguồn FinePDFs (đã sắp xếp: train trước test, bỏ thư mục .cache của HF)."""
    return source_files(spec, data_root)


def row_group_units(files: list[Path]) -> list[Unit]:
    """
    Mọi (file, row group) theo thứ tự cố định (file đã sắp xếp, row group tăng dần); chỉ đọc metadata nên nhanh.

    Thứ tự này là cơ sở của chia phần: cùng bộ file thì mọi lần chạy ra cùng phân hoạch.
    """
    units: list[Unit] = []
    for i, path in enumerate(files):
        units.extend((i, rg) for rg in range(pq.ParquetFile(path).metadata.num_row_groups))
    return units


def shard_units(units: list[Unit], shard: tuple[int, int] | None) -> list[Unit]:
    """Các đơn vị của phần I trong N phần: đơn vị thứ k thuộc phần `k % N` (không giao nhau, hợp lại đủ tập; shard=None trả tất cả)."""
    if not shard:
        return units
    i, n = shard
    return units[i::n]


def read_id_set(files: list[Path]) -> set[str]:
    """Tập id (đã chuẩn hoá) của các file parquet, chỉ đọc cột `id`."""
    out: set[str] = set()
    for path in files:
        for batch in pq.ParquetFile(path).iter_batches(batch_size=50_000, columns=["id"]):
            out.update(normalize_id(x) for x in batch.column("id").to_pylist())
    return out


_EDU_IDS_CACHE: dict[str, frozenset[str]] = {}


def edu_ids(data_root: Path) -> frozenset[str]:
    """Id của mọi văn bản trong Edu (đọc một lần mỗi tiến trình), dùng để loại phần trùng khỏi `finepdfs_vi`."""
    key = str(data_root)
    if key not in _EDU_IDS_CACHE:
        _EDU_IDS_CACHE[key] = frozenset(read_id_set(parquet_files(SOURCES[EDU_KEY], data_root)))
    return _EDU_IDS_CACHE[key]


def read_selected(data_root: Path) -> set[str] | None:
    """Id được giữ của `finepdfs_vi` (selected_ids.parquet); None nếu F2 chưa chạy xong."""
    path = data_root / SELECTED_REL
    if not path.is_file():
        return None
    return {normalize_id(x) for x in pq.read_table(path, columns=["id"]).column("id").to_pylist()}


def read_topics(data_root: Path) -> dict[str, tuple[str, float, str]]:
    """Nhãn chủ đề {id: (topic, topic_prob, tier)} từ topics.parquet; rỗng nếu chưa có."""
    path = data_root / TOPICS_REL
    if not path.is_file():
        return {}
    t = pq.read_table(path, columns=["id", "topic", "topic_prob", "tier"])
    return {normalize_id(i): (tp, float(p), tr) for i, tp, p, tr in zip(*(t.column(c).to_pylist() for c in ("id", "topic", "topic_prob", "tier")))}


def host_of(url: str | None) -> str:
    """Tên miền của URL (chữ thường, bỏ "www."); rỗng nếu URL hỏng."""
    from urllib.parse import urlsplit

    try:
        host = (urlsplit(url or "").hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def unit_name(files: list[Path], unit: Unit) -> str:
    """Tên ổn định của một đơn vị, dùng làm tên file kết quả: `<train|test>_<tên file>_<row group>`."""
    path = files[unit[0]]
    return f"{path.parent.name}_{path.stem}_{unit[1]:04d}"

