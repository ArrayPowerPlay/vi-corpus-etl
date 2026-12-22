"""
Kiểm tra trang OCR của giáo trình (GB-20, chỉ CPU): chạy vi_corpus.giao_trinh.page_audit trên mọi checkpoint, ghi bảng từng trang, tóm tắt và trang HTML duyệt mẫu.

Cách dùng:
    uv run --no-sync python scripts/giao_trinh/audit_ocr_pages.py --data-root <root> [--run-name gb20_v1] [--jobs 64] [--sample-per-reason 25] [--sample-ok 150]

Đầu ra trong <root>/processed/giao_trinh_ocr_audit/<run-name>/:
    pages.csv     một dòng / trang ocr_vlm status ok: số đo, lý do, mức (hard / soft / ok)
    summary.json  số trang theo mức, lý do, tầng OCR, có / không PDF gốc; danh sách tài liệu nhiều trang hard
    review.html   mẫu duyệt: ảnh trang gốc (nếu còn PDF) cạnh chữ OCR, nút "OCR sai" / "OCR đúng" lưu trong trình duyệt, xuất CSV
    img/          ảnh trang của mẫu duyệt
Không sửa checkpoint hay bộ đệm OCR.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import subprocess
import random
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.common.garbled import load_vocab  # noqa: E402
from vi_corpus.giao_trinh.page_audit import AUDIT_VERSION, HARD, SOFT, audit_checkpoint  # noqa: E402

CKPT_REL = "interim/giao_trinh_text"
OUT_REL = "processed/giao_trinh_ocr_audit"
SYLLABLES_REL = "processed/ocr_bakeoff/syllables.json"
FIELDS = ["sha256", "path", "page", "tier", "level", "reasons", "has_raw", "img_lines", "ink", "chars", "words", "tokens", "accent", "latex_share",
          "n_display", "n_textwrap", "textwrap_share", "spaced", "fake", "dup_short", "garbled", "guard", "doc_accent_median",
          "doc_latex_median", "doc_wpl_median"]

LINES_SUBDIR = "img_lines"  # bộ đệm số dòng ảnh theo tài liệu: <out>/img_lines/<sha256>.jsonl (một dòng / trang đã đo)


def lines_worker(pdf: str, out: str, pages: list[int]) -> None:
    """
    Chế độ tiến trình con (--_lines): đo dòng ảnh từng trang của một PDF, ghi nối mỗi trang một dòng JSON ngay khi đo xong.

    Chạy trong tiến trình riêng để MuPDF có chết hẳn (lỗi C) cũng chỉ mất trang đang đo; tiến trình cha đọc phần đã ghi rồi chạy tiếp từ trang sau.
    """
    import pymupdf

    from vi_corpus.giao_trinh.page_audit import image_lines

    doc = pymupdf.open(pdf)
    with open(out, "a", encoding="utf-8") as f:
        for i in pages:
            r = image_lines(doc[i]) if i < doc.page_count else None
            f.write(json.dumps({"page": i, "lines": r[0] if r else None, "ink": r[1] if r else None}) + "\n")
            f.flush()


def _read_lines(path: Path) -> dict[int, dict]:
    """Đọc bộ đệm dòng ảnh của một tài liệu (bỏ dòng ghi dở cuối file)."""
    out = {}
    if path.is_file():
        for ln in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except json.JSONDecodeError:
                continue
            out[r["page"]] = r
    return out


def measure_lines_doc(root: Path, ckpt: Path, cache_dir: Path) -> tuple[str, int]:
    """
    Đo dòng ảnh cho mọi trang ocr_vlm ok của một tài liệu còn PDF gốc, mỗi lượt một tiến trình con; tiến trình con chết thì ghi trang đang đo là
    lỗi (lines None) rồi chạy tiếp. Trả (sha256, số trang bị bỏ do làm chết tiến trình).
    """
    d = json.loads(ckpt.read_text(encoding="utf-8"))
    rel = (d.get("paths") or [""])[0]
    pdf = root / rel
    if not rel or not pdf.is_file() or pdf.suffix.lower() != ".pdf":
        return d["sha256"], 0
    want = [i for i, p in enumerate(d["pages"]) if p.get("method") == "ocr_vlm" and p.get("status") == "ok"]
    out = cache_dir / f'{d["sha256"]}.jsonl'
    dead = 0
    while True:
        have = _read_lines(out)
        todo = [i for i in want if i not in have]
        if not todo:
            return d["sha256"], dead
        r = subprocess.run([sys.executable, __file__, "--_lines", str(pdf), str(out), ",".join(map(str, todo))],
                           capture_output=True, text=True)
        if r.returncode != 0:
            have = _read_lines(out)
            left = [i for i in todo if i not in have]
            if left:  # trang đầu chưa ghi là trang làm chết tiến trình: ghi lỗi rồi chạy tiếp
                with out.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"page": left[0], "lines": None, "ink": None, "crash": True}) + "\n")
                dead += 1


_VOCAB = None
_ROOT = None
_CACHE = None


def _init(root: str, cache_dir: str) -> None:
    """Khởi tạo tiến trình con của lượt kiểm tra chữ: nạp tập âm tiết một lần."""
    global _VOCAB, _ROOT, _CACHE
    _ROOT, _CACHE = Path(root), Path(cache_dir)
    _VOCAB = load_vocab(_ROOT / SYLLABLES_REL)


def _work(path: str) -> list[dict]:
    """Kiểm tra một checkpoint (tiến trình con, không mở PDF): đọc dòng ảnh từ bộ đệm nếu có."""
    sha = Path(path).stem
    cached = _read_lines(_CACHE / f"{sha}.jsonl")
    lines = {i: (r["lines"], r["ink"]) for i, r in cached.items() if r.get("lines") is not None} if cached else None
    try:
        return audit_checkpoint(Path(path), _VOCAB, lines)
    except Exception as e:  # noqa: BLE001 - một checkpoint hỏng không dừng cả lượt
        print(f"[cảnh báo] bỏ qua {path}: {e}", file=sys.stderr, flush=True)
        return []


def run_audit(root: Path, jobs: int, cache_dir: Path) -> list[dict]:
    """
    Hai bước: (1) đo dòng ảnh cho tài liệu còn PDF gốc (luồng gọi tiến trình con riêng cho từng tài liệu, có bộ đệm nên chạy lại không đo lại);
    (2) kiểm tra chữ song song trên mọi checkpoint. Trả mọi dòng trang.
    """
    files = sorted((root / CKPT_REL).glob("*.json"))
    cache_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    dead = 0
    with ThreadPoolExecutor(jobs) as ex:
        for k, (_, n) in enumerate(ex.map(lambda f: measure_lines_doc(root, f, cache_dir), files), 1):
            dead += n
            if k % 100 == 0 or k == len(files):
                print(f"[audit] dòng ảnh {k}/{len(files)} tài liệu, {time.time() - t0:.0f}s, trang làm chết MuPDF: {dead}", flush=True)
    rows: list[dict] = []
    with ProcessPoolExecutor(jobs, initializer=_init, initargs=(str(root), str(cache_dir))) as ex:
        for k, r in enumerate(ex.map(_work, map(str, files), chunksize=1), 1):
            rows.extend(r)
            if k % 100 == 0 or k == len(files):
                print(f"[audit] chữ {k}/{len(files)} checkpoint, {len(rows)} trang, {time.time() - t0:.0f}s", flush=True)
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    """Ghi bảng từng trang ra CSV (danh sách thành chuỗi nối bằng '|')."""
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("|".join(v) if isinstance(v, list) else v) for k, v in r.items()})


def summarize(rows: list[dict]) -> dict:
    """Tóm tắt số trang theo mức, lý do (đếm mỗi lý do), tầng OCR x mức, có PDF gốc hay không; 25 tài liệu nhiều trang hard nhất."""
    by_level = Counter(r["level"] for r in rows)
    by_reason = Counter(x for r in rows for x in r["reasons"])
    tier_level = Counter(f'{r["tier"]}|{r["level"]}' for r in rows)
    raw = Counter(f'{"có_pdf" if r["has_raw"] else "không_pdf"}|{r["level"]}' for r in rows)
    docs = Counter(r["path"] for r in rows if r["level"] == "hard")
    only = Counter("+".join(sorted(set(r["reasons"]) & HARD)) for r in rows if r["level"] == "hard")
    return {"audit_version": AUDIT_VERSION, "pages": len(rows), "by_level": dict(by_level), "by_reason": dict(by_reason.most_common()),
            "hard_combos": dict(only.most_common(30)), "tier_level": dict(sorted(tier_level.items())), "raw_level": dict(raw),
            "docs_with_hard": len(docs), "top_docs_hard": docs.most_common(25)}


def pick_sample(rows: list[dict], per_reason: int, n_ok: int, seed: int) -> list[tuple[str, dict]]:
    """
    Chọn mẫu duyệt: mỗi lý do tối đa `per_reason` trang (ưu tiên trang có PDF gốc để xem ảnh), cộng `n_ok` trang mức ok chia đều theo tầng OCR (đo bỏ sót).

    Returns:
        Danh sách (nhóm, dòng) không trùng trang.
    """
    rnd = random.Random(seed)
    seen, out = set(), []

    def add(group: str, cands: list[dict], k: int) -> None:
        """Thêm tối đa k trang chưa chọn của cands vào mẫu."""
        cands = [c for c in cands if (c["sha256"], c["page"]) not in seen]
        with_raw = [c for c in cands if c["has_raw"]]
        pool = with_raw if len(with_raw) >= k else cands
        for c in rnd.sample(pool, min(k, len(pool))):
            seen.add((c["sha256"], c["page"]))
            out.append((group, c))

    for reason in sorted(HARD | SOFT):
        add(reason, [r for r in rows if reason in r["reasons"]], per_reason)
    ok = [r for r in rows if r["level"] == "ok"]
    tiers = sorted({r["tier"] for r in ok})
    for t in tiers:
        add("ok:" + str(t), [r for r in ok if r["tier"] == t], max(1, n_ok // max(len(tiers), 1)))
    return out


def render_images(root: Path, sample: list[tuple[str, dict]], img_dir: Path) -> dict:
    """Vẽ ảnh trang (JPEG 72 dpi) cho các trang mẫu có PDF gốc; trả {(sha, page): tên file}."""
    import pymupdf

    img_dir.mkdir(parents=True, exist_ok=True)
    names, docs = {}, {}
    for _, r in sample:
        if not r["has_raw"]:
            continue
        key = (r["sha256"], r["page"])
        name = f'{r["sha256"][:12]}_{r["page"]}.jpg'
        try:
            doc = docs.setdefault(r["path"], pymupdf.open(root / r["path"]))
            doc[r["page"]].get_pixmap(dpi=72).save(img_dir / name, jpg_quality=70)
            names[key] = name
        except Exception as e:  # noqa: BLE001 - thiếu ảnh chỉ làm mẫu kém tiện, không dừng
            print(f"[cảnh báo] không vẽ được {r['path']} trang {r['page']}: {e}", file=sys.stderr)
    return names


def page_text(root: Path, sha: str, page: int) -> str:
    """Đọc lại chữ OCR của một trang từ checkpoint (bảng CSV không giữ chữ)."""
    d = json.loads((root / CKPT_REL / f"{sha}.json").read_text(encoding="utf-8"))
    return d["pages"][page].get("text") or ""


def write_review(root: Path, out: Path, sample: list[tuple[str, dict]], images: dict, summary: dict) -> None:
    """Ghi review.html: mỗi trang mẫu một thẻ (ảnh trái, chữ phải, số đo, nút đánh giá lưu localStorage, nút xuất CSV)."""
    cards = []
    for n, (group, r) in enumerate(sample):
        key = f'{r["sha256"][:12]}_{r["page"]}'
        img = images.get((r["sha256"], r["page"]))
        img_html = f'<img src="img/{img}" loading="lazy">' if img else '<div class="noimg">Không còn PDF gốc ở máy này</div>'
        text = page_text(root, r["sha256"], r["page"])
        wpl = f'{r["tokens"] / r["img_lines"]:.1f}' if r.get("img_lines") else "–"
        meta = (f'nhóm <b>{html.escape(group)}</b> · mức <b>{r["level"]}</b> · lý do: {html.escape(", ".join(r["reasons"]) or "–")}<br>'
                f'tầng {html.escape(str(r["tier"]))} · {r["words"]} từ · dòng ảnh {r.get("img_lines") or "–"} · từ/dòng {wpl} '
                f'(trung vị sách {r["doc_wpl_median"]:.1f}) · có dấu {r["accent"]:.2f} · LaTeX {r["latex_share"]:.2f} · bọc chữ {r["n_textwrap"]}<br>'
                f'{html.escape(r["path"])} · trang {r["page"] + 1}')
        cards.append(f'<div class="card" id="c{n}" data-key="{key}" data-group="{html.escape(group)}" data-level="{r["level"]}">'
                     f'<div class="meta">#{n + 1} · {meta}</div><div class="row">{img_html}<pre>{html.escape(text)}</pre></div>'
                     f'<div class="btns"><button onclick="mark({n},\'sai\')">OCR sai</button><button onclick="mark({n},\'dung\')">OCR đúng</button>'
                     f'<button onclick="mark({n},\'\')">Bỏ chọn</button><span class="v"></span></div></div>')
    page = f"""<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>Duyệt trang OCR giáo trình (GB-20)</title>
<style>body{{font-family:system-ui,sans-serif;margin:16px;background:#f6f6f4;color:#222}}.card{{background:#fff;border:1px solid #ddd;border-radius:8px;margin:14px 0;padding:10px}}
.card.sai{{border-color:#c33;box-shadow:0 0 0 2px #f3c4c4}}.card.dung{{border-color:#393;box-shadow:0 0 0 2px #c4e8c4}}.meta{{font-size:13px;margin-bottom:6px}}
.row{{display:flex;gap:10px}}.row img{{width:46%;max-height:900px;object-fit:contain;border:1px solid #eee}}.noimg{{width:46%;color:#888;padding:20px}}
pre{{width:54%;max-height:900px;overflow:auto;white-space:pre-wrap;font-size:13px;background:#fafafa;margin:0;padding:8px}}
.btns button{{margin-right:6px}}.v{{font-weight:bold;margin-left:8px}}#bar{{position:sticky;top:0;background:#f6f6f4;padding:6px 0;z-index:2}}</style></head><body>
<h1>Duyệt mẫu trang OCR giáo trình (GB-20)</h1>
<p>{summary["pages"]} trang OCR được kiểm tra: {html.escape(json.dumps(summary["by_level"], ensure_ascii=False))}. Mẫu: {len(sample)} trang
(mỗi lý do tối đa vài chục trang để đo báo nhầm, cộng trang mức ok để đo bỏ sót). Bấm "OCR sai" nếu chữ thiếu, bịa, mất dấu, bọc LaTeX sai; "OCR đúng" nếu dùng được.
Kết quả lưu trong trình duyệt; bấm "Xuất CSV" rồi gửi file.</p>
<div id="bar"><button onclick="exportCsv()">Xuất CSV</button> <span id="stat"></span></div>
{''.join(cards)}
<script>
const KEY='gb20_review_v{AUDIT_VERSION}';let st=JSON.parse(localStorage.getItem(KEY)||'{{}}');
function paint(){{let c={{}};document.querySelectorAll('.card').forEach(e=>{{const v=st[e.dataset.key]||'';e.classList.remove('sai','dung');if(v)e.classList.add(v);
e.querySelector('.v').textContent=v==='sai'?'OCR sai':v==='dung'?'OCR đúng':'';const g=e.dataset.group;c[g]=c[g]||{{sai:0,dung:0}};if(v)c[g][v]++;}});
document.getElementById('stat').textContent=Object.entries(c).map(([g,x])=>g+': sai '+x.sai+' / đúng '+x.dung).join(' · ');}}
function mark(n,v){{const e=document.getElementById('c'+n);if(v)st[e.dataset.key]=v;else delete st[e.dataset.key];localStorage.setItem(KEY,JSON.stringify(st));paint();}}
function exportCsv(){{let s='key,group,level,verdict\\n';document.querySelectorAll('.card').forEach(e=>{{s+=[e.dataset.key,e.dataset.group,e.dataset.level,st[e.dataset.key]||''].join(',')+'\\n';}});
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([s],{{type:'text/csv'}}));a.download='gb20_review.csv';a.click();}}
paint();
</script></body></html>"""
    (out / "review.html").write_text(page, encoding="utf-8")


def main() -> int:
    """Điểm vào: kiểm tra, ghi pages.csv, summary.json, review.html (hoặc chế độ tiến trình con --_lines)."""
    if len(sys.argv) == 5 and sys.argv[1] == "--_lines":
        lines_worker(sys.argv[2], sys.argv[3], [int(x) for x in sys.argv[4].split(",") if x])
        return 0
    ap = argparse.ArgumentParser(description="Kiểm tra trang OCR giáo trình nhiều tầng (GB-20), chỉ CPU.")
    ap.add_argument("--data-root", required=True, type=Path)
    ap.add_argument("--run-name", default="gb20_v1")
    ap.add_argument("--jobs", type=int, default=64)
    ap.add_argument("--sample-per-reason", type=int, default=25)
    ap.add_argument("--sample-ok", type=int, default=150)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    root = a.data_root.resolve()
    out = root / OUT_REL / a.run_name
    out.mkdir(parents=True, exist_ok=True)
    rows = run_audit(root, a.jobs, out / LINES_SUBDIR)
    write_csv(rows, out / "pages.csv")
    summary = summarize(rows)
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    sample = pick_sample(rows, a.sample_per_reason, a.sample_ok, a.seed)
    images = render_images(root, sample, out / "img")
    write_review(root, out, sample, images, summary)
    print(json.dumps({k: summary[k] for k in ("pages", "by_level", "by_reason", "docs_with_hard")}, ensure_ascii=False, indent=1))
    print(f"[audit] xong: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
