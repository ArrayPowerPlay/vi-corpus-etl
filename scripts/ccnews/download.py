"""
Tải phần tiếng Việt của `stanford-oval/ccnews` (CC-NEWS đa ngôn ngữ, 479 file, ~967 GB) về `<data-root>/raw/ccnews_vi/`, chạy tiếp được.

Vì sao phải lọc lúc tải: mỗi file có 1.000.000 dòng của mọi ngôn ngữ trộn lẫn trong một row group và chỉ ~0,94% là tiếng Việt, nên không lấy
riêng được phần tiếng Việt bằng range request; giữ cả bộ thì tốn 967 GB đĩa. Cách làm: tải từng file gốc vào thư mục tạm, kiểm kích thước +
sha256 (LFS) của file gốc, chỉ giữ các dòng `language == "vi"` (đủ cả 15 cột, nguyên giá trị, đúng thứ tự gốc) ghi thành `raw/ccnews_vi/<tên file>`
rồi xoá file gốc. Tên file đầu ra giống tên trên HF. Mỗi file ghi một dòng vào `raw/ccnews_vi/_manifest.jsonl` (sha256 file gốc, số dòng gốc,
số dòng tiếng Việt, revision) để truy nguồn.

Revision ghim: REVISION bên dưới. Ví dụ:
    uv run --no-sync python scripts/ccnews/download.py --data-root data --workers 6 --limit-files 2     # thử
    setsid nohup uv run --no-sync python -u scripts/ccnews/download.py --data-root data --workers 6 >> data/logs/ccnews_download.log 2>&1 &
    uv run --no-sync python scripts/ccnews/download.py --data-root data --status
Dòng cuối log là `XONG TOAN BO` hoặc `DUNG: <lý do>`.
"""

import argparse
import hashlib
import json
import logging
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

import pyarrow as pa  # noqa: E402
import pyarrow.compute as pc  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from huggingface_hub import HfApi, hf_hub_download  # noqa: E402
from huggingface_hub.utils import disable_progress_bars  # noqa: E402


logger = logging.getLogger("vi_corpus")

REPO_ID = "stanford-oval/ccnews"
REVISION = "d733e654c9a506df519e1a166a86c118c7657ce4"  # ghim 2026-12-17
KEY = "ccnews_vi"
LANG = "vi"
OUT_ROW_GROUP = 20_000  # dòng / row group đầu ra (mỗi file ~9.000 dòng vi nên thường chỉ có 1 row group)
GIB = 1024**3
MANIFEST = "_manifest.jsonl"
DONE_MARKER = "XONG TOAN BO"
STOP_MARKER = "DUNG:"
_lock = threading.Lock()


def sha256_file(path: Path) -> str:
    """sha256 của một file, đọc từng khối 8 MiB."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8 << 20), b""):
            h.update(block)
    return h.hexdigest()


def read_manifest(path: Path) -> dict[str, dict]:
    """Đọc manifest (dòng cuối của mỗi file thắng); dòng cuối bị cắt dở thì bỏ qua."""
    out: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            out[rec["file"]] = rec
    return out


def process_file(name: str, size: int, sha: str, raw_dir: Path, tmp_dir: Path, token: str | None) -> dict:
    """
    Tải một file gốc, kiểm cỡ + sha256, giữ dòng tiếng Việt, ghi atomic, xoá file gốc.

    Returns:
        Bản ghi manifest của file.

    Raises:
        RuntimeError: nếu cỡ hoặc sha256 file gốc không khớp metadata của HF.
    """
    src = Path(hf_hub_download(REPO_ID, name, repo_type="dataset", revision=REVISION, local_dir=tmp_dir, token=token))
    try:
        if src.stat().st_size != size:
            raise RuntimeError(f"{name}: cỡ {src.stat().st_size} != {size}")
        got = sha256_file(src)
        if sha and got != sha:
            raise RuntimeError(f"{name}: sha256 {got} != {sha}")
        pf = pq.ParquetFile(src)
        tables, total = [], 0
        for batch in pf.iter_batches(batch_size=100_000):
            total += batch.num_rows
            tbl = pa.Table.from_batches([batch])
            tables.append(tbl.filter(pc.equal(tbl["language"], LANG)))
        vi = pa.concat_tables(tables)
        dest = raw_dir / name
        part = dest.with_name(dest.name + ".part")
        pq.write_table(vi, part, compression="zstd", row_group_size=OUT_ROW_GROUP)
        os.replace(part, dest)
        return {"file": name, "revision": REVISION, "source_sha256": got, "source_bytes": size, "rows_total": total,
                "rows_vi": vi.num_rows, "out_bytes": dest.stat().st_size}
    finally:
        src.unlink(missing_ok=True)


def main() -> int:
    """Điểm vào: liệt kê file, bỏ file đã có trong manifest, tải + lọc song song, ghi manifest từng file."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", type=Path, default=Path(os.environ.get("SEA_DATA_ROOT", "data")))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit-files", type=int, default=0, help="chỉ làm N file đầu (0 = hết)")
    ap.add_argument("--min-free-gib", type=int, default=150, help="dưới ngưỡng đĩa trống này thì dừng gọn")
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    disable_progress_bars()
    raw_dir = args.data_root / "raw" / KEY
    tmp_dir = args.data_root / "scratch" / "ccnews_dl"
    raw_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    token = os.environ.get("HF_TOKEN") or None  # bộ công khai: không có token vẫn tải được
    info = HfApi().dataset_info(REPO_ID, revision=REVISION, files_metadata=True, token=token)
    files = sorted((s.rfilename, s.size, (s.lfs.sha256 if s.lfs else "")) for s in info.siblings if s.rfilename.endswith(".parquet"))
    manifest = read_manifest(raw_dir / MANIFEST)
    todo = [f for f in files if f[0] not in manifest or not (raw_dir / f[0]).exists()]
    logger.info("ccnews: %d file trên HF, %d đã xong, %d còn lại; vi hiện có %d dòng", len(files), len(files) - len(todo),
                len(todo), sum(m["rows_vi"] for m in manifest.values()))
    if args.status:
        return 0
    if args.limit_files:
        todo = todo[: args.limit_files]
    failed, stop = [], None
    t0 = time.time()
    with ThreadPoolExecutor(args.workers) as ex:
        pending = iter(todo)
        running = {}
        def submit() -> bool:
            """Nộp file kế tiếp cho luồng tải nếu còn đĩa trống (đủ `--min-free-gib`); hết đĩa thì đặt cờ dừng; trả True khi đã nộp một file."""
            nonlocal stop
            free = os.statvfs(args.data_root).f_bavail * os.statvfs(args.data_root).f_frsize / GIB
            if free < args.min_free_gib:
                stop = f"đĩa trống {free:.0f} GiB < {args.min_free_gib}"
                return False
            nxt = next(pending, None)
            if nxt is None:
                return False
            running[ex.submit(process_file, *nxt, raw_dir, tmp_dir, token)] = nxt[0]
            return True
        for _ in range(args.workers):
            if not submit():
                break
        while running:
            for fut in as_completed(list(running)):
                name = running.pop(fut)
                try:
                    rec = fut.result()
                    with _lock, open(raw_dir / MANIFEST, "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    logger.info("xong %s: %d / %d dòng vi (%.0f giây)", name, rec["rows_vi"], rec["rows_total"], time.time() - t0)
                except Exception as exc:  # một file lỗi không dừng các file khác; chạy lại sẽ làm tiếp
                    logger.error("LỖI %s: %s", name, exc)
                    failed.append(name)
                if stop is None:
                    submit()
                break
    if stop:
        logger.info("%s %s", STOP_MARKER, stop)
        return 2
    if failed:
        logger.info("%s %d file lỗi: %s", STOP_MARKER, len(failed), failed[:5])
        return 1
    logger.info(DONE_MARKER)
    return 0


if __name__ == "__main__":
    sys.exit(main())
