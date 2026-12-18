"""
Tải bộ bài y tế `quannguyen204/vietnamese_medical_corpus_dataset` (3 file parquet, ~0,45 GB) về `<data-root>/raw/medical_vi/`, chạy tiếp được.

Ghim revision (ngày 2026-12-16), kiểm kích thước + sha256 từng file LFS rồi ghi state trong `state/medical_vi/`; chạy lại thì bỏ qua file đã xong.
Giữ nguyên đường dẫn như trên Hugging Face (`data/train-0000k-of-00003.parquet`, `README.md`). Cần HF_TOKEN trong `.env` (bộ này công khai nhưng token tránh bị giới hạn tốc độ).

Ví dụ:
    uv run --no-sync python scripts/medical_vi/download.py --data-root data
    uv run --no-sync python scripts/medical_vi/download.py --data-root data --status
"""

import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from huggingface_hub import HfApi  # noqa: E402

from vi_corpus.sea.checkpoint import Checkpoint  # noqa: E402
from vi_corpus.sea.datasets import DatasetSpec  # noqa: E402
from vi_corpus.sea.hub import download_file, list_remote_files, load_token  # noqa: E402

logger = logging.getLogger("vi_corpus")

KEY = "medical_vi"
REPO_ID = "quannguyen204/vietnamese_medical_corpus_dataset"
REVISION = "c935989c8d40523e052ebcbcbad4717576e1105f"  # ghim 2026-12-16 (bản cập nhật cuối của tác giả: 2025-11-19)
SPEC = DatasetSpec(key=KEY, repo_id=REPO_ID, vi_dir="", description=KEY, raw_root="raw", revision=REVISION)


def main() -> int:
    """Tải các file còn thiếu; trả về 0 khi đủ, 1 khi còn file lỗi."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--data-root", type=Path, default=Path("data"))
    ap.add_argument("--max-retries", type=int, default=5)
    ap.add_argument("--status", action="store_true", help="Chỉ in trạng thái (cần mạng để liệt kê file)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = load_token()
    api = HfApi(token=token)
    files = list_remote_files(api, SPEC, REVISION, args.max_retries)
    raw_dir = args.data_root / "raw" / KEY
    ckpt = Checkpoint(args.data_root / "state" / KEY)
    failed = 0
    for remote in files:
        local = raw_dir / remote.path
        done = ckpt.is_done(remote.path, remote.size, remote.sha256) and local.is_file() and local.stat().st_size == remote.size
        if args.status or done:
            logger.info("%s %s (%d byte)", "xong" if done else "CHƯA", remote.path, remote.size)
            continue
        try:
            raw_dir.mkdir(parents=True, exist_ok=True)
            download_file(SPEC, remote, REVISION, raw_dir, token, True, args.max_retries)
            ckpt.mark_done(remote.path, {"size": remote.size, "sha256": remote.sha256, "sha256_verified": bool(remote.sha256),
                                         "revision": REVISION, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
            logger.info("đã tải %s", remote.path)
        except Exception as exc:  # noqa: BLE001 - một file lỗi không dừng các file khác
            failed += 1
            logger.error("lỗi %s: %s", remote.path, exc)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
