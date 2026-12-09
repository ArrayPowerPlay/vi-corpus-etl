"""
Giao hàng cuốn chiếu cho nguồn lớn (SEA, FinePDFs), tốn ít đĩa: mỗi phần được finalize (stage content nếu chưa có, áp verdict dedup vòng 2), đổi sang file xuất ở ổ cục bộ, xoá ngay
clean.parquet, đẩy lên MinIO (kiểm cỡ file trên đích) và Hugging Face, rồi (--free-stages) xoá 05_dedup.parquet của phần đó. Đĩa dùng thêm trên ổ dùng chung chỉ
khoảng (số phần chạy song song) x (cỡ một clean.parquet) thay vì nhân đôi cả kho.

Ví dụ (cần `source env.sh; source minio.env` trước):
    .venv/bin/python scripts/hf/stream_deliver.py --data-root data --out /var/tmp/export --sources sea_pile_v2,sea_lion_pile_v1 \
        --verdict data/processed/dedup_global_scale --jobs 24 --minio --hf --free-stages
Thử vài phần trước (không đẩy, không xoá gì): thêm `--only 0,1` và bỏ --minio --hf --free-stages; clean.parquet được giữ lại để kiểm chất lượng.

Trạng thái ở <data-root>/state/deliver/<nguồn>.json (nằm trên ổ bền, chạy lại thì làm tiếp). 05_dedup chỉ bị xoá sau khi MinIO đã có file đúng cỡ. Khi Hugging Face từ
chối (vd hết hạn mức) thì bỏ đích đó cho phần còn lại; lần chạy sau tải lại file từ MinIO để đẩy bù, không phải tính lại.
"""

import argparse
import json
import logging
import multiprocessing
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path

os.environ.pop("HF_HUB_OFFLINE", None)  # tiến trình này phải đẩy lên HF; tiến trình finalize con được đặt lại offline
os.environ.setdefault("HF_XET_CACHE", "/var/tmp/hf-xet")  # không để bộ đệm tải lên ăn đĩa dùng chung
os.environ.setdefault("HF_XET_CHUNK_CACHE_SIZE_BYTES", "0")

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pyarrow.parquet as pq  # noqa: E402

from export_pipeline import export_one, push_hf, push_minio, retry  # noqa: E402
from vi_corpus.common.state import acquire_run_lock, read_json, write_json_atomic  # noqa: E402

log = logging.getLogger("stream_deliver")


def run_name(source: str, i: int, n: int) -> str:
    """Tên lần chạy của phần i trong n phần."""
    return f"{source}_full_s{i}of{n}"


def finalize_shard(args, source: str, i: int) -> None:
    """Chạy finalize cho một phần (tiến trình con, cùng tham số với scripts/run_pipeline_cpu.sh); ném lỗi nếu thất bại."""
    env = {**os.environ, "HF_HUB_OFFLINE": "1", "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
           "OPENBLAS_NUM_THREADS": "1", "TOKENIZERS_PARALLELISM": "false"}
    cmd = [sys.executable, str(REPO_ROOT / "scripts" / "run_pipeline.py"), "--data-root", str(args.data_root), "--mix", f"{source}=1", "--take-all",
           "--shard", f"{i}/{args.shards}", "--seed", "42", "--embedder", "none", "--run-name", run_name(source, i, args.shards),
           "--global-verdict", str(args.verdict), "--no-knowledge", "--drop-intermediate", *(["--keep-stale"] if args.keep_stale else [])]
    logfile = args.data_root / "logs" / f"{source}_pipe_s{i}of{args.shards}.log"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    with logfile.open("a") as f:
        subprocess.run(cmd, check=True, stdout=f, stderr=subprocess.STDOUT, env=env, cwd=REPO_ROOT)


def minio_sizes(remote: str, source: str) -> dict[str, int]:
    """Tên -> cỡ của mọi file đang có ở <remote>/<nguồn>/cpu/ (rỗng nếu thư mục chưa có)."""
    out: dict[str, int] = {}

    def go() -> None:
        r = subprocess.run([os.getenv("RCLONE", "rclone"), "lsjson", f"{remote}/{source}/cpu/", "--files-only"], capture_output=True, text=True)
        if r.returncode not in (0, 3):  # 3 = thư mục không tồn tại
            raise RuntimeError(r.stderr[:500])
        out.clear()
        out.update({x["Name"]: x["Size"] for x in json.loads(r.stdout or "[]")} if r.returncode == 0 else {})

    retry(f"liệt kê MinIO {source}", go)
    return out


def fetch_minio(remote: str, source: str, name: str, dst: Path) -> None:
    """Tải lại một file xuất từ MinIO (để đẩy bù sang đích khác khi bản cục bộ đã xoá)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    retry(f"tải {name}", lambda: subprocess.run([os.getenv("RCLONE", "rclone"), "copyto", f"{remote}/{source}/cpu/{name}", str(dst)],
                                                check=True, capture_output=True, text=True))


def prepare_shard(args, source: str, i: int, entry: dict, pool: ProcessPoolExecutor) -> dict:
    """
    Tạo file xuất của phần i: finalize, kiểm số dòng, đổi sang file xuất, kiểm lại số dòng, xoá clean.parquet (giữ nếu --keep-clean).

    Trả về {rows, tokens, bytes}. Phần đã bị xoá 05_dedup thì chỉ tải lại từ MinIO.

    Raises:
        RuntimeError: số dòng không khớp, hoặc phần đã xoá stage mà chưa có trên MinIO.
    """
    name = f"train-{i:05d}-of-{args.shards:05d}.parquet"
    dst = args.out / "data" / source / name
    if dst.exists() and entry.get("bytes") == dst.stat().st_size:
        return {}
    run_dir = args.data_root / "processed" / "pipeline_runs" / run_name(source, i, args.shards)
    if entry.get("freed"):
        if entry.get("rows") and "minio" not in entry.get("pushed", []):
            raise RuntimeError(f"{run_dir.name}: stage đã xoá nhưng chưa có trên MinIO")
        fetch_minio(args.minio_remote, source, name, dst)
        return {}
    clean = run_dir / "clean.parquet"
    finalize_shard(args, source, i)
    manifest = read_json(run_dir / "manifest.json") or {}
    expected = manifest.get("finalize", {}).get("clean_rows")
    if not clean.exists() or pq.ParquetFile(clean).metadata.num_rows != expected:
        raise RuntimeError(f"{run_dir.name}: clean.parquet thiếu hoặc lệch số dòng (manifest {expected})")
    res = pool.submit(export_one, (str(clean), str(dst))).result()
    if res["rows"] != expected or pq.ParquetFile(dst).metadata.num_rows != expected:
        raise RuntimeError(f"{run_dir.name}: file xuất lệch số dòng ({res['rows']} / {expected})")
    if not args.keep_clean:
        clean.unlink()
    return res


class Deliverer:
    """Giữ trạng thái giao hàng của một lần chạy: đẩy từng nhóm file, ghi sổ, giải phóng đĩa."""

    def __init__(self, args) -> None:
        """Nhận tham số dòng lệnh; đích hỏng hẳn được nhớ trong `down` cho mọi nguồn."""
        self.args = args
        self.targets = [t for t, on in (("minio", args.minio), ("hf", args.hf)) if on]
        self.down: set[str] = set()
        self.failed: list[str] = []
        self.lock = threading.Lock()

    def state_path(self, source: str) -> Path:
        """File sổ giao hàng của một nguồn."""
        return self.args.data_root / "state" / "deliver" / f"{source}.json"

    def done(self, entry: dict) -> bool:
        """Phần này đã xong với mọi đích được yêu cầu chưa (không có đích: chỉ cần đã xuất)."""
        if not self.targets:
            return False
        return "rows" in entry and set(self.targets) <= set(entry.get("pushed", []))

    def push_group(self, source: str, state: dict, group: list[int]) -> None:
        """Đẩy một nhóm phần đã xuất tới các đích còn sống, kiểm cỡ trên MinIO, rồi xoá stage / file xuất theo tuỳ chọn."""
        args = self.args
        names = {i: f"train-{i:05d}-of-{args.shards:05d}.parquet" for i in group}
        files = {i: args.out / "data" / source / names[i] for i in group}
        for i in group:
            if state[names[i]]["rows"] == 0:  # phần không có văn bản nào: không đẩy file rỗng
                state[names[i]]["pushed"] = list(self.targets)
        for target in self.targets:
            pend = [i for i in group if target not in state[names[i]].get("pushed", [])]
            if not pend or target in self.down:
                continue
            try:
                if target == "minio":
                    push_minio([files[i] for i in pend], args.minio_remote, source)
                    sizes = minio_sizes(args.minio_remote, source)
                    bad = [names[i] for i in pend if sizes.get(names[i]) != state[names[i]]["bytes"]]
                    if bad:
                        raise RuntimeError(f"cỡ trên MinIO không khớp: {bad[:5]}")
                else:
                    push_hf([files[i] for i in pend], args.repo_id, source)
            except Exception as e:  # noqa: BLE001
                msg = getattr(e, "stderr", None) or str(e)
                log.error("%s: đích %s hỏng, bỏ đích này cho phần còn lại: %s", source, target, msg[:1500])
                self.down.add(target)
                self.failed.append(f"{source}:{target}")
                continue
            for i in pend:
                state[names[i]].setdefault("pushed", []).append(target)
            write_json_atomic(self.state_path(source), state)
        for i in group:
            entry = state[names[i]]
            safe = "minio" in entry.get("pushed", [])  # chỉ xoá dữ liệu cục bộ khi MinIO đã giữ bản đúng cỡ (hoặc phần rỗng)
            if args.free_stages and safe:
                run_dir = args.data_root / "processed" / "pipeline_runs" / run_name(source, i, args.shards)
                entry["freed"] = True
                write_json_atomic(self.state_path(source), state)
                (run_dir / "05_dedup.parquet").unlink(missing_ok=True)
                (run_dir / "05b_content.parquet").unlink(missing_ok=True)  # file nhỏ của stage content, vô dụng khi 05_dedup đã xoá
                (run_dir / "clean.parquet").unlink(missing_ok=True)
            if safe and all(t in entry.get("pushed", []) or t in self.down for t in self.targets):
                files[i].unlink(missing_ok=True)
        write_json_atomic(self.state_path(source), state)

    def wait_for_disk(self) -> None:
        """Đợi tới khi ổ dữ liệu và ổ xuất còn đủ chỗ."""
        while True:
            free = shutil.disk_usage(self.args.data_root).free / 1e9
            local = shutil.disk_usage(self.args.out).free / 1e9
            if free >= self.args.min_free_gb and local >= self.args.min_free_gb:
                return
            log.warning("thiếu đĩa (dữ liệu %.0f GB, xuất %.0f GB, cần %d GB): đợi 5 phút", free, local, self.args.min_free_gb)
            time.sleep(300)

    def run_source(self, source: str) -> None:
        """Giao toàn bộ (hoặc --only) phần của một nguồn: `jobs` phần finalize song song, đẩy theo nhóm `batch` ngay khi đủ."""
        args = self.args
        path = self.state_path(source)
        path.parent.mkdir(parents=True, exist_ok=True)
        state: dict = read_json(path) or {}
        wanted = args.only if args.only is not None else range(args.shards)
        names = {i: f"train-{i:05d}-of-{args.shards:05d}.parquet" for i in wanted}
        todo = [i for i in wanted if not self.done(state.get(names[i], {}))]
        runs = args.data_root / "processed" / "pipeline_runs"
        missing = [i for i in todo if not state.get(names[i], {}).get("freed") and not (runs / run_name(source, i, args.shards) / "05_dedup.parquet").exists()]
        if missing:
            raise SystemExit(f"{source}: thiếu 05_dedup.parquet ở {len(missing)} phần, ví dụ {missing[:5]}")
        if args.minio:  # nhìn đích trước: file đã có mà sổ không ghi là mình đẩy thì dừng, không ghi đè
            known = {n for n, e in state.items() if "bytes" in e}
            strange = sorted(set(minio_sizes(args.minio_remote, source)) - known)
            if strange:
                raise SystemExit(f"{source}: MinIO đã có file không do sổ này ghi: {strange[:5]} (kiểm tra rồi mới chạy)")
        log.info("%s: %d phần cần làm", source, len(todo))
        ready: list[int] = []
        queue = list(todo)
        with ProcessPoolExecutor(args.jobs, mp_context=multiprocessing.get_context("spawn")) as procs, ThreadPoolExecutor(args.jobs) as threads:
            running: dict = {}
            while queue or running or ready:
                while queue and len(running) < args.jobs and len(ready) < 2 * args.batch:
                    self.wait_for_disk()
                    i = queue.pop(0)
                    running[threads.submit(prepare_shard, args, source, i, dict(state.get(names[i], {})), procs)] = i
                if running:
                    finished, _ = wait(running, timeout=60, return_when=FIRST_COMPLETED)
                    for fut in finished:
                        i = running.pop(fut)
                        try:
                            res = fut.result()
                        except Exception as e:  # noqa: BLE001 — một phần hỏng không dừng cả nguồn
                            log.error("%s phần %d lỗi: %s", source, i, str(e)[:800])
                            self.failed.append(f"{source}:{i}")
                            continue
                        state.setdefault(names[i], {}).update(res)
                        write_json_atomic(path, state)
                        ready.append(i)
                if ready and (len(ready) >= args.batch or not (queue or running)):
                    group, ready = ready[:args.batch], ready[args.batch:]
                    self.push_group(source, state, group)
                    vals = list(state.values())
                    log.info("%s: %d/%d phần đã xuất; %.2f triệu đoạn, %.2f tỷ token, %.1f GB", source, sum("rows" in v for v in vals), args.shards,
                             sum(v.get("rows", 0) for v in vals) / 1e6, sum(v.get("tokens", 0) for v in vals) / 1e9, sum(v.get("bytes", 0) for v in vals) / 1e9)


def parse_args(argv: list[str] | None = None):
    """Đọc tham số dòng lệnh."""
    p = argparse.ArgumentParser(description="Finalize, xuất, đẩy và giải phóng đĩa theo từng phần.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--out", type=Path, required=True, help="Thư mục xuất tạm (nên ở ổ cục bộ).")
    p.add_argument("--sources", required=True, help="Các nguồn, cách nhau bằng dấu phẩy, làm lần lượt.")
    p.add_argument("--verdict", type=Path, required=True, help="Thư mục verdict của dedup_global_scale.py.")
    p.add_argument("--shards", type=int, default=128)
    p.add_argument("--only", type=lambda s: [int(x) for x in s.split(",")], default=None, help="Chỉ làm các phần này.")
    p.add_argument("--jobs", type=int, default=24, help="Số phần finalize song song.")
    p.add_argument("--batch", type=int, default=8, help="Số file mỗi đợt đẩy (một commit HF).")
    p.add_argument("--min-free-gb", type=int, default=80)
    p.add_argument("--minio", action="store_true")
    p.add_argument("--minio-remote", default="minio:datacrawl/processed")
    p.add_argument("--hf", action="store_true")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--free-stages", action="store_true", help="Xoá 05_dedup.parquet của phần đã có đúng cỡ trên MinIO (cần --minio).")
    p.add_argument("--keep-clean", action="store_true", help="Giữ clean.parquet (để kiểm chất lượng khi chạy thử).")
    p.add_argument("--keep-stale", action="store_true", help="Finalize từ 05_dedup đã có dù không kiểm được vân tay (vd dữ liệu thô đã xoá).")
    args = p.parse_args(argv)
    if args.free_stages and not args.minio:
        p.error("--free-stages cần --minio")
    if not args.verdict.is_dir():
        p.error(f"--verdict phải là thư mục: {args.verdict}")
    return args


def main(argv: list[str] | None = None) -> int:
    """Giao lần lượt từng nguồn; trả 0 nếu mọi phần và mọi đích đều xong."""
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.data_root / "state" / "deliver").mkdir(parents=True, exist_ok=True)
    _lock = acquire_run_lock(args.data_root / "state" / "deliver")
    if args.hf:
        from dotenv import load_dotenv
        from huggingface_hub import HfApi
        load_dotenv(REPO_ROOT / ".env")
        if not HfApi().dataset_info(args.repo_id).private:
            raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    d = Deliverer(args)
    for source in args.sources.split(","):
        d.run_source(source)
    if d.failed:
        print("LỖI:", json.dumps(d.failed))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
