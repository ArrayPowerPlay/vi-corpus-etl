"""
Đẩy giáo trình đã xuất (scripts/hf/export_giao_trinh.py) lên repo Hugging Face đã có, KHÔNG đụng file của các nguồn khác (GT-11, GT-18).

Ví dụ (luôn chạy --dry-run trước):
    uv run --no-sync python scripts/hf/upload_giao_trinh.py --data-root data --dry-run
    uv run --no-sync python scripts/hf/upload_giao_trinh.py --data-root data
Trong MỘT commit: `data/giao_trinh/*.parquet` (chỉ đoạn sạch ngay sau dedup, không cpt_segments, quy tắc 2026-12-04), `README_giao_trinh.md`
(viết tay, docs/sources/read_me/) và sơ đồ `assets/giao_trinh_pipeline.png` (docs/diagrams/27_giao_trinh_hf.png, vẽ bằng scripts/draw_diagrams.py --png).
README.md của repo (dataset card chung, do nhiều nguồn cùng sửa) KHÔNG được đẩy: sửa phần giáo trình trên bản đang có ở HF rồi đẩy riêng.
Commit gắn với commit hiện tại của repo (parent_commit), nên ai đó đẩy chen giữa lúc chạy thì lệnh báo lỗi thay vì ghi đè. Dừng nếu repo không tồn tại
hoặc không private. Token đọc từ HF_TOKEN (.env hoặc biến môi trường).
"""

import argparse
import difflib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download  # noqa: E402
from huggingface_hub.utils import EntryNotFoundError  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
PATTERNS = ["data/giao_trinh/*.parquet"]
README_GT = REPO_ROOT / "docs" / "sources" / "read_me" / "README_giao_trinh.md"
DIAGRAM = REPO_ROOT / "docs" / "diagrams" / "27_giao_trinh_hf.png"


def main() -> int:
    """Kiểm repo, in việc sẽ làm (file, diff README_giao_trinh.md), rồi (không --dry-run) đẩy một commit; trả về 0 nếu xong."""
    p = argparse.ArgumentParser(description="Đẩy giáo trình lên repo Hugging Face đã có (không đụng nguồn khác, không đẩy README.md).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--folder", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_giao_trinh.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--docs-only", action="store_true", help="Chỉ đẩy README_giao_trinh.md và sơ đồ, không đẩy parquet.")
    p.add_argument("--dry-run", action="store_true", help="Chỉ in việc sẽ làm, không ghi lên repo.")
    args = p.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    folder = args.folder or args.data_root / "processed" / "hf_export_giao_trinh"
    stats_path = folder / "export_stats.json"
    files: list[Path] = []
    stats: dict = {}
    if not args.docs_only:
        if not stats_path.exists():
            raise SystemExit(f"Chưa có {stats_path}: chạy export_giao_trinh.py trước.")
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        files = sorted(f for pat in PATTERNS for f in folder.glob(pat))
        if not files:
            raise SystemExit(f"Không có file parquet nào trong {folder} khớp {PATTERNS}.")
    for path in (README_GT, DIAGRAM):
        if not path.exists():
            raise SystemExit(f"Thiếu {path}.")
    api = HfApi()
    info = api.dataset_info(args.repo_id)
    if not info.private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng, không đẩy dữ liệu bản quyền chưa rõ lên repo công khai.")
    print(f"Repo {args.repo_id} (private), commit gốc {info.sha[:8]}.")
    ops = []
    for f in files:
        print(f"  {f.relative_to(folder)}  {f.stat().st_size / 1e6:.0f} MB")
        ops.append(CommitOperationAdd(path_in_repo=str(f.relative_to(folder)), path_or_fileobj=str(f)))
    new = README_GT.read_text(encoding="utf-8")
    try:
        old = Path(hf_hub_download(args.repo_id, README_GT.name, repo_type="dataset", revision=info.sha)).read_text(encoding="utf-8")
    except EntryNotFoundError:
        old = ""
    diff = list(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"{README_GT.name} (trên HF)", f"{README_GT.name} (mới)"))
    print(f"  {README_GT.name}: " + ("không đổi" if not diff else f"đổi {sum(1 for d in diff if d[:1] in '+-' and d[:3] not in ('+++', '---'))} dòng"))
    if args.dry_run and diff:
        print("".join(diff[:80]) + ("\n... (cắt, còn nữa)" if len(diff) > 80 else ""))
    if new != old:
        ops.append(CommitOperationAdd(path_in_repo=README_GT.name, path_or_fileobj=new.encode("utf-8")))
    print(f"  assets/giao_trinh_pipeline.png  {DIAGRAM.stat().st_size / 1e3:.0f} KB")
    ops.append(CommitOperationAdd(path_in_repo="assets/giao_trinh_pipeline.png", path_or_fileobj=str(DIAGRAM)))
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    msg = (f"giao_trinh: run {stats['run_name']}, {stats['chunks']} đoạn, {stats['tokens']} token (ngay sau dedup) + README_giao_trinh"
           if stats else "README_giao_trinh + sơ đồ")
    r = api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops, parent_commit=info.sha, commit_message=msg)
    print(f"Xong: {r.commit_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
