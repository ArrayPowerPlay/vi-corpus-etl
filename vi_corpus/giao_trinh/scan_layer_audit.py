"""
Đối chiếu lớp chữ của các nhóm PDF "scan có lớp chữ" với OCR (GT-13): chọn mẫu trang phân tầng theo phần mềm tạo PDF, rồi chấm độ trùng từ giữa lớp chữ và OCR.

Bước 1 (`make_sample`): đọc `processed/giao_trinh_scan_layer/docs.csv` (scan_layer.py) và checkpoint `interim/giao_trinh_text/`, chọn trang `text` có >= MIN_CHARS ký tự của
tài liệu tiếng Việt theo tầng (STRATA), tối đa PER_DOC trang mỗi tài liệu, ghi JSONL cho scripts/giao_trinh/audit_pages.py (OCR bằng chuỗi VLM trên GPU).
Bước 2 (`score`): đọc `pages_*.jsonl` do audit_pages.py ghi, tính `word_overlap` (Dice theo túi từ, vjol.font_canary) giữa lớp chữ và OCR cho từng trang rồi tổng hợp theo tầng và theo tài liệu.
Độ trùng thấp = lớp chữ khác OCR nhiều (hỏng thật, hoặc OCR sai ở sơ đồ / công thức); mốc tham chiếu là tầng đối chứng (ctrl_born, tài liệu sinh từ file số).
"""

import csv
import json
import random
import re
import statistics
from collections import defaultdict
from pathlib import Path

from vi_corpus.giao_trinh.scan_layer import COVER, MIN_CHARS
from vi_corpus.vjol.font_canary import word_overlap

PER_DOC = 3  # trang tối đa lấy từ một tài liệu (để mẫu không bị một cuốn dày chi phối)
PER_STRATUM = 150
SLIDE_MAKERS = re.compile(r"powerpoint|keynote|libreoffice impress", re.I)
TEX_MAKERS = re.compile(r"pdftex|xetex|luatex|latex|miktex|beamer", re.I)
STRATA = ("abbyy", "scan_other", "quartz", "slides_ppt", "tex", "ctrl_born")  # ctrl_born = đối chứng: không có ảnh phủ kín


def stratum_of(row: dict) -> str | None:
    """Tầng của một dòng `docs.csv` (chỉ tài liệu tiếng Việt có chữ); None nếu không thuộc tầng nào (vd tiếng Anh, scan_share lưng chừng)."""
    if row["is_vi"] not in ("True", True) or int(row["text_pages"] or 0) == 0:
        return None
    share = float(row["scan_share"])
    prod = f"{row['producer']} {row['creator']}"
    if share < 0.01:
        return "ctrl_born"
    if share < COVER:
        return None
    if "abbyy" in prod.lower():
        return "abbyy"
    if SLIDE_MAKERS.search(prod):
        return "slides_ppt"
    if TEX_MAKERS.search(prod):
        return "tex"
    if "quartz" in prod.lower():
        return "quartz"
    return "scan_other"


def make_sample(data_root: Path, per_stratum: int = PER_STRATUM, seed: int = 0) -> tuple[list[dict], dict]:
    """
    Chọn mẫu trang; trả về (danh sách dòng mẫu, thống kê theo tầng {tầng: {docs, text_pages}}).

    Mỗi dòng mẫu: sha256, path (tương đối so với data-root), page (từ 0), stratum, text (lớp chữ). Tầng có ít trang hơn `per_stratum` thì lấy hết.
    """
    rng = random.Random(seed)
    by_stratum: dict[str, list[dict]] = defaultdict(list)
    with (data_root / "processed/giao_trinh_scan_layer/docs.csv").open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            s = stratum_of(row)
            if s:
                by_stratum[s].append(row)
    stats = {s: {"docs": len(r), "text_pages": sum(int(x["text_pages"]) for x in r)} for s, r in by_stratum.items()}
    sample: list[dict] = []
    for s in STRATA:
        docs = by_stratum.get(s, [])
        rng.shuffle(docs)
        picked: list[dict] = []
        rounds = 0
        while len(picked) < per_stratum and docs and rounds < PER_DOC:  # vòng 1: mỗi tài liệu một trang, vòng 2 thêm trang thứ hai ...
            rounds += 1
            for row in docs:
                if len(picked) >= per_stratum:
                    break
                ck = json.loads((data_root / "interim/giao_trinh_text" / f"{row['sha256']}.json").read_text(encoding="utf-8"))
                pages = [i for i, p in enumerate(ck["pages"]) if p.get("method") == "text" and len("".join((p.get("text") or "").split())) >= MIN_CHARS]
                have = {r["page"] for r in picked if r["sha256"] == row["sha256"]}
                pages = [i for i in pages if i not in have]
                if pages:
                    i = rng.choice(pages)
                    picked.append({"sha256": row["sha256"], "path": ck["paths"][0], "page": i, "stratum": s, "text": ck["pages"][i]["text"]})
        sample.extend(picked)
    return sample, stats


def score(out_dir: Path) -> dict:
    """
    Đọc mọi `pages_*.jsonl` trong `out_dir`, tính độ trùng từ lớp chữ / OCR từng trang.

    Trả về {"pages": [dòng kèm overlap], "strata": {tầng: số đo}, "docs": {sha256: {...}}}; trang OCR rỗng (blank / flagged) không tính.
    """
    rows = []
    for p in sorted(out_dir.glob("pages_*.jsonl")):
        with p.open(encoding="utf-8") as f:
            rows += [json.loads(line) for line in f if line.strip()]
    pages = []
    for r in rows:
        if (r.get("ocr") or "").strip() and (r.get("layer") or "").strip():
            pages.append({**{k: r[k] for k in ("sha256", "path", "page", "stratum")}, "overlap": word_overlap(r["layer"], r["ocr"]), "status": r.get("status")})
    strata = {}
    for s in STRATA:
        v = [p["overlap"] for p in pages if p["stratum"] == s]
        if v:
            q = sorted(v)
            strata[s] = {"pages": len(v), "median": statistics.median(v), "p10": q[int(0.1 * len(q))], "le_0.4": sum(x <= 0.4 for x in v) / len(v),
                         "ge_0.8": sum(x >= 0.8 for x in v) / len(v)}
    docs: dict[str, dict] = {}
    for p in pages:
        d = docs.setdefault(p["sha256"], {"stratum": p["stratum"], "path": p["path"], "overlaps": []})
        d["overlaps"].append(p["overlap"])
    for d in docs.values():
        d["median"] = statistics.median(d["overlaps"])
    return {"pages": pages, "strata": strata, "docs": docs}


def render(result: dict, stats: dict | None = None, pages_per_sec: float = 0.9) -> str:
    """Báo cáo: bảng theo tầng (kèm ước giờ OCR cả tầng nếu có `stats` từ make_sample) và các tài liệu có độ trùng trung vị thấp nhất mỗi tầng."""
    L = ["== Độ trùng từ lớp chữ / OCR theo tầng (thấp = lớp chữ khác OCR nhiều) =="]
    L.append(f"{'tầng':11s} {'trang':>6s} {'median':>7s} {'p10':>6s} {'<=0.4':>6s} {'>=0.8':>6s}   {'cả tầng: cuốn':>13s} {'trang chữ':>10s} {'giờ OCR 4 GPU':>14s}")
    for s, v in result["strata"].items():
        st = (stats or {}).get(s, {})
        hrs = f"{st['text_pages'] / pages_per_sec / 3600:.1f}" if st else "-"
        L.append(f"{s:11s} {v['pages']:6d} {v['median']:7.3f} {v['p10']:6.3f} {v['le_0.4']:6.0%} {v['ge_0.8']:6.0%}   {st.get('docs', '-'):>13} {st.get('text_pages', '-'):>10} {hrs:>14}")
    for s in result["strata"]:
        ds = sorted((d for d in result["docs"].values() if d["stratum"] == s), key=lambda d: d["median"])[:8]
        L.append(f"\n-- {s}: {len(ds)} tài liệu có trung vị thấp nhất (trong mẫu) --")
        for d in ds:
            L.append(f"  {d['median']:.2f} ({len(d['overlaps'])} trang)  {Path(d['path']).name}")
    return "\n".join(L)
