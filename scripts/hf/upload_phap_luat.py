"""
Đẩy phần pháp luật đã xuất (export_phap_luat.py) lên repo Hugging Face đã có (V-43), KHÔNG đụng file của VJOL / VISTA / giáo trình.

Ví dụ (luôn chạy --dry-run trước):
    uv run --no-sync python scripts/hf/upload_phap_luat.py --data-root data --dry-run
    uv run --no-sync python scripts/hf/upload_phap_luat.py --data-root data
Việc làm: (1) đẩy `data/phap_luat/*`, `data/phap_luat_legacy/*`, `data/cpt_segments_phap_luat/*` (chỉ các đường dẫn này); (2) vá README.md của repo
(thêm 3 config vào khối YAML, một dòng vào bảng tài liệu và một đoạn mô tả; in diff trước), đẩy `README_vbpl.md` và ảnh `assets/vbpl_pipeline.{png,svg}` trong MỘT commit.
Không bao giờ tạo repo hay đổi chế độ riêng tư: dừng nếu repo không tồn tại hoặc không private. Token đọc từ HF_TOKEN (.env hoặc biến môi trường), không ghi ra log.
`--readme-only` chỉ làm bước (2); `--data-only` chỉ làm bước (1).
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
PATTERNS = ["data/phap_luat/*.parquet", "data/phap_luat_legacy/*.parquet", "data/cpt_segments_phap_luat/*.parquet"]
README_VBPL = REPO_ROOT / "docs" / "sources" / "README_vbpl.md"
IMAGES = {REPO_ROOT / "docs" / "diagrams" / "25_vbpl_hf.png": "assets/vbpl_pipeline.png",
          REPO_ROOT / "docs" / "diagrams" / "25_vbpl_hf.svg": "assets/vbpl_pipeline.svg"}
YAML_CONFIGS = ("- config_name: phap_luat\n  data_files: data/phap_luat/*.parquet\n"
                "- config_name: phap_luat_legacy\n  data_files: data/phap_luat_legacy/*.parquet\n"
                "- config_name: cpt_segments_phap_luat\n  data_files: data/cpt_segments_phap_luat/*.parquet\n")
DOC_ROW = "| [README_vbpl.md](README_vbpl.md) | pipeline chi tiết của văn bản pháp luật (`phap_luat`, `phap_luat_legacy`: crawl vbpl.vn, gộp, dedup theo định danh, số đo, hạn chế) |\n"


def patch_card(card: str, stats: dict) -> str:
    """
    Vá README.md của repo: thêm 3 config vào YAML (trước `cpt_segments`), một dòng vào bảng tài liệu, một đoạn mô tả pháp luật sau bảng config.

    Idempotent: card đã có `config_name: phap_luat` thì trả lại nguyên. Dừng (ValueError) nếu không tìm thấy mốc cần chèn.
    """
    if "config_name: phap_luat\n" in card:
        return card
    marker_yaml = "- config_name: cpt_segments\n"
    marker_doc = "| [README_giao_trinh.md](README_giao_trinh.md) | pipeline chi tiết của giáo trình"
    marker_para = "`cpt_segments` chứa lại đúng văn bản của ba config trên"
    for m in (marker_yaml, marker_doc, marker_para):
        if card.count(m) != 1:
            raise ValueError(f"README.md trên repo đã đổi: không tìm đúng một mốc {m!r}")
    pl, lg, seg = stats["phap_luat"], stats["phap_luat_legacy"], stats["cpt_segments"]
    n = lambda v: f"{v:,}".replace(",", ".")  # noqa: E731 — số kiểu Việt (dấu chấm ngăn nghìn)
    para = (f"**Văn bản pháp luật** là nhóm config riêng, không nằm trong tổng ba nguồn học thuật ở trên: `phap_luat` ({n(pl['chunks'])} đoạn của {n(pl['docs'])} văn bản, "
            f"{n(pl['tokens'])} token; vbpl.vn gộp dataset HF), `phap_luat_legacy` ({n(lg['chunks'])} đoạn của {n(lg['docs'])} văn bản, {n(lg['tokens'])} token; `legacy_content` của dataset HF) và "
            f"`cpt_segments_phap_luat` ({n(seg['segments'])} segment, nối liền lại đúng văn bản của `phap_luat`, không cộng thêm token). Config `cpt_segments` ở trên **không** chứa văn bản pháp luật. "
            "Chi tiết, số đo và hạn chế: [README_vbpl.md](README_vbpl.md).\n\n")
    card = card.replace(marker_yaml, YAML_CONFIGS + marker_yaml)
    i = card.index(marker_doc)
    j = card.index("\n", i) + 1
    card = card[:j] + DOC_ROW + card[j:]
    return card.replace(marker_para, para + marker_para)


def main() -> int:
    """Kiểm repo, liệt kê việc sẽ làm, (không --dry-run) đẩy file dữ liệu rồi một commit README + ảnh; trả về 0 nếu xong."""
    p = argparse.ArgumentParser(description="Đẩy phap_luat + phap_luat_legacy lên repo Hugging Face đã có.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--folder", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_phap_luat.")
    p.add_argument("--repo-id", default="vi-corpus-etl/vi-scientific-corpus")
    p.add_argument("--readme-only", action="store_true")
    p.add_argument("--data-only", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="Chỉ in việc sẽ làm, không ghi lên repo.")
    args = p.parse_args()
    load_dotenv(REPO_ROOT / ".env")
    folder = args.folder or args.data_root / "processed" / "hf_export_phap_luat"
    stats = json.loads((folder / "export_stats.json").read_text(encoding="utf-8"))
    files = sorted(f for pat in PATTERNS for f in folder.glob(pat))
    if not files:
        raise SystemExit(f"Không có file parquet nào trong {folder} khớp {PATTERNS}: chạy export_phap_luat.py trước.")
    api = HfApi()
    if not api.dataset_info(args.repo_id).private:
        raise SystemExit(f"{args.repo_id} không phải repo private: dừng.")
    print(f"Repo {args.repo_id} (private).")
    if not args.readme_only:
        print(f"Dữ liệu: {len(files)} file, {sum(f.stat().st_size for f in files) / 1e9:.2f} GB")
        for f in files:
            print(f"  {f.relative_to(folder)}  {f.stat().st_size / 1e6:.0f} MB")
    ops = []
    if not args.data_only:
        old = Path(hf_hub_download(args.repo_id, "README.md", repo_type="dataset", force_download=True)).read_text(encoding="utf-8")
        new = patch_card(old, stats)
        print("\nThay đổi README.md:\n" + ("".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "README.md (hiện tại)", "README.md (mới)")) or "  (không đổi)"))
        if new != old:
            ops.append(CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=new.encode("utf-8")))
        ops.append(CommitOperationAdd(path_in_repo="README_vbpl.md", path_or_fileobj=README_VBPL.read_bytes()))
        for src, dst in IMAGES.items():
            ops.append(CommitOperationAdd(path_in_repo=dst, path_or_fileobj=str(src)))
        print("\nSẽ đẩy thêm: " + ", ".join(o.path_in_repo for o in ops))
    if args.dry_run:
        print("\n--dry-run: chưa ghi gì lên repo.")
        return 0
    if not args.readme_only:
        api.upload_folder(repo_id=args.repo_id, repo_type="dataset", folder_path=folder, allow_patterns=PATTERNS,
                          commit_message=f"Thêm phap_luat, phap_luat_legacy, cpt_segments_phap_luat (pipeline CPU, V-37): {stats['phap_luat']['chunks']} + {stats['phap_luat_legacy']['chunks']} đoạn")
    if ops:
        api.create_commit(repo_id=args.repo_id, repo_type="dataset", operations=ops,
                          commit_message="README: thêm config pháp luật, README_vbpl.md và sơ đồ pipeline")
    print(f"Xong: https://huggingface.co/datasets/{args.repo_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
