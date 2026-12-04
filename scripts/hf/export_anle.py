"""
Xuất đầu ra pipeline CPU của `anle` (bản án, án lệ; run `anle_cpu_20261204c`) thành parquet theo bố cục repo Hugging Face, giống `export_phap_luat.py`.

Ví dụ:
    uv run --no-sync python scripts/hf/export_anle.py --data-root data [--run-name anle_cpu_20261204c]
Kết quả trong <data-root>/processed/hf_export_anle/:
    data/anle/train-00000-of-00001.parquet          đoạn sạch, metadata làm phẳng (số hiệu, toà, loại án, cấp xét xử, án lệ...)
Chỉ data thuần: không segment CPT, không README, không export_stats (quy tắc 2026-12-04).
Không động tới mạng; chạy lại thì ghi đè.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import export_phap_luat as base  # noqa: E402

# Cột làm phẳng từ meta của anle: (tên cột, khoá trong meta). Mọi cột là chuỗi.
base.META_COLS["anle"] = [
    ("doc_name", "doc_name"), ("so_hieu", "so_hieu"), ("ngay_ban_hanh", "ngay_ban_hanh"), ("year", "year"),
    ("category", "category"), ("instance_level", "instance_level"), ("court", "court"), ("court_level", "court_level"),
    ("is_precedent", "is_precedent"), ("precedent_number", "precedent_number"), ("label_confidence", "label_confidence"),
    ("pages", "pages"), ("pdf_sha256", "pdf_sha256"), ("lineage_url", "lineage_url"), ("pdf_url", "pdf_url"),
]


def main() -> int:
    """Ghi một file parquet đoạn sạch; trả về 0."""
    p = argparse.ArgumentParser(description="Xuất anle thành parquet theo bố cục dataset Hugging Face.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--run-name", default="anle_cpu_20261204c")
    p.add_argument("--out", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_anle.")
    args = p.parse_args()
    run = args.data_root / "processed" / "pipeline_runs" / args.run_name
    out = args.out or args.data_root / "processed" / "hf_export_anle"
    for f in ("clean.parquet", "cpt_segments.parquet"):
        if not (run / f).exists():
            raise SystemExit(f"Thiếu {run / f}")
    if out.exists():
        shutil.rmtree(out)
    clean = base.write_group([str(run)], "clean.parquet", str(out / "data/anle/train-00000-of-00001.parquet"), "clean", "anle")
    print(json.dumps(clean, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
