"""
Tải 3 nguồn web / báo đã chốt (NS-81) từ Hugging Face về `<data-root>/raw/<khoá>/`, chạy tiếp được.

Thứ tự tải:
    1. bkai_news     bkai-foundation-models/BKAINewsCorpus (cả repo, ~29 GB)
    2. tmnam20_news  tmnam20/Vietnamese-News (cả repo, ~22 GB)
    3. hplt2_vi      HPLT/HPLT2.0_cleaned, chỉ config `vie_Latn` (thư mục vie_Latn_1..5, ~270 GB)
HPLT 3.0 không tải ở đây.

Mỗi repo ghim một revision; giữ nguyên đường dẫn như trên HF và thư mục `.cache/` của HF.
Mỗi file tải xong được kiểm kích thước + sha256 (file LFS) rồi ghi state trong `state/<khoá>/`;
lần chạy sau bỏ qua file đã xong. Trước mỗi file, nếu đĩa trống sẽ xuống dưới `--min-free-gib`
(mặc định 450 GiB) thì dừng gọn. Dòng cuối của log là `XONG TOAN BO` hoặc `DUNG: <lý do>`.

Ví dụ:
    .venv/bin/python scripts/web_news/download.py --data-root data --dry-run
    setsid nohup .venv/bin/python -u scripts/web_news/download.py --data-root data >> data/logs/web_news_download.log 2>&1 &
    .venv/bin/python scripts/web_news/download.py --data-root data --status
"""

import argparse
import logging
import os
import shutil
import signal
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from huggingface_hub import HfApi  # noqa: E402
from huggingface_hub.utils import disable_progress_bars  # noqa: E402

from vi_corpus.common.state import acquire_run_lock  # noqa: E402
from vi_corpus.sea.checkpoint import Checkpoint  # noqa: E402
from vi_corpus.sea.datasets import DatasetSpec  # noqa: E402
from vi_corpus.sea.downloader import cleanup_incomplete  # noqa: E402
from vi_corpus.sea.hub import RemoteFile, download_file, list_remote_files, load_token  # noqa: E402

logger = logging.getLogger("vi_corpus")

GB = 1000**3
GIB = 1024**3
DONE_MARKER = "XONG TOAN BO"
STOP_MARKER = "DUNG:"


@dataclass(frozen=True)
class Source:
    """
    Một nguồn cần tải.

    Attributes:
        key:      Tên thư mục dưới `raw/` và `state/`.
        repo_id:  Repo dataset trên Hugging Face.
        revision: Mã commit được ghim.
        dirs:     Các thư mục trong repo cần tải ("" = cả repo).
    """

    key: str
    repo_id: str
    revision: str
    dirs: tuple[str, ...] = ("",)

    def spec(self, directory: str = "") -> DatasetSpec:
        """DatasetSpec tương ứng, để dùng lại hàm liệt kê / tải của SEA."""
        return DatasetSpec(
            key=self.key, repo_id=self.repo_id, vi_dir=directory, description=self.key,
            raw_root="raw", revision=self.revision,
        )


# Thứ tự trong tuple là thứ tự tải. Revision ghim ngày 2026-12-08.
SOURCES = (
    Source("bkai_news", "bkai-foundation-models/BKAINewsCorpus", "783321886d11abffe99316606f21d68cbfd973be"),
    Source("tmnam20_news", "tmnam20/Vietnamese-News", "a5a26c8bf7c36ccb0870e9bb94474c021fcfd757"),
    Source(
        "hplt2_vi", "HPLT/HPLT2.0_cleaned", "d1324a5283f762ee62c2a5c81de08fc6450ea540",
        # config `vie_Latn` trong README của repo là mẫu `vie_Latn*/train-*`
        dirs=tuple(f"vie_Latn_{i}" for i in range(1, 6)),
    ),
)


class DiskFloorReached(Exception):
    """Tải thêm file sẽ làm đĩa trống xuống dưới ngưỡng cho phép."""


def is_complete(ckpt: Checkpoint, raw_dir: Path, remote: RemoteFile) -> bool:
    """File xong khi state là "done" (khớp kích thước, sha256) và file trên đĩa còn đúng kích thước."""
    local = raw_dir / remote.path
    return (
        ckpt.is_done(remote.path, remote.size, remote.sha256)
        and local.is_file()
        and local.stat().st_size == remote.size
    )


def list_source(api: HfApi, source: Source, max_retries: int) -> list[RemoteFile]:
    """Liệt kê mọi file cần tải của một nguồn tại revision đã ghim."""
    files: list[RemoteFile] = []
    for directory in source.dirs:
        found = list_remote_files(api, source.spec(directory), source.revision, max_retries)
        if not found:
            raise RuntimeError(f"{source.repo_id}/{directory}: không có file nào")
        files += found
    return files


class Progress:
    """Luồng nền ghi tiến độ định kỳ: dung lượng đã có, tốc độ, thời gian còn lại, đĩa trống."""

    def __init__(self, data_root: Path, total: int, done: int, interval: int):
        """Khởi tạo với tổng số byte, số byte đã xong và chu kỳ ghi log (giây)."""
        self.data_root = data_root
        self.total = total
        self.done = done
        self.interval = interval
        self.fetched = 0  # byte của các file tải xong trong lần chạy này
        self.started = time.time()
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def partial_bytes(self) -> int:
        """Số byte đang tải dở (các file *.incomplete trong .cache của HF)."""
        total = 0
        for source in SOURCES:
            cache = self.data_root / "raw" / source.key / ".cache" / "huggingface" / "download"
            for path in cache.rglob("*.incomplete"):
                try:
                    total += path.stat().st_blocks * 512  # byte thật đã ghi (file có thể được cấp trước)
                except FileNotFoundError:  # vừa tải xong, đã đổi tên
                    pass
        return total

    def _loop(self) -> None:
        """Ghi một dòng tiến độ sau mỗi chu kỳ."""
        while not self.stop_event.wait(self.interval):
            try:
                partial = self.partial_bytes()
                have = min(self.done + partial, self.total)
                speed = (self.fetched + partial) / max(time.time() - self.started, 1)
                eta = (self.total - have) / speed / 3600 if speed else float("inf")
                logger.info(
                    "Tiến độ %.1f/%.1f GB (%.1f%%) | TB %.0f MB/s | còn khoảng %.1f giờ | đĩa trống %.0f GiB",
                    have / GB, self.total / GB, 100 * have / self.total, speed / 1e6, eta,
                    shutil.disk_usage(self.data_root).free / GIB,
                )
            except Exception as exc:  # noqa: BLE001 — lỗi khi đo tiến độ không được ảnh hưởng việc tải
                logger.warning("Không đo được tiến độ: %s", exc)


def download_source(
    source: Source,
    files: list[RemoteFile],
    data_root: Path,
    token: str,
    progress: Progress,
    args: argparse.Namespace,
) -> int:
    """
    Tải các file còn thiếu của một nguồn.

    Chỉ giữ tối đa `--workers` file đang tải; trước khi giao file mới thì kiểm đĩa trống
    (trừ cả phần của các file đang tải).

    Returns:
        Số file lỗi.

    Raises:
        DiskFloorReached: đĩa không đủ; các file đang tải được làm xong trước khi ném lỗi.
    """
    raw_dir = data_root / "raw" / source.key
    ckpt = Checkpoint(data_root / "state" / source.key)
    pending = [f for f in files if not is_complete(ckpt, raw_dir, f)]
    logger.info(
        "=== %s (%s @ %s): %d file, cần tải %d (%.1f GB) ===", source.key, source.repo_id,
        source.revision[:10], len(files), len(pending), sum(f.size for f in pending) / GB,
    )
    raw_dir.mkdir(parents=True, exist_ok=True)
    cleanup_incomplete(raw_dir)

    def _work(remote: RemoteFile) -> None:
        """Tải một file, kiểm sha256 và ghi state "done" ngay khi xong."""
        started = time.time()
        download_file(source.spec(), remote, source.revision, raw_dir, token, True, args.max_retries)
        ckpt.mark_done(
            remote.path,
            {
                "size": remote.size,
                "sha256": remote.sha256,
                "sha256_verified": bool(remote.sha256),
                "revision": source.revision,
                "seconds": round(time.time() - started, 1),
                "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
        )

    queue = list(pending)
    running: dict = {}
    failed = 0
    disk_stop = ""
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        while queue or running:
            while queue and len(running) < args.workers and not disk_stop:
                remote = queue[0]
                free = shutil.disk_usage(data_root).free
                reserved = sum(f.size for f in running.values())
                if free - reserved - remote.size < args.min_free_gib * GIB:
                    disk_stop = (
                        f"đĩa trống {free / GIB:.0f} GiB, tải thêm {source.key}/{remote.path} sẽ xuống dưới "
                        f"{args.min_free_gib} GiB"
                    )
                    logger.warning("Ngừng giao file mới: %s. Chờ %d file đang tải.", disk_stop, len(running))
                    break
                queue.pop(0)
                running[pool.submit(_work, remote)] = remote
            if not running:
                break
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for fut in finished:
                remote = running.pop(fut)
                try:
                    fut.result()
                    progress.done += remote.size
                    progress.fetched += remote.size
                    logger.info("Xong %s/%s (%.2f GB)", source.key, remote.path, remote.size / GB)
                except Exception as exc:  # noqa: BLE001 — một file lỗi không làm dừng cả nguồn
                    failed += 1
                    ckpt.mark_failed(remote.path, f"{type(exc).__name__}: {exc}")
                    logger.error("LỖI %s/%s: %s: %s", source.key, remote.path, type(exc).__name__, exc)
    if disk_stop:
        raise DiskFloorReached(disk_stop)
    logger.info("Hết nguồn %s: lỗi %d file.", source.key, failed)
    return failed


def print_status(data_root: Path) -> None:
    """In tiến độ từng nguồn từ manifest và state trên đĩa (không cần mạng)."""
    for source in SOURCES:
        state_dir = data_root / "state" / source.key
        manifest = Checkpoint(state_dir).read_manifest() if state_dir.exists() else None
        if not manifest:
            print(f"[{source.key}] chưa chạy lần nào")
            continue
        ckpt = Checkpoint(state_dir)
        files = [RemoteFile(f["path"], f["size"], f["sha256"]) for f in manifest["files"]]
        done = [f for f in files if is_complete(ckpt, data_root / "raw" / source.key, f)]
        failed = sum(s.get("status") == "failed" for s in ckpt.all_states())
        print(
            f"[{source.key}] {len(done)}/{len(files)} file | {sum(f.size for f in done) / GB:.1f}/"
            f"{sum(f.size for f in files) / GB:.1f} GB | lỗi {failed}"
        )


def run(args: argparse.Namespace) -> int:
    """
    Liệt kê cả 3 nguồn, báo tổng dung lượng, rồi tải lần lượt.

    Returns:
        Số file lỗi trên cả 3 nguồn.
    """
    data_root: Path = args.data_root
    token = load_token()
    api = HfApi(token=token)
    listed = {s.key: list_source(api, s, args.max_retries) for s in SOURCES}

    total = done = 0
    for source in SOURCES:
        files = listed[source.key]
        size = sum(f.size for f in files)
        have = 0
        if (data_root / "state" / source.key).exists():
            ckpt = Checkpoint(data_root / "state" / source.key)
            have = sum(f.size for f in files if is_complete(ckpt, data_root / "raw" / source.key, f))
        total += size
        done += have
        logger.info(
            "Nguồn %-13s %5d file %8.2f GB (%.1f GiB) | đã có %.2f GB",
            source.key, len(files), size / GB, size / GIB, have / GB,
        )
    free = shutil.disk_usage(data_root).free
    after = (free - (total - done)) / GIB
    logger.info(
        "Tổng %.2f GB (%.1f GiB) | còn phải tải %.2f GB | đĩa trống %.0f GiB | dự kiến còn %.0f GiB | ngưỡng %d GiB",
        total / GB, total / GIB, (total - done) / GB, free / GIB, after, args.min_free_gib,
    )
    if after < args.min_free_gib:
        logger.warning("Không đủ chỗ cho cả 3 nguồn: sẽ tải tới ngưỡng rồi dừng.")
    if args.dry_run:
        return 0

    for source in SOURCES:
        Checkpoint(data_root / "state" / source.key).write_manifest(
            {
                "repo_id": source.repo_id,
                "revision": source.revision,
                "dirs": list(source.dirs),
                "files": [{"path": f.path, "size": f.size, "sha256": f.sha256} for f in listed[source.key]],
            }
        )

    progress = Progress(data_root, total, done, args.progress_seconds)
    progress.thread.start()
    failed = 0
    try:
        for source in SOURCES:
            failed += download_source(source, listed[source.key], data_root, token, progress, args)
    finally:
        progress.stop_event.set()
    return failed


def _on_signal(signum: int, _frame: object) -> None:
    """Khi bị dừng bằng tín hiệu: ghi dòng kết thúc rồi thoát ngay (state được ghi nguyên tử nên an toàn)."""
    os.write(1, f"{STOP_MARKER} nhận tín hiệu {signal.Signals(signum).name}; chạy lại đúng lệnh cũ để tải tiếp\n".encode())
    os._exit(128 + signum)


def main() -> None:
    """Đọc tham số, chạy tải, và luôn kết thúc log bằng `XONG TOAN BO` hoặc `DUNG: <lý do>`."""
    parser = argparse.ArgumentParser(description="Tải BKAINewsCorpus, Vietnamese-News và HPLT 2.0 vie_Latn.")
    parser.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")), help="Thư mục dữ liệu.")
    parser.add_argument("--workers", type=int, default=8, help="Số file tải cùng lúc (mặc định 8).")
    parser.add_argument("--max-retries", type=int, default=8, help="Số lần thử lại mỗi file (chờ tăng dần).")
    parser.add_argument("--min-free-gib", type=int, default=450, help="Dừng khi đĩa trống sẽ xuống dưới ngần này GiB.")
    parser.add_argument("--progress-seconds", type=int, default=60, help="Chu kỳ ghi dòng tiến độ (giây).")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ liệt kê và báo dung lượng.")
    parser.add_argument("--status", action="store_true", help="Chỉ in tiến độ rồi thoát.")
    args = parser.parse_args()

    if args.status:
        print_status(args.data_root)
        return

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    logger.propagate = False
    disable_progress_bars()
    args.data_root.mkdir(parents=True, exist_ok=True)

    # khoá giữ tới khi tiến trình kết thúc, chặn hai lượt chạy trùng
    locks = [] if args.dry_run else [acquire_run_lock(args.data_root / "state" / s.key) for s in SOURCES]  # noqa: F841
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)

    code = 0
    try:
        logger.info("Bắt đầu, PID %d", os.getpid())
        failed = run(args)
        if failed:
            code, last = 1, f"{STOP_MARKER} còn {failed} file lỗi; chạy lại đúng lệnh cũ để thử lại"
        else:
            last = "Chạy thử xong (--dry-run)" if args.dry_run else DONE_MARKER
    except DiskFloorReached as exc:
        code, last = 2, f"{STOP_MARKER} {exc}"
    except BaseException as exc:  # noqa: BLE001 — mọi cách chết đều phải để lại dòng kết thúc
        logger.exception("Lỗi ngoài dự kiến")
        code, last = 1, f"{STOP_MARKER} {type(exc).__name__}: {str(exc)[:300]}"
    print(last, flush=True)
    sys.stderr.flush()
    os._exit(code)  # không chờ luồng nền, không in thêm gì sau dòng kết thúc


if __name__ == "__main__":
    main()
