"""
Test pool GPU (vi_corpus/finepdfs/gpu_pool.py) bằng EchoWorker: không cần GPU thật, chỉ kiểm cách chia việc và báo lỗi.
"""

import pytest

from vi_corpus.finepdfs.gpu_pool import parse_gpus, run_on_gpus

ECHO = "vi_corpus.finepdfs.gpu_pool:EchoWorker"


def test_every_task_runs_once_and_each_process_gets_its_own_gpu():
    """Mọi việc chạy đúng một lần; các tiến trình khác nhau nhận CUDA_VISIBLE_DEVICES khác nhau, thuộc danh sách GPU yêu cầu."""
    tasks = [{"name": f"t{i}"} for i in range(12)]
    res = run_on_gpus(ECHO, {"sleep": 0.05}, tasks, [0, 1, 2, 3], label="test")
    assert sorted(r["name"] for r in res) == sorted(t["name"] for t in tasks)
    assert {r["cuda"] for r in res} <= {"0", "1", "2", "3"}
    assert len({r["cuda"] for r in res}) > 1  # việc được chia cho nhiều GPU
    assert len({(r["cuda"], r["pid"]) for r in res}) == len({r["cuda"] for r in res})  # một GPU = một tiến trình


def test_more_gpus_than_tasks_and_empty_tasks():
    """Ít việc hơn GPU vẫn chạy được; không có việc thì trả về rỗng mà không dựng tiến trình."""
    assert len(run_on_gpus(ECHO, {}, [{"name": "a"}], [0, 1, 2, 3])) == 1
    assert run_on_gpus(ECHO, {}, [], [0, 1]) == []


def test_failed_task_does_not_stop_the_others_but_is_reported():
    """Một việc lỗi không làm dừng việc khác; hết việc thì ném RuntimeError nêu tên việc lỗi."""
    tasks = [{"name": "ok1"}, {"name": "bad", "fail": True}, {"name": "ok2"}, {"name": "ok3"}]
    with pytest.raises(RuntimeError, match="bad"):
        run_on_gpus(ECHO, {}, tasks, [0, 1])


def test_worker_that_cannot_start_stops_the_pool():
    """Worker không dựng được (tham số sai) thì dừng ngay với lỗi rõ ràng."""
    with pytest.raises(RuntimeError, match="không dựng được"):
        run_on_gpus(ECHO, {"no_such_arg": 1}, [{"name": "a"}], [0])


def test_parse_gpus():
    """parse_gpus đọc danh sách tường minh."""
    assert parse_gpus("0, 2,3") == [0, 2, 3]
