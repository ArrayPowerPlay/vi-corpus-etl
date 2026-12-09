"""
Đẩy README của một nhóm nguồn (SEA, FinePDFs) lên repo dữ liệu Hugging Face và vá README.md của repo: thêm config cho các nguồn đã có file, một dòng
bảng tài liệu, một đoạn mô tả. Chạy lại được (chỉ thêm phần còn thiếu). Chỉ ghi khi repo đang private.

Ví dụ:
    uv run --no-sync python scripts/hf/upload_readme.py --name sea --configs sea_instruct_2602 --dry-run
"""

import argparse
import difflib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

GROUPS = {
    "sea": ("| [README_sea.md](README_sea.md) | pipeline của ba bộ SEA (`sea_instruct_2602`, `sea_pile_v2`, `sea_lion_pile_v1`: dedup, số đo, hạn chế) |",
            "**SEA (AI Singapore)**: phần tiếng Việt của SEA-Instruct, SEA-PILE v2 và SEA-PILE v1 (mC4), mỗi bộ một config, đoạn sạch ngay sau bước dedup. "
            "Chi tiết, số đo và hạn chế: [README_sea.md](README_sea.md)."),
    "finepdfs": ("| [README_finepdfs.md](README_finepdfs.md) | pipeline của FinePDFs tiếng Việt (`finepdfs_edu_vi`, `finepdfs_vi`: lọc chủ đề, làm sạch, dedup, số đo, hạn chế) |",
                 "**FinePDFs** tiếng Việt: `finepdfs_edu_vi` (toàn bộ FinePDFs-Edu) và `finepdfs_vi` (chỉ phần giáo dục + nghiên cứu sau lọc chủ đề). "
                 "Chi tiết, số đo và hạn chế: [README_finepdfs.md](README_finepdfs.md)."),
}


def patch_card(card: str, configs: list[str], row: str, para: str) -> str:
    """Thêm config còn thiếu vào khối YAML, dòng bảng tài liệu sau dòng README_anle, đoạn mô tả trước mục tư liệu văn kiện; thiếu mốc thì dừng."""
    head, sep, rest = card.partition("\n---\n")
    if not card.startswith("---") or not sep:
        raise ValueError("README.md trên repo không có khối YAML đầu file")
    for c in configs:
        if f"config_name: {c}\n" not in head + "\n":
            head += f"\n- config_name: {c}\n  data_files: data/{c}/*.parquet"
    card = head + sep + rest
    if row not in card:
        marker = "\n| [README_anle.md](README_anle.md) |"
        if card.count(marker) != 1:
            raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {marker!r}")
        j = card.index("\n", card.index(marker) + 1) + 1
        card = card[:j] + row + "\n" + card[j:]
    if para not in card:
        marker = "**Tư liệu văn kiện**"
        if card.count(marker) != 1:
            raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {marker!r}")
        card = card.replace(marker, para + "\n\n" + marker)
    return card


def main() -> int:
    """Đọc README.md trên repo, in diff, (không --dry-run) đẩy README.md + README_<name>.md trong một commit."""
    p = argparse.ArgumentParser(description="Đẩy README nhóm nguồn lên repo dữ liệu.")
    p.add_argument("--name", required=True, choices=sorted(GROUPS))
    p.add_argument("--configs", required=True, help="Config đã có file trên repo, cách nhau bằng dấu phẩy.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    sys.path.insert(0, str(REPO_ROOT))
    from dotenv import load_dotenv
    from huggingface_hub import CommitOperationAdd, HfApi, hf_hub_download
    load_dotenv(REPO_ROOT / ".env")
    api = HfApi()
    if not api.dataset_info(args.repo_id).private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    old = Path(hf_hub_download(args.repo_id, "README.md", repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
    new = patch_card(old, args.configs.split(","), *GROUPS[args.name])
    print("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "README.md (hiện tại)", "README.md (mới)")) or "README.md không đổi")
    if args.dry_run:
        return 0
    name = f"README_{args.name}.md"
    ops = [CommitOperationAdd(path_in_repo=name, path_or_fileobj=(REPO_ROOT / "docs" / "sources" / "read_me" / name).read_bytes())]
    if new != old:
        ops.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=new.encode("utf-8")))
    api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops, commit_message=f"README: {args.name}")
    print("Xong")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
