"""
Đối chiếu lớp chữ của sách scan mang lớp chữ với OCR (xem vi_corpus/giao_trinh/scan_layer_audit.py). Hai bước:

    # 1) chọn mẫu (CPU, vài giây); cần đã chạy scripts/giao_trinh/scan_layer.py
    uv run --no-sync python scripts/giao_trinh/scan_layer_audit.py sample --data-root $SEA_DATA_ROOT
    # 2) OCR mẫu trên GPU bằng scripts/giao_trinh/audit_pages.py (lệnh in ở bước 1)
    # 3) chấm điểm (CPU)
    uv run --no-sync python scripts/giao_trinh/scan_layer_audit.py score --data-root $SEA_DATA_ROOT
Mẫu ghi ở <root>/processed/giao_trinh_scan_audit/sample.jsonl, kết quả OCR ở cùng thư mục (pages_*of4.jsonl).
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.giao_trinh import scan_layer_audit as sa  # noqa: E402


def main() -> int:
    """`sample`: ghi mẫu + in lệnh OCR; `score`: chấm điểm và in báo cáo. Trả về 0, hoặc 1 nếu thiếu đầu vào."""
    p = argparse.ArgumentParser(description="Đối chiếu lớp chữ sách scan với OCR.")
    p.add_argument("command", choices=["sample", "score"])
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--per-stratum", type=int, default=sa.PER_STRATUM)
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()
    out = args.data_root / "processed/giao_trinh_scan_audit"
    stats_path = out / "strata.json"
    if args.command == "sample":
        if not (args.data_root / "processed/giao_trinh_scan_layer/docs.csv").is_file():
            print("Thiếu processed/giao_trinh_scan_layer/docs.csv: chạy scripts/giao_trinh/scan_layer.py trước.")
            return 1
        sample, stats = sa.make_sample(args.data_root, args.per_stratum, args.seed)
        out.mkdir(parents=True, exist_ok=True)
        (out / "sample.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sample), encoding="utf-8")
        stats_path.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Mẫu {len(sample)} trang -> {out / 'sample.jsonl'}")
        for s in sa.STRATA:
            print(f"  {s:11s} {sum(r['stratum'] == s for r in sample):4d} trang trong mẫu; cả tầng {stats.get(s, {})}")
        print("\nOCR mẫu (4 GPU; sửa --vllm-bin nếu cần), rồi chạy `score`:")
        print(f"for g in 0 1 2 3; do uv run --no-sync python scripts/giao_trinh/audit_pages.py --data-root {args.data_root} --sample-file {out / 'sample.jsonl'} "
              f"--out-dir {out} --shard $g/4 --gpu $g --port $((8100 + g)) --serve --vllm-bin $(which vllm) & done; wait")
        return 0
    result = sa.score(out)
    if not result["pages"]:
        print(f"Chưa có kết quả OCR trong {out} (pages_*.jsonl).")
        return 1
    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else None
    print(sa.render(result, stats))
    (out / "score.json").write_text(json.dumps({"strata": result["strata"], "docs": result["docs"]}, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
