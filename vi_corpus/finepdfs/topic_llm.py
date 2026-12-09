"""
Gán nhãn chủ đề bằng LLM trên đội server vLLM (F2 bước 2 và tầng 2, docs/design/FinePDFs.md mục 5.4; NS-26).

Mỗi văn bản một yêu cầu (prompt hệ thống dài giống nhau nên prefix cache của vLLM dùng được), `threads_per_server` luồng cho mỗi server, client chọn server
rảnh nhất (VllmFleet.chat), nên 4 GPU được dùng đều. Kết quả ghi nối tiếp ra JSONL (một dòng một id, flush liên tục): `kill -9` rồi chạy lại chỉ làm nốt id còn thiếu.
Đáp án sai định dạng được hỏi lại một lần, vẫn sai thì ghi nhãn `khac` kèm cờ `parse_error` (NS-26).
"""

import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.finepdfs.topic_labels import ANSWER_SCHEMA, KEEP_LABELS, build_messages, parse_answer, prompt_hash
from vi_corpus.finepdfs.vllm_fleet import VllmFleet

logger = logging.getLogger("vi_corpus")

ABORT_AFTER = 200  # đủ ngần này yêu cầu mà tỉ lệ lỗi mạng / server vượt ABORT_FRACTION thì dừng (server chết hẳn)
ABORT_FRACTION = 0.2
THINK_MAX_TOKENS = 4096  # tầng kiểm lại có suy nghĩ: trung bình ~560 token, 1500 làm cắt ~1% (đo 2026-12-04)


def read_done(path: Path, ph: str | None = None) -> set[str]:
    """Id đã có nhãn trong file JSONL (bỏ qua dòng cuối ghi dở); có `ph` thì chỉ tính nhãn của đúng prompt đó (đổi prompt thì gán lại)."""
    done: set[str] = set()
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                if ph is None or r.get("prompt_hash") == ph:
                    done.add(r["id"])
            except (ValueError, KeyError):
                continue
    return done


def read_labels(path: Path) -> list[dict]:
    """Mọi dòng nhãn hợp lệ của file JSONL (id lặp thì lấy dòng cuối)."""
    rows: dict[str, dict] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
                rows[r["id"]] = r
            except (ValueError, KeyError):
                continue
    return list(rows.values())


def label_docs(fleet: VllmFleet, docs: list[dict], out_path: Path, model: str, threads_per_server: int = 64, think: bool = False,
               fallback: dict[str, dict] | None = None) -> dict[str, int]:
    """
    Gán nhãn cho `docs` (mỗi doc: id, host, token_count, head, mid), ghi nối vào `out_path`, bỏ qua id đã có nhãn của prompt hiện tại.

    Args:
        think:    Gọi mô hình ở chế độ suy nghĩ (tầng kiểm lại).
        fallback: {id: dòng nhãn tầng đầu}; đáp án hỏng sau hai lần hỏi thì giữ nhãn tầng đầu (cờ `verify_error`) thay vì `khac`.

    Returns:
        {"total", "skipped" (đã có), "labeled", "parse_error", "failed" (lỗi server, sẽ làm lại ở lần chạy sau)}.

    Raises:
        RuntimeError: tỉ lệ yêu cầu lỗi quá cao (server chết).
    """
    ph = prompt_hash()
    done = read_done(out_path, ph)
    todo = [d for d in docs if d["id"] not in done]
    stats = {"total": len(docs), "skipped": len(docs) - len(todo), "labeled": 0, "parse_error": 0, "failed": 0}
    if not todo:
        return stats
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    abort = threading.Event()  # đặt khi server chết: các luồng còn lại bỏ việc ngay thay vì chờ hết hàng đợi
    t0 = time.time()
    fh = open(out_path, "a", encoding="utf-8")  # noqa: SIM115 — đóng ở cuối hàm

    def one(d: dict) -> None:
        """Gán nhãn một văn bản (hỏi lại một lần nếu đáp án sai định dạng) và ghi một dòng."""
        if abort.is_set():
            return
        msgs = build_messages(d.get("host") or "", d.get("token_count"), d.get("head") or "", d.get("mid") or "")
        kw = {"schema": ANSWER_SCHEMA, "think": True, "max_tokens": THINK_MAX_TOKENS} if think else {"schema": ANSWER_SCHEMA}
        try:
            label, conf, reason, ok = parse_answer(fleet.chat(msgs, **kw))
            if not ok:
                if think:
                    kw["max_tokens"] = 2 * THINK_MAX_TOKENS  # temperature 0: hỏi lại y hệt thì hỏng y hệt
                label, conf, reason, ok = parse_answer(fleet.chat(msgs, **kw))
        except RuntimeError as exc:
            with lock:
                stats["failed"] += 1
                if stats["failed"] >= ABORT_AFTER and stats["failed"] > ABORT_FRACTION * (stats["labeled"] + stats["failed"]):
                    abort.set()
                    raise RuntimeError(f"LLM lỗi {stats['failed']} / {stats['labeled'] + stats['failed']} yêu cầu: {exc}") from exc
            return
        row = {"id": d["id"], "label": label, "confidence": conf, "reason": reason, "parse_error": not ok, "model": model, "prompt_hash": ph}
        first = (fallback or {}).get(d["id"])
        if first is not None:
            row["first_label"] = first["label"]
            if not ok:
                row.update(label=first["label"], confidence=first["confidence"], reason=first.get("reason", ""), parse_error=False, verify_error=True)
        with lock:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            stats["labeled"] += 1
            stats["parse_error"] += not ok
            n = stats["labeled"]
            if n % 500 == 0:
                rate = n / max(time.time() - t0, 1e-9)
                logger.info("[label] %d/%d (%.1f văn bản/giây, còn ~%.0f phút)", n, len(todo), rate, (len(todo) - n) / max(rate, 1e-9) / 60)

    try:
        with ThreadPoolExecutor(max_workers=threads_per_server * len(fleet.urls)) as pool:
            list(pool.map(one, todo))
    finally:
        fh.close()
    return stats


def split_for_verify(first_path: Path, out_path: Path) -> dict[str, dict]:
    """
    Chuẩn bị tầng kiểm lại: chép nguyên nhãn tầng đầu thuộc nhóm BỎ sang `out_path`, trả về {id: dòng} của nhãn nhóm GIỮ còn phải kiểm.

    Chỉ nhìn nhãn của prompt hiện tại; id đã có trong `out_path` thì bỏ qua (chạy lại được).
    """
    ph = prompt_hash()
    done = read_done(out_path, ph)
    todo = [r for r in read_labels(first_path) if r.get("prompt_hash") == ph and r["id"] not in done]
    drop = [r for r in todo if r["label"] not in KEEP_LABELS]
    if drop:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "a", encoding="utf-8") as fh:
            fh.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in drop)
    return {r["id"]: r for r in todo if r["label"] in KEEP_LABELS}


def export_labels(jsonl_path: Path, out_path: Path, extra: dict | None = None) -> int:
    """Đổi file nhãn JSONL sang parquet (id, label, confidence, reason, parse_error, model, prompt_hash [+ cột hằng `extra`]). Trả về số dòng."""
    rows = read_labels(jsonl_path)
    if extra:
        for r in rows:
            r.update(extra)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    pq.write_table(pa.Table.from_pylist(rows), tmp)
    tmp.replace(out_path)
    return len(rows)
