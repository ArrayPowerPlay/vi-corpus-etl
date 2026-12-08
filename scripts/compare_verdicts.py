"""
So hai verdict dedup vòng 2 (cũ / mới), FW-07: khi thêm một nguồn mới (vd fineweb2_vi) vào dedup toàn cục, bao nhiêu văn bản của các nguồn ĐÃ
GIAO (SEA trước tiên) đổi trạng thái kept <-> duplicate, theo nguồn, do văn bản của nguồn nào, kèm ví dụ. Chỉ đọc, không sửa gì.

Verdict là thư mục của scripts/dedup_global_scale.py (một file <run>.parquet cho mỗi lần chạy) hoặc một file verdict.parquet của
scripts/dedup_global.py. Hai thư mục: so từng cặp file cùng tên (mỗi lần đọc chỉ một file, vài cột), file chỉ có ở một bên được liệt kê
riêng. Một file: đọc theo từng nguồn (lọc `source_key`) để không nạp cả file.

    uv run --no-sync python scripts/compare_verdicts.py --old data/processed/dedup_global_scale \\
        --new data/processed/dedup_global_scale_fw --sources sea_pile_v2,sea_lion_pile_v1,sea_instruct_2602 --jobs 16 \\
        --out data/processed/fineweb2_check/verdict_diff.json

Mã thoát: 0 (đã so; có đổi hay không xem số liệu), 2 (không có gì để so).
"""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

COLS = ["doc_id", "source_key", "status", "dup_of"]
ABSENT = "absent"  # văn bản chỉ có ở một bên


def units(old: Path, new: Path, sources: set[str] | None) -> tuple[list[tuple], list[str], list[str]]:
    """
    Các cặp cần so: [(tên, đường dẫn cũ, đường dẫn mới, nguồn hoặc None)], và tên lần chạy chỉ có ở bên cũ / bên mới.

    Hai thư mục: cặp theo tên file (bỏ file `_*.json`); lọc theo tiền tố nguồn nếu có `sources`. Một file (hoặc file + thư mục): theo nguồn.
    """
    if old.is_dir() and new.is_dir():
        def names(d: Path) -> set[str]:
            """Tên file verdict của một thư mục (lọc theo nguồn)."""
            out = {p.name for p in d.glob("*.parquet")}
            return {n for n in out if not sources or any(n.startswith(s + "_") or n.startswith(s + ".") for s in sources)}
        a, b = names(old), names(new)
        return [(n, old / n, new / n, None) for n in sorted(a & b)], sorted(a - b), sorted(b - a)
    srcs = sorted(sources) if sources else sorted(_sources(old) | _sources(new))
    return [(s, old, new, s) for s in srcs], [], []


def _sources(path: Path) -> set[str]:
    """Các nguồn có trong một verdict (file hoặc thư mục), chỉ đọc cột source_key theo lô."""
    out: set[str] = set()
    for batch in ds.dataset(path, format="parquet", exclude_invalid_files=True).to_batches(columns=["source_key"]):
        out.update(pc.unique(batch.column(0)).to_pylist())
    return out


def _read(path: Path, source: str | None) -> pa.Table:
    """Đọc 4 cột của một verdict; `source` khác None thì chỉ lấy dòng của nguồn đó (lọc lúc đọc)."""
    if source is None:
        return pq.read_table(path, columns=COLS)
    return ds.dataset(path, format="parquet", exclude_invalid_files=True).to_table(columns=COLS, filter=pc.field("source_key") == source)


def _prefix(arr: pa.ChunkedArray) -> pa.ChunkedArray:
    """Nguồn của doc_id (phần trước dấu ':' đầu tiên)."""
    return pc.list_element(pc.split_pattern(arr, ":", max_splits=1), 0)


def compare_unit(unit: tuple, n_examples: int) -> dict:
    """
    So một cặp: bảng chuyển trạng thái theo nguồn {nguồn: {"cũ->mới": số}}, văn bản kept -> duplicate theo nguồn của bản giữ lại (dup_of
    mới), và vài ví dụ cho mỗi kiểu đổi.
    """
    name, old_path, new_path, source = unit
    old, new = _read(old_path, source), _read(new_path, source)
    j = old.rename_columns(["doc_id", "src_o", "st_o", "dup_o"]).join(
        new.rename_columns(["doc_id", "src_n", "st_n", "dup_n"]), keys="doc_id", join_type="full outer")
    src = pc.coalesce(j["src_o"], j["src_n"])
    st_o, st_n = pc.fill_null(j["st_o"], ABSENT), pc.fill_null(j["st_n"], ABSENT)
    key = pc.binary_join_element_wise(src, st_o, st_n, "|")
    trans: dict[str, Counter] = {}
    for k, c in zip(*pc.value_counts(key).flatten()):
        s, a, b = k.as_py().split("|")
        trans.setdefault(s, Counter())[f"{a}->{b}"] += c.as_py()
    changed = j.filter(pc.not_equal(st_o, st_n))
    by_cause: dict[str, Counter] = {}
    examples: dict[str, list] = {}
    if changed.num_rows:
        c_src = pc.coalesce(changed["src_o"], changed["src_n"])
        c_o, c_n = pc.fill_null(changed["st_o"], ABSENT), pc.fill_null(changed["st_n"], ABSENT)
        k2d = changed.filter(pc.and_(pc.equal(c_o, "kept"), pc.equal(c_n, "duplicate")))
        if k2d.num_rows:
            cause = pc.binary_join_element_wise(pc.coalesce(k2d["src_o"], k2d["src_n"]), _prefix(k2d["dup_n"]), "|")
            for k, c in zip(*pc.value_counts(cause).flatten()):
                s, by = k.as_py().split("|")
                by_cause.setdefault(s, Counter())[by] += c.as_py()
        kinds = pc.binary_join_element_wise(c_src, c_o, c_n, "|").to_pylist()
        rows = changed.select(["doc_id", "dup_o", "dup_n"]).to_pylist()
        for kind, r in zip(kinds, rows):
            lst = examples.setdefault(kind, [])
            if len(lst) < n_examples:
                lst.append({"run": name, **r})
    return {"name": name, "rows_old": old.num_rows, "rows_new": new.num_rows,
            "transitions": {s: dict(c) for s, c in trans.items()}, "kept_to_dup_by": {s: dict(c) for s, c in by_cause.items()},
            "examples": examples}


def merge(results: list[dict], n_examples: int) -> dict:
    """Cộng kết quả các cặp; ví dụ giữ tối đa n_examples mỗi kiểu đổi."""
    trans: dict[str, Counter] = {}
    cause: dict[str, Counter] = {}
    examples: dict[str, list] = {}
    for r in results:
        for s, c in r["transitions"].items():
            trans.setdefault(s, Counter()).update(c)
        for s, c in r["kept_to_dup_by"].items():
            cause.setdefault(s, Counter()).update(c)
        for k, lst in r["examples"].items():
            examples.setdefault(k, []).extend(lst[: n_examples - len(examples.get(k, []))])
    summary = {}
    for s, c in sorted(trans.items()):
        total = sum(c.values())
        kept_old = sum(v for k, v in c.items() if k.startswith("kept->"))
        summary[s] = {"docs": total, "kept_old": kept_old, "kept_new": sum(v for k, v in c.items() if k.endswith("->kept")),
                      "kept_to_duplicate": c.get("kept->duplicate", 0), "duplicate_to_kept": c.get("duplicate->kept", 0),
                      "changed": sum(v for k, v in c.items() if k.split("->")[0] != k.split("->")[1]),
                      "kept_to_duplicate_rate": round(c.get("kept->duplicate", 0) / kept_old, 6) if kept_old else None}
    return {"summary": summary, "transitions": {s: dict(c) for s, c in sorted(trans.items())},
            "kept_to_duplicate_by_source_of_dup_of": {s: dict(c) for s, c in sorted(cause.items())}, "examples": examples}


def main(argv: list[str] | None = None) -> int:
    """Đọc tham số, so mọi cặp (song song theo cặp), in bảng tóm tắt, ghi JSON nếu có --out."""
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--old", type=Path, required=True, help="Verdict cũ (thư mục dedup_global_scale hoặc file verdict.parquet).")
    p.add_argument("--new", type=Path, required=True, help="Verdict mới, cùng dạng.")
    p.add_argument("--sources", default="", help="Chỉ so các nguồn này (phẩy), vd sea_pile_v2,sea_lion_pile_v1,sea_instruct_2602.")
    p.add_argument("--examples", type=int, default=5, help="Số ví dụ mỗi kiểu đổi (nguồn|cũ|mới).")
    p.add_argument("--jobs", type=int, default=8, help="Số cặp so song song (mỗi tiến trình đọc một cặp file).")
    p.add_argument("--out", type=Path, default=None, help="File JSON kết quả.")
    args = p.parse_args(argv)
    sources = {s.strip() for s in args.sources.split(",") if s.strip()} or None
    todo, only_old, only_new = units(args.old, args.new, sources)
    if not todo:
        print("Không có cặp verdict nào để so (kiểm --old / --new / --sources).")
        return 2
    if args.jobs <= 1:  # cùng tiến trình (test, máy nhỏ)
        results = [compare_unit(u, args.examples) for u in todo]
    else:
        with ProcessPoolExecutor(min(args.jobs, len(todo))) as pool:
            results = list(pool.map(compare_unit, todo, [args.examples] * len(todo)))
    out = merge(results, args.examples)
    out.update({"old": str(args.old), "new": str(args.new), "pairs": len(todo), "only_in_old": only_old, "only_in_new": only_new})
    print(f"{len(todo)} cặp; chỉ ở bản cũ: {len(only_old)}; chỉ ở bản mới: {len(only_new)}")
    print(f"{'nguồn':20} {'văn bản':>12} {'kept cũ':>12} {'kept mới':>12} {'kept->dup':>10} {'dup->kept':>10} {'đổi':>10}")
    for s, v in out["summary"].items():
        print(f"{s:20} {v['docs']:12,} {v['kept_old']:12,} {v['kept_new']:12,} {v['kept_to_duplicate']:10,} "
              f"{v['duplicate_to_kept']:10,} {v['changed']:10,}")
    for s, c in out["kept_to_duplicate_by_source_of_dup_of"].items():
        print(f"  {s}: kept->duplicate do bản giữ lại thuộc {c}")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Đã ghi {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
