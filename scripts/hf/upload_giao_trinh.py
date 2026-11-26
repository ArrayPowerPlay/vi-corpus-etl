"""
Đẩy phần giáo trình đã xuất (export_giao_trinh.py) lên repo Hugging Face đã có (GT-11), KHÔNG đụng file của VJOL / VISTA.

Ví dụ (luôn chạy --dry-run trước):
    uv run --no-sync python scripts/hf/upload_giao_trinh.py --data-root data --dry-run
    uv run --no-sync python scripts/hf/upload_giao_trinh.py --data-root data --update-readme
Khác scripts/hf/upload_dataset.py: script này chỉ đẩy `data/giao_trinh/*.parquet` và `data/cpt_segments/giao_trinh-*.parquet`
(upload_dataset.py đẩy cả thư mục, kể cả README.md nên sẽ ghi đè card của repo). Không bao giờ tạo repo hay đổi chế độ riêng tư:
báo lỗi nếu repo không tồn tại hoặc không phải private. Token đọc từ HF_TOKEN trong .env hoặc biến môi trường.
`--update-readme` vá card của repo (thêm config giao_trinh và một mục mô tả, in diff trước khi đẩy); không có cờ này thì README giữ nguyên.
`--readme-only` chỉ vá README (không đẩy lại file parquet), dùng khi chỉ đổi nội dung mô tả.
"""

import argparse
import difflib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402
from huggingface_hub import HfApi, hf_hub_download  # noqa: E402

from vi_corpus import hf_export as hx  # noqa: E402

PATTERNS = ["data/giao_trinh/*.parquet", "data/cpt_segments/giao_trinh-*.parquet"]


def main() -> int:
    """Kiểm repo, liệt kê file sẽ đẩy, (tuỳ chọn) đẩy file và vá README; trả về 0 nếu xong, 1 nếu thất bại."""
    p = argparse.ArgumentParser(description="Đẩy giáo trình lên repo Hugging Face đã có (không đụng VJOL / VISTA).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--folder", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_giao_trinh.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--update-readme", action="store_true", help="Vá README.md của repo (thêm config + mục giáo trình).")
    p.add_argument("--readme-only", action="store_true", help="Chỉ vá README (hàm ý --update-readme), không đẩy file parquet.")
    p.add_argument("--dry-run", action="store_true", help="Chỉ in việc sẽ làm (file, diff README), không ghi lên repo.")
    args = p.parse_args()
    args.update_readme = args.update_readme or args.readme_only
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    folder = args.folder or args.data_root / "processed" / "hf_export_giao_trinh"
    stats_path = folder / "export_stats.json"
    if not stats_path.exists():
        raise SystemExit(f"Chưa có {stats_path}: chạy export_giao_trinh.py trước.")
    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    files = [] if args.readme_only else sorted(f for pat in PATTERNS for f in folder.glob(pat))
    if not files and not args.readme_only:
        raise SystemExit(f"Không có file parquet nào trong {folder} khớp {PATTERNS}.")
    api = HfApi()
    info = api.dataset_info(args.repo_id)
    if not info.private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng, không đẩy dữ liệu bản quyền chưa rõ lên repo công khai.")
    print(f"Repo {args.repo_id} (private). Sẽ đẩy {len(files)} file ({sum(f.stat().st_size for f in files) / 1e6:.0f} MB):")
    for f in files:
        print(f"  {f.relative_to(folder)}  {f.stat().st_size / 1e6:.0f} MB")
    new_card = old_card = None
    if args.update_readme:
        old_card = Path(hf_hub_download(args.repo_id, "README.md", repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
        new_card = hx.patch_card_giao_trinh(old_card, stats, stats["run_name"], args.repo_id)
        diff = "".join(difflib.unified_diff(old_card.splitlines(True), new_card.splitlines(True), "README.md (hiện tại)", "README.md (mới)"))
        print("\nThay đổi README:\n" + (diff or "  (không đổi)"))
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    if files:
        api.upload_folder(repo_id=args.repo_id, repo_type="dataset", folder_path=folder, allow_patterns=PATTERNS,
                          commit_message=f"Thêm giao_trinh (pipeline CPU, run {stats['run_name']}): {stats['chunks']} đoạn, {stats['segments']} segment CPT")
    if new_card is not None and new_card != old_card:
        api.upload_file(path_or_fileobj=new_card.encode("utf-8"), path_in_repo="README.md", repo_id=args.repo_id, repo_type="dataset",
                        commit_message="README: giới thiệu đầy đủ giao_trinh")
    print(f"Xong: https://huggingface.co/datasets/{args.repo_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
