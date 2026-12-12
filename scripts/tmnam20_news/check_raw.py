"""
TM-01: kiểm raw của `tmnam20_news` (HF tmnam20/Vietnamese-News): đủ 8 thư mục báo, số dòng từng báo khớp README của nhà phát hành,
thư mục `all/` có đúng bằng tổng 8 báo (nó là bản chép, ingest không đọc), schema đồng nhất, số null theo cột (từ thống kê parquet)
và cách chia phần theo row group cho các số phần cho trước.

Chỉ đọc metadata parquet (không nạp cột chữ).
Chạy (CPU, vài giây):
    uv run --no-sync python scripts/tmnam20_news/check_raw.py --data-root <root> [--shards 64,128,256]
Kết quả: <root>/processed/tmnam20_news_check/check_raw.json (và tóm tắt trên màn hình). Mã thoát 1 nếu thiếu thư mục, lệch số dòng
so với README, `all/` không bằng tổng 8 báo, hoặc schema không đồng nhất.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow.parquet as pq  # noqa: E402

from vi_corpus.common.registry import SOURCES  # noqa: E402
from vi_corpus.common.state import write_json_atomic  # noqa: E402
from vi_corpus.sea.reader import source_files  # noqa: E402

# Số dòng từng báo ghi trong README của repo HF (num_examples), đối chiếu với metadata parquet đã tải.
EXPECTED_ROWS = {
    "baochinhphu": 58_400, "dantri": 100_396, "laodong": 392_668, "qdnd": 259_691,
    "vietnamnet": 1_444_898, "vnexpress": 133_438, "vtc": 10_440, "zingnews": 21_895,
}
EXPECTED_ALL = 2_421_826  # num_examples của thư mục `all/`
OUT_REL = Path("processed") / "tmnam20_news_check" / "check_raw.json"


def file_info(path: Path) -> dict:
    """Metadata của một file parquet: cỡ, số dòng, số row group, số dòng nhỏ / lớn nhất của row group, schema, số null theo cột."""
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
    return {"folder": path.parent.name, "file": path.name, "bytes": path.stat().st_size, "rows": md.num_rows, "row_groups": md.num_row_groups,
            "row_group_rows": [min(sizes, default=0), max(sizes, default=0)], "sizes": sizes, "schema": str(pf.schema_arrow), "nulls": nulls}


def shard_plan(infos: list[dict], n: int) -> dict:
    """
    Số row group / văn bản mỗi phần khi chia N phần theo luật của ingest (row group thứ k, đếm liên tục qua mọi file theo thứ tự `source_files`, thuộc phần k % N).

    Trả {shards, row_groups [min, max], docs [min, max], empty}.
    """
    groups = [0] * n
    docs = [0] * n
    k = 0
    for f in infos:
        for rows in f["sizes"]:
            groups[k % n] += 1
            docs[k % n] += rows
            k += 1
    return {"shards": n, "row_groups": [min(groups), max(groups)], "docs": [min(docs), max(docs)], "empty": sum(g == 0 for g in groups)}


def main() -> int:
    """Đọc tham số, kiểm, in tóm tắt, ghi JSON; trả 1 nếu có điểm không đạt."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--shards", default="64,128,256", help="Các số phần cần xem cách chia (mặc định %(default)s).")
    args = p.parse_args()
    spec = SOURCES["tmnam20_news"]
    base = args.data_root / spec.path
    used = source_files(spec, args.data_root)  # đúng danh sách ingest sẽ đọc (đã bỏ `all/`)
    all_paths = sorted((base / "all").glob("*.parquet"))
    with ThreadPoolExecutor(16) as pool:
        infos = list(pool.map(file_info, used))
        all_infos = list(pool.map(file_info, all_paths))
    per_folder: dict[str, int] = {}
    for f in infos:
        per_folder[f["folder"]] = per_folder.get(f["folder"], 0) + f["rows"]
    schemas = sorted({f["schema"] for f in infos + all_infos})
    nulls = {c: (None if any(f["nulls"].get(c) is None for f in infos) else sum(f["nulls"][c] for f in infos)) for c in infos[0]["nulls"]} if infos else {}
    rows = sum(per_folder.values())
    res = {
        "dir": str(base), "folders": per_folder, "expected_folders": EXPECTED_ROWS, "files": len(infos), "rows": rows,
        "all_rows": sum(f["rows"] for f in all_infos), "expected_all_rows": EXPECTED_ALL,
        "bytes": sum(f["bytes"] for f in infos), "row_groups": sum(f["row_groups"] for f in infos),
        "schema_uniform": len(schemas) == 1, "columns": list(pq.ParquetFile(used[0]).schema_arrow.names) if used else [], "nulls": nulls,
        "shard_plans": [shard_plan(infos, int(n)) for n in args.shards.split(",") if n.strip()],
        "per_file": [{k: v for k, v in f.items() if k not in ("schema", "nulls", "sizes")} for f in infos],
    }
    problems = []
    for folder, expected in EXPECTED_ROWS.items():
        if per_folder.get(folder) != expected:
            problems.append(f"{folder}: {per_folder.get(folder, 0):,} dòng, README {expected:,}")
    if res["all_rows"] != EXPECTED_ALL or res["all_rows"] != rows:
        problems.append(f"all/ có {res['all_rows']:,} dòng; README {EXPECTED_ALL:,}; tổng 8 báo {rows:,}")
    if len(schemas) != 1:
        problems.append(f"{len(schemas)} schema khác nhau")
    res["problems"] = problems
    out = args.data_root / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(out, res)
    print(f"{res['files']} file ở 8 báo, {res['bytes'] / 1e9:.1f} GB, {rows:,} dòng, {res['row_groups']:,} row group (all/ có {res['all_rows']:,} dòng, không đọc)")
    print(json.dumps(per_folder, ensure_ascii=False))
    print(f"schema đồng nhất: {res['schema_uniform']}; cột: {', '.join(res['columns'])}; null theo cột: {nulls}")
    for plan in res["shard_plans"]:
        print(f"chia {plan['shards']} phần: row group / phần {plan['row_groups']}, văn bản / phần {plan['docs']}, phần rỗng {plan['empty']}")
    print("KHÔNG ĐẠT: " + "; ".join(problems) if problems else "ĐẠT")
    print(f"Đã ghi {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
