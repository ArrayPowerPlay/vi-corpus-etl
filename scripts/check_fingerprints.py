"""
So vân tay mong đợi (cấu hình + đầu vào hiện tại) với manifest của các phần đã chạy; không chạy stage nào, không ghi gì. Nên chạy trước finalize khi đã dùng
--drop-intermediate: vân tay lệch sẽ làm cả phần bị tính lại từ ingest.

Ví dụ: uv run --no-sync python scripts/check_fingerprints.py --data-root data --sources sea_pile_v2,sea_lion_pile_v1 --shards 128
Trả 1 nếu có phần lệch vân tay, mất dữ liệu thô hoặc chưa có kết quả stage dedup.
"""

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_pipeline as cli  # noqa: E402

from vi_corpus.common.registry import load_sources  # noqa: E402
from vi_corpus.pipeline import io as pio  # noqa: E402
from vi_corpus.pipeline.runner import match_fingerprints  # noqa: E402


def check(specs: dict, data_root: str, source: str, i: int, n: int) -> list[str] | None:
    """Danh sách stage lệch vân tay của phần i (rỗng = khớp), hoặc ghi chú mất dữ liệu thô; None nếu manifest chưa có vân tay stage dedup."""
    args = cli.build_parser().parse_args(["--data-root", data_root, "--mix", f"{source}=1", "--take-all", "--shard", f"{i}/{n}", "--seed", "42",
                                          "--embedder", "none", "--run-name", f"{source}_full_s{i}of{n}"])
    mix, shard, run_dir = cli.resolve_run(args, specs)
    manifest = pio.read_manifest(run_dir)
    if "dedup" not in manifest.get("fingerprints", {}):
        return None
    expected, stored, lost = match_fingerprints(specs, args.data_root, cli.build_config(args, mix, shard), manifest)
    if lost:
        return [f"mất dữ liệu thô: {', '.join(lost)}"]
    return [k for k, v in stored.items() if k in expected and v != expected[k]]


def main(argv: list[str] | None = None) -> int:
    """Kiểm mọi phần của các nguồn, in phần lệch / thiếu."""
    p = argparse.ArgumentParser(description="Kiểm vân tay stage trước khi finalize.")
    p.add_argument("--data-root", default="data")
    p.add_argument("--sources", required=True)
    p.add_argument("--shards", type=int, default=128)
    args = p.parse_args(argv)
    specs = load_sources(Path("configs/sources.json"))
    bad = 0
    for source in args.sources.split(","):
        results = {i: check(specs, args.data_root, source, i, args.shards) for i in range(args.shards)}
        wrong = {i: r for i, r in results.items() if r is None or r}
        print(f"{source}: {args.shards - len(wrong)}/{args.shards} phần khớp", f"; lệch / thiếu: {dict(list(wrong.items())[:5])}" if wrong else "", flush=True)
        bad += len(wrong)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
