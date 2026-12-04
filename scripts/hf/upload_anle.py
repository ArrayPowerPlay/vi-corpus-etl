"""
Đẩy `anle` lên repo Hugging Face đã có, KHÔNG đụng file của các nguồn khác (theo mẫu `upload_phap_luat.py`).

Ví dụ (luôn chạy --dry-run trước):
    uv run --no-sync python scripts/hf/upload_anle.py --data-root data --dry-run
    uv run --no-sync python scripts/hf/upload_anle.py --data-root data
Việc làm: (1) đẩy `data/anle/*` và `data/cpt_segments_anle/*` (chỉ các đường dẫn này); (2) vá README.md của repo (thêm 2 config, một dòng
vào bảng tài liệu, một đoạn mô tả; in diff trước) và đẩy `README_anle.md` trong MỘT commit. Không bao giờ tạo repo hay đổi chế độ riêng tư:
dừng nếu repo không tồn tại hoặc không private. Token đọc từ HF_TOKEN (.env hoặc biến môi trường).
"""

import argparse
import difflib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402
from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
PATTERNS = ["data/anle/*.parquet"]
README_ANLE = REPO_ROOT / "docs" / "sources" / "README_anle.md"
YAML_CONFIG = "- config_name: anle\n  data_files: data/anle/*.parquet\n"
DOC_ROW = "| [README_anle.md](README_anle.md) | pipeline chi tiết của bản án / án lệ (`anle`: PDF gốc, làm sạch, che PII, dedup, số đo, hạn chế) |\n"
PARA = ("**Bản án, án lệ** (`anle`, config riêng): 11.685 đoạn của 1.661 văn bản, khoảng 12,99M token, đoạn sạch ngay sau bước dedup. "
        "Chi tiết, số đo và hạn chế: [README_anle.md](README_anle.md).\n\n")


def patch_card(card: str) -> str:
    """
    Vá README.md của repo: thêm config `anle` vào YAML (cuối khối config), một dòng vào bảng tài liệu, một đoạn mô tả.

    Idempotent: card đã có `config_name: anle` thì trả lại nguyên. Dừng (ValueError) nếu không tìm thấy mốc cần chèn.
    """
    if "config_name: anle\n" in card:
        return card
    head, sep, rest = card.partition("\n---\n")
    if not card.startswith("---") or not sep:
        raise ValueError("README.md trên repo không có khối YAML đầu file")
    card = head + "\n" + YAML_CONFIG.rstrip("\n") + sep + rest
    marker_doc = "\n| [README_giao_trinh.md](README_giao_trinh.md) |"
    if card.count(marker_doc) != 1:
        raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {marker_doc!r}")
    i = card.index(marker_doc) + 1
    j = card.index("\n", i) + 1
    card = card[:j] + DOC_ROW + card[j:]
    marker_para = "**Tư liệu văn kiện**"
    if card.count(marker_para) != 1:
        raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {marker_para!r}")
    return card.replace(marker_para, PARA + marker_para)


def main() -> int:
    """Kiểm repo, liệt kê việc sẽ làm, (không --dry-run) đẩy file dữ liệu rồi một commit README; trả về 0 nếu xong."""
    p = argparse.ArgumentParser(description="Đẩy anle lên repo Hugging Face đã có.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--folder", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_anle.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--dry-run", action="store_true", help="Chỉ in việc sẽ làm, không ghi lên repo.")
    args = p.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    folder = args.folder or args.data_root / "processed" / "hf_export_anle"
    files = sorted(f for pat in PATTERNS for f in folder.glob(pat))
    if not files:
        raise SystemExit(f"Không có file parquet nào trong {folder}: chạy export_anle.py trước.")
    api = HfApi()
    if not api.dataset_info(args.repo_id).private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    print(f"Repo {args.repo_id} (private).")
    for f in files:
        print(f"  {f.relative_to(folder)}  {f.stat().st_size / 1e6:.1f} MB")
    old = Path(hf_hub_download(args.repo_id, "README.md", repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
    new = patch_card(old)
    print("\nThay đổi README.md:\n" + ("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "README.md (hiện tại)", "README.md (mới)")) or "  (không đổi)"))
    ops = [CommitOperationAdd(path_in_repo="README_anle.md", path_or_fileobj=README_ANLE.read_bytes())]
    if new != old:
        ops.insert(0, CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=new.encode("utf-8")))
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    api.upload_folder(repo_id=args.repo_id, repo_type="dataset", folder_path=folder, allow_patterns=PATTERNS,
                      commit_message="Thêm anle (pipeline CPU, ngay sau dedup)")
    api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops, commit_message="README: thêm config anle và README_anle.md")
    print(f"Xong: https://huggingface.co/datasets/{args.repo_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
