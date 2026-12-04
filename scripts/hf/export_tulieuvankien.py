"""
Xuất đầu ra pipeline CPU của `tulieuvankien` (run `tlvk_full_20261204`, NS-56) thành parquet theo bố cục repo Hugging Face.

Ví dụ:
    uv run --no-sync python scripts/hf/export_tulieuvankien.py --data-root data
Kết quả trong <data-root>/processed/hf_export_tulieuvankien/:
    data/tulieuvankien/train-XXXXX-of-NNNNN.parquet               đoạn sạch (chỉ đoạn giữ), metadata làm phẳng (nhom, so_hieu, title, ...)
    data/cpt_segments_tulieuvankien/tulieuvankien-XXXXX-of-NNNNN.parquet   segment CPT, cùng schema với cpt_segments của các nguồn khác (config RIÊNG)
    export_stats.json                                             số dòng / token / theo nhóm, dùng viết README_tulieuvankien.md
Không động tới mạng; chạy lại thì ghi đè.
"""

import argparse
import json
import logging
import os
import shutil
import sys
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_phap_luat as ep  # noqa: E402  — dùng lại schema chung, split_bucket, flatten_cpt

log = logging.getLogger("hf_export_tulieuvankien")

META_COLS = [("nhom", "nhom"), ("so_hieu", "so_hieu"), ("title", "title"), ("ngay_ban_hanh", "ngay_ban_hanh"),
             ("ngay_hieu_luc", "ngay_hieu_luc"), ("source", "source"), ("format", "format"), ("pages", "pages")]
SCHEMA = pa.schema(ep.COMMON_CLEAN + [(n, pa.string()) for n, _ in META_COLS])


def flatten_clean(rows: list[dict]) -> pa.Table:
    """Đổi các dòng clean.parquet thành bảng theo SCHEMA: cột chung, meta làm phẳng (chuỗi), thêm split_bucket."""
    cols: dict[str, list] = {f.name: [] for f in SCHEMA}
    for r in rows:
        meta = json.loads(r["meta"]) if r.get("meta") else {}
        for name, _ in ep.COMMON_CLEAN:
            if name == "split_bucket":
                cols[name].append(ep.split_bucket(r["dedup_family_id"]))
            elif name == "reason_codes":
                cols[name].append(list(r.get(name) or []))
            else:
                cols[name].append(r.get(name))
        for name, key in META_COLS:
            cols[name].append(ep._str(meta.get(key)))
    return pa.table(cols, schema=SCHEMA)


def write_file(src: Path, out: Path, kind: str, n_files: int, prefix: str) -> list[dict]:
    """Chia `src` theo row group thành `n_files` file zstd ở `out`; trả về danh sách {file, rows, tokens, bytes}."""
    pf = pq.ParquetFile(src)
    groups = [list(range(i, pf.num_row_groups, n_files)) for i in range(n_files)]
    groups = [g for g in groups if g]
    res = []
    out.mkdir(parents=True, exist_ok=True)
    for gi, rgs in enumerate(groups):
        path = out / f"{prefix}-{gi:05d}-of-{len(groups):05d}.parquet"
        tmp = path.with_suffix(".parquet.part")
        rows = tokens = 0
        schema = SCHEMA if kind == "clean" else pa.schema(ep.CPT_COLS)
        with pq.ParquetWriter(tmp, schema, compression="zstd", compression_level=6) as w:
            for batch in pf.iter_batches(batch_size=2000, row_groups=rgs):
                t = flatten_clean(batch.to_pylist()) if kind == "clean" else ep.flatten_cpt(batch.to_pylist())
                w.write_table(t)
                rows += t.num_rows
                tokens += sum(x or 0 for x in t.column("token_count").to_pylist())
        tmp.rename(path)
        res.append({"file": f"{out.name}/{path.name}", "rows": rows, "tokens": tokens, "bytes": path.stat().st_size})
        log.info("xong %s: %s dòng, %s token, %.0f MB", path.name, rows, tokens, path.stat().st_size / 1e6)
    return res


def collect_stats(out: Path) -> dict:
    """Số liệu thật của dữ liệu đã xuất (đọc lại parquet): đoạn, token, văn bản, theo nhóm / band / định dạng / nguồn trích."""
    files = sorted((out / "data" / "tulieuvankien").glob("*.parquet"))
    rows = tokens = 0
    docs: set = set()
    by_nhom, tok_nhom, band, fmt, src = Counter(), Counter(), Counter(), Counter(), Counter()
    docs_nhom: dict[str, set] = {}
    for f in files:
        t = pq.read_table(f, columns=["parent_doc_id", "doc_id", "token_count", "nhom", "quality_band", "format", "source", "language"])
        for p, d, tk, n, b, fm, s, lg in zip(*(t.column(c).to_pylist() for c in t.column_names)):
            rows += 1
            tokens += tk or 0
            key = p or d
            docs.add(key)
            docs_nhom.setdefault(n, set()).add(key)
            by_nhom[n] += 1
            tok_nhom[n] += tk or 0
            band[b] += 1
            fmt[fm or "(html)"] += 1
            src[s] += 1
    seg = sorted((out / "data" / "cpt_segments_tulieuvankien").glob("*.parquet"))
    seg_rows = seg_tokens = 0
    for f in seg:
        t = pq.read_table(f, columns=["token_count"])
        seg_rows += t.num_rows
        seg_tokens += sum(x or 0 for x in t.column("token_count").to_pylist())
    return {"tulieuvankien": {"files": len(files), "chunks": rows, "tokens": tokens, "docs": len(docs),
                              "chunks_by_nhom": dict(by_nhom), "tokens_by_nhom": dict(tok_nhom),
                              "docs_by_nhom": {k: len(v) for k, v in docs_nhom.items()}, "chunks_by_band": dict(band),
                              "chunks_by_format": dict(fmt), "chunks_by_source": dict(src), "bytes": sum(f.stat().st_size for f in files)},
            "cpt_segments": {"files": len(seg), "segments": seg_rows, "tokens": seg_tokens, "bytes": sum(f.stat().st_size for f in seg)}}


def main() -> int:
    """Đọc tham số, ghi parquet, tính số liệu thật, ghi export_stats.json; trả về 0."""
    p = argparse.ArgumentParser(description="Xuất tulieuvankien thành parquet theo bố cục dataset Hugging Face.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--run", default="tlvk_full_20261204")
    p.add_argument("--files", type=int, default=4)
    p.add_argument("--out", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_tulieuvankien.")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    run = args.data_root / "processed" / "pipeline_runs" / args.run
    out = args.out or args.data_root / "processed" / "hf_export_tulieuvankien"
    if out.exists():
        shutil.rmtree(out)
    written = write_file(run / "clean.parquet", out / "data" / "tulieuvankien", "clean", args.files, "train")
    written += write_file(run / "cpt_segments.parquet", out / "data" / "cpt_segments_tulieuvankien", "cpt", 1, "tulieuvankien")
    stats = collect_stats(out)
    stats["files_written"] = written
    stats["run"] = args.run
    (out / "export_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    s = stats["tulieuvankien"]
    log.info("tulieuvankien: %s đoạn của %s văn bản, %s token", s["chunks"], s["docs"], s["tokens"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
