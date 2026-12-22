"""
Kiểm tra stop_server tắt cả nhóm tiến trình của server, không để tiến trình con mồ côi giữ GPU.

Mô phỏng sự cố 2026-12-16: vLLM có tiến trình API và tiến trình con EngineCore; trước đây chỉ tiến trình API bị giết,
EngineCore sống tiếp và giữ ~21 GB mỗi GPU.
"""

import os
import subprocess
import sys
import time

import pytest

from vi_corpus.ocr_bakeoff.engines import stop_server

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="cần nhóm tiến trình POSIX")


def _alive(pid: int) -> bool:
    """True nếu tiến trình pid còn chạy (zombie coi như đã chết)."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[2] != "Z"
    except FileNotFoundError:
        return False


def _spawn(tmp_path, child_ignores_term: bool) -> tuple[subprocess.Popen, int]:
    """Dựng 'server' giả: bash cha + một tiến trình con sleep (tuỳ chọn lờ SIGTERM như EngineCore đang bận)."""
    pid_file = tmp_path / "child.pid"
    trap = 'trap "" TERM; ' if child_ignores_term else ""
    script = f'({trap}exec sleep 300) & echo $! > {pid_file}; wait'
    proc = subprocess.Popen(["bash", "-c", script], start_new_session=True)
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        time.sleep(0.05)
    return proc, int(pid_file.read_text())


@pytest.mark.parametrize("child_ignores_term", [False, True])
def test_stop_server_kills_child_processes(tmp_path, child_ignores_term):
    """Sau stop_server, cả tiến trình cha lẫn tiến trình con đều đã tắt."""
    proc, child = _spawn(tmp_path, child_ignores_term)
    assert _alive(child)
    stop_server(proc)
    for _ in range(100):
        if not _alive(child):
            break
        time.sleep(0.05)
    assert proc.poll() is not None
    assert not _alive(child)


def test_stop_server_on_already_dead_group(tmp_path):
    """Gọi stop_server khi server đã tắt hẳn không báo lỗi."""
    proc = subprocess.Popen(["true"], start_new_session=True)
    proc.wait()
    stop_server(proc)
    assert os.path.exists("/proc")
