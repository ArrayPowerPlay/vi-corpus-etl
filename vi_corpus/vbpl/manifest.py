"""
Nhật ký `raw/vbpl/manifest.jsonl` (V-07): mỗi lần thử một văn bản ghi thêm một dòng JSON.

File chỉ ghi thêm (append) nên `kill -9` giữa chừng cùng lắm làm hỏng dòng cuối, và dòng hỏng bị bỏ qua khi đọc.
Với mỗi cặp (`kind`, `id`) dòng **cuối cùng** là trạng thái hiện hành. `kind` là `doc` (JSON gateway), `pdf`,
`ssr` (trang SSR dự phòng) hoặc `ssr_check` (đối chiếu 1%).

Trạng thái (`status`) của `doc`: ok, gone (400 văn bản không tồn tại), empty_data, persistent_error (5xx sau khi thử lại),
bad_json, net_error, rate_limited, http_<mã>. `TERMINAL` là các trạng thái không thử lại khi chạy tiếp.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

TERMINAL = frozenset({"ok", "gone", "empty_data", "persistent_error", "file_missing", "ssr_404", "match", "mismatch",
                      "no_initial_doc"})


def now_iso() -> str:
    """Thời điểm hiện tại theo UTC, định dạng ISO 8601 tới giây."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Manifest:
    """Ghi thêm dòng vào manifest (an toàn giữa các luồng) và đọc lại trạng thái hiện hành."""

    def __init__(self, path: Path):
        """Mở (tạo nếu chưa có) manifest tại `path`."""
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        needs_newline = False
        if path.exists() and path.stat().st_size:
            with open(path, "rb") as f:  # dòng cuối dở (kill -9) không có xuống dòng: tách ra để không dính dòng mới
                f.seek(-1, 2)
                needs_newline = f.read(1) != b"\n"
        self._f = open(path, "a", encoding="utf-8")  # noqa: SIM115 — giữ mở suốt lần chạy
        if needs_newline:
            self._f.write("\n")
            self._f.flush()

    def append(self, rec: dict) -> None:
        """Ghi một dòng, đẩy xuống đĩa ngay để mất tiến trình đột ngột không mất kết quả đã báo xong."""
        line = json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self._lock:
            self._f.write(line)
            self._f.flush()

    def close(self) -> None:
        """Đóng file."""
        with self._lock:
            self._f.close()


def load_latest(path: Path) -> dict[tuple[str, str], dict]:
    """Đọc manifest, trả về `{(kind, id): dòng cuối}`; bỏ qua dòng không phải JSON hợp lệ."""
    latest: dict[tuple[str, str], dict] = {}
    if not path.exists():
        return latest
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                rec = json.loads(line)
                latest[(rec["kind"], rec["id"])] = rec
            except (ValueError, KeyError, TypeError):
                continue  # dòng cuối có thể dở do kill -9
    return latest
