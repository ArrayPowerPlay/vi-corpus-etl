"""
FW-02: kiểm raw của `fineweb2_vi` sau khi tải: đủ file, số dòng, số row group từng file, schema đồng nhất, cột có / không,
số dòng null theo cột (từ thống kê parquet), id trùng (tuỳ chọn), và cách chia phần theo row group (FW-03) cho các số phần cho trước.

Chỉ đọc metadata parquet (không nạp cột text); `--ids` đọc thêm cột `id` (nhỏ) để đếm id trùng.
Chạy (CPU, vài giây; `--ids` vài phút):
    uv run --no-sync python scripts/fineweb2/check_raw.py --data-root <root> [--shards 128,256,512] [--ids]
Kết quả: <root>/processed/fineweb2_check/check_raw.json (và tóm tắt trên màn hình). Mã thoát 1 nếu thiếu file, lệch số dòng
so với số đo trên Hugging Face (EXPECTED_ROWS) hoặc schema không đồng nhất.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow as pa  # noqa: E402
import pyarrow.compute as pc  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from vi_corpus.common.registry import SOURCES  # noqa: E402
from vi_corpus.common.state import write_json_atomic  # noqa: E402

EXPECTED_FILES = 30  # data/vie_Latn/train của HuggingFaceFW/fineweb-2 (NS-72, WIKI_FINEWEB_LUANVAN.md mục 2)
EXPECTED_ROWS = 61_064_248  # số văn bản đo trên Hugging Face trước khi tải
OUT_REL = Path("processed") / "fineweb2_check" / "check_raw.json"


def file_info(path: Path) -> dict:
    """Metadata của một file parquet: cỡ, số dòng, số row group, cỡ row group nhỏ / lớn nhất, schema, số null theo cột."""
    pf = pq.ParquetFile(path)
    md = pf.metadata
    sizes = [md.row_group(g).num_rows for g in range(md.num_row_groups)]
    nulls: dict[str, int | None] = {}
    for c in range(md.num_columns):
        name = md.schema.column(c).path
        total = 0
        for g in range(md.num_row_groups):
            st = md.row_group(g).column(c).statistics
            if st is None or not st.has_null_count:
                total = None
                break
            total += st.null_count
        nulls[name] = total
    return {"file": path.name, "bytes": path.stat().st_size, "rows": md.num_rows, "row_groups": md.num_row_groups,
            "row_group_rows": [min(sizes, default=0), max(sizes, default=0)], "schema": str(pf.schema_arrow), "nulls": nulls}


def shard_plan(files: list[dict], n: int, rg_rows: dict[str, list[int]]) -> dict:
    """
    Số row group / văn bản mỗi phần khi chia N phần theo luật của ingest (row group thứ k, đếm liên tục qua mọi file theo tên, thuộc phần k % N).

    Trả {shards, row_groups [min, max], docs [min, max], empty}.
    """
    groups = [0] * n
    docs = [0] * n
    k = 0
    for f in files:
        for rows in rg_rows[f["file"]]:
            groups[k % n] += 1
            docs[k % n] += rows
            k += 1
    return {"shards": n, "row_groups": [min(groups), max(groups)], "docs": [min(docs), max(docs)], "empty": sum(g == 0 for g in groups)}


def count_ids(paths: list[Path]) -> dict:
    """Đếm id (cột `id`) tổng / duy nhất trên mọi file (chỉ đọc cột id)."""
    with ThreadPoolExecutor(8) as pool:
        arrays = list(pool.map(lambda p: pq.read_table(p, columns=["id"]).column("id"), paths))
    ids = pa.chunked_array([c.cast(pa.large_string()) for a in arrays for c in a.chunks], type=pa.large_string())  # > 2 GB: string thường tràn
    return {"total": len(ids), "unique": pc.count_distinct(ids).as_py()}


def main() -> int:
    """Đọc tham số, kiểm, in tóm tắt, ghi JSON; trả 1 nếu có điểm không đạt."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--shards", default="128,256,512", help="Các số phần cần xem cách chia (mặc định %(default)s).")
    p.add_argument("--ids", action="store_true", help="Đọc thêm cột id để đếm id trùng.")
    args = p.parse_args()
    base = args.data_root / SOURCES["fineweb2_vi"].path
    paths = sorted(base.glob("*.parquet"))
    with ThreadPoolExecutor(16) as pool:
        infos = list(pool.map(file_info, paths))
    rg_rows = {}
    for path in paths:
        md = pq.ParquetFile(path).metadata
        rg_rows[path.name] = [md.row_group(g).num_rows for g in range(md.num_row_groups)]
    schemas = sorted({f["schema"] for f in infos})
    rows = sum(f["rows"] for f in infos)
    nulls = {c: (None if any(f["nulls"].get(c) is None for f in infos) else sum(f["nulls"][c] for f in infos)) for c in infos[0]["nulls"]} if infos else {}
    res = {
        "dir": str(base), "files": len(infos), "expected_files": EXPECTED_FILES, "rows": rows, "expected_rows": EXPECTED_ROWS,
        "bytes": sum(f["bytes"] for f in infos), "row_groups": sum(f["row_groups"] for f in infos),
        "schema_uniform": len(schemas) == 1, "schemas": schemas,
        "columns": pq.ParquetFile(paths[0]).schema_arrow.names if paths else [],
        "nulls": nulls,
        "shard_plans": [shard_plan(infos, int(n), rg_rows) for n in args.shards.split(",") if n.strip()],
        "per_file": [{k: v for k, v in f.items() if k not in ("schema", "nulls")} for f in infos],
    }
    if args.ids and paths:
        res["ids"] = count_ids(paths)
    problems = []
    if len(infos) != EXPECTED_FILES:
        problems.append(f"có {len(infos)} file, cần {EXPECTED_FILES}")
    if rows != EXPECTED_ROWS:
        problems.append(f"{rows:,} dòng, số đo trên HF {EXPECTED_ROWS:,}")
    if len(schemas) != 1:
        problems.append(f"{len(schemas)} schema khác nhau")
    res["problems"] = problems
    out = args.data_root / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, res)
    print(f"{res['files']}/{EXPECTED_FILES} file, {res['bytes'] / 1e9:.1f} GB, {rows:,} dòng (HF {EXPECTED_ROWS:,}), {res['row_groups']:,} row group")
    print(f"schema đồng nhất: {res['schema_uniform']}; cột: {', '.join(res['columns'])}")
    print(f"null theo cột: {nulls}")
    for plan in res["shard_plans"]:
        print(f"chia {plan['shards']} phần: row group / phần {plan['row_groups']}, văn bản / phần {plan['docs']}, phần rỗng {plan['empty']}")
    if "ids" in res:
        print(f"id: {res['ids']['unique']:,} duy nhất / {res['ids']['total']:,}")
    print("KHÔNG ĐẠT: " + "; ".join(problems) if problems else "ĐẠT")
    print(f"Đã ghi {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
