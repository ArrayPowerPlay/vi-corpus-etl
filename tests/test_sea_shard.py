"""
Test H-01 / H-02: chia phần SEA theo file và đọc hết mọi dòng (không lấy mẫu).

Dùng parquet và jsonl.gz nhỏ dựng trong thư mục tạm của pytest, không đụng dữ liệu thật.
"""

import gzip
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SourceSpec
from vi_corpus.pipeline.config import TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import input_files, iter_text_source, sample_text_source, shard_files


def _spec(key: str, fmt: str, path: str) -> SourceSpec:
    """Dựng SourceSpec tối thiểu cho test."""
    return SourceSpec(key=key, fmt=fmt, path=path, owner="x", license="x", domain="web", text_col="text")


def _make(root: Path, fmt: str, n_files: int, rows: int) -> SourceSpec:
    """Tạo n_files file, mỗi file `rows` dòng text có số duy nhất."""
    base = root / "raw" / "t"
    base.mkdir(parents=True)
    for f in range(n_files):
        data = [{"text": f"văn bản số {f}-{r}"} for r in range(rows)]
        if fmt == "parquet":
            pq.write_table(pa.Table.from_pylist(data), base / f"p{f:03d}.parquet", row_group_size=3)
        else:
            with gzip.open(base / f"p{f:03d}.jsonl.gz", "wt", encoding="utf-8") as fh:
                fh.writelines(json.dumps(d, ensure_ascii=False) + "\n" for d in data)
    return _spec("sea_pile_v2", fmt, "raw/t")


def test_shard_files_covers_all_without_overlap() -> None:
    """Hợp các phần = đủ file, không file nào ở hai phần, N lớn hơn số file thì phần cuối rỗng."""
    files = [Path(f"f{i}") for i in range(10)]
    for n in (1, 3, 4, 10, 16):
        parts = [shard_files(files, (i, n)) for i in range(n)]
        flat = [p for part in parts for p in part]
        assert sorted(flat) == files and len(flat) == len(set(flat))
    assert shard_files(files, (12, 16)) == []
    assert shard_files(files, None) == files


def test_take_all_reads_every_row_of_shard(tmp_path: Path) -> None:
    """Lấy hết: số bản ghi = số dòng của các file thuộc phần, cho cả parquet và jsonl.gz; doc_id duy nhất."""
    for fmt in ("parquet", "jsonl.gz"):
        root = tmp_path / fmt.replace(".", "_")
        spec = _make(root, fmt, 5, 7)
        cfg = RunConfig(mix={"sea_pile_v2": TAKE_ALL}, shard=(1, 2))
        recs = sample_text_source(spec, root, TAKE_ALL, cfg)
        assert len(recs) == 2 * 7  # file 1 và 3
        assert {r["text"].split()[3].split("-")[0] for r in recs} == {"1", "3"}
        all_recs = [r for i in range(2) for r in sample_text_source(spec, root, TAKE_ALL, RunConfig(mix={}, shard=(i, 2)))]
        assert len(all_recs) == 35 and len({r["doc_id"] for r in all_recs}) == 35
        assert list(iter_text_source(spec, root, cfg)) == recs  # chạy lại ra đúng kết quả cũ (resume)


def test_input_files_follow_shard(tmp_path: Path) -> None:
    """Vân tay đầu vào chỉ gồm file của phần, nên đổi file ở phần khác không làm chạy lại phần này."""
    spec = _make(tmp_path, "parquet", 4, 2)
    assert len(input_files(spec, tmp_path, False)) == 4
    assert [p.name for p in input_files(spec, tmp_path, False, (2, 4))] == ["p002.parquet"]
