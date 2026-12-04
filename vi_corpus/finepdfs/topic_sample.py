"""
Lấy mẫu cho bộ lọc chủ đề (F2 bước 1, docs/design/FinePDFs.md mục 5.4) từ catalog:

- `eval`: mẫu ngẫu nhiên không thiên lệch của `finepdfs_vi` (10-20 nghìn): đo tỷ lệ nền, precision / recall; nửa dùng huấn luyện, nửa dùng kiểm.
- `train_extra`: mẫu bơm thêm chọn theo tín hiệu rẻ (host .edu.vn / .ac., từ khoá luận văn / tóm tắt + tài liệu tham khảo ...) để đủ ví dụ dương cho nhóm
  nghiên cứu; CỘNG vào huấn luyện, KHÔNG dùng đo.
- `edu_check`: ~500 văn bản Edu để kiểm bộ phân loại không lệch trên miền Edu (mục 5.8).
Chọn theo seed cố định nên chạy lại ra cùng mẫu. Mẫu ghi ở `<FILTER_DIR>/samples/<tên>.parquet` (id, source, how).
"""

import hashlib
import logging
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.finepdfs.catalog import load_catalog
from vi_corpus.finepdfs.layout import EDU_KEY, FILTER_DIR, FULL_KEY

logger = logging.getLogger("vi_corpus")

SAMPLES_REL = f"{FILTER_DIR}/samples"
# Chia eval thành các nhóm theo băm id (ổn định giữa các lần chạy): train (huấn luyện) / calib (hiệu chỉnh + chọn ngưỡng) / test (báo cáo).
SPLIT_FRACTIONS = (("train", 0.5), ("calib", 0.25), ("test", 0.25))


def stable_split(doc_id: str, seed: int = 0) -> str:
    """Nhóm (train | calib | test) của một id theo băm sha1 (không phụ thuộc thứ tự mẫu)."""
    x = int(hashlib.sha1(f"{seed}:{doc_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    acc = 0.0
    for name, frac in SPLIT_FRACTIONS:
        acc += frac
        if x < acc:
            return name
    return SPLIT_FRACTIONS[-1][0]


def signal_score(row) -> int:
    """Điểm tín hiệu rẻ cho mẫu bơm thêm: càng cao càng giống tài liệu giáo dục / nghiên cứu (host học thuật, từ khoá, điểm giáo dục của HF)."""
    host = row.host or ""
    score = 0
    score += 2 * (host.endswith(".edu.vn") or ".ac." in host or host.endswith(".edu"))
    score += 2 * bool(row.kw_luanvan)
    score += 2 * (bool(row.kw_tomtat) and bool(row.kw_tltk))
    score += bool(row.kw_abstract) + bool(row.kw_dethi) + bool(row.kw_giaoan)
    score += (row.fw_max or 0) >= 2.5
    return int(score)


def write_sample(data_root: Path, name: str, ids: list[str], source: str, how: list[str]) -> Path:
    """Ghi một mẫu (id, source, how) ra parquet nguyên tử và trả về đường dẫn."""
    path = data_root / SAMPLES_REL / f"{name}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(pa.table({"id": ids, "source": [source] * len(ids), "how": how}), tmp)
    tmp.replace(path)
    return path


def read_sample(data_root: Path, name: str) -> list[str]:
    """Danh sách id của một mẫu đã ghi."""
    return pq.read_table(data_root / SAMPLES_REL / f"{name}.parquet", columns=["id"]).column("id").to_pylist()


def make_samples(data_root: Path, eval_n: int = 15_000, extra_n: int = 3_000, edu_n: int = 500, seed: int = 42) -> dict[str, int]:
    """
    Lấy ba mẫu từ catalog và ghi ra samples/. Trả về {tên mẫu: số id}.

    `train_extra` loại id đã nằm trong `eval` và trong Edu (Edu đã là dữ liệu giữ chắc), lấy ưu tiên điểm tín hiệu cao rồi ngẫu nhiên trong cùng điểm.
    """
    cat = load_catalog(data_root).to_pandas()
    full = cat[cat.source == FULL_KEY].drop_duplicates("id").reset_index(drop=True)
    edu = cat[cat.source == EDU_KEY].drop_duplicates("id").reset_index(drop=True)
    rng = np.random.default_rng(seed)
    ev_idx = rng.choice(len(full), size=min(eval_n, len(full)), replace=False)
    ev = full.iloc[np.sort(ev_idx)]
    write_sample(data_root, "eval", ev.id.tolist(), FULL_KEY, ["random"] * len(ev))

    edu_ids = set(edu.id)
    rest = full[~full.id.isin(set(ev.id)) & ~full.id.isin(edu_ids)].copy()
    rest["sig"] = [signal_score(r) for r in rest.itertuples()]
    cand = rest[rest.sig >= 2]
    cand = cand.assign(_r=rng.random(len(cand))).sort_values(["sig", "_r"], ascending=[False, True]).head(extra_n)
    write_sample(data_root, "train_extra", cand.id.tolist(), FULL_KEY, [f"signal{s}" for s in cand.sig])

    ed = edu.iloc[np.sort(rng.choice(len(edu), size=min(edu_n, len(edu)), replace=False))]
    write_sample(data_root, "edu_check", ed.id.tolist(), EDU_KEY, ["random"] * len(ed))
    counts = {"eval": len(ev), "train_extra": len(cand), "edu_check": len(ed), "full_total": len(full), "edu_total": len(edu)}
    logger.info("Mẫu: %s", counts)
    return counts
