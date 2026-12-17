"""Cộng token giữ (Qwen3) và số đoạn giữ của mọi lần chạy cả kho từ audit.json từng phần, để đối chiếu bảng token trong docs (chỉ đọc, không ghi dữ liệu)."""
import glob
import json
import re
import sys
from collections import defaultdict

ROOT = sys.argv[1] if len(sys.argv) > 1 else "data/processed/pipeline_runs"


def main() -> None:
    """Gom audit.json theo tên nguồn (bỏ hậu tố _sIofN) và in tổng token giữ, đoạn giữ, số phần."""
    acc = defaultdict(lambda: [0, 0])
    for p in glob.glob(f"{ROOT}/*_full_s*of*/audit.json"):
        name = re.sub(r"_full_s\d+of\d+$", "", p.split("/")[-2])
        a = json.load(open(p))
        for _src, t in a.get("tokens", {}).items():
            acc[name][0] += t.get("tokens_kept", 0)
        acc[name][1] += 1
    for k, (tk, n) in sorted(acc.items()):
        print(f"{k:24s} phần={n:5d} token_giữ={tk:>16,d} ({tk/1e9:.2f} tỷ)")


if __name__ == "__main__":
    main()
