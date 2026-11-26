"""
Đẩy bộ README của repo Hugging Face (README.md, README_vista_vjol.md, README_giao_trinh.md) trong MỘT commit, không đụng file dữ liệu.

Ví dụ (luôn chạy --dry-run trước để xem diff):
    uv run --no-sync python scripts/hf/upload_readmes.py --dry-run
    uv run --no-sync python scripts/hf/upload_readmes.py
Ba file nằm ở gốc repo code (cùng cấp CLAUDE.md); mặc định đẩy cả ba, `--only README.md` để đẩy một file. Hình `giao_trinh_pipeline.png` được đẩy vào `assets/` cùng lúc (hình
`assets/vista_vjol_pipeline.*` đã có sẵn trên HF nên không đẩy lại). Kiểm trước khi đẩy: repo phải tồn tại và là private; README.md phải có khối YAML đầu file
khai đủ 4 config (vjol, vista, giao_trinh, cpt_segments), nếu không viewer của dataset hỏng. Token đọc từ HF_TOKEN (.env hoặc biến môi trường).
Lưu ý: bộ README này được viết tay, nên đừng dùng `upload_giao_trinh.py --update-readme` nữa (nó vá card theo mẫu cũ và sẽ chèn thêm một mục thừa).
"""

import argparse
import difflib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download  # noqa: E402
from huggingface_hub.utils import EntryNotFoundError  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
FILES = ["README.md", "README_vista_vjol.md", "README_giao_trinh.md"]
IMAGES = {"giao_trinh_pipeline.png": "assets/giao_trinh_pipeline.png"}  # tệp ở gốc repo code -> đường dẫn trên HF
REQUIRED_CONFIGS = ["vjol", "vista", "giao_trinh", "cpt_segments"]


def check_card(text: str) -> list[str]:
    """Danh sách lỗi của README.md làm dataset card: thiếu khối YAML đầu file hoặc thiếu config; rỗng nếu hợp lệ."""
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        return ["README.md không bắt đầu bằng khối YAML (---)"]
    yaml_block = text[4:].split("\n---\n", 1)[0]
    return [f"thiếu config_name: {c}" for c in REQUIRED_CONFIGS if f"config_name: {c}\n" not in yaml_block + "\n"]


def main() -> int:
    """Kiểm, in diff từng file so với bản trên repo, rồi (không --dry-run) đẩy một commit; trả về 0 nếu xong, 1 nếu có lỗi."""
    p = argparse.ArgumentParser(description="Đẩy README.md, README_vista_vjol.md, README_giao_trinh.md lên repo Hugging Face.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--folder", type=Path, default=REPO_ROOT, help="Thư mục chứa 3 file README (mặc định gốc repo code).")
    p.add_argument("--only", nargs="+", choices=FILES, default=FILES, help="Chỉ đẩy các file này.")
    p.add_argument("--dry-run", action="store_true", help="Chỉ in diff, không ghi lên repo.")
    args = p.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    local = {}
    for name in args.only:
        path = args.folder / name
        if not path.exists():
            print(f"Thiếu file {path}")
            return 1
        local[name] = path.read_text(encoding="utf-8")
    if "README.md" in local:
        errors = check_card(local["README.md"])
        if errors:
            print("README.md không hợp lệ làm dataset card: " + "; ".join(errors))
            return 1
    api = HfApi()
    if not api.dataset_info(args.repo_id).private:
        print(f"{args.repo_id} không phải repo private: dừng.")
        return 1
    ops = []
    for name, new in local.items():
        try:
            old = Path(hf_hub_download(args.repo_id, name, repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
        except EntryNotFoundError:
            old = ""
        diff = list(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"{name} (trên HF)", f"{name} (mới)"))
        status = "TẠO MỚI" if not old else ("không đổi" if not diff else f"đổi {sum(1 for d in diff if d[0] in '+-' and d[:3] not in ('+++', '---'))} dòng")
        print(f"\n===== {name}: {status} =====")
        if args.dry_run and diff:
            print("".join(diff[:80]) + ("\n... (cắt, còn nữa)" if len(diff) > 80 else ""))
        if new != old:
            ops.append(CommitOperationAdd(path_in_repo=name, path_or_fileobj=new.encode("utf-8")))
    for src, dst in IMAGES.items():
        if (args.folder / src).exists():
            print(f"\n===== {dst}: sẽ đẩy ({(args.folder / src).stat().st_size / 1e3:.0f} KB) =====")
            ops.append(CommitOperationAdd(path_in_repo=dst, path_or_fileobj=str(args.folder / src)))
        else:
            print(f"\nThiếu ảnh {args.folder / src}: bỏ qua (README_giao_trinh.md sẽ có ảnh hỏng).")
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    if not ops:
        print("Không có gì thay đổi.")
        return 0
    api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops,
                      commit_message="README: tách thành README (pipeline chung), README_vista_vjol, README_giao_trinh")
    print(f"Xong ({len(ops)} file): https://huggingface.co/datasets/{args.repo_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
