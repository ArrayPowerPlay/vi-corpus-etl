"""
Kiểm `legacy_content` của dataset HF `phap_luat` trước khi quyết lấy hay bỏ (K-30).

Trả lời bốn câu hỏi bằng số liệu, không sửa raw:
    1. ID legacy có cùng hệ với ID hiện tại không? (đo: trong số ID trùng nhau, bao nhiêu có cùng số hiệu;
       thực tế phần lớn KHÔNG, nên không được ghép theo ID)
    2. Ghép theo số hiệu + ngày ban hành với văn bản hiện tại (metadata HF): bao nhiêu văn bản đã có bản hiện tại,
       bao nhiêu trùng số hiệu nhưng khác ngày, bao nhiêu hoàn toàn chưa có?
    3. Chữ legacy trùng bao nhiêu với chữ hiện tại (độ bao hàm shingle 5 từ trên mẫu ngẫu nhiên)?
    4. Phần "chỉ có ở legacy" là loại văn bản gì (năm, loại, hiệu lực, độ dài), có rỗng hoặc trùng nhau không?
Kết quả: `<out>/summary.json`, `<out>/report.txt`, `<out>/review_sample.txt` (mẫu đọc tay).
"""

from __future__ import annotations

import json
import logging
import random
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from .reader import html_to_text

logger = logging.getLogger("vbpl.legacy_check")

SHINGLE_WORDS = 5
MAX_WORDS = 20000  # chỉ so tối đa chừng này từ đầu mỗi văn bản
REAL_TEXT_MIN = 200
_WORD = re.compile(r"\w+", re.UNICODE)


def norm_words(text: str) -> list[str]:
    """Chuẩn hoá văn bản thành danh sách từ viết thường (NFC), bỏ dấu câu và ký tự bảng."""
    return _WORD.findall(unicodedata.normalize("NFC", text).lower())[:MAX_WORDS]


def shingles(words: list[str], n: int = SHINGLE_WORDS) -> set[int]:
    """Tập băm các cụm n từ liên tiếp; văn bản ngắn hơn n từ cho một cụm duy nhất."""
    if len(words) < n:
        return {hash(" ".join(words))} if words else set()
    return {hash(" ".join(words[i:i + n])) for i in range(len(words) - n + 1)}


def containment(a: set[int], b: set[int]) -> float:
    """Tỉ lệ cụm của `a` có mặt trong `b` (0 nếu `a` rỗng)."""
    return len(a & b) / len(a) if a else 0.0


def norm_number(number: str | None) -> str:
    """Số hiệu văn bản dạng khoá so sánh: chữ hoa, bỏ khoảng trắng; rỗng nếu thiếu."""
    if not number or number == "None":
        return ""
    return re.sub(r"\s+", "", unicodedata.normalize("NFC", number)).upper()


def norm_date(date: str | None) -> str:
    """Đưa ngày về dạng `yyyy-mm-dd` (nhận `dd/mm/yyyy` hoặc `yyyy-mm-dd`); rỗng nếu không hiểu."""
    if not date or date == "None":
        return ""
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", date.strip())
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", date.strip())
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""


def bucket(x: float) -> str:
    """Xếp độ bao hàm vào nhóm đọc được."""
    if x >= 0.9:
        return ">=0.9 (gần như trùng)"
    if x >= 0.5:
        return "0.5-0.9 (trùng một phần)"
    return "<0.5 (khác)"


def _current_texts(merged: Path, ids: list[str]) -> dict[str, str]:
    """Đọc `content_html` của các ID trong bảng gộp rồi đổi sang văn bản."""
    if not ids:
        return {}
    t = pq.read_table(merged, columns=["id", "content_html"], filters=[("id", "in", ids)])
    return {i: html_to_text(h or "") for i, h in zip(t.column("id").to_pylist(), t.column("content_html").to_pylist())}


def run_check(data_root: Path, out_dir: Path | None = None, sample: int = 500, seed: int = 20261125) -> dict:
    """
    Chạy toàn bộ phép kiểm K-30 và ghi báo cáo.

    Args:
        data_root: thư mục dữ liệu (có raw/phap_luat, raw/phap_luat_legacy, processed/phap_luat).
        out_dir: nơi ghi kết quả (mặc định processed/phap_luat_legacy_check).
        sample: số văn bản lấy mẫu cho mỗi nhóm khi so chữ.
        seed: hạt giống chọn mẫu.

    Returns:
        Dict số liệu (cũng được ghi vào summary.json).
    """
    out_dir = out_dir or data_root / "processed" / "phap_luat_legacy_check"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    leg_dir = data_root / "raw" / "phap_luat_legacy" / "legacy"
    merged = data_root / "processed" / "phap_luat" / "phap_luat_merged.parquet"

    logger.info("Đọc metadata legacy + hiện tại")
    lm = pq.read_table(leg_dir / "metadata.parquet").to_pylist()
    cur_meta = pq.read_table(data_root / "raw" / "phap_luat" / "data" / "metadata.parquet",
                             columns=["id", "so_ky_hieu", "ngay_ban_hanh"]).to_pylist()
    merged_ids = set(pq.read_table(merged, columns=["id"]).column("id").to_pylist())
    cur_by_key: dict[tuple[str, str], str] = {}
    cur_numbers: set[str] = set()
    cur_number_of_id: dict[str, str] = {}
    for r in cur_meta:
        n = norm_number(r["so_ky_hieu"])
        cur_number_of_id[r["id"]] = n
        if n:
            cur_numbers.add(n)
            cur_by_key.setdefault((n, norm_date(r["ngay_ban_hanh"])), r["id"])

    logger.info("Đọc content legacy (%s)", leg_dir / "content.parquet")
    lc = pq.read_table(leg_dir / "content.parquet")
    leg_text = dict(zip((str(i) for i in lc.column("id").to_pylist()), lc.column("content").to_pylist()))
    lens = {i: len(t or "") for i, t in leg_text.items()}

    # --- 1-2. phân nhóm theo ID / số hiệu + ngày ---
    groups: dict[str, list[dict]] = {"B_trung_so_hieu_ngay": [], "C_trung_so_hieu_khac_ngay": [], "D_chi_o_legacy": []}
    match_id: dict[str, str] = {}
    same_id = same_id_same_number = 0
    for r in lm:
        i = str(r["id"])
        n, d = norm_number(r["document_number"]), norm_date(r["issuance_date"])
        if i in cur_number_of_id:
            same_id += 1
            same_id_same_number += int(bool(n) and cur_number_of_id[i] == n)
        if n and (n, d) in cur_by_key:
            groups["B_trung_so_hieu_ngay"].append(r)
            match_id[i] = cur_by_key[(n, d)]
        elif n and n in cur_numbers:
            groups["C_trung_so_hieu_khac_ngay"].append(r)
        else:
            groups["D_chi_o_legacy"].append(r)
    res: dict = {"legacy_metadata_rows": len(lm), "legacy_content_rows": len(leg_text),
                 "id_trung_voi_metadata_hien_tai": same_id, "trong_do_cung_so_hieu": same_id_same_number,
                 "groups": {k: len(v) for k, v in groups.items()}}

    # --- độ dài, rỗng, trùng nội bộ ---
    res["legacy_empty_lt200"] = sum(1 for v in lens.values() if v < REAL_TEXT_MIN)
    res["groups_empty_lt200"] = {k: sum(1 for r in v if lens.get(str(r["id"]), 0) < REAL_TEXT_MIN) for k, v in groups.items()}
    res["groups_chars"] = {k: sum(lens.get(str(r["id"]), 0) for r in v) for k, v in groups.items()}
    logger.info("Đếm trùng nội bộ legacy")
    seen: dict[int, int] = Counter()
    for i, t in leg_text.items():
        if lens[i] >= REAL_TEXT_MIN:
            seen[hash(" ".join(norm_words(t)))] += 1
    res["legacy_internal_exact_dup_extra_docs"] = sum(c - 1 for c in seen.values() if c > 1)

    # --- 3. so chữ trên mẫu (nhóm B) ---
    sim: dict = {}
    for name, rows, id_of in (("B_trung_so_hieu_ngay", groups["B_trung_so_hieu_ngay"], lambda i: match_id[i]),):
        pick = [str(r["id"]) for r in rng.sample(rows, min(sample, len(rows)))]
        cur = _current_texts(merged, [id_of(i) for i in pick])
        buckets, ratios, examples = Counter(), [], []
        for i in pick:
            ct = cur.get(id_of(i), "")
            a, b = norm_words(leg_text.get(i) or ""), norm_words(ct)
            if not a or not b:
                buckets["hiện tại rỗng (không có chữ)" if a else "legacy rỗng"] += 1
                continue
            c = containment(shingles(a), shingles(b))
            buckets[bucket(c)] += 1
            ratios.append(len(a) / len(b))
            if c < 0.5 and len(examples) < 5:
                examples.append({"legacy_id": i, "current_id": id_of(i), "containment": round(c, 3)})
        ratios.sort()
        sim[name] = {"mau": len(pick), "nhom": dict(buckets),
                     "ti_le_do_dai_legacy_tren_hien_tai_trung_vi": round(ratios[len(ratios) // 2], 3) if ratios else None,
                     "vi_du_khac": examples}
    res["so_chu"] = sim

    # --- 4. phần chỉ có ở legacy ---
    only = groups["D_chi_o_legacy"]
    res["chi_o_legacy"] = {
        "theo_nam": dict(sorted(Counter((norm_date(r["issuance_date"]) or "?")[:4] for r in only).items())),
        "theo_loai": dict(Counter(r["legal_type"] for r in only).most_common(12)),
        "theo_hieu_luc": dict(Counter(r["effect_status"] for r in only).most_common(8)),
        "theo_co_quan_top": dict(Counter(r["issuing_authority"] for r in only).most_common(8)),
    }
    lines = ["# K-30: mẫu ngẫu nhiên văn bản CHỈ có ở legacy (nhóm D), đọc tay xem là văn bản cũ hay rác\n"]
    for r in rng.sample(only, min(30, len(only))):
        i = str(r["id"])
        lines.append(f"## id={i} | {r['document_number']} | {r['legal_type']} | ban hành {r['issuance_date']} | hiệu lực: {r['effect_status']} | {lens.get(i, 0)} ký tự")
        lines.append(f"tiêu đề: {r['title']}")
        lines.append((leg_text.get(i) or "")[:400].replace("\n", " ⏎ ") + "\n")
    (out_dir / "review_sample.txt").write_text("\n".join(lines), encoding="utf-8")
    (out_dir / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Xong: %s", out_dir)
    return res


def probe_dedup(data_root: Path, sample: int = 1000, seed: int = 20261125, threshold: float = 0.8) -> dict:
    """
    Thử dedup mờ của pipeline trên `sample` cặp (legacy, hiện tại) cùng số hiệu + ngày (NS-38).

    Với mỗi cặp: Jaccard ước lượng từ MinHash (cùng hàm `vi_corpus.pipeline.dedup.minhash`), cặp có được LSH nối vào
    một họ ở ngưỡng `threshold` không, và độ bao hàm shingle hai chiều (phần L1 sẽ bắt). Chữ hiện tại lấy từ
    `html_to_paragraphs`, chữ legacy giữ nguyên, đúng như hai adapter ingest sẽ đưa vào pipeline.

    Returns:
        Dict số liệu, đồng thời ghi `<processed>/phap_luat_legacy_check/dedup_probe.json`.
    """
    import numpy as np

    from vi_corpus.pipeline.dedup import lsh_pairs, minhash

    from .records import MERGED_REL, html_to_paragraphs

    rng = random.Random(seed)
    leg_dir = data_root / "raw" / "phap_luat_legacy" / "legacy"
    lm = pq.read_table(leg_dir / "metadata.parquet").to_pylist()
    cur_by_key: dict[tuple[str, str], str] = {}
    for r in pq.read_table(data_root / "raw" / "phap_luat" / "data" / "metadata.parquet",
                           columns=["id", "so_ky_hieu", "ngay_ban_hanh"]).to_pylist():
        n = norm_number(r["so_ky_hieu"])
        if n:
            cur_by_key.setdefault((n, norm_date(r["ngay_ban_hanh"])), r["id"])
    pairs = []
    for r in lm:
        key = (norm_number(r["document_number"]), norm_date(r["issuance_date"]))
        if key[0] and key in cur_by_key:
            pairs.append((str(r["id"]), cur_by_key[key]))
    pairs = rng.sample(pairs, min(sample * 2, len(pairs)))  # lấy dư vì có bản hiện tại rỗng

    merged = pq.read_table(data_root / MERGED_REL, columns=["id", "source_used", "content_html"],
                           filters=[("id", "in", [c for _, c in pairs])])
    cur = {i: html_to_paragraphs(h or "") for i, u, h in zip(merged.column("id").to_pylist(),
                                                              merged.column("source_used").to_pylist(),
                                                              merged.column("content_html").to_pylist()) if u in ("site", "hf")}
    leg_ids = {a for a, _ in pairs}
    lc = pq.read_table(leg_dir / "content.parquet", filters=[("id", "in", [int(a) for a in leg_ids])])
    leg = {str(i): t or "" for i, t in zip(lc.column("id").to_pylist(), lc.column("content").to_pylist())}
    kept = [(a, c) for a, c in pairs if cur.get(c) and leg.get(a)][:sample]

    sigs, rows = [], []
    for a, c in kept:
        sa, sb = minhash(leg[a]), minhash(cur[c])
        if sa is None or sb is None:
            continue
        sigs += [sa, sb]
        wa, wb = shingles(norm_words(leg[a])), shingles(norm_words(cur[c]))
        rows.append({"legacy": a, "current": c, "jaccard": float((sa == sb).mean()),
                     "cont_legacy_in_current": containment(wa, wb), "cont_current_in_legacy": containment(wb, wa)})
    linked = set()
    if len(sigs) > 1:
        for i, j in lsh_pairs(np.stack(sigs), threshold):
            if i // 2 == j // 2:
                linked.add(int(i) // 2)
    n = len(rows)
    res = {
        "cap": n, "nguong_fuzzy": threshold,
        "noi_cung_ho_bang_fuzzy": len(linked),
        "jaccard": {">=0.8": sum(r["jaccard"] >= 0.8 for r in rows),
                    "0.5-0.8": sum(0.5 <= r["jaccard"] < 0.8 for r in rows),
                    "0.2-0.5": sum(0.2 <= r["jaccard"] < 0.5 for r in rows),
                    "<0.2": sum(r["jaccard"] < 0.2 for r in rows)},
        "bao_ham_>=0.9_mot_chieu_nao_do": sum(max(r["cont_legacy_in_current"], r["cont_current_in_legacy"]) >= 0.9 for r in rows),
        "khong_bat_duoc_bang_fuzzy_nhung_bao_ham_>=0.9": sum(
            i not in linked and max(r["cont_legacy_in_current"], r["cont_current_in_legacy"]) >= 0.9 for i, r in enumerate(rows)),
        "vi_du_khac_hanh": [r for r in rows if r["jaccard"] < 0.2][:8],
    }
    out = data_root / "processed" / "phap_luat_legacy_check"
    out.mkdir(parents=True, exist_ok=True)
    (out / "dedup_probe.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res
