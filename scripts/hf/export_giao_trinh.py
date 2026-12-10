"""
Xuất đầu ra pipeline CPU của giáo trình (một run, không chia phần) thành file parquet đúng bố cục của repo Hugging Face đang có (GT-11).

Ví dụ:
    uv run --no-sync python scripts/hf/export_giao_trinh.py --data-root data --run-name giao_trinh_full_20261207
Kết quả: <data-root>/processed/hf_export_giao_trinh/data/giao_trinh/train-00000-of-00001.parquet và export_stats.json. Không động tới mạng; chạy lại thì ghi đè.
Chỉ đoạn sạch ngay sau dedup (clean.parquet), không cpt_segments (quy tắc 2026-12-04; `--cpt-files N` bật lại nếu run có cpt_segments.parquet).
Không tạo README.md: README_giao_trinh.md viết tay ở docs/sources/read_me/, đẩy bằng upload_giao_trinh.py.
"""

import argparse
import json
import logging
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus import hf_export as hx  # noqa: E402


def main() -> int:
    """Đọc tham số, ghi parquet của giáo trình (tuần tự), tính số liệu thật, ghi export_stats.json; trả về 0."""
    p = argparse.ArgumentParser(description="Xuất giáo trình thành parquet theo bố cục dataset Hugging Face.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--run-name", required=True, help="Tên run của scripts/run_pipeline.py, ví dụ giao_trinh_full_20261125b.")
    p.add_argument("--out", type=Path, default=None, help="Mặc định <data-root>/processed/hf_export_giao_trinh.")
    p.add_argument("--files", type=int, default=1, help="Số file parquet của config giao_trinh.")
    p.add_argument("--cpt-files", type=int, default=0, help="Số file cpt_segments của giáo trình (mặc định 0 = không xuất).")
    p.add_argument("--text-layer-only", action="store_true",
                   help="Run chỉ có lớp chữ, chưa OCR GPU (ví dụ giao_trinh_full_20261120): card ghi như VJOL / VISTA v0.")
    p.add_argument("--total-files", type=int, default=None,
                   help="Số file giáo trình đã trích lớp chữ (toàn bộ, kể cả file scan không có đoạn nào); ghi vào card.")
    p.add_argument("--total-needs-ocr-pages", type=int, default=None,
                   help="Số trang chưa có chữ của toàn bộ giáo trình lúc trích lớp chữ (GT-05: 35663); ghi vào card.")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    run_dir = args.data_root / "processed" / "pipeline_runs" / args.run_name
    needed = ["clean.parquet"] + (["cpt_segments.parquet"] if args.cpt_files > 0 else [])
    missing = [n for n in needed if not (run_dir / n).exists()]
    if missing:
        raise SystemExit(f"Thiếu {missing} trong {run_dir}: run chưa xong hoặc sai --run-name.")
    out = args.out or args.data_root / "processed" / "hf_export_giao_trinh"
    if out.exists():
        shutil.rmtree(out)
    written = []
    for task in hx.plan_tasks(run_dir.parent, out, "giao_trinh", 1, args.files, args.cpt_files, dirs=[run_dir]):
        r = hx.write_group(*task)
        logging.info("xong %s: %s dòng, %s token, %.0f MB", r["file"], r["rows"], r["tokens"], r["bytes"] / 1e6)
        written.append(r)
    stats = hx.collect_source_stats(out, "giao_trinh")
    stats.update({"run_name": args.run_name, "text_layer_only": args.text_layer_only,
                  "total_files": args.total_files, "total_needs_ocr_pages": args.total_needs_ocr_pages, "files_written": written})
    (out / "export_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    logging.info("Xong: %s | %s đoạn của %s tài liệu, %s token", out, stats["chunks"], stats["docs"], stats["tokens"])
    logging.info("Trang thiếu lớp chữ: %s tài liệu thiếu, %s trang; trang OCR: %s", stats["docs_with_missing_pages"],
                 stats["missing_pages"], stats["ocr_pages"])
    if args.text_layer_only and stats["missing_pages"] == 0:
        logging.warning("Run chỉ lớp chữ nhưng meta không có trang thiếu nào (needs_ocr_pages = 0 / vắng): card sẽ ghi 0 trang thiếu, "
                        "sai so với thực tế (~35.663 trang scan). Kiểm meta của run trước khi đẩy.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
