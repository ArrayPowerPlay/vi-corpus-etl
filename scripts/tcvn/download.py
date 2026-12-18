"""
Tải phần TCVN / QCVN của HF `tmquan/thuvienphapluat-vn-vbpl` (NS-88) về `<data-root>/raw/tcvn_qcvn/`.

Bộ gốc có 573.851 văn bản pháp luật; ta chỉ lấy dòng `section == "TCVN"` (18.944 văn bản tiêu chuẩn / quy chuẩn kỹ thuật, ~0,6 tỉ ký tự). HF không lọc dòng ở máy chủ nên script
tải 96 file `documents-*.parquet` (~2 GB) vào thư mục tạm `--cache-dir` (mặc định `<data-root>/scratch/tcvn_dl`), kiểm kích thước + sha256 so với HF ở revision đã ghim, lọc dòng,
ghi MỘT file `tcvn-00000-of-00001.parquet` (đủ 40 cột, không đổi giá trị) + `manifest.json` (revision, số dòng mỗi file nguồn, số dòng giữ) vào raw. Raw chỉ giữ phần đã lọc nên
đẩy MinIO không kéo theo 97% văn bản luật không dùng. Chạy lại thì bỏ qua file tạm đã đúng và ghi đè file đầu ra.

Ví dụ:
    uv run --no-sync python scripts/tcvn/download.py --data-root data [--keep-cache]
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

import pyarrow as pa  # noqa: E402
import pyarrow.compute as pc  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

from vi_corpus.sea.hub import load_token  # noqa: E402

logger = logging.getLogger("vi_corpus")

REPO_ID = "tmquan/thuvienphapluat-vn-vbpl"
REVISION = "705ade585384108ded5fc30f40a06fe110bdff22"  # ghim 2026-12-17
SECTION = "TCVN"
OUT_NAME = "tcvn-00000-of-00001.parquet"


def sha256_of(path: Path) -> str:
    """sha256 của một file, đọc từng khối 16 MiB."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 24):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    """Tải + kiểm file nguồn, lọc dòng TCVN / QCVN, ghi raw. Trả 0 nếu đủ, 1 nếu có file sai."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", default=os.environ.get("SEA_DATA_ROOT", "data"))
    parser.add_argument("--cache-dir", default=None)
    parser.add_argument("--keep-cache", action="store_true", help="giữ thư mục tạm sau khi lọc")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    root = Path(args.data_root)
    cache = Path(args.cache_dir) if args.cache_dir else root / "scratch" / "tcvn_dl"
    out_dir = root / "raw" / "tcvn_qcvn"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    token = load_token()
    info = HfApi(token=token).dataset_info(REPO_ID, revision=REVISION, files_metadata=True)
    wanted = sorted((s for s in info.siblings if s.rfilename.startswith(("documents-", "README.md"))), key=lambda s: s.rfilename)
    bad, tables, per_file = 0, [], {}
    for s in wanted:
        local = cache / s.rfilename
        expect = s.lfs.sha256 if s.lfs else None
        if not (local.is_file() and local.stat().st_size == s.size and (expect is None or sha256_of(local) == expect)):
            hf_hub_download(REPO_ID, s.rfilename, repo_type="dataset", revision=REVISION, local_dir=str(cache), token=token)
            if not (local.stat().st_size == s.size and (expect is None or sha256_of(local) == expect)):
                logger.error("SAI %s", s.rfilename)
                bad += 1
                continue
        if s.rfilename.endswith(".parquet"):
            t = pq.read_table(local)
            kept = t.filter(pc.equal(t["section"], SECTION))
            per_file[s.rfilename] = {"rows": t.num_rows, "kept": kept.num_rows}
            if kept.num_rows:
                tables.append(kept)
    if bad:
        logger.error("DUNG: %d file sai", bad)
        return 1
    table = pa.concat_tables(tables, promote_options="permissive")  # en_text có file kiểu null, file kiểu string
    tmp = out_dir / (OUT_NAME + ".part")
    pq.write_table(table, tmp, compression="zstd", row_group_size=2000)
    tmp.replace(out_dir / OUT_NAME)
    shutil.copy2(cache / "README.md", out_dir / "README.md")
    manifest = {"repo_id": REPO_ID, "revision": REVISION, "section": SECTION, "rows_total": sum(v["rows"] for v in per_file.values()),
                "rows_kept": table.num_rows, "files": per_file}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    logger.info("XONG: %d dòng TCVN / QCVN trên %d dòng", table.num_rows, manifest["rows_total"])
    if not args.keep_cache:
        shutil.rmtree(cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
