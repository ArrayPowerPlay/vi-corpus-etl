"""
Xem trực tiếp chất lượng dữ liệu giáo trình: lấy mẫu đoạn từ một run pipeline, in kèm nguồn gốc và trang PDF để đối chiếu bằng mắt.

Mỗi đoạn (chunk) trong `<run>/05_dedup.parquet` (cả đoạn giữ và đoạn bị loại, có `status` và `reason_codes`) được nối ngược về:
- file gốc: `<data-root>/raw/giao_trinh/<source_path>` (mở bằng trình đọc PDF để so);
- checkpoint trích text: `<data-root>/interim/giao_trinh_text/<sha256 file>.json`, tìm ra TRANG chứa đoạn đó (khớp theo vài chuỗi ngắn lấy từ đoạn)
  và cách trang đó được đọc (`text` = lớp chữ, `tcvn3`, `ocr_vlm` ...).
`doc_id` có dạng `giao_trinh:<sha1(sha256 file)[:10]>:0#c<k>`, nên checkpoint được tìm bằng cách băm tên các file trong thư mục checkpoint.
Lưu ý: checkpoint là bản trích MỚI NHẤT. Với run cũ (trước khi OCR), trang lớp chữ hỏng đã bị thay bằng OCR nên có thể "không tìm thấy trang":
đó thường là dấu hiệu trang đã được trích lại, không phải lỗi của công cụ này.
"""

import hashlib
import json
import random
from pathlib import Path

import pyarrow.parquet as pq

TEXT_DIR = "interim/giao_trinh_text"  # trùng vi_corpus.giao_trinh.extract.TEXT_DIR (không import để chạy được không cần các thư viện OCR)
RAW_DIR = "raw/giao_trinh"
LIGHT_COLUMNS = ["doc_id", "parent_doc_id", "source_path", "status", "quality_band", "quality_score", "reason_codes",
                 "language", "token_count", "dup_of", "meta"]


def checkpoint_index(data_root: Path) -> dict[str, Path]:
    """Bảng `băm 10 ký tự của sha256 file -> đường dẫn checkpoint`, dựng chỉ từ tên file (không đọc nội dung)."""
    return {hashlib.sha1(p.stem.encode("utf-8")).hexdigest()[:10]: p for p in (data_root / TEXT_DIR).glob("*.json")}


def _norm(text: str) -> str:
    """Gộp mọi khoảng trắng thành một dấu cách để so chuỗi không phụ thuộc ngắt dòng."""
    return " ".join((text or "").split())


def find_pages(pages: list[dict], chunk_text: str, probe: int = 40) -> list[int]:
    """
    Số trang (tính từ 1) của checkpoint có chứa đoạn `chunk_text`, khớp theo ba chuỗi ngắn (đầu, giữa, cuối đoạn).

    Bước làm sạch / xoá dòng lặp có thể làm lệch ký tự nên thử lần lượt từng chuỗi; trả về kết quả của chuỗi đầu tiên có trang khớp,
    danh sách rỗng nếu cả ba đều không thấy.
    """
    body = _norm(chunk_text)
    if len(body) < probe:
        probes = [body] if body else []
    else:
        mid = len(body) // 2
        probes = [body[:probe], body[mid:mid + probe], body[-probe:]]
    normed = [_norm(p.get("text", "")) for p in pages]
    for snippet in probes:
        hits = [i + 1 for i, t in enumerate(normed) if snippet in t]
        if hits:
            return hits
    return []


def select_chunks(run_dir: Path, status: str = "kept", language: str | None = None, band: str | None = None,
                  nganh: str | None = None, reason: str | None = None, contains: str | None = None,
                  n: int = 5, seed: int = 42) -> list[str]:
    """
    Chọn ngẫu nhiên (cố định theo `seed`) tối đa `n` doc_id của đoạn thoả mọi điều kiện.

    status: "kept", "rejected:quality", "rejected:duplicate" hoặc "all". reason: một mã trong `reason_codes`. nganh: so khớp đúng
    tên ngành trong meta. contains: chuỗi con phải có trong text (đọc cột text theo lô, không nạp cả bảng).
    """
    path = run_dir / "05_dedup.parquet"
    table = pq.read_table(path, columns=LIGHT_COLUMNS)
    cols = {c: table.column(c).to_pylist() for c in LIGHT_COLUMNS}
    ok = []
    for i, doc_id in enumerate(cols["doc_id"]):
        if status != "all" and cols["status"][i] != status:
            continue
        if language and cols["language"][i] != language:
            continue
        if band and cols["quality_band"][i] != band:
            continue
        if reason and reason not in (cols["reason_codes"][i] or []):
            continue
        if nganh and (json.loads(cols["meta"][i]).get("nganh") if cols["meta"][i] else None) != nganh:
            continue
        ok.append(doc_id)
    if contains:
        wanted, ok_set, ok = set(), set(ok), []
        for batch in pq.ParquetFile(path).iter_batches(batch_size=2000, columns=["doc_id", "text"]):
            for doc_id, text in zip(batch["doc_id"].to_pylist(), batch["text"].to_pylist()):
                if doc_id in ok_set and contains in (text or ""):
                    ok.append(doc_id)
    random.Random(seed).shuffle(ok)
    return ok[:n]


def raw_path(data_root: Path, source_path: str) -> Path:
    """Đường dẫn tệp gốc: `source_path` trong dữ liệu thật đã gồm `raw/giao_trinh/` (tính từ data-root); dạng ngắn thì ghép thêm RAW_DIR."""
    return data_root / source_path if source_path.startswith(RAW_DIR) else data_root / RAW_DIR / source_path


def describe_chunk(run_dir: Path, data_root: Path, doc_id: str, index: dict[str, Path], max_chars: int = 1200) -> str:
    """Khối văn bản mô tả một đoạn: trạng thái, lý do, nguồn gốc, trang khớp trong checkpoint, và nội dung (cắt tại `max_chars`)."""
    path = run_dir / "05_dedup.parquet"
    row = pq.read_table(path, columns=LIGHT_COLUMNS + ["text"], filters=[("doc_id", "=", doc_id)]).to_pylist()[0]
    meta = json.loads(row["meta"]) if row["meta"] else {}
    parent_hash = row["parent_doc_id"].split(":")[1]
    ckpt = index.get(parent_hash)
    pages_info = "không có checkpoint"
    if ckpt is not None:
        done = json.loads(ckpt.read_text(encoding="utf-8"))
        pages = done.get("pages", [])
        hits = find_pages(pages, row["text"])
        if hits:
            shown = ", ".join(f"{p} ({pages[p - 1].get('method')})" for p in hits[:6])
            pages_info = f"trang {shown}" + (" ..." if len(hits) > 6 else "")
        else:
            pages_info = "không tìm thấy trang khớp (trang có thể đã được trích lại bằng OCR sau run này)"
    text = row["text"] or ""
    shown_text = text if len(text) <= max_chars else text[:max_chars] + f"\n... (cắt, còn {len(text) - max_chars} ký tự)"
    return "\n".join([
        f"doc_id   : {doc_id}",
        f"trạng thái: {row['status']}  band {row['quality_band']} ({row['quality_score']})  ngôn ngữ {row['language']}  {row['token_count']} token",
        f"lý do    : {', '.join(row['reason_codes'] or []) or '-'}" + (f"   trùng với {row['dup_of']}" if row.get("dup_of") else ""),
        f"ngành/môn: {meta.get('nganh')} / {meta.get('mon')}   định dạng {meta.get('format')}   {meta.get('pages')} trang",
        f"file gốc : {raw_path(data_root, row['source_path'])}",
        f"khớp     : {pages_info}",
        "--- nội dung đoạn ---", shown_text, ""])
