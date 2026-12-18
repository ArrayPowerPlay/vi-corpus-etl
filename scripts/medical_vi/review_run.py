"""
Công cụ đọc kiểm một run mẫu của `medical_vi` (pha 3 của docs/design/QUY_TRINH_XU_LY_NGUON.md).

Đọc `05_dedup.parquet` + `05b_content.parquet` của run (không nạp cột minhash), in:
- bảng theo nhóm: số đoạn, giữ, loại chất lượng, loại trùng, loại content, token giữ;
- mã lý do đầu tiên của đoạn bị loại theo nhóm;
và với `--dump DIR` ghi các file mẫu để đọc tay (mỗi mẫu một file .txt, mỗi đoạn kèm doc_id, nhóm, mã lý do, điểm):
  a_rejected_<mã>.txt   đoạn bị loại theo từng mã lý do (rải đều các nhóm)
  b_band_BC.txt         đoạn band B / C đang được giữ
  c_band_A.txt          đoạn band A ngẫu nhiên
  g_content.txt         đoạn bị stage content loại
  e_edges_<nhóm>.txt     đầu / cuối bài của từng nhóm (khối khuôn)
  f_dups.txt            cặp đoạn bị dedup gộp (bản bị loại + bản được giữ)

Chạy (CPU, một luồng pyarrow, ~1 phút cho 35.000 đoạn):
    uv run --no-sync python scripts/medical_vi/review_run.py --run-dir <run> [--dump <thư mục>] [--per-group 30] [--seed 1]
"""

import argparse
import collections
import json
import os
import pickle
import random
import sys
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

COLS = ["doc_id", "source_path", "text", "language", "quality_band", "reason_codes", "token_count", "meta", "quality_score", "status", "dup_kind", "dup_of", "word_count"]


BRANDS = ("Long Châu", "BookingCare", "Vinmec", "Tâm Anh", "Thu Cúc", "Medlatec")  # nhóm tạm theo chữ trong đoạn (chỉ để rải mẫu, không phải nhãn thật)


def site_of(row: dict) -> str:
    """Nhóm để rải mẫu: `page_kind` (profile / clinic) nếu có, không thì tên cơ sở y tế đầu tiên xuất hiện trong đoạn, không có thì "khác"."""
    try:
        kind = json.loads(row["meta"]).get("page_kind")
    except (TypeError, KeyError, ValueError):
        kind = None
    if kind:
        return kind
    text = row.get("text") or ""
    return next((b for b in BRANDS if b in text), "khác")


def _read(path: Path, cols: list[str]) -> list[dict]:
    """Đọc từng row group một luồng (đọc cả bảng nhiều luồng bị khựng hàng chục giây khi máy thiếu bộ nhớ trống)."""
    pf = pq.ParquetFile(path)
    out: list[dict] = []
    for g in range(pf.num_row_groups):
        out.extend(pf.read_row_group(g, columns=cols, use_threads=False).to_pylist())
    return out


def load(run: Path) -> list[dict]:
    """Nạp 05_dedup + cờ content của run (cache ở `<run>/review_cache.pkl`, xoá khi chạy lại stage); thêm khoá `site`, `content_flags`, `status_final`."""
    cache = run / "review_cache.pkl"
    if cache.is_file() and cache.stat().st_mtime > (run / "05b_content.parquet").stat().st_mtime:
        with open(cache, "rb") as f:
            return pickle.load(f)
    rows = _load(run)
    with open(cache, "wb") as f:
        pickle.dump(rows, f)
    return rows


def _load(run: Path) -> list[dict]:
    """Đọc thật từ parquet (xem load)."""
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    rows = _read(run / "05_dedup.parquet", COLS)
    content = {r["doc_id"]: r["flags"] for r in _read(run / "05b_content.parquet", ["doc_id", "flags"])}
    for r in rows:
        r["site"] = site_of(r)
        r["content_flags"] = content.get(r["doc_id"]) or []
        r["status_final"] = "rejected:content" if (r["status"] == "kept" and r["content_flags"]) else r["status"]
    return rows


def table(rows: list[dict]) -> None:
    """In bảng theo nhóm và mã lý do đầu tiên của đoạn bị loại."""
    by: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    why: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for r in rows:
        c = by[r["site"]]
        c["chunks"] += 1
        c[r["status_final"]] += 1
        if r["status_final"] == "kept":
            c["tok_kept"] += r["token_count"] or 0
        c["tok_all"] += r["token_count"] or 0
        if r["status_final"] != "kept":
            codes = r["reason_codes"] or r["content_flags"] or [r["dup_kind"] or "?"]
            why[r["site"]][codes[0]] += 1
    print(f"{'nhóm':12s} {'đoạn':>7s} {'giữ':>7s} {'chất lượng':>10s} {'trùng':>6s} {'content':>7s} {'%token giữ':>10s}")
    tot = collections.Counter()
    for s, c in sorted(by.items()):
        print(f"{s:12s} {c['chunks']:7d} {c['kept']:7d} {c['rejected:quality']:10d} {c['rejected:duplicate']:6d} {c['rejected:content']:7d} {100 * c['tok_kept'] / max(1, c['tok_all']):9.1f}%")
        tot.update(c)
    print(f"{'TỔNG':12s} {tot['chunks']:7d} {tot['kept']:7d} {tot['rejected:quality']:10d} {tot['rejected:duplicate']:6d} {tot['rejected:content']:7d} {100 * tot['tok_kept'] / max(1, tot['tok_all']):9.1f}%")
    print("\nMã lý do đầu tiên của đoạn bị loại, theo nhóm:")
    for s, c in sorted(why.items()):
        print(f"  {s:12s} {dict(c.most_common(8))}")


def write(path: Path, rows: list[dict], note=lambda r: "") -> None:
    """Ghi các đoạn mẫu ra file văn bản để đọc tay."""
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(f"##### {r['doc_id']} | {r['site']} | band {r['quality_band']} | {r['status_final']} | {r['reason_codes']} | {r['word_count']} từ | lang {r['language']} {note(r)}\n")
            f.write((r["text"] or "") + "\n\n")


def dump(rows: list[dict], out: Path, per: int, seed: int) -> None:
    """Chọn và ghi các nhóm mẫu (a, b, c, e, f, g)."""
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    pick = lambda xs, n: rng.sample(xs, min(n, len(xs)))  # noqa: E731
    codes = collections.Counter(c for r in rows if r["status"] == "rejected:quality" for c in (r["reason_codes"] or [])[:1])
    for code, n in codes.most_common(12):
        write(out / f"a_rejected_{code}.txt", pick([r for r in rows if r["status"] == "rejected:quality" and (r["reason_codes"] or [""])[0] == code], per))
    write(out / "b_band_BC.txt", pick([r for r in rows if r["quality_band"] in ("B", "C") and r["status"] == "kept"], per))
    write(out / "c_band_A.txt", pick([r for r in rows if r["quality_band"] == "A" and r["status_final"] == "kept"], per * 2))
    write(out / "g_content.txt", pick([r for r in rows if r["status_final"] == "rejected:content"], per * 2))
    for site in sorted({r["site"] for r in rows}):
        kept = [r for r in rows if r["site"] == site and r["status_final"] == "kept"]
        chosen = pick(kept, max(10, per // 2))
        with open(out / f"e_edges_{site}.txt", "w", encoding="utf-8") as f:
            for r in chosen:
                ls = [x for x in (r["text"] or "").split("\n") if x.strip()]
                f.write(f"##### {r['doc_id']} ({len(ls)} dòng)\n" + "\n".join(x[:200] for x in ls[:4]) + "\n  [...]\n" + "\n".join(x[:200] for x in ls[-4:]) + "\n\n")
    by_id = {r["doc_id"]: r for r in rows}
    pairs = [r for r in rows if r["status"] == "rejected:duplicate" and r["dup_of"] in by_id]
    with open(out / "f_dups.txt", "w", encoding="utf-8") as f:
        for r in pick(pairs, per):
            o = by_id[r["dup_of"]]
            f.write(f"===== {r['dup_kind']} | bị loại {r['doc_id']} ({r['site']}) <- giữ {o['doc_id']} ({o['site']})\n--- BỊ LOẠI:\n{(r['text'] or '')[:700]}\n--- GIỮ:\n{(o['text'] or '')[:700]}\n\n")
    print(f"Đã ghi các file mẫu vào {out}")


def show(rows: list[dict], site: str | None, status: str | None, code: str | None, n: int, seed: int, width: int) -> None:
    """In n đoạn (rải ngẫu nhiên) khớp bộ lọc: nhóm, trạng thái cuối (kept / rejected:quality / ...), mã lý do (bất kỳ vị trí)."""
    sel = [r for r in rows if (not site or r["site"] == site) and (not status or r["status_final"] == status)
           and (not code or code in (r["reason_codes"] or []) + (r["content_flags"] or []) + [r["dup_kind"] or ""])]
    print(f"{len(sel)} đoạn khớp; in {min(n, len(sel))}")
    for r in random.Random(seed).sample(sel, min(n, len(sel))):
        print(f"##### {r['doc_id'][-14:]} | {r['site']} | band {r['quality_band']} | {r['status_final']} | {r['reason_codes']} {r['content_flags']} | {r['word_count']} từ")
        print((r["text"] or "")[:width].replace("\n", " ⏎ "))


def main() -> int:
    """Đọc tham số, in bảng, ghi mẫu nếu có --dump."""
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--run-dir", type=Path, required=True)
    p.add_argument("--dump", type=Path, default=None)
    p.add_argument("--per-group", type=int, default=30)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--show", action="store_true", help="In các đoạn khớp --site / --status / --code thay cho bảng + mẫu.")
    p.add_argument("--site")
    p.add_argument("--status", help="kept | rejected:quality | rejected:duplicate | rejected:content")
    p.add_argument("--code", help="một mã lý do (bất kỳ vị trí), mã content hoặc loại trùng (exact / fuzzy)")
    p.add_argument("-n", type=int, default=10)
    p.add_argument("--width", type=int, default=600)
    args = p.parse_args()
    rows = load(args.run_dir)
    if args.show:
        show(rows, args.site, args.status, args.code, args.n, args.seed, args.width)
        return 0
    table(rows)
    if args.dump:
        dump(rows, args.dump, args.per_group, args.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
