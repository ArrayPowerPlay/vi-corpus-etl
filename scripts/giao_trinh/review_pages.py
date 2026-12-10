"""
Tạo trang HTML để xem bằng mắt: ảnh trang PDF (bên trái) cạnh lớp chữ đã trích (bên phải), cho mẫu trang của scan_layer_audit.py. Không cần GPU.

Ví dụ:
    uv run --no-sync python scripts/giao_trinh/review_pages.py --data-root $SEA_DATA_ROOT --per-stratum 10
    # rồi nén thư mục kết quả và tải về máy:
    cd $SEA_DATA_ROOT/processed/giao_trinh_scan_audit && zip -qr review.zip review
Đọc `<root>/processed/giao_trinh_scan_audit/sample.jsonl` (lệnh `sample` của scan_layer_audit.py), mỗi tầng lấy tối đa --per-stratum trang, mỗi cuốn một trang
trước. Ghi <root>/processed/giao_trinh_scan_audit/review/index.html + ảnh JPEG cạnh nó. Chỉ đọc PDF gốc và mẫu.
"""

import argparse
import html
import json
import os
import random
from pathlib import Path

import pymupdf

DEFAULT_STRATA = ["abbyy", "scan_other", "quartz", "slides_ppt", "tex", "ctrl_born"]
HEAD = """<!doctype html><meta charset="utf-8"><title>Đối chiếu ảnh trang với lớp chữ</title>
<style>body{font-family:sans-serif;margin:16px;max-width:1500px} .row{display:flex;gap:12px;margin:10px 0 28px;border-top:2px solid #888;padding-top:8px}
.row img{width:48%;border:1px solid #bbb;align-self:flex-start} .txt{width:50%;white-space:pre-wrap;font-family:monospace;font-size:13px;background:#f6f6f6;padding:8px;overflow-wrap:anywhere}
h2{background:#223;color:#fff;padding:6px 10px} .meta{font-size:12px;color:#444} .help{background:#ffd;padding:8px;border:1px solid #cc8}</style>"""
HELP = """<div class="help"><b>Cách chấm:</b> với mỗi trang, so chữ bên phải với ảnh bên trái. Ghi A = đúng (sai vài chữ không đáng kể), B = sai dấu / sai chữ rải rác
(đọc vẫn hiểu), C = hỏng nặng (nhiều từ vô nghĩa, mất dấu, chữ lạ). Sơ đồ, công thức, bảng sai là chuyện khác, hãy bỏ qua và chỉ chấm phần văn xuôi.</div>"""


def render_page(data_root: Path, row: dict, out_dir: Path, name: str, zoom: float = 1.3) -> bool:
    """Vẽ trang `row["page"]` của PDF `row["path"]` thành `<out_dir>/<name>.jpg`; trả về False nếu không mở / vẽ được."""
    try:
        with pymupdf.open(data_root / row["path"]) as doc:
            pix = doc[row["page"]].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            (out_dir / f"{name}.jpg").write_bytes(pix.tobytes("jpeg"))
        return True
    except Exception:  # noqa: BLE001 - PDF hỏng: bỏ qua trang này
        return False


def pick(sample: list[dict], stratum: str, n: int, seed: int) -> list[dict]:
    """Chọn tối đa n trang của một tầng, mỗi cuốn một trang trước (rồi mới trang thứ hai), thứ tự ngẫu nhiên theo seed."""
    rows = [r for r in sample if r["stratum"] == stratum]
    random.Random(seed).shuffle(rows)
    first, rest, seen = [], [], set()
    for r in rows:
        (rest if r["sha256"] in seen else first).append(r)
        seen.add(r["sha256"])
    return (first + rest)[:n]


def main() -> int:
    """Dựng index.html và ảnh; trả về 0, hoặc 1 nếu chưa có mẫu."""
    p = argparse.ArgumentParser(description="Trang HTML đối chiếu ảnh trang PDF với lớp chữ (không cần GPU).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")))
    p.add_argument("--strata", default=",".join(DEFAULT_STRATA), help="Các tầng, cách nhau dấu phẩy.")
    p.add_argument("--per-stratum", type=int, default=10)
    p.add_argument("--max-chars", type=int, default=1500, help="Cắt lớp chữ ở ngần này ký tự.")
    p.add_argument("--seed", type=int, default=0)
    args = p.parse_args()
    base = args.data_root / "processed/giao_trinh_scan_audit"
    if not (base / "sample.jsonl").is_file():
        print("Chưa có sample.jsonl: chạy `scan_layer_audit.py sample` trước.")
        return 1
    sample = [json.loads(line) for line in (base / "sample.jsonl").open(encoding="utf-8") if line.strip()]
    out = base / "review"
    out.mkdir(parents=True, exist_ok=True)
    parts = [HEAD, "<h1>Đối chiếu ảnh trang với lớp chữ</h1>", HELP]
    total = 0
    for stratum in args.strata.split(","):
        rows = pick(sample, stratum, args.per_stratum, args.seed)
        parts.append(f"<h2>Tầng: {html.escape(stratum)} ({len(rows)} trang)</h2>")
        for k, r in enumerate(rows, 1):
            name = f"{stratum}_{k:02d}"
            if not render_page(args.data_root, r, out, name):
                continue
            total += 1
            text = r["text"] if len(r["text"]) <= args.max_chars else r["text"][:args.max_chars] + "\n... (cắt)"
            parts.append(f'<div class="row"><img src="{name}.jpg" alt="{name}"><div><div class="meta"><b>{name}</b> · trang {r["page"] + 1} · '
                         f'{html.escape(Path(r["path"]).name)}</div><div class="txt">{html.escape(text)}</div></div></div>')
    (out / "index.html").write_text("\n".join(parts), encoding="utf-8")
    print(f"Đã vẽ {total} trang -> {out / 'index.html'}")
    print(f"Tải về: cd {base} && zip -qr review.zip review   (rồi tải review.zip, giải nén và mở index.html)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
