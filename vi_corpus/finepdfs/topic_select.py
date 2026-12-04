"""
Đo tỷ lệ nền / cổng go-no-go, phiếu gán nhãn tay, vùng xám cho LLM tầng 2 và bước chọn cuối của bộ lọc chủ đề (F2, docs/design/FinePDFs.md mục 5.5-5.9).

Quyết định giữ một văn bản `finepdfs_vi` (không có trong Edu):
- tầng 2 (LLM) đã có nhãn: giữ nếu nhãn thuộc KEEP_LABELS (tier "llm");
- ngược lại giữ nếu điểm đã hiệu chỉnh của một nhóm >= ngưỡng cao `hi` của nhóm đó (tier "clf");
- vùng xám (>= ngưỡng thấp `lo` của một nhóm nhưng chưa tới `hi`) được gửi LLM tầng 2; còn lại bỏ.
Edu không bị loại (NS-27): chỉ gắn nhãn `topic` = nhãn có xác suất thô lớn nhất.
"""

import csv
import json
import logging
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.finepdfs.catalog import load_catalog, load_catalog_rows
from vi_corpus.finepdfs.layout import EDU_KEY, FILTER_DIR, FULL_KEY, SELECTED_REL, TOPICS_REL, parquet_files
from vi_corpus.finepdfs.topic_labels import KEEP_LABELS, LABELS, prompt_hash
from vi_corpus.finepdfs.topic_model import GROUPS, SCORES_REL

logger = logging.getLogger("vi_corpus")

LABELS_DIR = f"{FILTER_DIR}/labels"
GATE_TOKENS = 0.3e9  # NS-29 / mục 5.7: phần thêm < ngưỡng này thì hỏi chủ dự án (token tokenizer HF, ước thô)
GRAY_FRACTION = 0.05  # vùng xám ~5% bộ (mục 5.5)
PARTIAL_CATALOG_FRACTION = 0.99  # catalog có ít hơn tỉ lệ này số dòng của finepdfs_vi thì không phán cổng go/no-go
LO_FLOOR = 0.02  # văn bản có điểm dưới mức này không bao giờ vào vùng xám


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Khoảng tin cậy Wilson 95% của tỉ lệ k/n."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def measure(data_root: Path, eval_labels: list[dict]) -> dict:
    """
    Tỷ lệ nền theo nhãn LLM trên mẫu `eval` và ước lượng phần token thêm (cổng go/no-go, mục 5.7); ghi `measure.json`.

    Phần thêm = token (HF) của văn bản thuộc nhóm giữ mà chưa nằm trong Edu, nhân hệ số quy mô (số văn bản bộ đầy đủ / cỡ mẫu). Là ước thô: nhóm nghiên cứu
    chỉ vài chục mẫu nên khoảng tin cậy rộng (có trong kết quả).
    """
    cat = load_catalog(data_root, columns=["id", "source", "token_count"]).to_pandas()
    full = cat[cat.source == FULL_KEY].drop_duplicates("id")
    edu_ids = set(cat[cat.source == EDU_KEY].id)
    lab = pd.DataFrame(eval_labels)[["id", "label", "parse_error"]].merge(full[["id", "token_count"]], on="id", how="left")
    n = len(lab)
    scale = len(full) / max(n, 1)
    res: dict = {"n_eval": n, "full_docs": len(full), "edu_docs": len(edu_ids), "parse_error": int(lab.parse_error.sum()), "prompt_hash": prompt_hash(), "labels": {}}
    for name in LABELS:
        sel = lab[lab.label == name]
        lo, hi = wilson(len(sel), n)
        res["labels"][name] = {"n": len(sel), "share": len(sel) / max(n, 1), "ci95": [lo, hi],
                               "tokens_hf_est": float(sel.token_count.fillna(0).sum() * scale)}
    added = lab[lab.label.isin(KEEP_LABELS) & ~lab.id.isin(edu_ids)]
    res["added_docs_est"] = len(added) * scale
    res["added_tokens_hf_est"] = float(added.token_count.fillna(0).sum() * scale)
    for g in GROUPS:
        sub_g = added[added.label == g]
        k = len(sub_g)
        lo, hi = wilson(k, n)
        mean_tok = float(sub_g.token_count.fillna(0).mean()) if k else 0.0
        res["labels"][g]["added_n"] = k
        res["labels"][g]["added_tokens_hf_ci95"] = [lo * len(full) * mean_tok, hi * len(full) * mean_tok]  # khoảng tin cậy của TỶ LỆ nhân số văn bản và token trung bình của nhóm
    expected = sum(pq.ParquetFile(f).metadata.num_rows for f in parquet_files(SOURCES[FULL_KEY], data_root))
    res["expected_full_rows"] = expected
    partial = expected > 0 and len(full) < PARTIAL_CATALOG_FRACTION * expected  # catalog chưa quét đủ (vd chạy thử --limit-units): ước lượng quy mô vô nghĩa
    res["gate"] = {"threshold_tokens": GATE_TOKENS, "go": None if partial else res["added_tokens_hf_est"] >= GATE_TOKENS,
                   **({"reason": f"catalog chỉ có {len(full):,}/{expected:,} văn bản của finepdfs_vi: quét đủ (`--step catalog`) rồi chạy lại measure"} if partial else {})}
    out = data_root / FILTER_DIR / "measure.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


def handsheet(data_root: Path, eval_labels: list[dict], n: int = 200, seed: int = 7) -> Path:
    """
    Xuất phiếu `hand_labels.csv` (n trích đoạn phân tầng theo nhãn LLM, cột `hand_label` để trống) cho người đọc điền nhãn tay; không ghi đè phiếu đã có.
    """
    path = data_root / FILTER_DIR / "hand_labels.csv"
    if path.is_file():
        logger.warning("Đã có %s: giữ nguyên (xoá file để xuất lại)", path)
        return path
    rng = np.random.default_rng(seed)
    by_label: dict[str, list[dict]] = {}
    for r in eval_labels:
        by_label.setdefault(r["label"], []).append(r)
    chosen: list[dict] = []
    per = max(1, n // len(LABELS))
    for lab in LABELS:
        rows = by_label.get(lab, [])
        chosen += [rows[i] for i in rng.choice(len(rows), size=min(per, len(rows)), replace=False)] if rows else []
    table = load_catalog_rows(data_root, {r["id"] for r in chosen}, ["host", "url", "token_count", "head"]).to_pylist()
    info = {t["id"]: t for t in table}
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "llm_label", "llm_confidence", "host", "url", "token_count", "head_excerpt", "hand_label", "note"])
        for r in sorted(chosen, key=lambda r: r["id"]):
            t = info.get(r["id"], {})
            w.writerow([r["id"], r["label"], r["confidence"], t.get("host"), t.get("url"), t.get("token_count"), (t.get("head") or "")[:1500], "", ""])
    return path


def hand_agreement(data_root: Path) -> dict | None:
    """Độ khớp giữa nhãn LLM và nhãn tay (cột `hand_label` đã điền) trên phiếu; None nếu chưa có dòng nào được điền."""
    path = data_root / FILTER_DIR / "hand_labels.csv"
    if not path.is_file():
        return None
    rows = [r for r in csv.DictReader(open(path, encoding="utf-8")) if (r.get("hand_label") or "").strip()]
    if not rows:
        return None
    ok = sum(r["hand_label"].strip() == r["llm_label"] for r in rows)
    keep_ok = sum((r["hand_label"].strip() in KEEP_LABELS) == (r["llm_label"] in KEEP_LABELS) for r in rows)
    return {"n": len(rows), "exact_agreement": ok / len(rows), "keep_vs_drop_agreement": keep_ok / len(rows)}


def load_scores(data_root: Path) -> pd.DataFrame:
    """Đọc scores.parquet (chạy `--step score` trước)."""
    path = data_root / SCORES_REL
    if not path.is_file():
        raise FileNotFoundError(f"Chưa có {path}: chạy `filter.py --step score`")
    return pq.read_table(path).to_pandas()


def set_low_thresholds(scores: pd.DataFrame, hi: dict[str, float], gray_fraction: float = GRAY_FRACTION) -> dict[str, float]:
    """
    Ngưỡng thấp `lo` của từng nhóm giữ trên các văn bản `finepdfs_vi` chưa nằm trong Edu: chọn sao cho vùng xám (lo <= điểm < hi) của nhóm chiếm
    `gray_fraction / số nhóm` số văn bản đó, và không thấp hơn LO_FLOOR.
    """
    edu = set(scores[scores.source == EDU_KEY].id)
    pool = scores[(scores.source == FULL_KEY) & ~scores.id.isin(edu)]
    lo: dict[str, float] = {}
    for g in GROUPS:
        s = np.sort(pool[f"s_{g}"].to_numpy())
        below = s[s < hi[g]]
        want = int(gray_fraction / len(GROUPS) * len(pool))
        lo[g] = float(max(below[-want] if 0 < want <= len(below) else (below[0] if len(below) else hi[g]), LO_FLOOR))
        lo[g] = min(lo[g], hi[g])
    return lo


def gray_ids(scores: pd.DataFrame, hi: dict[str, float], lo: dict[str, float]) -> list[str]:
    """Id vùng xám của `finepdfs_vi` (chưa trong Edu): có điểm nhóm nào trong [lo, hi) và không nhóm nào đã tới hi."""
    edu = set(scores[scores.source == EDU_KEY].id)
    pool = scores[(scores.source == FULL_KEY) & ~scores.id.isin(edu)]
    sure = np.any([pool[f"s_{g}"] >= hi[g] for g in GROUPS], axis=0)
    gray = np.any([(pool[f"s_{g}"] >= lo[g]) & (pool[f"s_{g}"] < hi[g]) for g in GROUPS], axis=0)
    return pool.id[gray & ~sure].drop_duplicates().tolist()


def select(data_root: Path, hi: dict[str, float], tier2: list[dict]) -> dict:
    """
    Quyết định cuối và ghi `selected_ids.parquet` (id, label, tier, prob, source), `topics.parquet` (Edu + phần được chọn) và `report.json`.

    Args:
        hi:    Ngưỡng cao từng nhóm (từ mô hình).
        tier2: Nhãn LLM tầng 2 của vùng xám (dòng JSONL của topic_llm).
    """
    scores = load_scores(data_root)
    cat = load_catalog(data_root, columns=["id", "source", "token_count"]).to_pandas().drop_duplicates(["source", "id"])
    edu = set(scores[scores.source == EDU_KEY].id)
    llm = {r["id"]: r for r in tier2 if not r.get("parse_error")}
    pool = scores[(scores.source == FULL_KEY) & ~scores.id.isin(edu)].drop_duplicates("id")
    sc = np.stack([pool[f"s_{g}"].to_numpy() for g in GROUPS], axis=1)
    margin = sc - np.array([hi[g] for g in GROUPS])
    best = margin.argmax(1)
    keep_clf = (margin.max(1) >= 0) & ~pool.id.isin(llm).to_numpy()
    sel_clf = pd.DataFrame({"id": pool.id.to_numpy()[keep_clf], "label": np.array(GROUPS)[best[keep_clf]], "tier": "clf",
                            "prob": np.take_along_axis(sc[keep_clf], best[keep_clf][:, None], 1)[:, 0]})
    pool_ids = set(pool.id)
    sel_llm = pd.DataFrame([(i, r["label"], "llm", float(r["confidence"])) for i, r in llm.items() if r["label"] in KEEP_LABELS and i in pool_ids],
                           columns=["id", "label", "tier", "prob"])
    sel = pd.concat([sel_clf, sel_llm], ignore_index=True).assign(source="full")
    _write(data_root / SELECTED_REL, pa.Table.from_pandas(sel, preserve_index=False))

    praw = scores[scores.source == EDU_KEY].drop_duplicates("id")
    arr = praw[[f"p_{x}" for x in LABELS]].to_numpy()
    edu_topics = pd.DataFrame({"id": praw.id.to_numpy(), "topic": np.array(LABELS)[arr.argmax(1)], "topic_prob": arr.max(1), "tier": "clf", "source": "edu"})
    topics = pd.concat([edu_topics, sel.rename(columns={"label": "topic", "prob": "topic_prob"})[["id", "topic", "topic_prob", "tier", "source"]]])
    _write(data_root / TOPICS_REL, pa.Table.from_pandas(topics, preserve_index=False))

    tok = cat[cat.source == FULL_KEY].set_index("id").token_count
    sel_tokens = tok.reindex(sel.id).fillna(0)
    report = {"selected_docs": len(sel), "selected_tokens_hf": int(sel_tokens.sum()), "by_label": sel.label.value_counts().to_dict(),
              "by_tier": sel.tier.value_counts().to_dict(), "tier2_labeled": len(llm), "tier2_kept": int((sel.tier == "llm").sum()),
              "edu_topics": edu_topics.topic.value_counts().to_dict(), "hi": hi, "prompt_hash": prompt_hash(),
              "hand_agreement": hand_agreement(data_root)}
    (data_root / FILTER_DIR / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def _write(path: Path, table: pa.Table) -> None:
    """Ghi bảng parquet nguyên tử."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd")
    tmp.replace(path)
