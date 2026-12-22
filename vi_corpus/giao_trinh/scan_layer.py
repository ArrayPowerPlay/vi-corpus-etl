"""
Khảo sát "sách scan mang lớp chữ do phần mềm OCR đời cũ" trong giáo trình (GT-13): PDF mà mỗi trang là một ảnh phủ kín nhưng vẫn có lớp chữ dài.

Bối cảnh: chỉ số âm tiết lạ (rank_quality.py) không phân biệt được cuốn hỏng, vì lớp chữ OCR đời cũ sai dấu kiểu "đẩu", "stíng", "dồng" vẫn là âm tiết
hợp lệ trong tập tham chiếu. Đặc điểm nhận ra được từ PDF: trang là ảnh phủ kín (>= COVER) mà vẫn có chữ (>= MIN_CHARS ký tự), và trường `producer` / `creator`
của PDF thường ghi tên phần mềm OCR. Số đo này KHÔNG kết luận chữ hỏng; nó khoanh vùng những cuốn cần đối chiếu với OCR (audit_pages.py) trước khi quyết.
Chỉ đọc (PDF gốc + checkpoint), chỉ CPU.
"""

import csv
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

COVER = 0.8  # ảnh phủ >= tỷ lệ này diện tích trang thì coi là trang scan
MIN_CHARS = 100  # lớp chữ của trang có >= ngần này ký tự (không kể khoảng trắng) thì là "scan có lớp chữ"
VI_ONLY = frozenset("ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")


def vi_letters(text: str) -> int:
    """Số chữ cái chỉ có trong tiếng Việt (thường), để ước lượng tài liệu có phải tiếng Việt."""
    return sum(c in VI_ONLY for c in text.lower())


def survey_doc(args: tuple[str, str]) -> dict:
    """
    Đo một tài liệu: (đường dẫn checkpoint, data_root) -> dict số liệu; bỏ qua (trả `skip`) nếu không phải PDF hoặc không mở được.

    Số liệu: pages, text_pages (method text / tcvn3), scan_text_pages (ảnh phủ >= COVER và chữ >= MIN_CHARS), scan_ocr_pages (ảnh phủ kín mà đã OCR_vlm),
    producer, creator, vi_letters, chars.
    """
    ckpt_path, data_root = args
    import pymupdf  # import muộn: chạy trong tiến trình con

    from vi_corpus.common.pdf_text import image_coverage

    done = json.loads(Path(ckpt_path).read_text(encoding="utf-8"))
    out = {"sha256": Path(ckpt_path).stem, "nganh": done.get("nganh") or "", "mon": done.get("mon") or "", "format": done.get("format"),
           "file": (done.get("paths") or [""])[0]}
    pages = done.get("pages", [])
    if done.get("format") != "pdf" or not pages:
        return {**out, "skip": "không phải PDF"}
    path = Path(data_root) / out["file"]
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # noqa: BLE001 - tệp hỏng: ghi lý do rồi bỏ qua
        return {**out, "skip": f"không mở được: {e}"[:80]}
    meta = doc.metadata or {}
    scan_text = scan_ocr = 0
    chars = vil = 0
    for i, p in enumerate(pages[:len(doc)]):
        text = p.get("text") or ""
        n = len("".join(text.split()))
        chars += n
        vil += vi_letters(text)
        if p.get("method") in ("text", "tcvn3", "vni") and n >= MIN_CHARS or p.get("method") == "ocr_vlm":
            try:
                cov = image_coverage(doc[i]) if doc[i].get_images() else 0.0
            except Exception:  # noqa: BLE001
                cov = 0.0
            if cov >= COVER:
                if p.get("method") == "ocr_vlm":
                    scan_ocr += 1
                else:
                    scan_text += 1
    text_pages = sum(p.get("method") in ("text", "tcvn3", "vni") for p in pages)
    doc.close()
    return {**out, "pages": len(pages), "text_pages": text_pages, "scan_text_pages": scan_text, "scan_ocr_pages": scan_ocr,
            "producer": (meta.get("producer") or "")[:60], "creator": (meta.get("creator") or "")[:60], "chars": chars, "vi_letters": vil}


def run(data_root: Path, jobs: int = 8, limit: int | None = None) -> list[dict]:
    """Đo mọi checkpoint giáo trình song song (`jobs` tiến trình), ghi CSV vào processed/giao_trinh_scan_layer/docs.csv, trả về danh sách dict (đã bỏ `skip`)."""
    ckpts = sorted((data_root / "interim/giao_trinh_text").glob("*.json"))[:limit]
    with ProcessPoolExecutor(jobs) as ex:
        rows = list(ex.map(survey_doc, [(str(p), str(data_root)) for p in ckpts], chunksize=4))
    ok = [r for r in rows if "skip" not in r]
    for r in ok:
        r["scan_share"] = r["scan_text_pages"] / r["text_pages"] if r["text_pages"] else 0.0
        r["is_vi"] = r["vi_letters"] >= 20 and r["vi_letters"] / max(r["chars"], 1) >= 0.01
    out = data_root / "processed/giao_trinh_scan_layer"
    out.mkdir(parents=True, exist_ok=True)
    fields = ["scan_share", "is_vi", "nganh", "mon", "file", "pages", "text_pages", "scan_text_pages", "scan_ocr_pages", "producer", "creator", "chars",
              "vi_letters", "sha256"]
    with (out / "docs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in sorted(ok, key=lambda r: -r["scan_share"]):
            w.writerow({**r, "scan_share": f"{r['scan_share']:.3f}"})
    return rows


def render(rows: list[dict], top: int = 40, min_share: float = 0.5) -> str:
    """Báo cáo: số tài liệu theo tỷ lệ trang "scan có lớp chữ", producer của nhóm đó (tiếng Việt / còn lại), và `top` cuốn tiếng Việt nhiều trang nhất."""
    ok = [r for r in rows if "skip" not in r]
    skipped = Counter(r["skip"] for r in rows if "skip" in r)
    L = [f"Đo {len(ok)} PDF; bỏ qua {sum(skipped.values())}: {dict(skipped)}"]
    bins = [(0.0, 0.01), (0.01, 0.2), (0.2, 0.5), (0.5, 0.8), (0.8, 1.01)]
    L.append("\n== Tỷ lệ trang chữ là 'ảnh phủ kín + lớp chữ dài' (scan_share) ==")
    for vi in (True, False):
        L.append("tiếng Việt:" if vi else "không phải tiếng Việt:")
        for lo, hi in bins:
            ds = [r for r in ok if r["is_vi"] == vi and lo <= r["scan_share"] < hi]
            L.append(f"  [{lo:.2f}, {min(hi, 1.0):.2f}]  {len(ds):4d} cuốn  {sum(r['text_pages'] for r in ds):7,d} trang chữ  {sum(r['chars'] for r in ds):12,d} ký tự")
    sus = [r for r in ok if r["is_vi"] and r["scan_share"] >= min_share]
    L.append(f"\n== Cuốn tiếng Việt có scan_share >= {min_share}: {len(sus)} cuốn, {sum(r['text_pages'] for r in sus):,} trang chữ ==")
    prod = Counter((r["producer"] or "(trống)", r["creator"] or "(trống)") for r in sus)
    for (p, c), n in prod.most_common(15):
        L.append(f"  {n:4d}  producer={p!r}  creator={c!r}")
    L.append("\n== Cuốn tiếng Việt nhiều trang nhất trong nhóm đó ==")
    for r in sorted(sus, key=lambda r: -r["text_pages"])[:top]:
        L.append(f"{r['scan_share']:.2f}  {r['text_pages']:4d} trang  {r['sha256'][:10]}  {r['nganh']} / {r['mon']} / {Path(r['file']).name}  [{r['producer']} | {r['creator']}]")
    return "\n".join(L)
