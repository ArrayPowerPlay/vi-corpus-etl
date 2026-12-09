"""
Đo nhanh prompt gán nhãn chủ đề trên phiếu nhãn tay (FinePDFs vòng B, NS-60): gán lại các id của `hand_labels.csv` bằng prompt hiện tại,
rồi in độ khớp, precision hai nhóm giữ và các ca nhầm. Chạy trên server vLLM đã dựng sẵn (`--endpoint`), mỗi lần vài chục giây.

Chạy: uv run --no-sync python scripts/finepdfs/hand_eval.py --data-root <root> --endpoint http://127.0.0.1:8310/v1 [--model Qwen/Qwen3-8B] [--show-errors]
      Thêm `--verify-endpoint http://127.0.0.1:8300/v1` để đo cả chuỗi hai tầng (tầng kiểm lại có suy nghĩ chỉ xem nhãn nhóm giữ).
"""

import argparse
import csv
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.finepdfs.topic_labels import KEEP_LABELS, PROMPT_VERSION, prompt_hash  # noqa: E402
from vi_corpus.finepdfs.topic_llm import label_docs, read_labels, split_for_verify  # noqa: E402
from vi_corpus.finepdfs.catalog import load_catalog_rows  # noqa: E402
from vi_corpus.finepdfs.vllm_fleet import VllmFleet  # noqa: E402


def main() -> None:
    """Gán lại phiếu nhãn tay bằng prompt hiện tại và in số đo (xem docstring đầu file)."""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", type=Path, required=True)
    p.add_argument("--endpoint", default="http://127.0.0.1:8300/v1")
    p.add_argument("--model", default="Qwen/Qwen3-8B")
    p.add_argument("--verify-endpoint", default=None, help="Server của mô hình kiểm lại; có thì đo chuỗi hai tầng.")
    p.add_argument("--verify-model", default="Qwen/Qwen3-30B-A3B")
    p.add_argument("--show-errors", action="store_true")
    p.add_argument("--sheet", default="hand_labels.csv", help="Tên phiếu trong processed/finepdfs_filter (vd hand_labels_heldout.csv)")
    a = p.parse_args()
    root = a.data_root
    sheet = root / "processed" / "finepdfs_filter" / a.sheet
    rows = list(csv.DictReader(open(sheet, encoding="utf-8")))
    ids = [r["id"] for r in rows]
    docs = load_catalog_rows(root, set(ids), ["host", "token_count", "head", "mid"]).to_pylist()
    out = root / "processed" / "finepdfs_filter" / "labels" / f"{a.sheet[:-4]}_{a.model.split(chr(47))[-1]}_{prompt_hash()}.jsonl"
    fleet = VllmFleet(a.model, [0], 1, 8300, "vllm", root / "logs" / "finepdfs_vllm", 8192, 0.9, endpoints=[a.endpoint])
    fleet.start()
    print("prompt", PROMPT_VERSION, prompt_hash(), label_docs(fleet, docs, out, a.model, 64))
    if a.verify_endpoint:
        final = out.with_name(f"{a.sheet[:-4]}_cascade_{prompt_hash()}.jsonl")
        pending = split_for_verify(out, final)
        vf = VllmFleet(a.verify_model, [0], 1, 8300, "vllm", root / "logs" / "finepdfs_vllm", 8192, 0.9, endpoints=[a.verify_endpoint])
        vf.start()
        print("kiểm lại", label_docs(vf, [d for d in docs if d["id"] in pending], final, a.verify_model, 64, think=True, fallback=pending))
        out = final
    new = {r["id"]: r for r in read_labels(out)}
    n = len(rows)
    ok = sum(new[r["id"]]["label"] == r["hand_label"] for r in rows)
    kv = sum((new[r["id"]]["label"] in KEEP_LABELS) == (r["hand_label"] in KEEP_LABELS) for r in rows)
    print(f"khớp đúng nhãn {ok / n:.3f}; giữ-vs-bỏ {kv / n:.3f}")
    for g in sorted(KEEP_LABELS):
        pred = [r for r in rows if new[r["id"]]["label"] == g]
        tp = sum(r["hand_label"] == g for r in pred)
        recall_den = sum(r["hand_label"] == g for r in rows)
        print(f"  {g}: LLM gán {len(pred)}; precision {tp / max(len(pred), 1):.3f}; recall {sum(1 for r in pred if r['hand_label'] == g) / max(recall_den, 1):.3f} (nhãn tay {recall_den})")
    print("  nhóm giữ gộp: precision", sum(r["hand_label"] in KEEP_LABELS for r in rows if new[r["id"]]["label"] in KEEP_LABELS) / max(sum(new[r["id"]]["label"] in KEEP_LABELS for r in rows), 1))
    conf = collections.Counter((r["hand_label"], new[r["id"]]["label"]) for r in rows if r["hand_label"] != new[r["id"]]["label"])
    print("  nhầm (tay -> LLM):", conf.most_common(12))
    if a.show_errors:
        for r in rows:
            nl = new[r["id"]]["label"]
            if (nl in KEEP_LABELS) != (r["hand_label"] in KEEP_LABELS):
                print(f"  [{r['hand_label']} -> {nl}] {r['url'][:80]} | {new[r['id']]['reason'][:100]}")


if __name__ == "__main__":
    main()
