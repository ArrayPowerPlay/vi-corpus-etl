"""
Tải phần `documents` của HF `tmquan/cbba-toaan-gov-vn` (bản án congbobanan.toaan.gov.vn, 16 file ~4,6 GB) về `<data-root>/raw/cbba_toaan/`.

Chỉ tải `documents-*.parquet`, `README.md`, `manifest.json`; bỏ `embeddings-*` (~34 GB) và `reduces-*` vì pipeline không dùng.
Ghim revision, kiểm kích thước + sha256 (file LFS) sau khi tải; chạy lại thì bỏ qua file đã đúng.

Ví dụ:
    uv run --no-sync python scripts/cbba/download.py --data-root data
"""

import argparse
import hashlib
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

from vi_corpus.sea.hub import load_token  # noqa: E402

logger = logging.getLogger("vi_corpus")

REPO_ID = "tmquan/cbba-toaan-gov-vn"
REVISION = "8ace3afc9c974afd51e12dccbefd4b3ba54ce1ec"  # ghim 2026-12-17
WANTED = ("documents-", "README.md", "manifest.json")


def sha256_of(path: Path) -> str:
    """sha256 của một file, đọc từng khối 16 MiB."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    """Liệt kê file ở revision đã ghim, tải file còn thiếu / sai, kiểm sha256. Trả 0 nếu đủ, 1 nếu còn lỗi."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=os.environ.get("SEA_DATA_ROOT", "data"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    token = load_token()
    out = Path(args.data_root) / "raw" / "cbba_toaan"
    out.mkdir(parents=True, exist_ok=True)
    info = HfApi(token=token).dataset_info(REPO_ID, revision=REVISION, files_metadata=True)
    bad = 0
    for s in sorted(info.siblings, key=lambda x: x.rfilename):
        if not s.rfilename.startswith(WANTED):
            continue
        local = out / s.rfilename
        expect = s.lfs.sha256 if s.lfs else None
        if local.is_file() and local.stat().st_size == s.size and (expect is None or sha256_of(local) == expect):
            logger.info("đã có %s", s.rfilename)
            continue
        hf_hub_download(REPO_ID, s.rfilename, repo_type="dataset", revision=REVISION, local_dir=str(out), token=token)
        ok = local.stat().st_size == s.size and (expect is None or sha256_of(local) == expect)
        logger.info("%s %s", "tải xong" if ok else "SAI", s.rfilename)
        bad += not ok
    logger.info("XONG TOAN BO" if not bad else f"DUNG: {bad} file sai")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
