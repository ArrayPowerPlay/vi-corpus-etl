"""
Đẩy phần tulieuvankien đã xuất (export_tulieuvankien.py) lên repo Hugging Face đã có, KHÔNG đụng file của nguồn khác.

Ví dụ (luôn chạy --dry-run trước):
    uv run --no-sync python scripts/hf/upload_tulieuvankien.py --data-root data --dry-run
    uv run --no-sync python scripts/hf/upload_tulieuvankien.py --data-root data
Việc làm: (1) đẩy `data/tulieuvankien/*` và `data/cpt_segments_tulieuvankien/*`; (2) vá README.md của repo (2 config, một dòng bảng tài liệu, một đoạn mô tả; in diff trước)
và đẩy `README_tulieuvankien.md` trong MỘT commit. Dừng nếu repo không tồn tại hoặc không private. Token đọc từ HF_TOKEN (.env), không ghi ra log.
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

REPO_ROOT = Path(__file__).resolve().parents[2]
PATTERNS = ["data/tulieuvankien/*.parquet", "data/cpt_segments_tulieuvankien/*.parquet"]
README_SRC = REPO_ROOT / "docs" / "sources" / "README_tulieuvankien.md"
YAML_CONFIGS = ("- config_name: tulieuvankien\n  data_files: data/tulieuvankien/*.parquet\n"
                "- config_name: cpt_segments_tulieuvankien\n  data_files: data/cpt_segments_tulieuvankien/*.parquet\n")
DOC_ROW = "| [README_tulieuvankien.md](README_tulieuvankien.md) | pipeline chi tiết của tư liệu văn kiện (`tulieuvankien`: văn kiện Đảng, pháp luật, sách, tin bài; chạy CPU, chưa OCR) |\n"


def patch_card(card: str, stats: dict) -> str:
    """Vá README.md của repo (idempotent): thêm 2 config vào YAML, một dòng vào bảng tài liệu, một đoạn mô tả; ValueError nếu không thấy mốc."""
    if "config_name: tulieuvankien\n" in card:
        return card
    marker_yaml = "- config_name: cpt_segments\n"
    marker_doc = "| [README_vbpl.md](README_vbpl.md) |"
    marker_para = "`cpt_segments` chứa lại đúng văn bản của ba config trên"
    for m in (marker_yaml, marker_doc, marker_para):
        if card.count(m) != 1:
            raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {m!r}")
    t, seg = stats["tulieuvankien"], stats["cpt_segments"]
    n = lambda v: f"{v:,}".replace(",", ".")  # noqa: E731
    para = (f"**Tư liệu văn kiện** (`tulieuvankien.dangcongsan.vn`) là nhóm config riêng: `tulieuvankien` ({n(t['chunks'])} đoạn của {n(t['docs'])} văn bản, {n(t['tokens'])} token; "
            f"sách, văn bản quy phạm, văn kiện Đảng, tin bài; **chạy CPU, chưa OCR**, quyền chưa rõ) và `cpt_segments_tulieuvankien` ({n(seg['segments'])} segment, nối liền lại đúng văn bản đó, không cộng thêm token). "
            "Chi tiết: [README_tulieuvankien.md](README_tulieuvankien.md).\n\n")
    card = card.replace(marker_yaml, YAML_CONFIGS + marker_yaml)
    i = card.index(marker_doc)
    j = card.index("\n", i) + 1
    card = card[:j] + DOC_ROW + card[j:]
    return card.replace(marker_para, para + marker_para)


def main() -> int:
    """Kiểm repo, liệt kê việc sẽ làm, (không --dry-run) đẩy file dữ liệu rồi một commit README; trả về 0 nếu xong."""
    p = argparse.ArgumentParser(description="Đẩy tulieuvankien lên repo Hugging Face đã có.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    folder = args.data_root / "processed" / "hf_export_tulieuvankien"
    stats = json.loads((folder / "export_stats.json").read_text(encoding="utf-8"))
    files = sorted(f for pat in PATTERNS for f in folder.glob(pat))
    if not files:
        raise SystemExit("Không có parquet nào: chạy export_tulieuvankien.py trước.")
    api = HfApi()
    if not api.dataset_info(args.repo_id).private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    print(f"Repo {args.repo_id} (private). Dữ liệu: {len(files)} file, {sum(f.stat().st_size for f in files) / 1e9:.2f} GB")
    old = Path(hf_hub_download(args.repo_id, "README.md", repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
    new = patch_card(old, stats)
    print("\nThay đổi README.md:\n" + ("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "README.md (hiện tại)", "README.md (mới)")) or "  (không đổi)"))
    ops = [CommitOperationAdd(path_in_repo="README_tulieuvankien.md", path_or_fileobj=README_SRC.read_bytes())]
    if new != old:
        ops.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=new.encode("utf-8")))
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    api.upload_folder(repo_id=args.repo_id, repo_type="dataset", folder_path=folder, allow_patterns=PATTERNS,
                      commit_message=f"Thêm tulieuvankien, cpt_segments_tulieuvankien (pipeline CPU, NS-56): {stats['tulieuvankien']['chunks']} đoạn")
    api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops, commit_message="README: thêm config tulieuvankien và README_tulieuvankien.md")
    print(f"Xong: https://huggingface.co/datasets/{args.repo_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
