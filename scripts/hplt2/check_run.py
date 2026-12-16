"""
Kiểm tiến độ lần chạy cả kho `hplt2_vi` (các phần ingest -> dedup, rồi stage content). Chỉ đọc.

    uv run --no-sync python scripts/hplt2/check_run.py                 # in tình trạng một lần
    uv run --no-sync python scripts/hplt2/check_run.py --wait          # đợi tới khi xong hoặc có sự cố rồi thoát

`--wait` thoát với mã: 0 = xong cả hai bước; 1 = có phần lỗi; 2 = tiến trình đã dừng mà chưa xong; 3 = đĩa trống dưới ngưỡng;
4 = quá lâu không có phần nào xong thêm. Không tự chạy lại và không dừng tiến trình nào.
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

SOURCE = "hplt2_vi"
STEPS = {"dedup": "shards", "content": "content"}  # khoá trong manifest -> tên bước của run_pipeline_cpu.sh


def shard_status(data_root: Path, shards: int) -> dict[str, list[float]]:
    """Với mỗi bước, giờ sửa manifest của các phần đã xong bước đó (manifest đang ghi dở thì bỏ qua lượt này)."""
    done: dict[str, list[float]] = {step: [] for step in STEPS}
    for path in (data_root / "processed" / "pipeline_runs").glob(f"{SOURCE}_full_s*of{shards}/manifest.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            mtime = path.stat().st_mtime
        except (OSError, ValueError):
            continue
        for step in STEPS:
            if step in manifest:
                done[step].append(mtime)
    return done


def failed_shards(data_root: Path) -> list[str]:
    """Các phần lỗi của nguồn này mà run_pipeline_cpu.sh đã ghi lại."""
    out: list[str] = []
    for name in STEPS.values():
        path = data_root / "logs" / f"pipe_failed_{name}.txt"
        if path.is_file():
            out += [f"{name}:{line.split()[1]}" for line in path.read_text().splitlines() if line.startswith(f"{SOURCE} ")]
    return out


def is_running() -> bool:
    """Còn tiến trình chạy phần nào của nguồn này không (đọc /proc)."""
    for path in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            cmd = path.read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if SOURCE in cmd and ("run_part" in cmd or "run_pipeline.py" in cmd):
            return True
    return False


def eta_hours(times: list[float], shards: int, window: int = 200) -> float | None:
    """Số giờ còn lại, suy từ tốc độ của `window` phần xong gần nhất; None khi chưa đủ số đo."""
    recent = sorted(times)[-window:]
    if len(recent) < 50 or recent[-1] <= recent[0]:
        return None
    return (shards - len(times)) / ((len(recent) - 1) / (recent[-1] - recent[0])) / 3600


def report(data_root: Path, shards: int) -> dict:
    """In tình trạng hiện tại và trả về số liệu để quyết định có thoát không."""
    done = shard_status(data_root, shards)
    failed = failed_shards(data_root)
    free = shutil.disk_usage(data_root).free / 1e9
    state = {"done": {s: len(t) for s, t in done.items()}, "failed": failed, "free_gb": free, "running": is_running(),
             "latest": max((t for times in done.values() for t in times), default=0.0)}
    current = "dedup" if state["done"]["dedup"] < shards else "content"
    eta = eta_hours(done[current], shards) if state["done"][current] < shards else None
    print(f"{time.strftime('%F %T')}  phần xong đến dedup {state['done']['dedup']}/{shards}, content {state['done']['content']}/{shards}; "
          f"lỗi {len(failed)}; đĩa trống {free:.0f} GB; {'đang chạy' if state['running'] else 'KHÔNG còn tiến trình'}"
          f"{f'; bước {current} còn khoảng {eta:.1f} giờ' if eta is not None else ''}", flush=True)
    return state


def main() -> int:
    """In tình trạng; với --wait thì lặp tới khi xong hoặc gặp sự cố."""
    p = argparse.ArgumentParser(description="Kiểm tiến độ lần chạy cả kho hplt2_vi.")
    p.add_argument("--data-root", type=Path, default=Path("data"))
    p.add_argument("--shards", type=int, default=1000)
    p.add_argument("--wait", action="store_true", help="Đợi tới khi xong hoặc có sự cố.")
    p.add_argument("--interval", type=int, default=600, help="Số giây giữa hai lần kiểm.")
    p.add_argument("--min-free-gb", type=float, default=60.0)
    p.add_argument("--stall-hours", type=float, default=3.0, help="Không có phần nào xong thêm quá lâu thì báo.")
    args = p.parse_args()
    started = time.time()
    idle = 0  # số lần liên tiếp không thấy tiến trình (giữa hai bước make có khoảng trống ngắn)
    while True:
        s = report(args.data_root, args.shards)
        complete = all(n >= args.shards for n in s["done"].values())
        idle = 0 if s["running"] else idle + 1
        if complete and not s["failed"] and not s["running"]:
            print("KẾT QUẢ: XONG cả shards và content")
            return 0
        if not args.wait:
            return 0
        if s["failed"]:
            print(f"KẾT QUẢ: CÓ PHẦN LỖI: {', '.join(s['failed'][:20])} (nhật ký data/logs/{SOURCE}_pipe_s<i>of{args.shards}.log)")
            return 1
        if idle >= 2:
            print("KẾT QUẢ: ĐÃ DỪNG mà chưa xong")
            return 2
        if s["free_gb"] < args.min_free_gb:
            print(f"KẾT QUẢ: ĐĨA sắp đầy ({s['free_gb']:.0f} GB)")
            return 3
        if time.time() - max(s["latest"], started) > args.stall_hours * 3600:
            print(f"KẾT QUẢ: ĐỨNG, hơn {args.stall_hours:g} giờ không có phần nào xong thêm")
            return 4
        time.sleep(min(args.interval, 60) if not s["running"] else args.interval)


if __name__ == "__main__":
    sys.exit(main())
