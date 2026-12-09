"""
Xuất đầu ra pipeline CPU (clean.parquet của từng phần) của SEA và FinePDFs thành parquet theo bố cục repo dữ liệu, một file mỗi phần, rồi (tuỳ chọn) đẩy
lên MinIO (rclone, chỉ parquet) và Hugging Face.

Ví dụ:
    uv run --no-sync python scripts/hf/export_pipeline.py --data-root data --out /var/tmp/export --sources sea_instruct_2602
    uv run --no-sync python scripts/hf/export_pipeline.py --data-root data --out /var/tmp/export --sources sea_instruct_2602 --minio --hf
Kết quả: <out>/data/<nguồn>/train-XXXXX-of-NNNNN.parquet (zstd) và <out>/stats/<nguồn>.json (số đoạn, token, byte của từng file). Phần rỗng (0 đoạn) không đẩy. File đã xuất (có trong stats
và đã đẩy xong các đích được yêu cầu) thì bỏ qua khi chạy lại. --delete-after xoá file xuất ra sau khi mọi đích yêu cầu đã nhận (tiết kiệm đĩa).
MinIO: <remote>/<nguồn>/cpu/train-....parquet (cần `source minio.env` trước); HF: data/<nguồn>/ của repo --repo-id (chỉ khi repo private).
"""

import argparse
import hashlib
import json
import logging
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from vi_corpus.common.state import read_json, write_json_atomic  # noqa: E402

log = logging.getLogger("export_pipeline")

SCHEMA = pa.schema([
    ("doc_id", pa.string()), ("parent_doc_id", pa.string()), ("chunk_index", pa.int64()), ("source_key", pa.string()),
    ("text", pa.string()), ("language", pa.string()), ("lang_score", pa.float64()), ("token_count", pa.int64()),
    ("char_count", pa.int64()), ("word_count", pa.int64()), ("quality_band", pa.string()), ("quality_score", pa.float64()),
    ("reason_codes", pa.list_(pa.string())), ("dedup_family_id", pa.string()), ("split_bucket", pa.int64()),
    ("domain", pa.string()), ("rights_status", pa.string()), ("license", pa.string()), ("source_path", pa.string()),
    ("source_sha256", pa.string()), ("meta", pa.string()),
])


def split_bucket(family: str) -> int:
    """Số 0..99 ổn định từ dedup_family_id (cùng công thức `vi_corpus.pipeline.knowledge.split_bucket`)."""
    return int(hashlib.sha1(family.encode("utf-8")).hexdigest()[:8], 16) % 100


def export_one(task: tuple[str, str]) -> dict:
    """Đổi một clean.parquet thành file xuất (ghi .part rồi đổi tên); trả về số đoạn, token, byte."""
    src, dst = Path(task[0]), Path(task[1])
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part")
    names = [n for n in SCHEMA.names if n != "split_bucket"]
    rows = tokens = 0
    with pq.ParquetWriter(tmp, SCHEMA, compression="zstd", compression_level=6) as w:
        for batch in pq.ParquetFile(src).iter_batches(batch_size=4000, columns=names):
            cols = {n: batch.column(n) for n in names}
            cols["split_bucket"] = pa.array([split_bucket(f) for f in cols["dedup_family_id"].to_pylist()], type=pa.int64())
            table = pa.table([cols[n] for n in SCHEMA.names], names=SCHEMA.names).cast(SCHEMA)
            w.write_table(table)
            rows += table.num_rows
            tokens += sum(x or 0 for x in table.column("token_count").to_pylist())
    tmp.replace(dst)
    return {"rows": rows, "tokens": tokens, "bytes": dst.stat().st_size}


def retry(what: str, fn, tries: int = 6) -> None:
    """Gọi fn, lỗi thì đợi lâu dần rồi thử lại; hết lượt thì ném lỗi cuối."""
    for i in range(tries):
        try:
            fn()
            return
        except Exception as e:  # noqa: BLE001 — lỗi mạng / dịch vụ: thử lại
            if i == tries - 1:
                raise
            log.warning("%s lỗi (lần %d): %s", what, i + 1, str(e)[:300])
            time.sleep(30 * 2 ** i)


def push_minio(files: list[Path], remote: str, source: str) -> None:
    """Chép từng file lên <remote>/<nguồn>/cpu/ (tuần tự, ít luồng: MinIO từng trả 403 khi dội nhiều); file đã có đúng cỡ thì rclone tự bỏ qua."""
    rclone = os.getenv("RCLONE", "rclone")
    for f in files:
        def go(f=f):
            subprocess.run([rclone, "copyto", str(f), f"{remote}/{source}/cpu/{f.name}", "--s3-upload-cutoff", "20M", "--s3-chunk-size", "16M",
                            "--s3-upload-concurrency", "4", "--retries", "5"], check=True, capture_output=True, text=True)
        retry(f"MinIO {f.name}", go)


def push_hf(files: list[Path], repo_id: str, source: str) -> None:
    """Đẩy một nhóm file vào data/<nguồn>/ của repo trong một commit."""
    from huggingface_hub import CommitOperationAdd, HfApi
    api = HfApi()
    ops = [CommitOperationAdd(path_in_repo=f"data/{source}/{f.name}", path_or_fileobj=str(f)) for f in files]
    retry(f"HF {source} {files[0].name}", lambda: api.create_commit(repo_id=repo_id, repo_type="dataset", operations=ops,
                                                                 commit_message=f"{source}: {files[0].name} .. {files[-1].name} (pipeline CPU, ngay sau dedup)"))


def main() -> int:
    """Xuất (và đẩy) từng nguồn; trả 0 nếu mọi file được yêu cầu đã xong."""
    p = argparse.ArgumentParser(description="Xuất / đẩy clean.parquet của SEA và FinePDFs.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--out", type=Path, required=True, help="Thư mục xuất (có thể ở ổ cục bộ).")
    p.add_argument("--sources", required=True, help="Các nguồn, cách nhau bằng dấu phẩy.")
    p.add_argument("--shards", type=int, default=128)
    p.add_argument("--batch", type=int, default=8, help="Số phần xử lý mỗi đợt (xuất song song, đẩy, một commit HF).")
    p.add_argument("--minio", action="store_true")
    p.add_argument("--minio-remote", default="minio:datacrawl/processed")
    p.add_argument("--hf", action="store_true")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--delete-after", action="store_true", help="Xoá file xuất sau khi mọi đích yêu cầu đã nhận.")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.hf:
        from dotenv import load_dotenv
        from huggingface_hub import HfApi
        load_dotenv(REPO_ROOT / ".env")
        if not HfApi().dataset_info(args.repo_id).private:
            raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    runs = args.data_root / "processed" / "pipeline_runs"
    targets = [t for t, on in (("minio", args.minio), ("hf", args.hf)) if on]
    failed: list[str] = []
    for source in args.sources.split(","):
        n = args.shards
        dirs = [runs / f"{source}_full_s{i}of{n}" for i in range(n)]
        missing = [d.name for d in dirs if not (d / "clean.parquet").exists()]
        if missing:
            raise SystemExit(f"{source}: thiếu clean.parquet ở {len(missing)} phần, ví dụ {missing[:3]}")
        stats_path = args.out / "stats" / f"{source}.json"
        stats_path.parent.mkdir(parents=True, exist_ok=True)
        stats: dict = read_json(stats_path) or {}
        names = [f"train-{i:05d}-of-{n:05d}.parquet" for i in range(n)]
        todo = [i for i in range(n) if not set(targets) <= set(stats.get(names[i], {}).get("pushed", [])) or
                (not targets and names[i] not in stats)]
        down: set[str] = set()  # đích đã hỏng hẳn trong lần chạy này (vd HF hết hạn mức): đẩy tiếp đích còn lại
        for s in range(0, len(todo), args.batch):
            group = todo[s:s + args.batch]
            files = [args.out / "data" / source / names[i] for i in group]
            need = [(str(dirs[i] / "clean.parquet"), str(f)) for i, f in zip(group, files) if not f.exists()]
            if need:
                with ProcessPoolExecutor(min(len(need), args.batch)) as pool:
                    for (_, dst), res in zip(need, pool.map(export_one, need)):
                        stats.setdefault(Path(dst).name, {}).update(res)
                write_json_atomic(stats_path, stats)
            for f in [f for f in files if stats.get(f.name, {}).get("rows") == 0]:  # phần không có văn bản nào: không đẩy file rỗng
                f.unlink(missing_ok=True)
                stats[f.name]["pushed"] = list(targets)
                files.remove(f)
            for target in targets:
                if target in down:
                    continue
                pend = [f for f in files if target not in stats.get(f.name, {}).get("pushed", [])]
                if not pend:
                    continue
                try:
                    if target == "minio":
                        push_minio(pend, args.minio_remote, source)
                    else:
                        push_hf(pend, args.repo_id, source)
                except Exception as e:  # noqa: BLE001
                    msg = getattr(e, "stderr", None) or str(e)
                    log.error("%s: đích %s hỏng, bỏ đích này cho nguồn còn lại: %s", source, target, msg[:1500])
                    down.add(target)
                    failed.append(f"{source}:{target}")
                    continue
                for f in pend:
                    stats.setdefault(f.name, {}).setdefault("pushed", []).append(target)
                write_json_atomic(stats_path, stats)
            if args.delete_after and files:
                for f in files:
                    if set(targets) <= set(stats.get(f.name, {}).get("pushed", [])) and targets:
                        f.unlink(missing_ok=True)
            log.info("%s: %d/%d phần; %.1f triệu đoạn, %.2f tỷ token, %.1f GB", source, min(s + args.batch, len(todo)), len(todo),
                     sum(v.get("rows", 0) for v in stats.values()) / 1e6, sum(v.get("tokens", 0) for v in stats.values()) / 1e9,
                     sum(v.get("bytes", 0) for v in stats.values()) / 1e9)
    if failed:
        print("ĐÍCH LỖI:", json.dumps(failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
