"""
F2: bộ lọc chủ đề cho FinePDFs (docs/design/FinePDFs.md mục 5), chạy trên tối đa 4 GPU. Mỗi bước chạy lại được (đã xong thì bỏ qua phần đã có).

Các bước (--step), theo thứ tự:
  catalog     CPU   quét mọi row group của cả hai bộ -> processed/finepdfs_filter/catalog/ (đặc trưng rẻ + đoạn đầu / giữa văn bản)
  sample      CPU   mẫu eval (ngẫu nhiên), train_extra (bơm thêm theo tín hiệu rẻ), edu_check (Edu)
  label       GPU   LLM (vLLM) gán nhãn ba mẫu hai tầng (8B mọi văn bản -> 30B suy nghĩ kiểm lại nhóm giữ) -> labels/{eval,train_extra,edu_check}.jsonl
  measure     CPU   tỷ lệ nền, ước lượng token thêm, cổng go/no-go (measure.json), phiếu gán nhãn tay (hand_labels.csv)
  features    GPU   embedding Qwen3-Embedding-0.6B của ~512 token đầu mọi văn bản, chia đơn vị cho các GPU
  train       CPU   hồi quy logistic + hiệu chỉnh + ngưỡng cao (classifier/, eval_report.json)
  score       CPU   chấm cả hai bộ -> scores.parquet
  adjudicate  GPU   vùng xám -> LLM tầng 2 (labels/tier2.jsonl)
  select      CPU   selected_ids.parquet, topics.parquet, report.json
  gpucheck    GPU   kiểm mỗi tiến trình nhận đúng một GPU (torch thấy 1 GPU)
  all         chạy lần lượt tới hết `measure` rồi DỪNG ở cổng go/no-go (mục 5.7); thêm --pass-gate để chạy tiếp tới hết.

Ví dụ (từ gốc repo, sau `source /home/jovyan/dinh/env.sh`):
    uv run --no-sync python scripts/finepdfs/filter.py --data-root <root> --step catalog --jobs 64
    uv run --no-sync python scripts/finepdfs/filter.py --data-root <root> --step label --gpus 0,1,2,3     # 4 server vLLM song song
    uv run --no-sync python scripts/finepdfs/filter.py --data-root <root> --step features --gpus 0,1,2,3  # 4 tiến trình embedding song song
Tầng kiểm lại: `--verify-model` (mặc định Qwen3-30B-A3B, hai server TP2), `none` để tắt. Dùng server vLLM chạy sẵn: `--endpoints http://host:8200/v1,...` và `--verify-endpoints`.
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.common.state import acquire_run_lock, setup_logging  # noqa: E402
from vi_corpus.common.tracking import mlflow_run, numbers  # noqa: E402
from vi_corpus.finepdfs.catalog import build_catalog, catalog_dir, load_catalog, load_catalog_rows  # noqa: E402
from vi_corpus.finepdfs.gpu_pool import parse_gpus, run_on_gpus  # noqa: E402
from vi_corpus.finepdfs.layout import FILTER_DIR, FULL_KEY, SOURCE_KEYS  # noqa: E402
from vi_corpus.finepdfs.topic_embed import DEFAULT_MODEL as EMBED_MODEL, embeddings_dir  # noqa: E402
from vi_corpus.finepdfs.topic_llm import export_labels, label_docs, read_labels, split_for_verify  # noqa: E402
from vi_corpus.finepdfs.topic_model import CLASSIFIER_DIR, agreement, load_features, score_all, train  # noqa: E402
from vi_corpus.finepdfs.topic_sample import make_samples, read_sample  # noqa: E402
from vi_corpus.finepdfs.topic_select import (BIG_DOC_TOKENS, GRAY_FRACTION, LABELS_DIR, big_ids, gray_ids, handsheet, hand_agreement, load_scores, measure, select,  # noqa: E402
                                             set_low_thresholds)
from vi_corpus.finepdfs.vllm_fleet import VllmFleet  # noqa: E402

logger = logging.getLogger("vi_corpus")
STEPS = ("catalog", "sample", "label", "measure", "features", "train", "score", "adjudicate", "select")
DEFAULT_LLM = "Qwen/Qwen3-8B"  # NS-26: bản đầu Qwen3-8B
DEFAULT_VERIFY_LLM = "Qwen/Qwen3-30B-A3B"  # tầng kiểm lại (có suy nghĩ) cho văn bản tầng đầu xếp nhóm GIỮ (FP-B2, 2026-12-04)
SAMPLES_TO_LABEL = ("eval", "train_extra", "edu_check")


def build_parser() -> argparse.ArgumentParser:
    """Dựng bộ đọc tham số dòng lệnh."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--step", choices=(*STEPS, "all", "gpucheck"), required=True)
    p.add_argument("--limit-units", type=int, default=None, help="Bước catalog: chỉ quét ngần này row group rải đều mỗi bộ (chạy thử).")
    p.add_argument("--pass-gate", action="store_true", help="Với --step all: đã qua cổng go/no-go, chạy tiếp tới hết (mặc định dừng sau measure).")
    p.add_argument("--jobs", type=int, default=64, help="Số tiến trình CPU của bước catalog (mặc định %(default)s).")
    p.add_argument("--gpus", default=None, help="Danh sách GPU, vd 0,1,2,3 (mặc định: mọi GPU nvidia-smi thấy).")
    g = p.add_argument_group("LLM (bước label, adjudicate)")
    g.add_argument("--model", default=DEFAULT_LLM, help="Mô hình gán nhãn (mặc định %(default)s).")
    g.add_argument("--gpus-per-server", type=int, default=1, help="1 = mỗi GPU một server; 2 = mỗi cặp GPU một server TP2.")
    g.add_argument("--verify-model", default=DEFAULT_VERIFY_LLM, help="Mô hình kiểm lại (suy nghĩ) nhãn nhóm giữ; 'none' = bỏ tầng này (mặc định %(default)s).")
    g.add_argument("--verify-gpus-per-server", type=int, default=2, help="Số GPU mỗi server kiểm lại (mặc định %(default)s = TP2).")
    g.add_argument("--vllm-bin", default=os.getenv("VLLM_BIN", "vllm"))
    g.add_argument("--base-port", type=int, default=8200)
    g.add_argument("--endpoints", default=None, help="URL gốc của server vLLM chạy sẵn, cách nhau bằng dấu phẩy (không dựng server).")
    g.add_argument("--verify-endpoints", default=None, help="Như --endpoints cho mô hình kiểm lại.")
    g.add_argument("--threads-per-server", type=int, default=64, help="Số yêu cầu đồng thời mỗi server (mặc định %(default)s).")
    g.add_argument("--max-model-len", type=int, default=8192)
    g.add_argument("--gpu-mem", type=float, default=0.90)
    g = p.add_argument_group("mẫu / cổng")
    g.add_argument("--eval-n", type=int, default=15_000, help="Cỡ mẫu eval (mặc định %(default)s; NS-29: 10-20 nghìn).")
    g.add_argument("--extra-n", type=int, default=3_000, help="Cỡ mẫu bơm thêm (mặc định %(default)s).")
    g.add_argument("--edu-n", type=int, default=500)
    g.add_argument("--hand-n", type=int, default=200, help="Số dòng phiếu gán nhãn tay.")
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--gray-fraction", type=float, default=GRAY_FRACTION, help="Tỉ lệ vùng xám gửi LLM tầng 2 (mặc định %(default)s).")
    g.add_argument("--big-doc-tokens", type=int, default=BIG_DOC_TOKENS, help="văn bản bộ phân loại định giữ dài từ chừng này token cũng được LLM kiểm lại (0 = tắt)")
    g.add_argument("--embed-model", default=EMBED_MODEL)
    return p


def make_fleet(args, gpus: list[int], verify: bool = False) -> VllmFleet:
    """Đội server vLLM theo tham số dòng lệnh (`verify` = đội của mô hình kiểm lại)."""
    raw = args.verify_endpoints if verify else args.endpoints
    eps = [e.strip() for e in raw.split(",")] if raw else None
    return VllmFleet(args.verify_model if verify else args.model, gpus, args.verify_gpus_per_server if verify else args.gpus_per_server, args.base_port, args.vllm_bin, args.data_root / "logs" / "finepdfs_vllm",
                     args.max_model_len * (2 if verify else 1),  # tầng kiểm lại cần chỗ cho phần suy nghĩ (8192 làm vài yêu cầu vượt ngữ cảnh)
                     args.gpu_mem, endpoints=eps)


def docs_for(root: Path, ids: list[str]) -> list[dict]:
    """Đầu vào LLM (id, host, token_count, head, mid) của các id, lấy từ catalog."""
    return load_catalog_rows(root, set(ids), ["host", "token_count", "head", "mid"]).to_pylist()


def run_labeling(args, gpus: list[int], jobs: dict[str, list[str]]) -> None:
    """
    Gán nhãn {tên: id} hai tầng, ghi nhãn CUỐI vào labels/<tên>.jsonl.

    Tầng đầu (`--model`, không suy nghĩ) gán mọi văn bản vào labels/<tên>.first.jsonl; tầng kiểm lại (`--verify-model`, có suy nghĩ) chỉ xem các văn bản
    tầng đầu xếp nhóm giữ. Mỗi tầng dựng một đội server riêng (hai mô hình không cùng nằm trên một GPU). `--verify-model none` thì tầng đầu là nhãn cuối.
    """
    root = args.data_root
    verify = args.verify_model.lower() != "none"
    firsts = {name: root / LABELS_DIR / (f"{name}.first.jsonl" if verify else f"{name}.jsonl") for name in jobs}
    with make_fleet(args, gpus) as fleet:
        for name, ids in jobs.items():
            logger.info("label %s: %s", name, label_docs(fleet, docs_for(root, ids), firsts[name], args.model, args.threads_per_server))
    if not verify:
        return
    pending = {name: split_for_verify(firsts[name], root / LABELS_DIR / f"{name}.jsonl") for name in jobs}
    total = sum(map(len, pending.values()))
    logger.info("Kiểm lại %d văn bản nhóm giữ bằng %s", total, args.verify_model)
    if not total:
        return
    with make_fleet(args, gpus, verify=True) as fleet:
        for name, first in pending.items():
            if first:
                stats = label_docs(fleet, docs_for(root, list(first)), root / LABELS_DIR / f"{name}.jsonl", args.verify_model, args.threads_per_server,
                                   think=True, fallback=first)
                logger.info("verify %s: %s", name, stats)


def step_label(args, gpus: list[int]) -> None:
    """Gán nhãn ba mẫu bằng LLM hai tầng và xuất parquet."""
    root = args.data_root
    run_labeling(args, gpus, {name: read_sample(root, name) for name in SAMPLES_TO_LABEL})
    for name in SAMPLES_TO_LABEL:
        export_labels(root / LABELS_DIR / f"{name}.jsonl", root / LABELS_DIR / f"{name}.parquet")


def step_features(args, gpus: list[int]) -> None:
    """Embedding mọi file catalog còn thiếu trên các GPU (hàng đợi chung)."""
    root = args.data_root
    tasks = []
    for key in SOURCE_KEYS:
        for part in sorted(catalog_dir(root, key).glob("*.parquet")):
            out = embeddings_dir(root) / key / part.name
            if not out.is_file():
                tasks.append({"name": f"{key}/{part.stem}", "src": str(part), "out": str(out)})
    logger.info("features: %d file catalog cần embedding, %d GPU", len(tasks), len(gpus))
    run_on_gpus("vi_corpus.finepdfs.topic_embed:EmbedWorker", {"model_id": args.embed_model}, tasks, gpus, label="embed")


def train_labels(root: Path) -> dict[str, str]:
    """Nhãn LLM dùng huấn luyện: mẫu eval + train_extra ({id: nhãn}, bỏ dòng parse_error)."""
    out: dict[str, str] = {}
    for name in ("eval", "train_extra"):
        out.update({r["id"]: r["label"] for r in read_labels(root / LABELS_DIR / f"{name}.jsonl") if not r.get("parse_error")})
    return out


def step_train(args) -> None:
    """Huấn luyện, hiệu chỉnh, chọn ngưỡng cao; ghi mô hình, thresholds.json và eval_report.json (kèm độ khớp trên mẫu Edu)."""
    import joblib

    root = args.data_root
    with mlflow_run("finepdfs-topic-logreg", "finepdfs-topic-classifier") as ml:
        labels = train_labels(root)
        model, report = train(root, labels)
        if ml:
            ml.log_params({"model": "logistic_regression", "embed_model": args.embed_model, "n_labels": len(labels), "C": report["C"], "max_iter": 500})
        cat, emb = load_features(root)
        edu = {r["id"]: r["label"] for r in read_labels(root / LABELS_DIR / "edu_check.jsonl") if not r.get("parse_error")}
        report["edu_check"] = agreement(model, cat, emb, edu)
        report["hand_agreement"] = hand_agreement(root)
        d = root / CLASSIFIER_DIR
        d.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, d / "model.joblib")
        (d / "thresholds.json").write_text(json.dumps({"hi": model.hi, "lo": model.lo}, indent=2), encoding="utf-8")
        (root / FILTER_DIR / "eval_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("splits", "C", "groups", "keep_union_test", "edu_check")}, ensure_ascii=False, indent=2))
        if ml:
            ml.log_metrics(numbers({k: report[k] for k in ("splits", "groups", "keep_union_test", "edu_check", "hand_agreement") if isinstance(report[k], dict)}))


def load_model(root: Path):
    """Mô hình đã huấn luyện (classifier/model.joblib)."""
    import joblib

    path = root / CLASSIFIER_DIR / "model.joblib"
    if not path.is_file():
        raise FileNotFoundError(f"Chưa có {path}: chạy `--step train`")
    return joblib.load(path)


def step_adjudicate(args, gpus: list[int]) -> None:
    """Đặt ngưỡng thấp theo tỉ lệ vùng xám, gửi vùng xám cho LLM tầng 2."""
    root = args.data_root
    model = load_model(root)
    scores = load_scores(root)
    model.lo = set_low_thresholds(scores, model.hi, args.gray_fraction)
    import joblib

    joblib.dump(model, root / CLASSIFIER_DIR / "model.joblib")
    (root / CLASSIFIER_DIR / "thresholds.json").write_text(json.dumps({"hi": model.hi, "lo": model.lo}, indent=2), encoding="utf-8")
    ids = gray_ids(scores, model.hi, model.lo)
    logger.info("Vùng xám: %d văn bản (hi=%s, lo=%s)", len(ids), model.hi, model.lo)
    if args.big_doc_tokens > 0:
        cat = load_catalog(root, columns=["id", "source", "token_count"]).to_pandas()
        tokens = cat[cat.source == FULL_KEY].drop_duplicates("id").set_index("id").token_count
        big = big_ids(scores, model.hi, tokens, args.big_doc_tokens)
        logger.info("Văn bản dài (>= %d token) bộ phân loại định giữ, gửi thêm LLM: %d", args.big_doc_tokens, len(big))
        ids = big + ids
    run_labeling(args, gpus, {"tier2": ids})


def step_measure(args) -> bool:
    """Đo tỷ lệ nền và cổng go/no-go, xuất phiếu nhãn tay. Trả về True nếu qua cổng (phần thêm >= ngưỡng)."""
    root = args.data_root
    labels = read_labels(root / LABELS_DIR / "eval.jsonl")
    res = measure(root, labels)
    sheet = handsheet(root, labels, args.hand_n)
    print(json.dumps({k: res[k] for k in ("n_eval", "parse_error", "labels", "added_docs_est", "added_tokens_hf_est", "gate")}, ensure_ascii=False, indent=2))
    print(f"\nPhiếu gán nhãn tay: {sheet} (điền cột hand_label rồi chạy lại --step measure / train để có độ khớp)")
    if res["gate"]["go"] is None:
        print(f"Cổng go/no-go: CHƯA PHÁN ĐƯỢC: {res['gate']['reason']}")
    else:
        print(f"Cổng go/no-go: phần thêm ~{res['added_tokens_hf_est'] / 1e9:.2f} tỷ token (HF) so với ngưỡng {res['gate']['threshold_tokens'] / 1e9:.1f} tỷ -> "
              f"{'GO' if res['gate']['go'] else 'DƯỚI NGƯỠNG: hỏi chủ dự án (chạy đầy đủ hay đường rẻ, mục 5.7)'}")
    return bool(res["gate"]["go"])


def main() -> int:
    """Chạy bước (hoặc chuỗi bước) được chọn."""
    args = build_parser().parse_args()
    root = args.data_root
    setup_logging(root / "logs", "finepdfs_filter")
    _lock = acquire_run_lock(root / "state" / "finepdfs_filter")  # noqa: F841 — giữ khoá: hai lần chạy cùng ghi một thư mục kết quả
    steps = list(STEPS) if args.step == "all" else [args.step]
    needs_gpu = ({"features", "gpucheck"} | (set() if args.endpoints and (args.verify_endpoints or args.verify_model.lower() == "none") else {"label", "adjudicate"})) & set(steps)  # có --endpoints thì LLM chạy ở nơi khác
    gpus = parse_gpus(args.gpus) if needs_gpu else []
    for step in steps:
        logger.info("=== bước %s", step)
        if step == "catalog":
            print(build_catalog(root, jobs=args.jobs, limit_units=args.limit_units))
        elif step == "gpucheck":
            res = run_on_gpus("vi_corpus.finepdfs.gpu_pool:EchoWorker", {"sleep": 1.0, "check_torch": True},
                              [{"name": f"check{i}"} for i in range(4 * len(gpus))], gpus, label="gpucheck")
            print(sorted({(r["cuda"], r["torch_gpus"]) for r in res}), "(CUDA_VISIBLE_DEVICES, số GPU torch thấy)")
        elif step == "sample":
            print(make_samples(root, args.eval_n, args.extra_n, args.edu_n, args.seed))
        elif step == "label":
            step_label(args, gpus)
        elif step == "measure":
            go = step_measure(args)
            if args.step == "all" and not args.pass_gate:
                print("\nDừng ở cổng go/no-go. Xem measure.json, quyết định rồi chạy tiếp: --step features, train, score, adjudicate, select (hoặc --step all --pass-gate).")
                return 0
            if not go:
                logger.warning("Phần thêm dưới ngưỡng nhưng --pass-gate được đặt: chạy tiếp theo quyết định của người chạy")
        elif step == "features":
            step_features(args, gpus)
        elif step == "train":
            step_train(args)
        elif step == "score":
            print(score_all(root, load_model(root)), "dòng")
        elif step == "adjudicate":
            step_adjudicate(args, gpus)
        elif step == "select":
            model = load_model(root)
            print(json.dumps(select(root, model.hi, read_labels(root / LABELS_DIR / "tier2.jsonl")), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
