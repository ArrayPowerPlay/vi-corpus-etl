"""
Xếp hạng chất lượng chữ của từng tài liệu giáo trình trong `clean.parquet` của một run (GT-12): sách nào còn chữ hỏng mà vẫn lọt qua bộ lọc.

Hai câu hỏi cần số đo trước khi quyết định bước làm sạch tiếp theo:
(2) có bật `odd_words` / lọc theo từ điển âm tiết cho giáo trình không, tức bao nhiêu token tiếng Việt đang giữ lại có tỷ lệ "âm tiết lạ" cao;
(3) bộ dò chữ hỏng (`garbled`, ngưỡng GT-07) có bỏ sót cuốn nào không, tức cuốn nào đọc bằng lớp chữ (`text`) chứ không qua OCR mà vẫn hỏng.

Cách làm, chỉ CPU, chỉ đọc:
- mỗi đoạn giữ lại được đo bằng `page_measures` (tám tín hiệu của bộ dò chữ hỏng, trong đó `unknown` = tỷ lệ từ Latinh ngoài tập âm tiết Việt);
- gộp theo tài liệu (`parent_doc_id`); đoạn tiếng Việt mới tính tỷ lệ âm tiết lạ (sách tiếng Anh vốn có 30-50% từ ngoài tập âm tiết Việt nên không đo);
- đọc checkpoint `interim/giao_trinh_text/<sha256>.json` để biết mỗi tài liệu chủ yếu đọc bằng gì (`ocr` nếu >= 50% trang là `ocr_vlm`, còn lại `text`);
- nhóm `ocr` làm mốc: chữ đã qua OCR nên phân bố tỷ lệ lạ của nó là mức "sạch" thực tế; cuốn thuộc nhóm `text` vượt hẳn mốc đó là ứng viên hỏng.
"""

import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.garbled import SIGNALS, load_unaccented, load_vocab, page_measures, signals_from_measures
from vi_corpus.giao_trinh.extract import GIAO_TRINH_THRESHOLDS
from vi_corpus.giao_trinh.inspect_sample import checkpoint_index

MIN_WORDS = 30  # đoạn có ít từ Latinh hơn thì không dùng tỷ lệ âm tiết lạ (quá ít mẫu)
THRESHOLDS = (0.15, 0.20, 0.30, 0.40, 0.50)  # ngưỡng tỷ lệ âm tiết lạ để đếm token vượt ngưỡng
OCR_SHARE = 0.5  # tài liệu thuộc nhóm "ocr" khi >= tỷ lệ này số trang là ocr_vlm
PAGES_PER_SEC = 0.9  # tốc độ OCR đo được ở GT-09 trên 4 GPU, để ước giờ chạy


def doc_group(methods: Counter) -> str:
    """Nhóm cách đọc của tài liệu theo đếm `method` các trang: "ocr", "text" hoặc "no_ckpt" khi không có checkpoint."""
    total = sum(methods.values())
    if not total:
        return "no_ckpt"
    return "ocr" if methods.get("ocr_vlm", 0) / total >= OCR_SHARE else "text"


def percentile(values: list[float], q: float) -> float:
    """Phân vị q (0..1) của danh sách số; 0.0 khi rỗng."""
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def measure_chunk(text: str, vocab, unaccented) -> dict:
    """Số đo một đoạn: tỷ lệ âm tiết lạ (None nếu không có vocab), số từ Latinh, và các tín hiệu chữ hỏng vượt ngưỡng GIAO_TRINH_THRESHOLDS."""
    m = page_measures(text, vocab, unaccented)
    unk = m["unknown"]
    return {"unk": unk[0] if unk else None, "words": unk[1] if unk else 0,
            "signals": signals_from_measures(m, GIAO_TRINH_THRESHOLDS)}


def scan_run(run_dir: Path, vocab, unaccented, limit: int | None = None) -> dict[str, dict]:
    """
    Đọc `<run>/clean.parquet` theo lô, trả về {parent_doc_id: số liệu gộp của tài liệu}.

    Số liệu: chunks, tokens, vi_tokens, vi_unk_words / vi_words (tổng từ lạ / từ Latinh của đoạn tiếng Việt), signal_chunks (Counter theo tên tín hiệu),
    chunk_unk (danh sách (tỷ lệ lạ, token) của từng đoạn tiếng Việt đủ từ), source_path.
    """
    docs: dict[str, dict] = {}
    seen = 0
    for batch in pq.ParquetFile(run_dir / "clean.parquet").iter_batches(
            batch_size=1000, columns=["parent_doc_id", "language", "token_count", "text", "source_path"]):
        cols = {k: batch[k].to_pylist() for k in batch.schema.names}
        for i, parent in enumerate(cols["parent_doc_id"]):
            d = docs.setdefault(parent, {"chunks": 0, "tokens": 0, "vi_tokens": 0, "vi_unk_words": 0.0, "vi_words": 0,
                                         "signal_chunks": Counter(), "chunk_unk": [], "source_path": cols["source_path"][i]})
            tok = cols["token_count"][i] or 0
            d["chunks"] += 1
            d["tokens"] += tok
            if cols["language"][i] != "vi":
                continue
            d["vi_tokens"] += tok
            ms = measure_chunk(cols["text"][i] or "", vocab, unaccented)
            for s in ms["signals"]:
                d["signal_chunks"][s] += 1
            if ms["unk"] is not None and ms["words"] >= MIN_WORDS:
                d["vi_unk_words"] += ms["unk"] * ms["words"]
                d["vi_words"] += ms["words"]
                d["chunk_unk"].append((ms["unk"], tok))
            seen += 1
        if limit and seen >= limit:
            break
    return docs


def attach_checkpoints(docs: dict[str, dict], data_root: Path) -> None:
    """Gắn vào mỗi tài liệu: nhóm cách đọc, số trang theo method, ngành / môn / tên tệp, đọc từ checkpoint (thiếu thì nhóm "no_ckpt")."""
    index = checkpoint_index(data_root)
    for parent, d in docs.items():
        ckpt = index.get(parent.split(":")[1])
        methods: Counter = Counter()
        d.update({"nganh": "", "mon": "", "file": d["source_path"]})
        if ckpt is not None:
            done = json.loads(ckpt.read_text(encoding="utf-8"))
            methods = Counter(p.get("method") for p in done.get("pages", []))
            d.update({"nganh": done.get("nganh") or "", "mon": done.get("mon") or "", "file": (done.get("paths") or [d["source_path"]])[0]})
        d["methods"] = methods
        d["pages"] = sum(methods.values())
        d["group"] = doc_group(methods)
        d["unk_rate"] = d["vi_unk_words"] / d["vi_words"] if d["vi_words"] else None


def summarize(docs: dict[str, dict]) -> dict:
    """
    Tóm tắt toàn run: theo nhóm cách đọc (ocr / text / no_ckpt), phân vị tỷ lệ lạ của tài liệu tiếng Việt, token tiếng Việt vượt từng ngưỡng,
    số đoạn dính từng tín hiệu chữ hỏng, và ước giờ OCR cho cuốn nhóm `text` vượt ngưỡng.
    """
    out: dict = {"groups": {}, "over_threshold": {}, "signals": {}, "ocr_cost": {}}
    by_group = defaultdict(list)
    for d in docs.values():
        by_group[d["group"]].append(d)
    for g, ds in by_group.items():
        rates = [d["unk_rate"] for d in ds if d["unk_rate"] is not None and d["vi_tokens"] >= 5000]
        chunk_unk = [c for d in ds for c in d["chunk_unk"]]
        vi_tok = sum(t for _, t in chunk_unk)
        out["groups"][g] = {"docs": len(ds), "chunks": sum(d["chunks"] for d in ds), "tokens": sum(d["tokens"] for d in ds),
                            "vi_tokens": sum(d["vi_tokens"] for d in ds), "vi_docs_measured": len(rates),
                            "unk_median": statistics.median(rates) if rates else None, "unk_p90": percentile(rates, 0.90), "unk_p95": percentile(rates, 0.95)}
        out["over_threshold"][g] = {str(t): (sum(tok for u, tok in chunk_unk if u >= t) / vi_tok if vi_tok else 0.0) for t in THRESHOLDS}
        sig = Counter()
        for d in ds:
            sig.update(d["signal_chunks"])
        out["signals"][g] = {s: sig.get(s, 0) for s in SIGNALS if sig.get(s, 0)}
    ref = out["groups"].get("ocr", {}).get("unk_p95")
    for t in sorted({0.20, 0.30, 0.40, 0.50, *( [round(ref, 2)] if ref else [] )}):
        bad = [d for d in by_group.get("text", []) if d["unk_rate"] is not None and d["vi_tokens"] >= 5000 and d["unk_rate"] >= t]
        pages = sum(d["pages"] for d in bad)
        out["ocr_cost"][str(t)] = {"docs": len(bad), "pages": pages, "vi_tokens": sum(d["vi_tokens"] for d in bad),
                                   "hours_4gpu": round(pages / PAGES_PER_SEC / 3600, 1)}
    return out


def write_csv(docs: dict[str, dict], path: Path) -> None:
    """Ghi bảng từng tài liệu (xếp theo tỷ lệ lạ giảm dần, tài liệu không đo được xuống cuối) ra CSV UTF-8."""
    rows = sorted(docs.items(), key=lambda kv: -(kv[1]["unk_rate"] if kv[1]["unk_rate"] is not None else -1))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["parent_doc_id", "unk_rate", "group", "nganh", "mon", "file", "pages", "pages_text", "pages_tcvn3", "pages_ocr_vlm",
                    "chunks", "tokens", "vi_tokens", "signal_chunks"])
        for parent, d in rows:
            m = d["methods"]
            w.writerow([parent, "" if d["unk_rate"] is None else f"{d['unk_rate']:.3f}", d["group"], d["nganh"], d["mon"], d["file"], d["pages"],
                        m.get("text", 0), m.get("tcvn3", 0), m.get("ocr_vlm", 0), d["chunks"], d["tokens"], d["vi_tokens"],
                        json.dumps(dict(d["signal_chunks"]), ensure_ascii=False)])


def render(summary: dict, docs: dict[str, dict], top: int = 25) -> str:
    """Báo cáo văn bản để đọc trên terminal: bảng nhóm, token vượt ngưỡng, tín hiệu, ước giờ OCR và `top` tài liệu tiếng Việt xấu nhất."""
    L = ["== Theo nhóm cách đọc (ocr = >= 50% trang là ocr_vlm) =="]
    for g, v in summary["groups"].items():
        med = "-" if v["unk_median"] is None else f"{v['unk_median']:.3f}"
        L.append(f"{g:8s} {v['docs']:5d} tài liệu  {v['chunks']:6d} đoạn  {v['tokens']:11,d} token (vi {v['vi_tokens']:11,d})  "
                 f"tỷ lệ lạ tài liệu vi: median {med}  p90 {v['unk_p90']:.3f}  p95 {v['unk_p95']:.3f}  (đo {v['vi_docs_measured']} tài liệu)")
    L.append("\n== Phần token tiếng Việt thuộc đoạn có tỷ lệ âm tiết lạ >= ngưỡng ==")
    L.append("nhóm      " + "  ".join(f">={t:.2f}" for t in THRESHOLDS))
    for g, v in summary["over_threshold"].items():
        L.append(f"{g:8s}  " + "  ".join(f"{v[str(t)]:6.1%}" for t in THRESHOLDS))
    L.append("\n== Đoạn đang giữ mà vẫn dính tín hiệu chữ hỏng (ngưỡng GT-07) ==")
    for g, v in summary["signals"].items():
        L.append(f"{g:8s} {v}")
    L.append("\n== Nếu OCR cả cuốn của nhóm `text` có tỷ lệ lạ >= ngưỡng (tài liệu vi >= 5.000 token) ==")
    for t, v in summary["ocr_cost"].items():
        L.append(f">= {t}: {v['docs']} cuốn, {v['pages']:,} trang, {v['vi_tokens']:,} token vi, ~{v['hours_4gpu']} giờ trên 4 GPU")
    L.append(f"\n== {top} tài liệu tiếng Việt (>= 5.000 token vi) có tỷ lệ lạ cao nhất ==")
    ranked = sorted((d for d in docs.values() if d["unk_rate"] is not None and d["vi_tokens"] >= 5000), key=lambda d: -d["unk_rate"])
    for d in ranked[:top]:
        m = d["methods"]
        L.append(f"{d['unk_rate']:.3f} [{d['group']}] vi {d['vi_tokens']:>8,d} tok  {d['pages']:>4d} trang (text {m.get('text', 0)}, tcvn3 {m.get('tcvn3', 0)}, "
                 f"ocr {m.get('ocr_vlm', 0)})  {d['nganh']} / {d['mon']} / {Path(d['file']).name}")
    return "\n".join(L)


def run(data_root: Path, run_name: str, syllables: Path | None = None, top: int = 25, limit: int | None = None) -> tuple[dict, dict]:
    """Đo cả run, ghi `docs.csv` + `summary.json` vào processed/giao_trinh_quality_rank/<run_name>/; trả về (summary, docs). Thiếu syllables.json thì ném FileNotFoundError."""
    vocab = load_vocab(syllables or data_root / "processed/ocr_bakeoff/syllables.json")
    if vocab is None:
        raise FileNotFoundError("Thiếu processed/ocr_bakeoff/syllables.json (tập âm tiết): không đo được tỷ lệ âm tiết lạ.")
    unaccented = load_unaccented(data_root / "processed/ocr_bakeoff/unaccented.json")
    docs = scan_run(data_root / "processed/pipeline_runs" / run_name, vocab, unaccented, limit)
    attach_checkpoints(docs, data_root)
    summary = summarize(docs)
    out = data_root / "processed/giao_trinh_quality_rank" / run_name
    write_csv(docs, out / "docs.csv")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary, docs
