"""
Xử lý thô tulieuvankien (TL-20..TL-22): trích text từng trang PDF / doc / docx, trang scan OCR bằng cascade VLM, xuất Parquet.

Đọc <data-root>/raw/tulieuvankien/files (không sửa) + index.jsonl, ghi:
    interim/tulieuvankien_text/<sha256>.json     text từng trang + method (checkpoint theo file)
    processed/tulieuvankien/tulieuvankien.parquet  bản ghi CORPUS_SCHEMA, mỗi mục của index.jsonl có chữ một dòng (chỉ để xem)
Checkpoint theo file: bị ngắt thì chạy lại đúng lệnh cũ. Ví dụ:
    uv run python scripts/tulieuvankien/extract.py --data-root <root> --no-ocr            # lượt CPU: chữ có sẵn, đếm trang cần OCR
    uv run python scripts/tulieuvankien/extract.py --data-root <root> --status
    uv run python scripts/tulieuvankien/extract.py --data-root <root> --gpu 0 --serve --vllm-bin <vllm> --no-export   # một GPU, nhiều tiến trình chia file bằng khoá
    uv run python scripts/tulieuvankien/extract.py --data-root <root> --export-only
Mã thoát 1 nếu có file lỗi hoặc OCR hỏng.
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

sys.path[0] = str(Path(__file__).resolve().parents[2])

from vi_corpus.common.garbled import load_vocab  # noqa: E402
from vi_corpus.common.ocr_cascade import CascadeOcrGetter  # noqa: E402
from vi_corpus.common.parquet_export import export_parquet  # noqa: E402
from vi_corpus.common.registry import SOURCES  # noqa: E402
from vi_corpus.common.state import acquire_run_lock, setup_logging  # noqa: E402
from vi_corpus.ocr_bakeoff.cascade import DEFAULT_TIERS, EngineUnavailable, ServerDown, build_tiers  # noqa: E402
from vi_corpus.ocr_bakeoff.engines import DEFAULT_ENGINES, load_engines  # noqa: E402
from vi_corpus.pipeline.ingest import read_ids_file  # noqa: E402
from vi_corpus.tulieuvankien.extract import run_extract, status  # noqa: E402
from vi_corpus.tulieuvankien.records import iter_records  # noqa: E402
from vi_corpus.vjol.extract import SYLLABLES_REL  # noqa: E402

OUT_PATH = "processed/tulieuvankien/tulieuvankien.parquet"


def export(data_root: Path) -> int:
    """Xuất Parquet (không cột meta) từ checkpoint hiện có; trả về số bản ghi."""
    n = export_parquet(iter_records(SOURCES["tulieuvankien"], data_root, with_meta=False), data_root / OUT_PATH)
    logging.getLogger("vi_corpus").info("Đã xuất %d bản ghi ra %s", n, data_root / OUT_PATH)
    return n


def main() -> int:
    """Đọc tham số rồi in tiến độ, xuất Parquet hoặc trích text (+ xuất). Trả về 1 nếu có file lỗi hoặc OCR hỏng."""
    p = argparse.ArgumentParser(description="Xử lý thô tulieuvankien: trích text từng trang, OCR trang scan, xuất Parquet.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")), help="Thư mục gốc dữ liệu.")
    p.add_argument("--limit-files", type=int, default=None, help="Chỉ xử lý N file đầu (chạy thử).")
    p.add_argument("--ids-file", type=Path, default=None, help="Chỉ xử lý tệp của các mục trong file này (mỗi dòng tulieuvankien:<đường dẫn>), mẫu cố định của vòng lặp sửa pipeline.")
    p.add_argument("--retry-skipped", action="store_true", help="Làm lại cả file từng bị bỏ qua (vd sau khi cài LibreOffice cho .doc).")
    p.add_argument("--no-ocr", action="store_true", help="Không OCR: trang scan để needs_ocr (không cần GPU).")
    p.add_argument("--no-export", action="store_true", help="Không xuất Parquet ở cuối (nhiều tiến trình chạy cùng lúc).")
    p.add_argument("--export-only", action="store_true", help="Chỉ xuất Parquet từ checkpoint hiện có.")
    p.add_argument("--status", action="store_true", help="Chỉ in tiến độ rồi thoát.")
    g = p.add_argument_group("OCR trang scan (chuỗi engine VLM, O-20)")
    g.add_argument("--config", type=Path, default=DEFAULT_ENGINES, help="File cấu hình engine.")
    g.add_argument("--tiers", default=",".join(DEFAULT_TIERS), help="Các tầng engine, phân cách bằng dấu phẩy.")
    g.add_argument("--gpu", default=None, help="CUDA_VISIBLE_DEVICES cho server và engine baseline.")
    g.add_argument("--serve", action="store_true", help="Tự dựng / tắt server vLLM (lúc gặp trang scan đầu tiên).")
    g.add_argument("--vllm-bin", default=None, help="Đường dẫn lệnh vllm.")
    g.add_argument("--port", type=int, default=None, help="Cổng server (mỗi GPU một cổng khác nhau).")
    g.add_argument("--gpu-mem", type=float, default=0.85, help="--gpu-memory-utilization của server.")
    g.add_argument("--concurrency", type=int, default=32, help="Số trang scan gửi đồng thời (O-22).")
    g.add_argument("--device", default="cuda", choices=["cuda", "cpu"], help="Thiết bị của engine baseline.")
    g.add_argument("--server-timeout", type=float, default=3600, help="Thời gian chờ server sẵn sàng (giây).")
    g.add_argument("--worker-name", default=None, help="Tên tiến trình, chống chạy trùng (mặc định gpu<N> hoặc main).")
    args = p.parse_args()
    root = args.data_root / SOURCES["tulieuvankien"].path
    if args.export_only:
        export(args.data_root)
        return 0
    if not (root / "files").is_dir():
        p.error(f"Không thấy thư mục {root / 'files'}")
    if args.status:
        s = status(args.data_root)
        pages = ", ".join(f"{m}={n}" for m, n in sorted(s["pages"].items())) or "chưa có"
        print(f"[tulieuvankien] {s['files']} file trong raw; {s['checkpoints']} đã trích text ({s['errors']} lỗi, {s['skipped']} bỏ qua); trang theo method: {pages}")
        return 0

    ids = read_ids_file(str(args.ids_file), "tulieuvankien") if args.ids_file else None
    tiers = []
    if not args.no_ocr:
        try:
            tiers = build_tiers([t.strip() for t in args.tiers.split(",") if t.strip()], load_engines(args.config),
                                port=args.port, device=args.device, gpu_mem=args.gpu_mem)
        except ValueError as e:
            p.error(str(e))
    if args.gpu is not None:
        os.environ["CUDA_VISIBLE_DEVICES"] = args.gpu
    worker = args.worker_name or (f"gpu{args.gpu}" if args.gpu is not None else "main")
    state = args.data_root / "state" / "tulieuvankien_extract" / worker
    _lock = acquire_run_lock(state)  # noqa: F841 — giữ khoá
    log = logging.getLogger("vi_corpus")
    setup_logging(args.data_root / "logs", f"tulieuvankien_extract_{worker}")
    getter = CascadeOcrGetter(tiers, args.concurrency, enabled=not args.no_ocr, serve=args.serve, gpu=args.gpu, vllm_bin=args.vllm_bin,
                              state_dir=state, server_timeout=args.server_timeout, vocab=load_vocab(args.data_root / SYLLABLES_REL))
    try:
        failed = run_extract(args.data_root, getter, ocr_enabled=not args.no_ocr, limit_files=args.limit_files,
                             retry_skipped=args.retry_skipped, claim_dir="state/tulieuvankien_claims", ids=ids)
    except (ServerDown, EngineUnavailable) as exc:
        log.error("%s. Dừng cả lượt (không loại trang âm thầm); sửa server / môi trường rồi chạy lại đúng lệnh cũ.", exc, exc_info=True)
        return 1
    finally:
        getter.close()
    if not args.no_export:
        export(args.data_root)
    log.info("%s", json.dumps(status(args.data_root), ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
