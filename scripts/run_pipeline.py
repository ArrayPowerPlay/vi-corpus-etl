"""
Chạy pipeline end-to-end (ingest -> prepare -> language -> quality -> dedup -> content -> embed -> reduce -> finalize) trên một mẫu
N bản ghi từ data/raw, để kiểm tra chất lượng pipeline và xem bản đồ embedding. Chi tiết các stage: vi_corpus/pipeline/runner.py.

Chạy toàn bộ (10.000 mẫu), tuần tự trong một tiến trình:
    uv run python scripts/run_pipeline.py --data-root /duong/dan/data --total 10000
Chạy từng bước (mỗi lệnh dừng sau stage chọn, lệnh sau làm tiếp từ checkpoint):
    uv run python scripts/run_pipeline.py --data-root ... --total 10000 --until prepare
    uv run python scripts/run_pipeline.py --data-root ... --total 10000 --until quality
    uv run python scripts/run_pipeline.py --data-root ... --total 10000            # làm nốt các stage còn lại
Chạy song song 4 GPU (NeMo Curator + Ray; cần `uv sync --group curator --group viz`):
    uv run python scripts/run_pipeline.py --data-root ... --total 10000 --executor xenna --num-gpus 4
Thử nhanh trên máy không có mạng / GPU (đếm từ thay token, heuristic thay fastText, nhúng tfidf):
    uv run python scripts/run_pipeline.py --data-root ... --total 2000 --tokenizer words --lang-model heuristic --embedder tfidf
Đổi tham số rồi chạy lại cùng lệnh: stage nào có tham số / đầu vào đổi thì tự chạy lại từ đó (vân tay stage);
--keep-stale để cố ý dùng kết quả cũ.
Kết quả ở <data-root>/processed/pipeline_runs/<run-name>/ (mở report.html để xem). Kho dấu vân tay dedup vòng 1 ghi ở
<data-root>/state/dedup_index/; dedup vòng 2 giữa mọi nguồn: scripts/dedup_global.py, rồi chạy lại với --global-verdict.
"""

import argparse
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # để import được vi_corpus
# Chạy bằng `uv run`, Ray mặc định bắt worker chạy lại `uv run` trong bản sao thư mục làm việc (không có .venv vì
# .gitignore): uv tạo .venv rỗng, worker lỗi "No module named 'ray'". Tắt để worker dùng đúng python của driver.
os.environ.setdefault("RAY_ENABLE_UV_RUN_RUNTIME_ENV", "0")

from vi_corpus.common.registry import load_sources  # noqa: E402
from vi_corpus.common.state import acquire_run_lock, setup_logging  # noqa: E402
from vi_corpus.pipeline.config import (DEFAULT_LANG_MODEL, DEFAULT_MIX, DEFAULT_TOKENIZER, TAKE_ALL, RunConfig,  # noqa: E402
                                       parse_shard, scale_mix)
from vi_corpus.pipeline.reduce import CLUSTER_SPACES  # noqa: E402
from vi_corpus.pipeline.runner import STAGES, run_pipeline  # noqa: E402

EXECUTORS = ("xenna", "ray_actor_pool", "ray_data")


SHARDABLE = {"vjol", "vista", "phap_luat", "phap_luat_legacy", "sea_pile_v2", "sea_lion_pile_v1", "sea_instruct_2602", "finepdfs_edu_vi", "finepdfs_vi", "fineweb2_vi", "finewiki_vi", "bkai_news", "tmnam20_news", "hplt2_vi", "cbba_toaan", "ccnews_vi", "medical_vi", "tcvn_qcvn", "hplt3_vi", "stbook"}  # nguồn chia được thành phần: vjol / vista theo sha256 PDF, stbook theo cuốn, phap_luat* theo băm id (V-28), SEA theo chỉ số file (H-01)


def parse_mix(text: str | None) -> dict[str, int]:
    """Đọc 'nguồn=trọng số,...' thành dict; None thì dùng DEFAULT_MIX."""
    if not text:
        return dict(DEFAULT_MIX)
    return {k.strip(): int(v) for k, v in (item.split("=") for item in text.split(","))}


def specs_chunked(specs: dict) -> set[str]:
    """Khoá các nguồn được phép lấy hết (`--take-all`): nguồn sách (PROFILES[...].chunked) và nguồn có cờ take_all (phap_luat*, V-27; SEA, H-02)."""
    cfg = RunConfig(mix={})
    return {k for k in specs if cfg.profile(k).chunked or cfg.profile(k).take_all}


def take_all_mix(weights: dict[str, int], chunked: set[str]) -> dict[str, int]:
    """
    Cơ cấu "lấy hết": mỗi nguồn trong `weights` nhận TAKE_ALL mẫu (stage chunk không lấy mẫu xuống).

    Raises:
        ValueError: nếu có nguồn không phải nguồn sách (nguồn text không có cờ take_all phải lấy mẫu).
    """
    bad = sorted(set(weights) - chunked)
    if bad:
        raise ValueError(f"--take-all chỉ dùng được cho nguồn sách, phap_luat* và SEA, không dùng được cho: {', '.join(bad)}")
    return {k: TAKE_ALL for k in weights}


def build_parser() -> argparse.ArgumentParser:
    """Dựng bộ đọc tham số dòng lệnh."""
    p = argparse.ArgumentParser(description="Chạy pipeline end-to-end trên mẫu N bản ghi.")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--total", type=int, default=10_000, help="Tổng số mẫu (nguồn sách tính theo số đoạn).")
    p.add_argument("--mix", default=None, help=f"Trọng số nguồn, vd sea_pile_v2=30,stbook=25 (mặc định {DEFAULT_MIX}).")
    p.add_argument("--take-all", action="store_true",
                   help="Lấy HẾT (không lấy mẫu): mọi nguồn trong --mix phải là nguồn sách (stbook, giao_trinh, vjol, vista) phap_luat / phap_luat_legacy SEA (sea_pile_v2, sea_lion_pile_v1, sea_instruct_2602), finepdfs_edu_vi / finepdfs_vi, fineweb2_vi, finewiki_vi, bkai_news, tmnam20_news, hplt2_vi hoặc hplt3_vi; bỏ qua --total.")
    p.add_argument("--shard", default=None, metavar="I/N",
                   help="Chỉ đọc phần I trong N phần (băm sha256 PDF của vjol / vista; băm id của phap_luat / phap_luat_legacy; file thứ k thuộc phần k %% N với SEA; row group thứ k thuộc phần k %% N với finepdfs_edu_vi / finepdfs_vi / fineweb2_vi / finewiki_vi / bkai_news / tmnam20_news / hplt2_vi / hplt3_vi) để chạy cả kho thành N lần nhỏ vừa RAM, vd 0/8; dedup_global.py gộp các phần.")
    p.add_argument("--ids-file", type=Path, default=None, metavar="FILE",
                   help="Lấy ĐÚNG các văn bản phap_luat / phap_luat_legacy trong file (mỗi dòng `<nguồn>:<id>`) thay cho lấy mẫu ngẫu nhiên (V-33); các nguồn khác không đổi.")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--run-name", default=None, help="Tên thư mục kết quả (mặc định run_<total>_seed<seed>).")
    p.add_argument("--until", choices=STAGES, default=None, help="Dừng sau stage này (chạy từng bước).")
    p.add_argument("--force-from", choices=STAGES, default=None, help="Xoá kết quả từ stage này và chạy lại.")
    p.add_argument("--keep-stale", action="store_true",
                   help="Dùng lại kết quả stage dù tham số / đầu vào đã đổi (chỉ cảnh báo).")
    p.add_argument("--tokenizer", default=DEFAULT_TOKENIZER,
                   help="Bộ đếm token: 'hf:<repo>', 'tiktoken:<enc>' hoặc 'words' (mặc định %(default)s).")
    p.add_argument("--compare-tokenizers", default="",
                   help="Các tokenizer khác (cách nhau bằng dấu phẩy) chỉ để so tổng token giữ lại trong báo cáo.")
    p.add_argument("--lang-model", default=DEFAULT_LANG_MODEL,
                   help="Nhận diện ngôn ngữ: 'fasttext:lid.176' (tự tải), 'fasttext:<file.bin>' hoặc 'heuristic'.")
    p.add_argument("--unaccented", type=Path, default=None,
                   help="Danh sách từ không dấu cho mã lost_diacritics (mặc định <data-root>/processed/ocr_bakeoff/unaccented.json, sinh bằng scripts/build_unaccented.py; thiếu thì dùng danh sách tối thiểu).")
    p.add_argument("--perplexity-model", default=None,
                   help="Chấm perplexity đoạn bài báo khoa học (J-25 D3) bằng mô hình này, vd Qwen/Qwen3-0.6B; mặc định tắt. Cần GPU (--perplexity-device).")
    p.add_argument("--hyphen-lm-model", default=None,
                   help="Gỡ chỗ \"ph-ơng / l-ơng\" mơ hồ của VJOL (J-57) bằng mô hình này, vd Qwen/Qwen3-0.6B; mặc định tắt (chỉ dùng bằng chứng dấu thanh cả bài).")
    p.add_argument("--hyphen-lm-device", default="cuda", choices=["cuda", "cpu", "auto"], help="Thiết bị của --hyphen-lm-model (mặc định cuda).")
    p.add_argument("--perplexity-device", default="cuda", choices=["cuda", "cpu", "auto"], help="Thiết bị chấm perplexity (mặc định cuda, không rơi xuống CPU lặng lẽ).")
    p.add_argument("--syllables", type=Path, default=None,
                   help="Tập âm tiết cho chỉ số chữ đảo ngược / từ lạ ở stage quality (mặc định <data-root>/processed/ocr_bakeoff/syllables.json nếu có).")
    p.add_argument("--rights-gate", choices=["tag", "enforce"], default="tag")
    p.add_argument("--drop-intermediate", action="store_true",
                   help="Xoá file của stage trước ngay khi stage sau ghi xong (chỉ giữ file mới nhất, tới 05_dedup): tiết kiệm đĩa cho lần chạy toàn bộ.")
    p.add_argument("--no-dedup-index", action="store_true", help="Không ghi kho dấu vân tay dedup vòng 1 (state/dedup_index/).")
    p.add_argument("--global-verdict", type=Path, default=None,
                   help="verdict.parquet của dedup vòng 2 (scripts/dedup_global.py), áp vào trước khi sinh knowledge unit.")
    p.add_argument("--no-knowledge", action="store_true",
                   help="finalize chỉ ghi clean.parquet + audit + report, KHÔNG sinh knowledge_units / cpt_segments (chỉ chạy tới xong dedup).")
    p.add_argument("--content-keywords", type=Path, default=None,
                   help="File danh sách cụm từ + ngưỡng của stage content (mặc định configs/content/keywords.json; nội dung file vào vân tay).")
    p.add_argument("--ocr-books", type=int, default=0, help="OCR trước N cuốn stbook chưa OCR (cần --group ocr và GPU).")
    p.add_argument("--device", default="cuda", choices=["cuda", "cpu"], help="Thiết bị OCR.")
    g = p.add_argument_group("embedding / bản đồ")
    g.add_argument("--embedder", default="hf:intfloat/multilingual-e5-base",
                   help="'hf:<model_id>' (GPU), 'tfidf' (CPU, thử nhanh, không song song) hoặc 'none' để bỏ embed/reduce/bản đồ.")
    g.add_argument("--embed-prompt", default="passage: ", help="Tiền tố trước văn bản khi nhúng (E5 cần 'passage: ').")
    g.add_argument("--embed-batch-size", type=int, default=64)
    g.add_argument("--embed-device", choices=["auto", "cuda", "cpu"], default="auto",
                   help="auto: GPU nếu có (không thì CPU kèm cảnh báo); cuda: không có GPU thì dừng với lỗi; cpu.")
    g.add_argument("--embed-scope", choices=["all", "kept"], default="all",
                   help="all: nhúng mọi bản ghi (bản đồ thấy cả bản bị loại); kept: chỉ phần còn sống (R-05, chạy lớn).")
    g.add_argument("--no-gpu-reduce", action="store_true", help="Giảm chiều bằng scikit-learn/umap-learn dù có cuML.")
    g.add_argument("--cluster-space", choices=CLUSTER_SPACES, default="raw",
                   help="Không gian gom cụm HDBSCAN: raw = embedding gốc (mặc định), pca50 / umap10 khi raw quá chậm.")
    g.add_argument("--min-cluster-size", type=int, default=None,
                   help="HDBSCAN min_cluster_size (mặc định max(2, min(20, n // 10)) như ViLA).")
    g.add_argument("--min-samples", type=int, default=None, help="HDBSCAN min_samples (mặc định để thư viện tự đặt).")
    g = p.add_argument_group("chạy song song (NeMo Curator + Ray)")
    g.add_argument("--executor", choices=EXECUTORS, default=None,
                   help="Bật chạy song song language/quality/embed/OCR bằng executor này (mặc định: tuần tự).")
    g.add_argument("--num-gpus", type=int, default=None, help="Số GPU Ray được dùng (mặc định: tự phát hiện).")
    g.add_argument("--num-cpus", type=int, default=None, help="Số CPU Ray được dùng (mặc định: tự phát hiện).")
    g.add_argument("--ray-address", default=None, help="Nối vào cụm Ray có sẵn (vd auto) thay vì chạy Ray cục bộ.")
    g.add_argument("--rows-per-task", type=int, default=500, help="Số bản ghi mỗi phân vùng gửi cho một actor.")
    g.add_argument("--gpus-per-worker", type=float, default=1.0, help="Phần GPU mỗi actor giữ (0.5 = 2 actor / GPU).")
    return p


def resolve_run(args: argparse.Namespace, specs: dict) -> tuple[dict, tuple | None, Path]:
    """
    (cơ cấu nguồn, phần I/N, thư mục kết quả) theo tham số dòng lệnh.

    Raises:
        ValueError: nếu --mix / --shard / --take-all không hợp lệ.
    """
    shard = parse_shard(args.shard)
    mix = take_all_mix(parse_mix(args.mix), specs_chunked(specs)) if args.take_all else scale_mix(parse_mix(args.mix), args.total)
    if shard and (extra := sorted(set(mix) - SHARDABLE)):
        raise ValueError(f"--shard chỉ dùng được khi --mix chỉ có {' / '.join(sorted(SHARDABLE))}, thừa: {', '.join(extra)}")
    suffix = "" if shard is None else f"_s{shard[0]}of{shard[1]}"
    default_name = f"run_all_seed{args.seed}{suffix}" if args.take_all else f"run_{args.total}_seed{args.seed}{suffix}"
    return mix, shard, args.data_root / "processed" / "pipeline_runs" / (args.run_name or default_name)


def build_config(args: argparse.Namespace, mix: dict, shard: tuple | None) -> RunConfig:
    """RunConfig theo tham số dòng lệnh (không ghi gì; scripts/check_fingerprints.py dùng chung)."""
    syllables = args.syllables or args.data_root / "processed" / "ocr_bakeoff" / "syllables.json"
    if not syllables.is_file():
        logging.getLogger("vi_corpus").warning("Không thấy tập âm tiết %s: bỏ chỉ số chữ đảo ngược / từ lạ ở stage quality", syllables)
        syllables = None
    unaccented = args.unaccented or args.data_root / "processed" / "ocr_bakeoff" / "unaccented.json"
    if not unaccented.is_file():
        logging.getLogger("vi_corpus").warning("Không thấy danh sách từ không dấu %s: mã lost_diacritics dùng danh sách tối thiểu (chạy scripts/build_unaccented.py)", unaccented)
        unaccented = None
    cfg = RunConfig(mix=mix, syllables=str(syllables) if syllables else None, unaccented=str(unaccented) if unaccented else None,
                    hyphen_lm_model=args.hyphen_lm_model, hyphen_lm_device=args.hyphen_lm_device, perplexity_model=args.perplexity_model, perplexity_device=args.perplexity_device, seed=args.seed, tokenizer=args.tokenizer,
                    compare_tokenizers=tuple(t.strip() for t in args.compare_tokenizers.split(",") if t.strip()),
                    lang_model=args.lang_model, rights_gate=args.rights_gate, dedup_index=not args.no_dedup_index, drop_intermediate=args.drop_intermediate,
                    global_verdict=str(args.global_verdict) if args.global_verdict else None, build_knowledge=not args.no_knowledge,
                    content_keywords=str(args.content_keywords) if args.content_keywords else None,
                    embed_spec=None if args.embedder == "none" else args.embedder, embed_prompt=args.embed_prompt,
                    embed_batch_size=args.embed_batch_size, embed_scope=args.embed_scope, embed_device=args.embed_device,
                    prefer_gpu=not args.no_gpu_reduce, cluster_space=args.cluster_space,
                    hdbscan_min_cluster_size=args.min_cluster_size, hdbscan_min_samples=args.min_samples, shard=shard,
                    ids_file=str(args.ids_file) if args.ids_file else None)
    return cfg


def main() -> int:
    """Đọc tham số, (tuỳ chọn) OCR stbook, rồi chạy pipeline. Trả về 1 nếu kết quả không có bản ghi nào."""
    args = build_parser().parse_args()
    specs = load_sources(Path("configs/sources.json"))
    try:
        mix, shard, run_dir = resolve_run(args, specs)
    except ValueError as exc:
        build_parser().error(str(exc))
    _lock = acquire_run_lock(args.data_root / "state" / f"pipeline_{run_dir.name}")  # noqa: F841 — giữ khoá
    setup_logging(args.data_root / "logs", "pipeline")
    cfg = build_config(args, mix, shard)

    backend = None
    if args.executor:
        from vi_corpus.pipeline.curator import CuratorBackend  # import muộn: cần `uv sync --group curator`
        backend = CuratorBackend(args.executor, args.num_gpus, args.num_cpus, args.ray_address,
                                 args.rows_per_task, args.gpus_per_worker)
        backend.__enter__()
    try:
        if args.ocr_books and "stbook" in mix:
            stbook_root = args.data_root / specs["stbook"].path
            if backend:
                from vi_corpus.stbook.ocr_parallel import run_ocr_parallel
                run_ocr_parallel(stbook_root, args.data_root, backend, args.device, args.ocr_books)
            else:
                from vi_corpus.stbook.ocr_books import run_ocr
                run_ocr(stbook_root, args.data_root, args.device, args.ocr_books)
        manifest = run_pipeline(specs, args.data_root, run_dir, cfg, force_from=args.force_from,
                                until=args.until, backend=backend, keep_stale=args.keep_stale)
    finally:
        if backend:
            backend.__exit__(None, None, None)
    if "finalize" not in manifest:
        print(f"\nĐã dừng sau stage '{args.until}'. Chạy lại cùng lệnh (bỏ --until) để làm tiếp. Thư mục: {run_dir}")
        return 0
    print(f"\nXong. Mở: {run_dir / 'report.html'}")
    empty_input = manifest.get("ingest", {}).get("rows") == 0  # phần không có file / nhóm dòng nào (nhiều phần hơn số file): không phải lỗi
    return 0 if manifest["finalize"]["clean_rows"] or empty_input else 1


if __name__ == "__main__":
    sys.exit(main())
