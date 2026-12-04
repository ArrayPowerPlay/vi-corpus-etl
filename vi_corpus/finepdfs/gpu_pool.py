"""
Chạy một danh sách việc trên nhiều GPU: mỗi GPU một tiến trình riêng (CUDA_VISIBLE_DEVICES đặt TRƯỚC khi nạp torch), các tiến trình lấy việc từ một
hàng đợi chung nên GPU nhanh làm nhiều việc hơn (cân tải động, không chia cứng 1/4).

Hợp đồng worker: một lớp `Worker(**init_kwargs)` nạp mô hình ở `__init__` (một lần mỗi GPU) và `__call__(task: dict) -> dict` xử lý một việc.
Worker được chỉ bằng chuỗi "module:Class" để tiến trình con (spawn) tự nhập, không pickle mô hình. Việc phải idempotent (ghi kết quả nguyên tử ra file
của riêng nó) và người gọi lọc bỏ việc đã xong trước khi đưa vào, nên `kill -9` giữa chừng rồi chạy lại chỉ làm nốt phần còn thiếu.
Một việc lỗi không dừng các việc khác; hết việc thì ném RuntimeError liệt kê các việc lỗi. Worker không nạp được (thiếu GPU, hết RAM GPU ...) dừng cả pool ngay.
"""

import importlib
import logging
import multiprocessing as mp
import os
import queue
import subprocess
import time
import traceback

logger = logging.getLogger("vi_corpus")

POLL_SECONDS = 20
PROGRESS_EVERY = 25


def detect_gpus() -> list[int]:
    """Chỉ số các GPU thấy được bằng nvidia-smi (không nạp torch ở tiến trình cha); rỗng nếu không có."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"], capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(x) for x in out.stdout.split() if x.strip().isdigit()]


def parse_gpus(text: str | None) -> list[int]:
    """Đọc "0,1,2,3" thành danh sách; None / rỗng thì dùng mọi GPU phát hiện được (lỗi nếu không có GPU nào)."""
    if text:
        return [int(x) for x in text.split(",") if x.strip()]
    gpus = detect_gpus()
    if not gpus:
        raise RuntimeError("Không thấy GPU nào (nvidia-smi); truyền --gpus nếu chủ ý")
    return gpus


def _entry(gpu: int, worker_spec: str, init_kwargs: dict, task_q, result_q) -> None:
    """Điểm vào của tiến trình con: gán GPU, dựng worker, rồi xử lý việc cho tới khi gặp None."""
    os.environ["CUDA_VISIBLE_DEVICES"] = str(gpu)
    try:
        module, cls = worker_spec.split(":")
        worker = getattr(importlib.import_module(module), cls)(**init_kwargs)
    except BaseException:  # noqa: BLE001 — báo cho tiến trình cha mọi lý do không dựng được worker
        result_q.put(("fatal", gpu, None, traceback.format_exc()))
        return
    result_q.put(("ready", gpu, None, None))
    while True:
        task = task_q.get()
        if task is None:
            return
        try:
            result_q.put(("ok", gpu, task.get("name"), worker(task)))
        except Exception:  # noqa: BLE001 — một việc lỗi không được làm chết GPU
            result_q.put(("err", gpu, task.get("name"), traceback.format_exc()))


def run_on_gpus(worker_spec: str, init_kwargs: dict, tasks: list[dict], gpus: list[int], label: str = "gpu") -> list[dict]:
    """
    Chạy `tasks` trên các GPU `gpus` (mỗi GPU một tiến trình worker), trả về kết quả của các việc theo thứ tự hoàn thành.

    Mỗi task là dict có khoá "name" (tên việc, dùng trong log và danh sách lỗi).

    Raises:
        RuntimeError: worker không dựng được, tiến trình con chết giữa chừng, hoặc có việc lỗi (nêu tên và traceback đầu).
    """
    if not tasks:
        return []
    if not gpus:
        raise ValueError("Không có GPU nào để chạy")
    ctx = mp.get_context("spawn")
    task_q, result_q = ctx.Queue(), ctx.Queue()
    for t in tasks:
        task_q.put(t)
    n = min(len(gpus), len(tasks))
    for _ in range(n):
        task_q.put(None)
    procs = [ctx.Process(target=_entry, args=(g, worker_spec, init_kwargs, task_q, result_q), name=f"{label}-gpu{g}", daemon=True) for g in gpus[:n]]
    for p in procs:
        p.start()
    results: list[dict] = []
    errors: list[tuple[str, str]] = []
    per_gpu: dict[int, int] = {}
    t0 = time.time()
    ready = 0
    try:
        while len(results) + len(errors) < len(tasks):
            try:
                kind, gpu, name, payload = result_q.get(timeout=POLL_SECONDS)
            except queue.Empty:
                # Tiến trình thoát với mã khác 0 (bị OOM-kill, segfault ...) làm mất việc đang giữ: dừng ngay để người dùng chạy lại phần còn thiếu.
                crashed = [f"{p.name} (mã {p.exitcode})" for p in procs if not p.is_alive() and p.exitcode not in (0, None)]
                if crashed:
                    raise RuntimeError(f"[{label}] tiến trình GPU chết giữa chừng, còn {len(tasks) - len(results) - len(errors)} việc chưa xong: {crashed}") from None
                continue
            if kind == "fatal":
                raise RuntimeError(f"[{label}] worker GPU {gpu} không dựng được:\n{payload}")
            if kind == "ready":
                ready += 1
                logger.info("[%s] GPU %d sẵn sàng (%d/%d)", label, gpu, ready, n)
            elif kind == "ok":
                results.append(payload)
                per_gpu[gpu] = per_gpu.get(gpu, 0) + 1
                done = len(results) + len(errors)
                if done % PROGRESS_EVERY == 0 or done == len(tasks):
                    rate = done / max(time.time() - t0, 1e-9)
                    logger.info("[%s] %d/%d việc (%.2f việc/giây, còn ~%.0f phút), theo GPU %s", label, done, len(tasks), rate,
                                (len(tasks) - done) / max(rate, 1e-9) / 60, dict(sorted(per_gpu.items())))
            else:
                errors.append((str(name), payload))
                logger.error("[%s] việc %s lỗi trên GPU %d:\n%s", label, name, gpu, payload)
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
        for p in procs:
            p.join(timeout=30)
    if errors:
        raise RuntimeError(f"[{label}] {len(errors)}/{len(tasks)} việc lỗi (chạy lại cùng lệnh để làm nốt): "
                           f"{[e[0] for e in errors[:10]]}\n{errors[0][1]}")
    return results


class EchoWorker:
    """
    Worker thử: báo lại GPU mà tiến trình được cấp (CUDA_VISIBLE_DEVICES) và tự kiểm torch thấy đúng một GPU khi `check_torch`.

    Dùng cho test (không cần GPU) và để xác nhận trên server rằng mỗi tiến trình nhận một GPU riêng: `filter.py --step gpucheck`.
    """

    def __init__(self, sleep: float = 0.0, check_torch: bool = False) -> None:
        """Lưu tham số; `check_torch` nạp torch và ghi số GPU nhìn thấy."""
        self.sleep = sleep
        self.visible = os.environ.get("CUDA_VISIBLE_DEVICES")
        self.torch_gpus = None
        if check_torch:
            import torch

            self.torch_gpus = torch.cuda.device_count()

    def __call__(self, task: dict) -> dict:
        """Ngủ `sleep` giây, ném lỗi nếu task đòi (`fail`), rồi trả về GPU được cấp."""
        time.sleep(self.sleep)
        if task.get("fail"):
            raise ValueError(f"việc {task['name']} cố ý lỗi")
        return {"name": task["name"], "cuda": self.visible, "torch_gpus": self.torch_gpus, "pid": os.getpid()}
