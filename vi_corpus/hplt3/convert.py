"""
Đổi một file raw `.jsonl.zst` của HPLT 3.0 sang parquet để pipeline chia phần theo row group được.

File nén của HPLT chỉ có một khung zstd nên muốn đọc dòng thứ N phải giải nén từ đầu; mỗi file tới 26 GB. Parquet giữ đúng thứ tự và đủ mọi dòng
(dòng thứ i của parquet là dòng thứ i của file raw), chỉ bỏ cột: `xml` (bản có đánh dấu của cùng chữ, to hơn `text`), `pii`, `seg_langs` và các cột
định vị trong WARC. Raw không bị sửa.
"""

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA = pa.schema([("id", pa.string()), ("u", pa.string()), ("ts", pa.string()), ("crawl_id", pa.string()), ("wds", pa.float32()),
                    ("register", pa.string()), ("cluster_size", pa.int32()), ("text", pa.large_string())])
MAIN_REGISTERS = ("MT", "LY", "SP", "ID", "NA", "HI", "IN", "OP", "IP")  # nhãn thể loại chính (chữ hoa) của bộ phân loại Turku
REGISTER_MIN = 0.4  # xác suất tối thiểu để ghi nhãn
ROW_GROUP_ROWS = 1000
_READ_BYTES = 1 << 22


def iter_lines(path: Path, allow_truncated: bool = False) -> Iterator[bytes]:
    """
    Sinh từng dòng trọn vẹn của file `.jsonl.zst` (hoặc đoạn đầu của file khi `allow_truncated`).

    Raises:
        OSError: file nén hỏng / cụt và không cho phép cụt.
        ValueError: dòng cuối không kết thúc bằng xuống dòng và không cho phép cụt.
    """
    rest = b""
    with pa.input_stream(str(path), compression="zstd") as stream:
        while True:
            try:
                block = stream.read(_READ_BYTES)
            except OSError:
                if allow_truncated:
                    return
                raise
            if not block:
                break
            lines = (rest + block).split(b"\n")
            rest = lines.pop()
            yield from (x for x in lines if x)
    if rest and not allow_truncated:
        raise ValueError(f"{path}: dòng cuối bị cụt")


def to_row(record: dict) -> dict:
    """Một bản ghi JSON của HPLT 3.0 thành một dòng theo SCHEMA."""
    scores = record.get("doc_scores") or []
    register = record.get("web-register") or {}
    return {"id": record.get("id"), "u": record.get("u"), "ts": record.get("ts"), "crawl_id": record.get("crawl_id"),
            "wds": scores[0] if scores else None,
            "register": ",".join(k for k in MAIN_REGISTERS if register.get(k, 0) >= REGISTER_MIN),
            "cluster_size": record.get("cluster_size"), "text": record.get("text") or ""}


def convert_file(src: Path, dst: Path, allow_truncated: bool = False) -> int:
    """
    Đổi `src` thành parquet `dst` (ghi vào file tạm rồi đổi tên, nên `dst` đã có là đã xong). Trả số dòng.

    Đọc theo dòng, mỗi lần giữ ROW_GROUP_ROWS dòng trong RAM.
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    total, rows = 0, []
    with pq.ParquetWriter(tmp, SCHEMA, compression="zstd", compression_level=6) as writer:
        for line in iter_lines(src, allow_truncated):
            rows.append(to_row(json.loads(line)))
            if len(rows) == ROW_GROUP_ROWS:
                writer.write_table(pa.Table.from_pylist(rows, schema=SCHEMA))
                total, rows = total + len(rows), []
        if rows:
            writer.write_table(pa.Table.from_pylist(rows, schema=SCHEMA))
            total += len(rows)
    os.replace(tmp, dst)
    return total
