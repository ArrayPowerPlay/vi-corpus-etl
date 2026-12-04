"""
Catalog của bộ lọc chủ đề (F2): một lượt quét CPU qua mọi row group của hai bộ, ghi cho MỖI văn bản các đặc trưng rẻ (host, điểm giáo dục của HF, số trang,
tỉ lệ trang ngoại ngữ, cờ từ khoá) cùng đoạn đầu / giữa văn bản. Mọi bước sau (lấy mẫu, gán nhãn LLM, embedding 4 GPU, huấn luyện, chọn) đọc catalog
thay vì quét lại 16 GB parquet; catalog nhỏ hơn nhiều vì chỉ giữ ~6.000 ký tự mỗi văn bản.

Mỗi row group một file `<FILTER_DIR>/catalog/<nguồn>/<tên đơn vị>.parquet` (ghi nguyên tử, đã có thì bỏ qua), nên quét chạy lại / chạy song song nhiều tiến trình được.
"""

import logging
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.finepdfs.layout import FILTER_DIR, LIGHT_COLUMNS, SOURCE_KEYS, host_of, normalize_id, parquet_files, row_group_units, unit_name
from vi_corpus.finepdfs.pages import ALLOWED_PAGE_LANGS

logger = logging.getLogger("vi_corpus")

CATALOG_REL = f"{FILTER_DIR}/catalog"
CATALOG_VERSION = "1"
HEAD_CHARS = 5000  # đoạn đầu: đủ cho ~1.500 token của prompt LLM và ~512 token của embedding
MID_CHARS = 1000  # đoạn giữa (quanh vị trí giữa văn bản)
SCAN_CHARS = 20_000  # từ khoá "đề thi / tóm tắt ..." tìm trong ngần này ký tự đầu
TAIL_CHARS = 6_000  # "tài liệu tham khảo / abstract" thường nằm cuối bài
KEYWORDS = {
    "kw_tomtat": re.compile(r"tóm\s+tắt", re.I),
    "kw_abstract": re.compile(r"\babstract\b", re.I),
    "kw_tltk": re.compile(r"tài\s+liệu\s+tham\s+khảo|references\b", re.I),
    "kw_dethi": re.compile(r"đề\s+thi|đề\s+kiểm\s+tra|đáp\s+án|bài\s+tập", re.I),
    "kw_giaoan": re.compile(r"giáo\s+án|bài\s+giảng|giáo\s+trình|sách\s+giáo\s+khoa|học\s+sinh|sinh\s+viên", re.I),
    "kw_luanvan": re.compile(r"luận\s+văn|luận\s+án|khóa\s+luận|khoá\s+luận|nghiên\s+cứu\s+sinh|tạp\s+chí\s+khoa\s+học", re.I),
}
CATALOG_SCHEMA = pa.schema([
    ("id", pa.string()), ("source", pa.string()), ("file", pa.string()), ("rg", pa.int32()), ("row", pa.int32()),
    ("host", pa.string()), ("url", pa.string()), ("dump", pa.string()), ("token_count", pa.int64()), ("extractor", pa.string()),
    ("is_truncated", pa.bool_()), ("n_pages", pa.int32()), ("nonvi_frac", pa.float32()), ("fw_max", pa.float32()), ("fw_mean", pa.float32()),
    ("text_chars", pa.int64()), *[(k, pa.bool_()) for k in KEYWORDS], ("head", pa.string()), ("mid", pa.string()),
])
LIGHT_FIELDS = [f.name for f in CATALOG_SCHEMA if f.name not in ("head", "mid")]


def catalog_dir(data_root: Path, key: str) -> Path:
    """Thư mục các file catalog của một nguồn."""
    return data_root / CATALOG_REL / key


def _middle(text: str) -> str:
    """Đoạn MID_CHARS ký tự quanh giữa văn bản (rỗng nếu văn bản ngắn hơn đoạn đầu: đã nằm trong `head`)."""
    if len(text) <= HEAD_CHARS + MID_CHARS:
        return ""
    start = (len(text) - MID_CHARS) // 2
    return text[start:start + MID_CHARS]


def scan_unit(task: tuple[str, str, int, str]) -> tuple[str, int]:
    """
    Quét một row group, ghi file catalog của nó (bỏ qua nếu đã có). Hàm cấp module để ProcessPoolExecutor pickle được.

    Args:
        task: (khoá nguồn, đường dẫn tuyệt đối file parquet, chỉ số row group, đường dẫn file catalog).

    Returns:
        (đường dẫn file catalog, số dòng).
    """
    key, path_s, rg, out_s = task
    out = Path(out_s)
    if out.is_file():
        return out_s, pq.ParquetFile(out).metadata.num_rows
    path = Path(path_s)
    cols = ["text", *[c for c in LIGHT_COLUMNS if c in pq.ParquetFile(path).schema_arrow.names]]
    rows = pq.ParquetFile(path).read_row_group(rg, columns=cols).to_pylist()
    data: dict[str, list] = {f.name: [] for f in CATALOG_SCHEMA}
    for i, r in enumerate(rows):
        text = r["text"] or ""
        langs = r.get("per_page_languages") or []
        fw = r.get("fw_edu_scores") or []
        scan = text[:SCAN_CHARS] + "\n" + text[-TAIL_CHARS:]
        data["id"].append(normalize_id(r["id"]))
        data["source"].append(key)
        data["file"].append(path_s)
        data["rg"].append(rg)
        data["row"].append(i)
        data["host"].append(host_of(r.get("url")))
        data["url"].append(r.get("url"))
        data["dump"].append(r.get("dump"))
        data["token_count"].append(r.get("token_count"))
        data["extractor"].append(r.get("extractor"))
        data["is_truncated"].append(bool(r.get("is_truncated")))
        data["n_pages"].append(len(r.get("page_ends") or []))
        data["nonvi_frac"].append(sum(x not in ALLOWED_PAGE_LANGS for x in langs) / len(langs) if langs else 0.0)
        data["fw_max"].append(max(fw) if fw else None)
        data["fw_mean"].append(sum(fw) / len(fw) if fw else None)
        data["text_chars"].append(len(text))
        for k, rx in KEYWORDS.items():
            data[k].append(bool(rx.search(scan)))
        data["head"].append(text[:HEAD_CHARS])
        data["mid"].append(_middle(text))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    pq.write_table(pa.table(data, schema=CATALOG_SCHEMA), tmp, compression="zstd")
    tmp.replace(out)
    return out_s, len(rows)


def build_catalog(data_root: Path, keys: tuple[str, ...] = SOURCE_KEYS, jobs: int = 32, limit_units: int | None = None) -> dict[str, int]:
    """
    Quét mọi row group của các nguồn `keys` bằng `jobs` tiến trình CPU; trả về {nguồn: số dòng catalog}. Chạy lại chỉ làm các row group còn thiếu.

    `limit_units`: chỉ quét ngần này row group rải đều mỗi nguồn (chạy thử trên thư mục dữ liệu riêng; catalog thiếu thì các bước sau chỉ thấy phần đã quét).
    """
    tasks = []
    for key in keys:
        files = parquet_files(SOURCES[key], data_root)
        units = row_group_units(files)
        if limit_units:
            units = units[::max(1, len(units) // limit_units)][:limit_units]
        for unit in units:
            tasks.append((key, str(files[unit[0]]), unit[1], str(catalog_dir(data_root, key) / f"{unit_name(files, unit)}.parquet")))
    todo = sum(not Path(t[3]).is_file() for t in tasks)
    logger.info("Catalog: %d row group, còn %d việc, %d tiến trình", len(tasks), todo, jobs)
    counts = dict.fromkeys(keys, 0)
    done = 0
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for (out_s, n), task in zip(pool.map(scan_unit, tasks, chunksize=1), tasks):
            counts[task[0]] += n
            done += 1
            if done % 100 == 0:
                logger.info("Catalog: %d/%d row group", done, len(tasks))
    return counts


def load_catalog(data_root: Path, keys: tuple[str, ...] = SOURCE_KEYS, columns: list[str] | None = None) -> pa.Table:
    """
    Đọc catalog của các nguồn `keys` thành một bảng Arrow (mặc định chỉ các cột nhẹ, không có `head` / `mid`). Thứ tự dòng cố định (nguồn, đơn vị, dòng).

    Raises:
        FileNotFoundError: chưa chạy bước catalog.
    """
    parts = []
    for key in keys:
        files = sorted(catalog_dir(data_root, key).glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"Chưa có catalog của {key} ở {catalog_dir(data_root, key)}: chạy `filter.py --step catalog`")
        parts.append(ds.dataset([str(f) for f in files], format="parquet").to_table(columns=columns or LIGHT_FIELDS))
    return pa.concat_tables(parts)


def load_catalog_rows(data_root: Path, ids: set[str], columns: list[str], keys: tuple[str, ...] = SOURCE_KEYS) -> pa.Table:
    """
    Các dòng catalog có `id` thuộc `ids` (đọc cả cột nặng `head` / `mid` nếu `columns` có), mỗi id chỉ lấy bản đầu tiên (id của HF có vài trăm bản lặp).

    Raises:
        FileNotFoundError: chưa chạy bước catalog.
    """
    import pyarrow.compute as pc

    cols = list(dict.fromkeys([*columns, "id"]))
    out = []
    for key in keys:
        files = sorted(catalog_dir(data_root, key).glob("*.parquet"))
        if not files:
            raise FileNotFoundError(f"Chưa có catalog của {key}: chạy `filter.py --step catalog`")
        flt = pc.field("id").isin(pa.array(sorted(ids)))
        out.append(ds.dataset([str(f) for f in files], format="parquet").to_table(columns=cols, filter=flt))
    table = pa.concat_tables(out)
    keep, seen = [], set()
    for i, x in enumerate(table.column("id").to_pylist()):
        if x not in seen:
            seen.add(x)
            keep.append(i)
    return table.take(pa.array(keep, type=pa.int64()))
