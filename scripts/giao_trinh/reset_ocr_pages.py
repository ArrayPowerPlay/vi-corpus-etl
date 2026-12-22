"""
Đặt lại các trang OCR hỏng của giáo trình (GB-20) về "chờ OCR" để lượt GPU sau chỉ OCR lại đúng những trang đó.

Đầu vào là bảng pages.csv của lượt kiểm tra (scripts/giao_trinh/audit_ocr_pages.py), lấy các trang mức `hard`. Với mỗi tài liệu có trang hard:
  1. Sao lưu checkpoint interim/giao_trinh_text/<sha>.json và file bộ đệm OCR interim/giao_trinh_ocr_cache/<sha[:2]>/<sha>.json (nếu có) sang
     state/giao_trinh_ocr_reset/<tên lượt>/ (khôi phục: chép ngược lại).
  2. Bộ đệm OCR: nếu chưa có file hoặc chữ ký khác chữ ký hiện tại (tài liệu OCR thời Qwen3-VL, chưa có bộ đệm) thì nạp bộ đệm từ checkpoint cho mọi trang
     ocr_vlm còn tốt, gắn chữ ký hiện tại (mục vẫn giữ trường `tier` gốc), để lượt sau KHÔNG OCR lại cả cuốn. Trang do engine tuần tự (baseline) đọc hoặc
     bị flagged không nạp (giống vi_corpus.vjol.ocr_seed: lần chạy cũ có thể chưa xoay thử trang) nên sẽ được OCR lại cùng lượt.
     Sau đó xoá mục của các trang hard (cả khoá vẽ lại lẫn ảnh nhúng).
  3. Checkpoint: trang hard đổi method thành "needs_ocr" (chữ cũ giữ ở `gb20_prev_text`, lý do ở `gb20_reasons`), để lượt chạy nhận ra file còn việc;
     lượt chạy trích lại cả file, trang khác lấy từ bộ đệm.
Ghi danh sách trang đã đặt lại ở state/giao_trinh_ocr_reset/<tên lượt>/reset_pages.csv. Có --dry-run (chỉ đếm, không ghi gì).

Cách dùng:
    uv run --no-sync python scripts/giao_trinh/reset_ocr_pages.py --data-root <root> --audit-run gb20_v3 [--name gb20_reset1] [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from vi_corpus.common.ocr_cache import OcrCache, ocr_signature, page_key  # noqa: E402
from vi_corpus.common.state import read_json, write_json_atomic  # noqa: E402
from vi_corpus.giao_trinh.extract import OCR_CACHE_DIR, TEXT_DIR  # noqa: E402

DEFAULT_TIERS = "qwen35_9b_mt4k,qwen35_9b_rp110,baseline"  # TIERS mặc định của scripts/giao_trinh/run_extract_vlm.sh (GB-14)
SERIAL_TIERS = frozenset({"baseline"})
ENTRY_KEYS = ("text", "method", "tier", "status", "rotation", "rejected_text", "text_md", "reason", "signals", "garbled_text", "vlm_noise_removed")


def hard_pages(audit_csv: Path) -> dict[str, dict[int, str]]:
    """{sha256: {số trang: các lý do nối '|'}} của mọi trang mức hard trong pages.csv."""
    out: dict[str, dict[int, str]] = defaultdict(dict)
    with audit_csv.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["level"] == "hard":
                out[r["sha256"]][int(r["page"])] = r["reasons"]
    return out


def reset_doc(data_root: Path, sha: str, pages: dict[int, str], signature: str, backup: Path, dry_run: bool) -> dict:
    """
    Đặt lại các trang `pages` của một tài liệu (xem docstring module). Trả số đếm: seeded (mục bộ đệm nạp từ checkpoint), not_seeded (trang
    tốt không nạp được, sẽ OCR lại), removed (mục bộ đệm của trang hard bị xoá), reset (trang hard đổi sang needs_ocr), raw (còn PDF gốc hay không).
    """
    ck_path = data_root / TEXT_DIR / f"{sha}.json"
    ck = read_json(ck_path)
    cache_path = OcrCache.cache_path(data_root, sha, OCR_CACHE_DIR)
    old = read_json(cache_path) if cache_path.exists() else None
    stats = {"seeded": 0, "not_seeded": 0, "removed": 0, "reset": 0, "raw": (data_root / ck["paths"][0]).is_file()}
    cache = OcrCache(cache_path, signature)
    if not (isinstance(old, dict) and old.get("signature") == signature):
        for i, pg in enumerate(ck["pages"]):
            if pg.get("method") != "ocr_vlm" or i in pages:
                continue
            if pg.get("status") == "flagged" or pg.get("tier") in SERIAL_TIERS:
                stats["not_seeded"] += 1
                continue
            cache.put(i, bool(pg.get("reason")), {k: pg[k] for k in ENTRY_KEYS if k in pg})
            stats["seeded"] += 1
    for i in pages:
        for render in (False, True):
            if cache.get(i, render) is not None:
                cache._pages.pop(page_key(i, render))  # noqa: SLF001 - OcrCache chưa có hàm xoá mục
                cache._dirty = True  # noqa: SLF001
                stats["removed"] += 1
    for i, reasons in pages.items():
        pg = ck["pages"][i]
        if pg.get("method") == "ocr_vlm":
            pg["gb20_prev_text"] = pg.get("text") or ""
            pg["gb20_reasons"] = reasons
            pg["method"] = "needs_ocr"
            pg["text"] = ""
            stats["reset"] += 1
    if not dry_run:
        (backup / "text").mkdir(parents=True, exist_ok=True)
        (backup / "cache").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ck_path, backup / "text" / ck_path.name)
        if cache_path.exists():
            shutil.copy2(cache_path, backup / "cache" / cache_path.name)
        cache._dirty = True  # noqa: SLF001 - luôn ghi để file mang chữ ký hiện tại
        cache.save()
        write_json_atomic(ck_path, ck)
    return stats


def main() -> int:
    """Điểm vào: đọc pages.csv của lượt kiểm tra, đặt lại trang hard, ghi nhật ký và tóm tắt."""
    ap = argparse.ArgumentParser(description="Đặt lại trang OCR hỏng của giáo trình về needs_ocr (GB-20).")
    ap.add_argument("--data-root", required=True, type=Path)
    ap.add_argument("--audit-run", required=True, help="tên lượt kiểm tra trong processed/giao_trinh_ocr_audit/")
    ap.add_argument("--name", default="gb20_reset1", help="tên lượt đặt lại (thư mục sao lưu)")
    ap.add_argument("--tiers", default=DEFAULT_TIERS, help="chuỗi engine của lượt GPU sau (để tính chữ ký bộ đệm)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    root = a.data_root.resolve()
    signature = ocr_signature(a.tiers.split(","), True)
    backup = root / "state" / "giao_trinh_ocr_reset" / a.name
    if backup.exists() and not a.dry_run:
        print(f"[lỗi] {backup} đã có: đặt --name khác (tránh ghi đè bản sao lưu)", file=sys.stderr)
        return 1
    docs = hard_pages(root / "processed" / "giao_trinh_ocr_audit" / a.audit_run / "pages.csv")
    total = defaultdict(int)
    log = []
    for sha, pages in sorted(docs.items()):
        st = reset_doc(root, sha, pages, signature, backup, a.dry_run)
        for k in ("seeded", "not_seeded", "removed", "reset"):
            total[k] += st[k]
        total["docs"] += 1
        total["docs_no_raw"] += not st["raw"]
        log.extend({"sha256": sha, "page": i, "reasons": r} for i, r in sorted(pages.items()))
    if not a.dry_run:
        with (backup / "reset_pages.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["sha256", "page", "reasons"])
            w.writeheader()
            w.writerows(log)
        (backup / "summary.json").write_text(json.dumps({"signature": signature, "audit_run": a.audit_run, **total}, ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    print(json.dumps({"dry_run": a.dry_run, "signature": signature, **total}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
