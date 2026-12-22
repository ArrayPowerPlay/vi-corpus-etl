"""
So hai lượt OCR giáo trình trên cùng bộ file (GB-14: Qwen3.5-9B so với Qwen3-VL-8B). Chỉ đọc checkpoint, chỉ CPU.

Ghép trang theo (sha256, chỉ số trang) giữa hai data root, rồi đo cho từng lượt:
  - số trang theo tầng engine / trạng thái (ok, blank, flagged): tỷ lệ phải chạy lại tầng rp110 / rơi xuống baseline / bị loại;
  - tỷ lệ từ có dấu ngoài tập âm tiết (từ lạ, càng thấp càng tốt), số ký tự mỗi trang, số trang còn sót khối <think>;
  - độ khớp giữa hai lượt (difflib, 0..1) trên trang cùng được OCR.
Ghi <out>/summary.md (bảng số) và <out>/pages.md (đặt cạnh nhau: các trang hai lượt khác nhau nhiều nhất, trang lượt B có nhiều từ lạ
nhất, và một mẫu ngẫu nhiên) để đọc bằng mắt.

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/compare_ocr_runs.py \\
        --a trial/gtbs_sample_20261209 --a-name qwen3vl_8b \\
        --b trial/gtbs_sample_q35_20261210 --b-name qwen35_9b \\
        --syllables data/processed/ocr_bakeoff/syllables.json --out trial/gtbs_sample_q35_20261210/compare
"""

import argparse
import difflib
import json
import random
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.common.garbled import load_vocab  # noqa: E402

TEXT_DIR = Path("interim/giao_trinh_text")
WORD = re.compile(r"[^\W\d_]+")
VI_MARKED = set("ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ")


def load_pages(data_root: Path) -> tuple[dict, dict]:
    """
    Đọc mọi checkpoint của một data root.

    Returns:
        (pages, docs): pages[(sha, i)] = trang (dict của checkpoint); docs[sha] = đường dẫn đầu tiên của tài liệu.
    """
    pages, docs = {}, {}
    for f in sorted((data_root / TEXT_DIR).glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        docs[d["sha256"]] = (d.get("paths") or [""])[0]
        for i, p in enumerate(d.get("pages") or []):
            pages[(d["sha256"], i)] = p
    return pages, docs


def odd_rate(text: str, vocab: frozenset[str]) -> tuple[int, int]:
    """Số từ có dấu tiếng Việt ngoài tập âm tiết và tổng số từ có dấu của văn bản (chữ thường, NFC)."""
    words = [w for w in WORD.findall(unicodedata.normalize("NFC", text).lower()) if VI_MARKED & set(w)]
    return sum(w not in vocab for w in words), len(words)


def similarity(a: str, b: str, limit: int = 4000) -> float:
    """Độ khớp difflib (0..1) của hai văn bản sau khi gộp khoảng trắng; chỉ xét `limit` ký tự đầu cho nhanh."""
    a, b = " ".join(a.split())[:limit], " ".join(b.split())[:limit]
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def run_stats(pages: dict, keys: list, vocab: frozenset[str]) -> dict:
    """Thống kê một lượt trên các trang `keys` có method ocr_vlm: tầng / trạng thái, từ lạ, độ dài, sót <think>."""
    tiers, status = Counter(), Counter()
    odd = total = think = 0
    lengths, forced = [], 0
    for k in keys:
        p = pages[k]
        tiers[p.get("tier")] += 1
        status[p.get("status")] += 1
        forced += p.get("reason") == "forced_doc"
        text = p.get("text") or ""
        think += "<think" in text or "</think>" in text
        if p.get("status") == "ok":
            o, t = odd_rate(text, vocab)
            odd, total = odd + o, total + t
            lengths.append(len(text))
    return {"pages": len(keys), "tiers": dict(tiers), "status": dict(status), "forced_pages": forced, "think_leak": think,
            "odd_pct": 100 * odd / max(1, total), "chars_mean": mean(lengths) if lengths else 0, "chars_median": median(lengths) if lengths else 0}


def fmt_counter(c: dict, n: int) -> str:
    """Bộ đếm thành chuỗi `khoá: số (tỷ lệ %)`."""
    return ", ".join(f"{k}: {v} ({100 * v / max(1, n):.1f}%)" for k, v in sorted(c.items(), key=lambda z: -z[1]))


def side_by_side(title: str, rows: list, docs: dict, a_name: str, b_name: str, max_chars: int) -> list[str]:
    """Các dòng markdown đặt hai bản OCR của từng trang cạnh nhau (khối code để giữ xuống dòng)."""
    out = [f"## {title}", ""]
    for r in rows:
        (sha, i), pa, pb, sim = r["key"], r["a"], r["b"], r["sim"]
        out += [f"### {docs.get(sha, sha)[-90:]} — trang {i + 1} (sha {sha[:12]})",
                f"độ khớp {sim:.2f}; {a_name}: {pa.get('tier')}/{pa.get('status')}; {b_name}: {pb.get('tier')}/{pb.get('status')}; "
                f"từ lạ {b_name}: {r['b_odd']}", "",
                f"**{a_name}**", "```", (pa.get("text") or pa.get("rejected_text") or "")[:max_chars], "```",
                f"**{b_name}**", "```", (pb.get("text") or pb.get("rejected_text") or "")[:max_chars], "```", ""]
    return out


def main() -> int:
    """Đọc hai lượt, ghi summary.md + pages.md, in summary ra màn hình; trả về 1 nếu không có trang chung."""
    ap = argparse.ArgumentParser(description="So hai lượt OCR giáo trình trên cùng bộ file.")
    ap.add_argument("--a", type=Path, required=True, help="Data root lượt A (đối chứng).")
    ap.add_argument("--b", type=Path, required=True, help="Data root lượt B (lượt mới).")
    ap.add_argument("--a-name", default="A")
    ap.add_argument("--b-name", default="B")
    ap.add_argument("--syllables", type=Path, required=True, help="processed/ocr_bakeoff/syllables.json")
    ap.add_argument("--out", type=Path, required=True, help="Thư mục ghi summary.md, pages.md")
    ap.add_argument("--show", type=int, default=12, help="Số trang mỗi nhóm trong pages.md")
    ap.add_argument("--max-chars", type=int, default=1500, help="Số ký tự tối đa mỗi bản trong pages.md")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    vocab = load_vocab(args.syllables)
    if vocab is None:
        ap.error(f"Không thấy {args.syllables}")
    pa, docs_a = load_pages(args.a)
    pb, docs_b = load_pages(args.b)
    docs = {**docs_a, **docs_b}
    common_docs = {s for s, _ in pa} & {s for s, _ in pb}
    keys_a = [k for k in pa if k[0] in common_docs and pa[k].get("method") == "ocr_vlm"]
    keys_b = [k for k in pb if k[0] in common_docs and pb[k].get("method") == "ocr_vlm"]
    both = sorted(set(keys_a) & set(keys_b))
    if not both:
        print("Không có trang nào cùng được OCR ở hai lượt (lượt B đã chạy chưa?).")
        return 1
    sa, sb = run_stats(pa, keys_a, vocab), run_stats(pb, keys_b, vocab)
    rows = []
    for k in both:
        o, t = odd_rate(pb[k].get("text") or "", vocab)
        rows.append({"key": k, "a": pa[k], "b": pb[k], "sim": similarity(pa[k].get("text") or "", pb[k].get("text") or ""),
                     "b_odd": f"{o}/{t}", "b_odd_rate": o / max(1, t) if t >= 30 else 0})
    sims = [r["sim"] for r in rows]
    only_a, only_b = len(set(keys_a) - set(keys_b)), len(set(keys_b) - set(keys_a))
    lines = [f"# So OCR: {args.a_name} (A) với {args.b_name} (B)", "",
             f"- A: `{args.a}`", f"- B: `{args.b}`",
             f"- Tài liệu chung: {len(common_docs)}; trang OCR ở A: {len(keys_a)}, ở B: {len(keys_b)}, cả hai: {len(both)} "
             f"(chỉ A: {only_a}, chỉ B: {only_b})", "",
             "| Chỉ số | " + args.a_name + " | " + args.b_name + " |", "|---|---|---|"]
    for label, key, f in [("Trang OCR", "pages", "{}"), ("Trang OCR lại cả cuốn (forced_doc)", "forced_pages", "{}"),
                          ("Từ có dấu lạ (trang ok)", "odd_pct", "{:.2f}%"), ("Ký tự / trang (TB)", "chars_mean", "{:.0f}"),
                          ("Ký tự / trang (trung vị)", "chars_median", "{:.0f}"), ("Trang sót khối <think>", "think_leak", "{}")]:
        lines.append(f"| {label} | {f.format(sa[key])} | {f.format(sb[key])} |")
    lines.append(f"| Trạng thái | {fmt_counter(sa['status'], sa['pages'])} | {fmt_counter(sb['status'], sb['pages'])} |")
    lines.append(f"| Tầng engine | {fmt_counter(sa['tiers'], sa['pages'])} | {fmt_counter(sb['tiers'], sb['pages'])} |")
    lines += ["", f"Độ khớp A–B trên {len(both)} trang chung: trung bình {mean(sims):.3f}, trung vị {median(sims):.3f}, "
              f"< 0,8: {sum(s < 0.8 for s in sims)} trang, < 0,5: {sum(s < 0.5 for s in sims)} trang.", ""]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    random.seed(args.seed)
    worst = sorted(rows, key=lambda r: r["sim"])[:args.show]
    odd_b = sorted((r for r in rows if r["b_odd_rate"] > 0), key=lambda r: -r["b_odd_rate"])[:args.show]
    rand = random.sample(rows, min(args.show, len(rows)))
    md = [f"# Trang đặt cạnh nhau: {args.a_name} / {args.b_name}", ""]
    md += side_by_side("Khác nhau nhiều nhất", worst, docs, args.a_name, args.b_name, args.max_chars)
    md += side_by_side(f"{args.b_name} nhiều từ lạ nhất", odd_b, docs, args.a_name, args.b_name, args.max_chars)
    md += side_by_side("Mẫu ngẫu nhiên", rand, docs, args.a_name, args.b_name, args.max_chars)
    (args.out / "pages.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"Đã ghi {args.out / 'summary.md'} và {args.out / 'pages.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
