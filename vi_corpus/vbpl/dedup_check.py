"""
Kiểm dedup của `phap_luat` / `phap_luat_legacy` (V-33, tiêu chí dừng (iv) của TASKS.md mục E6).

Hai bước, cả hai chỉ đọc raw / bảng gộp và ghi vào `<data-root>/processed/phap_luat_dedup_check/`:

1. `make_ids`: chọn ID để đưa vào MỘT lần chạy pipeline thật (`run_pipeline.py --ids-file ids.txt`):
   * nhóm A: cặp (legacy, hiện tại) cùng số hiệu + ngày ban hành (nhóm B của `legacy_check`), đã có chữ cả hai phía;
   * nhóm T: văn bản NGẮN của bảng gộp có tiêu đề thuộc các khuôn dễ gộp nhầm ("bãi bỏ", "công bố danh mục", "ban hành danh mục",
     "đính chính", "bổ nhiệm"...), mỗi văn bản một số hiệu riêng, nên mọi cặp bị gộp giữa chúng cần đọc kỹ.
2. `review`: đọc `05_dedup.parquet` của lần chạy, lấy mọi văn bản bị loại vì trùng (`exact` / `fuzzy` / `contained`), ghép với văn
   bản được giữ, gắn nhãn tự động (cùng số hiệu + ngày = gộp đúng; khác số hiệu hoặc khác ngày = cần đọc) và ghi
   `merged_pairs.csv`, `review_<n>.txt` (mẫu đọc tay) và `summary.json`.
"""

from __future__ import annotations

import csv
import json
import logging
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

from .legacy_check import containment, norm_date, norm_number, norm_words, shingles
from .records import LEGACY_DIR_REL, MERGED_REL, TEXT_SOURCES

logger = logging.getLogger("vbpl.dedup_check")

OUT_REL = "processed/phap_luat_dedup_check"
TEMPLATE_TITLES = re.compile(
    r"bãi bỏ|công bố danh mục|ban hành danh mục|đính chính|bổ nhiệm|miễn nhiệm|phê duyệt|điều chỉnh|gia hạn|"
    r"công nhận|công bố|thành lập|giao chỉ tiêu|khen thưởng|cho phép", re.IGNORECASE)
SHORT_MAX_CHARS = 3000  # "văn bản ngắn": dưới ~600 token


def make_ids(data_root: Path, pairs: int = 500, templates: int = 400, seed: int = 20261128) -> dict:
    """
    Chọn ID cho lần chạy kiểm dedup và ghi `ids.txt` (mỗi dòng `<nguồn>:<id>`) cùng `groups.json` (nhóm của từng ID).

    Args:
        data_root: thư mục dữ liệu.
        pairs: số cặp (legacy, hiện tại) cùng số hiệu + ngày.
        templates: số văn bản ngắn khuôn mẫu của bảng gộp (nhóm T).
        seed: hạt giống.

    Returns:
        Số liệu chọn mẫu (cũng ghi vào `groups.json`).
    """
    rng = random.Random(seed)
    out = data_root / OUT_REL
    out.mkdir(parents=True, exist_ok=True)
    leg_dir = data_root / LEGACY_DIR_REL
    cur_meta = pq.read_table(data_root / "raw" / "phap_luat" / "data" / "metadata.parquet",
                             columns=["id", "title", "so_ky_hieu", "ngay_ban_hanh"]).to_pylist()
    cur_by_key = {}
    for r in cur_meta:
        n = norm_number(r["so_ky_hieu"])
        if n:
            cur_by_key.setdefault((n, norm_date(r["ngay_ban_hanh"])), r["id"])
    merged = pq.read_table(data_root / MERGED_REL, columns=["id", "source_used", "site_chars", "hf_chars"])
    chars = {i: max(a or 0, b or 0) for i, a, b in zip(merged.column("id").to_pylist(), merged.column("site_chars").to_pylist(),
                                                       merged.column("hf_chars").to_pylist())}
    has_text = {i for i, u in zip(merged.column("id").to_pylist(), merged.column("source_used").to_pylist()) if u in TEXT_SOURCES}

    cand = []
    for r in pq.read_table(leg_dir / "metadata.parquet").to_pylist():
        key = (norm_number(r["document_number"]), norm_date(r["issuance_date"]))
        cur = cur_by_key.get(key) if key[0] else None
        if cur and cur in has_text:
            cand.append((str(r["id"]), cur))
    pick = rng.sample(cand, min(pairs, len(cand)))
    pair_ids = {"phap_luat_legacy": [a for a, _ in pick], "phap_luat": [b for _, b in pick]}

    tpl = [r["id"] for r in cur_meta if r["id"] in has_text and 0 < chars.get(r["id"], 0) <= SHORT_MAX_CHARS
           and TEMPLATE_TITLES.search(r["title"] or "") and not str(r["id"]).startswith("vbpqta_")]
    tpl_pick = rng.sample(tpl, min(templates, len(tpl)))
    lines = [f"phap_luat_legacy:{i}" for i in pair_ids["phap_luat_legacy"]]
    lines += [f"phap_luat:{i}" for i in dict.fromkeys(pair_ids["phap_luat"] + tpl_pick)]
    (out / "ids.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    info = {"cap_A": len(pick), "template_pool": len(tpl), "template_T": len(tpl_pick),
            "pairs": [{"legacy": a, "current": b} for a, b in pick], "template_ids": tpl_pick}
    (out / "groups.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    logger.info("ids.txt: %d cặp A + %d văn bản T (pool %d)", len(pick), len(tpl_pick), len(tpl))
    return {k: info[k] for k in ("cap_A", "template_pool", "template_T")}


def _key(meta: dict) -> tuple[str, str]:
    """(số hiệu chuẩn hoá, ngày ISO) của một bản ghi, từ meta của adapter hiện tại hoặc legacy."""
    return (norm_number(meta.get("so_hieu") or meta.get("document_number")),
            norm_date(meta.get("ngay_ban_hanh") or meta.get("issuance_date")))


def _title(meta: dict, text: str) -> str:
    """Tiêu đề để đọc: `title` của legacy; bản hiện tại không có nên lấy 160 ký tự đầu của chữ."""
    return meta.get("title") or text[:160].replace("\n", " ⏎ ")


def review(data_root: Path, run_name: str, sample: int = 100, seed: int = 7) -> dict:
    """
    Tổng hợp văn bản bị gộp trong lần chạy `run_name` và ghi mẫu đọc tay.

    Args:
        data_root: thư mục dữ liệu.
        run_name: tên lần chạy pipeline (đã chạy tới hết dedup, bằng `--ids-file` của `make_ids`).
        sample: số cặp bị gộp lấy ra đọc tay cho mỗi nhóm (cùng số hiệu + ngày / khác).
        seed: hạt giống.

    Returns:
        Số liệu (cũng ghi vào `summary.json`).
    """
    out = data_root / OUT_REL
    run = data_root / "processed" / "pipeline_runs" / run_name / "05_dedup.parquet"
    t = pq.read_table(run, columns=["doc_id", "parent_doc_id", "source_key", "text", "meta", "status", "dup_kind", "dup_of",
                                    "quality_band", "token_count"]).to_pylist()
    docs: dict[str, dict] = {}
    for r in t:
        d = docs.setdefault(r["parent_doc_id"] or r["doc_id"], {"source": r["source_key"], "meta": json.loads(r["meta"] or "{}"),
                                                                 "chunks": [], "status": Counter(), "kind": Counter(), "of": Counter()})
        d["chunks"].append(r["text"] or "")
        d["status"][r["status"]] += 1
        if r["dup_kind"]:
            d["kind"][r["dup_kind"]] += 1
            d["of"][r["dup_of"]] += 1
    for d in docs.values():
        d["text"] = "\n\n".join(d["chunks"])
    # dup_of của đoạn là doc_id đoạn (chunk_exact) hoặc doc_id văn bản; quy về văn bản
    chunk_parent = {r["doc_id"]: (r["parent_doc_id"] or r["doc_id"]) for r in t}
    groups = json.loads((out / "groups.json").read_text(encoding="utf-8"))
    pair_of = {p["legacy"]: p["current"] for p in groups["pairs"]}
    tpl = set(groups["template_ids"])

    rows = []
    for did, d in docs.items():
        total = sum(d["status"].values())
        dup = d["status"].get("rejected:duplicate", 0)
        if not dup:
            continue
        kind, _ = d["kind"].most_common(1)[0]
        target = chunk_parent.get(d["of"].most_common(1)[0][0], d["of"].most_common(1)[0][0])
        o = docs.get(target)
        if o is None or target == did:
            continue
        ka, kb = _key(d["meta"]), _key(o["meta"])
        same = bool(ka[0]) and ka == kb
        va, vb = shingles(norm_words(d["text"])), shingles(norm_words(o["text"]))
        vid, oid = d["meta"].get("vbpl_id") or d["meta"].get("legacy_id"), o["meta"].get("vbpl_id") or o["meta"].get("legacy_id")
        if d["source"] == "phap_luat_legacy" and pair_of.get(vid) == oid:
            grp = "A"
        elif vid in tpl or oid in tpl:
            grp = "T"
        else:
            grp = "other"
        rows.append({"group": grp, "kind": kind, "frac_dup_chunks": round(dup / total, 2), "dropped": did, "dropped_src": d["source"],
                     "dropped_id": vid, "kept": target, "kept_src": o["source"], "kept_id": oid, "same_key": int(same),
                     "so_hieu_dropped": ka[0], "ngay_dropped": ka[1], "so_hieu_kept": kb[0], "ngay_kept": kb[1],
                     "chars_dropped": len(d["text"]), "chars_kept": len(o["text"]),
                     "cont_dropped_in_kept": round(containment(va, vb), 3), "cont_kept_in_dropped": round(containment(vb, va), 3)})
    with (out / "merged_pairs.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["group"])
        w.writeheader()
        w.writerows(rows)

    def tally(rs: list[dict]) -> dict:
        """Đếm một nhóm cặp theo loại gộp và cờ cùng số hiệu + ngày."""
        return {"n": len(rs), "theo_loai": dict(Counter(r["kind"] for r in rs)), "cung_so_hieu_ngay": sum(r["same_key"] for r in rs),
                "khac_so_hieu_ngay": sum(not r["same_key"] for r in rs)}

    res = {"run": run_name, "docs": len(docs), "docs_co_doan_bi_loai_trung": len(rows),
           "A": tally([r for r in rows if r["group"] == "A"]), "T": tally([r for r in rows if r["group"] == "T"]),
           "other": tally([r for r in rows if r["group"] == "other"]),
           "A_so_cap_trong_mau": len(groups["pairs"]), "T_so_van_ban": len(groups["template_ids"])}
    rng = random.Random(seed)
    lines = []
    for title, rs in (("A_cung_so_hieu_ngay", [r for r in rows if r["group"] == "A"]),
                      ("khac_so_hieu_hoac_ngay", [r for r in rows if not r["same_key"]])):
        lines.append(f"\n######## {title}: {len(rs)} cặp bị gộp, đọc {min(sample, len(rs))}\n")
        for r in rng.sample(rs, min(sample, len(rs))):
            a, b = docs[r["dropped"]], docs[r["kept"]]
            lines.append(f"=== [{r['group']}/{r['kind']}] loại {r['dropped_src']}:{r['dropped_id']} ({r['chars_dropped']} ký tự, {r['so_hieu_dropped']} {r['ngay_dropped']}) "
                         f"<- giữ {r['kept_src']}:{r['kept_id']} ({r['chars_kept']} ký tự, {r['so_hieu_kept']} {r['ngay_kept']}) | bao hàm loại∈giữ {r['cont_dropped_in_kept']} giữ∈loại {r['cont_kept_in_dropped']}")
            lines.append("LOẠI : " + _title(a["meta"], a["text"]) + " || " + a["text"][:260].replace("\n", " ⏎ "))
            lines.append("GIỮ  : " + _title(b["meta"], b["text"]) + " || " + b["text"][:260].replace("\n", " ⏎ ") + "\n")
    (out / f"review_{run_name}.txt").write_text("\n".join(lines), encoding="utf-8")
    (out / f"summary_{run_name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("review: %s", res)
    return res
