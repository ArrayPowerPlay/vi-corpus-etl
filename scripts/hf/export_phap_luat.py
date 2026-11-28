"""
Xuất đầu ra pipeline CPU của `phap_luat` + `phap_luat_legacy` (V-37, 64 phần mỗi nguồn) thành parquet theo bố cục repo Hugging Face (V-43).

Ví dụ:
    uv run --no-sync python scripts/hf/export_phap_luat.py --data-root data
Kết quả trong <data-root>/processed/hf_export_phap_luat/:
    data/phap_luat/train-XXXXX-of-NNNNN.parquet            đoạn sạch của văn bản hiện hành (bảng gộp site + HF), metadata pháp lý làm phẳng
    data/phap_luat_legacy/train-XXXXX-of-NNNNN.parquet     đoạn sạch của legacy_content (HF), metadata legacy làm phẳng
    data/cpt_segments_phap_luat/phap_luat-XXXXX-of-NNNNN.parquet  segment CPT của phap_luat, cùng schema với cpt_segments của VJOL / VISTA / giáo trình
                                                           (config RIÊNG, không trộn vào cpt_segments để config cũ không đổi nghĩa)
    export_stats.json                                      số dòng / token / band / loại văn bản / hiệu lực, dùng viết README_vbpl.md
Segment CPT của legacy KHÔNG xuất (K-33 chưa chốt có đưa legacy vào mix hay không). Không động tới mạng; chạy lại thì ghi đè.
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

log = logging.getLogger("hf_export_phap_luat")

COMMON_CLEAN = [
    ("doc_id", pa.string()), ("parent_doc_id", pa.string()), ("chunk_index", pa.int64()), ("source_key", pa.string()),
    ("text", pa.string()), ("language", pa.string()), ("lang_score", pa.float64()), ("token_count", pa.int64()),
    ("char_count", pa.int64()), ("word_count", pa.int64()), ("quality_band", pa.string()), ("quality_score", pa.float64()),
    ("reason_codes", pa.list_(pa.string())), ("dedup_family_id", pa.string()), ("split_bucket", pa.int64()),
    ("domain", pa.string()), ("rights_status", pa.string()), ("license", pa.string()), ("source_path", pa.string()),
    ("source_sha256", pa.string()),
]
# Cột làm phẳng từ meta (JSON), theo nguồn: (tên cột, khoá trong meta). Mọi cột là chuỗi.
META_COLS = {
    "phap_luat": [("vbpl_id", "vbpl_id"), ("source_used", "source_used"), ("flag", "flag"), ("so_hieu", "so_hieu"),
                  ("loai_van_ban", "loai_van_ban"), ("co_quan_ban_hanh", "co_quan_ban_hanh"), ("ngay_ban_hanh", "ngay_ban_hanh"),
                  ("ngay_co_hieu_luc", "ngay_co_hieu_luc"), ("ngay_het_hieu_luc", "ngay_het_hieu_luc"), ("hieu_luc", "hieu_luc"),
                  ("linh_vuc", "linh_vuc"), ("pham_vi", "pham_vi"), ("ngon_ngu_id", "ngon_ngu_id"), ("lineage_url", "lineage_url")],
    "phap_luat_legacy": [("legacy_id", "legacy_id"), ("so_hieu", "document_number"), ("title", "title"), ("loai_van_ban", "legal_type"),
                         ("ngay_ban_hanh", "issuance_date"), ("co_quan_ban_hanh", "issuing_authority"), ("hieu_luc", "hieu_luc"),
                         ("lineage_url", "lineage_url")],
}
CPT_COLS = [  # đúng schema config cpt_segments của VJOL / VISTA / giáo trình (viewer đòi cùng cột)
    ("segment_id", pa.string()), ("parent_doc_id", pa.string()), ("source_key", pa.string()), ("text", pa.string()),
    ("token_count", pa.int64()), ("title", pa.string()), ("journal_title", pa.string()), ("year", pa.int64()),
    ("language", pa.string()), ("domain", pa.string()), ("rights_status", pa.string()), ("license", pa.string()),
    ("dedup_family_id", pa.string()), ("split_bucket", pa.int64()), ("doc_ids", pa.list_(pa.string())),
    ("quality_bands", pa.list_(pa.string())), ("chunk_start", pa.int64()), ("chunk_end", pa.int64()),
    ("chunk_token_counts", pa.list_(pa.int64())), ("chunk_char_offsets", pa.list_(pa.int64())),
    ("doc_start", pa.bool_()), ("doc_end", pa.bool_()), ("doc_complete", pa.bool_()), ("break_reason", pa.string()),
    ("source_path", pa.string()), ("source_sha256", pa.string()),
]


def split_bucket(family: str) -> int:
    """Số 0..99 ổn định từ dedup_family_id (cùng công thức `vi_corpus.pipeline.knowledge.split_bucket`)."""
    return int(hashlib.sha1(family.encode("utf-8")).hexdigest()[:8], 16) % 100


def clean_schema(source: str) -> pa.Schema:
    """Schema config văn bản sạch của một nguồn: cột chung rồi cột metadata riêng (chuỗi)."""
    return pa.schema(COMMON_CLEAN + [(n, pa.string()) for n, _ in META_COLS[source]])


def _str(value) -> str | None:
    """Giá trị metadata về chuỗi; None và chuỗi rỗng thành None."""
    return None if value in (None, "") else str(value)


def flatten_clean(rows: list[dict], source: str) -> pa.Table:
    """Đổi các dòng clean.parquet thành bảng theo `clean_schema(source)`, làm phẳng meta và thêm split_bucket."""
    schema = clean_schema(source)
    cols: dict[str, list] = {f.name: [] for f in schema}
    for r in rows:
        meta = json.loads(r["meta"]) if r.get("meta") else {}
        for name, _ in COMMON_CLEAN:
            if name == "split_bucket":
                cols[name].append(split_bucket(r["dedup_family_id"]))
            elif name == "reason_codes":
                cols[name].append(list(r.get(name) or []))
            else:
                cols[name].append(r.get(name))
        for name, key in META_COLS[source]:
            cols[name].append(_str(meta.get(key)))
    return pa.table(cols, schema=schema)


def flatten_cpt(rows: list[dict]) -> pa.Table:
    """Đổi các dòng cpt_segments.parquet thành bảng theo CPT_COLS; `year` và `journal_title` để trống (văn bản pháp luật không có)."""
    cols: dict[str, list] = {n: [] for n, _ in CPT_COLS}
    for r in rows:
        for name, typ in CPT_COLS:
            if name in ("year", "journal_title"):
                cols[name].append(None)
            elif pa.types.is_list(typ) and not pa.types.is_string(typ.value_type):
                cols[name].append(list(r.get(name) or []))
            elif name == "doc_ids":
                cols[name].append(list(r.get(name) or []))
            else:
                cols[name].append(r.get(name))
    return pa.table(cols, schema=pa.schema(CPT_COLS))


def write_group(dirs: list[str], fname: str, out_path: str, kind: str, source: str, batch_rows: int = 4000) -> dict:
    """
    Ghi các file `fname` của một nhóm phần vào một file parquet zstd (ra `.part` rồi đổi tên); trả về số dòng, token, byte.

    `kind` = "clean" (làm phẳng theo `source`) hoặc "cpt_segments".
    """
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".parquet.part")
    schema = clean_schema(source) if kind == "clean" else pa.schema(CPT_COLS)
    rows = tokens = 0
    with pq.ParquetWriter(tmp, schema, compression="zstd", compression_level=6) as w:
        for d in dirs:
            for batch in pq.ParquetFile(Path(d) / fname).iter_batches(batch_size=batch_rows):
                table = flatten_clean(batch.to_pylist(), source) if kind == "clean" else flatten_cpt(batch.to_pylist())
                w.write_table(table)
                rows += table.num_rows
                tokens += sum(x or 0 for x in table.column("token_count").to_pylist())
    tmp.rename(out)
    return {"file": "/".join(out.parts[-3:]), "kind": kind, "source": source, "rows": rows, "tokens": tokens, "bytes": out.stat().st_size}


def shard_dirs(runs: Path, source: str, shards: int) -> list[Path]:
    """Thư mục của mọi phần của một nguồn; dừng nếu thiếu phần hoặc thiếu file kết quả."""
    dirs = [runs / f"{source}_full_s{i}of{shards}" for i in range(shards)]
    missing = [d.name for d in dirs if not (d / "clean.parquet").exists() or not (d / "cpt_segments.parquet").exists()]
    if missing:
        raise SystemExit(f"{source}: thiếu clean/cpt_segments ở {len(missing)} phần, ví dụ {missing[:3]}")
    return dirs


def plan(runs: Path, out: Path, shards: int, files: dict[str, int], cpt_files: int) -> list[tuple]:
    """Danh sách đối số cho `write_group`: nhóm phần liên tiếp của từng nguồn thành từng file đầu ra."""
    tasks = []
    for source in ("phap_luat", "phap_luat_legacy"):
        dirs = [str(d) for d in shard_dirs(runs, source, shards)]
        specs = [("clean", "clean.parquet", files[source])]
        if source == "phap_luat":
            specs.append(("cpt_segments", "cpt_segments.parquet", cpt_files))  # legacy không xuất segment (K-33)
        for kind, fname, n_files in specs:
            per = -(-len(dirs) // n_files)
            groups = [dirs[i:i + per] for i in range(0, len(dirs), per)]
            for gi, group in enumerate(groups):
                name = f"train-{gi:05d}-of-{len(groups):05d}.parquet" if kind == "clean" else f"{source}-{gi:05d}-of-{len(groups):05d}.parquet"
                path = out / "data" / (source if kind == "clean" else "cpt_segments_phap_luat") / name
                tasks.append((group, fname, str(path), kind, source))
    return tasks


def collect_stats(out: Path) -> dict:
    """Số liệu thật của dữ liệu đã xuất (đọc lại parquet): dòng, token, văn bản, band, ngôn ngữ, loại văn bản, hiệu lực, năm."""
    res: dict = {}
    for source in ("phap_luat", "phap_luat_legacy"):
        files = sorted((out / "data" / source).glob("*.parquet"))
        cols = ["parent_doc_id", "doc_id", "language", "quality_band", "token_count", "hieu_luc", "loai_van_ban", "ngay_ban_hanh"]
        rows = tokens = 0
        docs: set = set()
        lang, band, hl, lv, years = Counter(), Counter(), Counter(), Counter(), Counter()
        for f in files:
            t = pq.read_table(f, columns=cols)
            for doc, did, lg, b, tk, h, lo, nb in zip(*(t.column(c).to_pylist() for c in cols)):
                rows += 1
                tokens += tk or 0
                docs.add(doc or did)  # văn bản không bị cắt có parent_doc_id rỗng
                lang[lg] += tk or 0
                band[b] += 1
                hl[h or "(không có)"] += 1
                lv[lo or "(không có)"] += 1
                if nb and len(nb) >= 4 and nb[-4:].isdigit():
                    years[nb[-4:]] += 1
                elif nb and nb[:4].isdigit():
                    years[nb[:4]] += 1
        res[source] = {"files": len(files), "chunks": rows, "tokens": tokens, "docs": len(docs), "tokens_by_language": dict(lang),
                       "chunks_by_band": dict(band), "chunks_by_hieu_luc": dict(hl.most_common(12)),
                       "chunks_by_loai_van_ban": dict(lv.most_common(15)),
                       "year_min": min(years) if years else None, "year_max": max(years) if years else None,
                       "bytes": sum(f.stat().st_size for f in files)}
    seg_rows = seg_tokens = 0
    seg_files = sorted((out / "data" / "cpt_segments_phap_luat").glob("phap_luat-*.parquet"))
    for f in seg_files:
        t = pq.read_table(f, columns=["token_count"])
        seg_rows += t.num_rows
        seg_tokens += sum(x or 0 for x in t.column("token_count").to_pylist())
    res["cpt_segments"] = {"files": len(seg_files), "segments": seg_rows, "tokens": seg_tokens,
                           "bytes": sum(f.stat().st_size for f in seg_files)}
    return res


def main() -> int:
    """Đọc tham số, ghi parquet song song, tính số liệu thật, ghi export_stats.json; trả về 0."""
    p = argparse.ArgumentParser(description="Xuất phap_luat + phap_luat_legacy thành parquet theo bố cục dataset Hugging Face.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--shards", type=int, default=64, help="Số phần của lần chạy V-37 (mặc định 64).")
    p.add_argument("--files-phap-luat", type=int, default=8)
    p.add_argument("--files-legacy", type=int, default=16)
    p.add_argument("--cpt-files", type=int, default=2)
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--out", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_phap_luat.")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    runs = args.data_root / "processed" / "pipeline_runs"
    out = args.out or args.data_root / "processed" / "hf_export_phap_luat"
    if out.exists():
        shutil.rmtree(out)
    tasks = plan(runs, out, args.shards, {"phap_luat": args.files_phap_luat, "phap_luat_legacy": args.files_legacy}, args.cpt_files)
    written = []
    with ProcessPoolExecutor(args.workers) as pool:
        for r in pool.map(write_group, *zip(*tasks)):
            log.info("xong %s: %s dòng, %s token, %.0f MB", r["file"], r["rows"], r["tokens"], r["bytes"] / 1e6)
            written.append(r)
    stats = collect_stats(out)
    stats["files_written"] = written
    (out / "export_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    for k in ("phap_luat", "phap_luat_legacy"):
        s = stats[k]
        log.info("%s: %s đoạn của %s văn bản, %s token, %.1f GB", k, s["chunks"], s["docs"], s["tokens"], s["bytes"] / 1e9)
    log.info("cpt_segments (phap_luat): %s segment, %s token", stats["cpt_segments"]["segments"], stats["cpt_segments"]["tokens"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
