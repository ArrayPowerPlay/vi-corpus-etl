"""
Bộ phân loại chủ đề rẻ (F2 bước 5, docs/design/FinePDFs.md mục 5.4-5.5): hồi quy logistic 5 lớp trên embedding (Qwen3-Embedding-0.6B, ~512 token đầu) +
đặc trưng rẻ từ catalog (tên miền băm, điểm giáo dục của HF, độ dài, số trang, cờ từ khoá), huấn luyện trên nhãn LLM, hiệu chỉnh xác suất bằng isotonic cho hai
nhóm giữ (`giao_duc`, `nghien_cuu`), chọn ngưỡng theo mục tiêu precision của từng nhóm (NS-29).

Chia dữ liệu theo băm id (`topic_sample.stable_split`): mẫu `eval` -> train 50% / calib 25% (hiệu chỉnh + ngưỡng) / test 25% (số đo báo cáo); mẫu `train_extra`
(bơm thêm, thiên lệch) chỉ vào train. Nhờ đó precision / recall báo cáo trên test không lẫn dữ liệu thiên lệch cũng không bị ngưỡng "học thuộc".
Mọi hàm nặng chạy theo khối để 1,36 triệu văn bản vừa RAM.
"""

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse
from sklearn.feature_extraction import FeatureHasher
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from vi_corpus.finepdfs.catalog import KEYWORDS, catalog_dir, load_catalog
from vi_corpus.finepdfs.layout import FILTER_DIR, SOURCE_KEYS
from vi_corpus.finepdfs.topic_embed import embeddings_dir, read_embeddings
from vi_corpus.finepdfs.topic_labels import KEEP_LABELS, LABELS
from vi_corpus.finepdfs.topic_sample import stable_split

logger = logging.getLogger("vi_corpus")

CLASSIFIER_DIR = f"{FILTER_DIR}/classifier"
SCORES_REL = f"{FILTER_DIR}/scores.parquet"
HASH_DIM = 4096
TARGET_PRECISION = {"giao_duc": 0.85, "nghien_cuu": 0.75}  # NS-29: mục tiêu ban đầu, chỉnh theo số đo thật
C_GRID = (0.02, 0.1, 0.5)
CHUNK = 100_000
SCORE_COLS = tuple(f"p_{x}" for x in LABELS)
GROUPS = tuple(sorted(KEEP_LABELS))  # giao_duc, nghien_cuu


def host_tokens(host: str) -> list[str]:
    """Token của một tên miền: từng nhãn con, đuôi, 'miền cấp 2' ghép và cờ cấu trúc (vd 'tld:vn', 'sld:edu.vn', 'lab:truongnguyenkhuyen')."""
    parts = [p for p in (host or "").split(".") if p]
    if not parts:
        return ["host:none"]
    toks = [f"lab:{p}" for p in parts] + [f"tld:{parts[-1]}"]
    if len(parts) >= 2:
        toks.append(f"sld:{'.'.join(parts[-2:])}")
    if len(parts) >= 3:
        toks.append(f"sld3:{'.'.join(parts[-3:])}")
    return toks


def dense_features(df: pd.DataFrame) -> np.ndarray:
    """Đặc trưng số rẻ của catalog (không gồm tên miền băm): độ dài, số trang, điểm giáo dục của HF, cờ từ khoá, cờ host học thuật."""
    host = df["host"].fillna("")
    cols = [np.log1p(df["token_count"].fillna(0)), np.log1p(df["n_pages"].fillna(0)), df["is_truncated"].astype(float),
            (df["extractor"] == "docling").astype(float), df["fw_max"].fillna(0), df["fw_mean"].fillna(0), df["nonvi_frac"].fillna(0),
            np.log1p(df["text_chars"].fillna(0)), *[df[k].astype(float) for k in KEYWORDS],
            host.str.endswith(".edu.vn").astype(float), host.str.contains(r"\.ac\.|\.edu$", regex=True).astype(float),
            host.str.endswith(".gov.vn").astype(float)]
    return np.stack([np.asarray(c, dtype=np.float32) for c in cols], axis=1)


@dataclass
class TopicModel:
    """Bộ phân loại đã huấn luyện: bộ chuẩn hoá, bộ băm tên miền, hồi quy logistic, isotonic hiệu chỉnh từng nhóm giữ và ngưỡng cao `hi`."""

    scaler: StandardScaler
    hasher: FeatureHasher
    lr: LogisticRegression
    iso: dict[str, IsotonicRegression] = field(default_factory=dict)
    hi: dict[str, float] = field(default_factory=dict)
    lo: dict[str, float] = field(default_factory=dict)

    def matrix(self, emb: np.ndarray, df: pd.DataFrame) -> sparse.csr_matrix:
        """Ma trận đặc trưng (embedding + đặc trưng số đã chuẩn hoá + tên miền băm) của một khối văn bản."""
        dense = self.scaler.transform(np.hstack([emb.astype(np.float32), dense_features(df)]))
        host = self.hasher.transform(host_tokens(h) for h in df["host"].fillna(""))
        return sparse.hstack([sparse.csr_matrix(dense), host], format="csr")

    def proba(self, emb: np.ndarray, df: pd.DataFrame) -> np.ndarray:
        """Xác suất thô (n, 5) theo thứ tự LABELS."""
        out = np.zeros((len(df), len(LABELS)), dtype=np.float32)
        out[:, [LABELS.index(c) for c in self.lr.classes_]] = self.lr.predict_proba(self.matrix(emb, df))
        return out

    def calibrated(self, p: np.ndarray) -> dict[str, np.ndarray]:
        """Điểm đã hiệu chỉnh của từng nhóm giữ từ xác suất thô (không có isotonic thì dùng xác suất thô)."""
        res = {}
        for g in GROUPS:
            raw = p[:, LABELS.index(g)]
            res[g] = self.iso[g].predict(raw).astype(np.float32) if g in self.iso else raw
        return res


def load_features(data_root: Path, keys: tuple[str, ...] = SOURCE_KEYS) -> tuple[pd.DataFrame, np.ndarray]:
    """
    Catalog (cột nhẹ) và ma trận embedding cùng thứ tự dòng.

    Raises:
        FileNotFoundError: thiếu file embedding (chạy `--step features`).
        RuntimeError: embedding lệch catalog (id khác nhau tại cùng vị trí).
    """
    cat = load_catalog(data_root, keys).to_pandas()
    ids: list[str] = []
    mats = []
    for key in keys:
        for part in sorted(catalog_dir(data_root, key).glob("*.parquet")):
            f = embeddings_dir(data_root) / key / part.name
            if not f.is_file():
                raise FileNotFoundError(f"Thiếu embedding {f}: chạy `filter.py --step features`")
            i, m = read_embeddings(f)
            ids.extend(i)
            mats.append(m)
    emb = np.concatenate(mats)
    if len(ids) != len(cat) or ids != cat["id"].tolist():
        raise RuntimeError("Embedding không khớp catalog (số dòng hoặc id khác): xoá thư mục embeddings và chạy lại `--step features`")
    return cat, emb


def pick_threshold(scores: np.ndarray, y: np.ndarray, target: float, min_keep: int = 20) -> float | None:
    """
    Ngưỡng thấp nhất sao cho precision của tập {điểm >= ngưỡng} đạt `target` (và tập có ít nhất `min_keep` văn bản); None nếu không có ngưỡng nào đạt.

    Chỉ xét ngưỡng tại ranh giới giữa hai giá trị điểm KHÁC nhau: điểm isotonic có nhiều giá trị bằng nhau, nên chọn theo vị trí thứ k sẽ kéo theo cả nhóm điểm
    bằng nhau và precision thật thấp hơn nhiều so với tính được.
    """
    order = np.argsort(-scores, kind="stable")
    s = scores[order]
    cum = np.cumsum(y[order])
    k = np.arange(1, len(s) + 1)
    boundary = np.append(s[1:] != s[:-1], True)  # vị trí cuối của mỗi nhóm điểm bằng nhau
    ok = np.where(boundary & (cum / k >= target) & (k >= min_keep))[0]
    return float(s[ok.max()]) if len(ok) else None


def precision_recall(pred: np.ndarray, truth: np.ndarray) -> dict:
    """Precision, recall và số đếm (tp, số dự đoán, số thật) của dự đoán nhị phân `pred` so với `truth`."""
    tp = int((pred & truth).sum())
    return {"precision": tp / pred.sum() if pred.sum() else None, "recall": tp / truth.sum() if truth.sum() else None,
            "tp": tp, "predicted": int(pred.sum()), "actual": int(truth.sum())}


def train(data_root: Path, labels: dict[str, str], seed: int = 0) -> tuple[TopicModel, dict]:
    """
    Huấn luyện bộ phân loại từ nhãn LLM `labels` ({id: nhãn}, mẫu eval và train_extra), hiệu chỉnh, chọn ngưỡng cao và đo trên test.

    Args:
        labels: nhãn của cả hai mẫu; id thuộc `eval` chia theo băm, id chỉ có ở `train_extra` vào train.

    Returns:
        (mô hình, báo cáo). Báo cáo có: số mẫu mỗi nhóm, C đã chọn, ngưỡng `hi`, precision / recall từng nhóm và hợp trên test, ma trận nhầm lẫn.
    """
    from vi_corpus.finepdfs.topic_sample import read_sample

    cat, emb = load_features(data_root)
    first = {i: k for k, i in reversed(list(enumerate(cat["id"].tolist())))}  # id lặp: lấy dòng đầu
    eval_ids = set(read_sample(data_root, "eval"))
    rows = [(first[i], lab, stable_split(i, seed) if i in eval_ids else "train") for i, lab in labels.items() if i in first]
    idx = np.array([r[0] for r in rows])
    y = np.array([r[1] for r in rows])
    split = np.array([r[2] for r in rows])
    logger.info("Huấn luyện: %d nhãn (%s)", len(rows), {s: int((split == s).sum()) for s in ("train", "calib", "test")})
    if len(set(y[split == "train"])) < 2:
        raise RuntimeError("Tập train chỉ có một lớp: cần chạy `--step label` cho đủ mẫu trước")

    sub = cat.iloc[idx].reset_index(drop=True)
    scaler = StandardScaler().fit(np.hstack([emb[idx][split == "train"].astype(np.float32), dense_features(sub[split == "train"])]))
    model = TopicModel(scaler, FeatureHasher(n_features=HASH_DIM, input_type="string", alternate_sign=False),
                       LogisticRegression(max_iter=500))
    x = model.matrix(emb[idx], sub)
    best = None
    for c in C_GRID:
        lr = LogisticRegression(C=c, max_iter=500).fit(x[split == "train"], y[split == "train"])
        pc = lr.predict_proba(x[split == "calib"])
        yc = y[split == "calib"]
        ll = -np.mean([math.log(max(pc[i, list(lr.classes_).index(t)], 1e-9)) if t in lr.classes_ else math.log(1e-9) for i, t in enumerate(yc)])
        logger.info("C=%.2f: log-loss calib %.4f", c, ll)
        if best is None or ll < best[0]:
            best = (ll, c, lr)
    model.lr = best[2]
    report: dict = {"n_labels": len(rows), "splits": {s: int((split == s).sum()) for s in ("train", "calib", "test")}, "C": best[1],
                    "calib_logloss": best[0], "label_counts": {lab: int((y == lab).sum()) for lab in LABELS}, "groups": {}}

    pcal = model.lr.predict_proba(x[split == "calib"])
    full_cal = np.zeros((len(pcal), len(LABELS)), dtype=np.float32)
    full_cal[:, [LABELS.index(c) for c in model.lr.classes_]] = pcal
    ycal = y[split == "calib"]
    for g in GROUPS:
        raw = full_cal[:, LABELS.index(g)]
        if (ycal == g).sum() >= 5:
            model.iso[g] = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(raw, (ycal == g).astype(float))
        s = model.iso[g].predict(raw) if g in model.iso else raw
        thr = pick_threshold(s, (ycal == g).astype(int), TARGET_PRECISION[g])
        model.hi[g] = thr if thr is not None else 1.01
        if thr is None:
            logger.warning("Nhóm %s: không có ngưỡng đạt precision %.2f trên tập hiệu chỉnh: mọi văn bản vào vùng xám / bỏ", g, TARGET_PRECISION[g])

    pt = np.zeros((int((split == "test").sum()), len(LABELS)), dtype=np.float32)
    pt[:, [LABELS.index(c) for c in model.lr.classes_]] = model.lr.predict_proba(x[split == "test"])
    yt = y[split == "test"]
    sc = model.calibrated(pt)
    for g in GROUPS:
        report["groups"][g] = {"hi": model.hi[g], "target_precision": TARGET_PRECISION[g], **precision_recall(sc[g] >= model.hi[g], yt == g)}
    keep_pred = np.any([sc[g] >= model.hi[g] for g in GROUPS], axis=0)
    report["keep_union_test"] = precision_recall(keep_pred, np.isin(yt, list(KEEP_LABELS)))
    pred_arg = np.array(LABELS)[pt.argmax(1)]
    report["confusion_test"] = {a: {b: int(((yt == a) & (pred_arg == b)).sum()) for b in LABELS} for a in LABELS}
    return model, report


def score_all(data_root: Path, model: TopicModel, out_path: Path | None = None) -> int:
    """
    Chấm cả catalog (cả hai bộ) theo khối CHUNK dòng, ghi scores.parquet (id, source, p_* thô, s_giao_duc, s_nghien_cuu đã hiệu chỉnh). Trả về số dòng.
    """
    cat, emb = load_features(data_root)
    out_path = out_path or data_root / SCORES_REL
    writer = None
    tmp = out_path.with_name(out_path.name + ".tmp")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for a in range(0, len(cat), CHUNK):
        part = cat.iloc[a:a + CHUNK]
        p = model.proba(emb[a:a + CHUNK], part)
        sc = model.calibrated(p)
        table = pa.table({"id": part["id"].tolist(), "source": part["source"].tolist(),
                          **{c: p[:, k] for k, c in enumerate(SCORE_COLS)}, **{f"s_{g}": sc[g] for g in GROUPS}})
        writer = writer or pq.ParquetWriter(tmp, table.schema, compression="zstd")
        writer.write_table(table)
        logger.info("[score] %d/%d", min(a + CHUNK, len(cat)), len(cat))
    if writer:
        writer.close()
        tmp.replace(out_path)
    return len(cat)


def agreement(model: TopicModel, cat: pd.DataFrame, emb: np.ndarray, labels: dict[str, str]) -> dict:
    """
    Độ khớp của bộ phân loại với nhãn LLM trên các id `labels` (kiểm Edu, mục 5.8: bộ phân loại huấn luyện trên bộ đầy đủ không được lệch trên miền Edu).

    Returns:
        {"n", "exact" (nhãn trùng), "keep_vs_drop" (cùng phía giữ / bỏ), "classifier_counts", "llm_counts"}.
    """
    first = {i: k for k, i in reversed(list(enumerate(cat["id"].tolist())))}
    ids = [i for i in labels if i in first]
    if not ids:
        return {"n": 0}
    idx = np.array([first[i] for i in ids])
    pred = np.array(LABELS)[model.proba(emb[idx], cat.iloc[idx].reset_index(drop=True)).argmax(1)]
    truth = np.array([labels[i] for i in ids])
    keep = list(KEEP_LABELS)
    return {"n": len(ids), "exact": float((pred == truth).mean()), "keep_vs_drop": float((np.isin(pred, keep) == np.isin(truth, keep)).mean()),
            "classifier_counts": {k: int((pred == k).sum()) for k in LABELS}, "llm_counts": {k: int((truth == k).sum()) for k in LABELS}}
