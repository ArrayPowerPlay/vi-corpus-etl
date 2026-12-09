"""
Một đội server vLLM, mỗi server giữ một (hoặc `gpus_per_server`) GPU, và một client chia yêu cầu cho các server (NS-26: LLM gán nhãn chạy local trên 4×A100).

- Tận dụng 4 GPU: 4 server độc lập (mỗi cái một bản mô hình, `--gpus-per-server 1`, mô hình 8B bf16 ~16 GB vừa A100 40 GB) hoặc 2 server TP2 cho mô hình lớn
  (Qwen3-30B-A3B, `--gpus-per-server 2`). Client chọn server đang rảnh nhất (ít yêu cầu chạy dở nhất), nên server nhanh nhận nhiều hơn.
- Server là tiến trình con có PDEATHSIG: tiến trình cha chết (kể cả `kill -9`) thì server tự tắt, không để lại GPU bị giữ.
- Đã có server chạy sẵn thì truyền `endpoints=[...]` (không dựng, không tắt).
- Trả lời cố định bằng `response_format` json_schema nếu server hỗ trợ; server báo 400 thì tắt tính năng này cho cả đội và chạy lại yêu cầu.
"""

import atexit
import ctypes
import logging
import os
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from vi_corpus.ocr_bakeoff.engines import stop_server, wait_ready

logger = logging.getLogger("vi_corpus")

SERVED_NAME = "topic-llm"
READY_TIMEOUT = 3600  # lần đầu phải tải trọng số + biên dịch
PR_SET_PDEATHSIG = 1


def _die_with_parent() -> None:
    """Chạy trong tiến trình con trước exec: yêu cầu hệ điều hành gửi SIGTERM cho nó khi tiến trình cha chết (Linux)."""
    try:
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
    except OSError:
        pass


def prefetch_model(model: str) -> None:
    """Tải trọng số về cache HF một lần ở tiến trình cha (tránh nhiều server cùng tải một mô hình); đường dẫn local thì bỏ qua."""
    if os.path.isdir(model):
        return
    from huggingface_hub import snapshot_download

    logger.info("Tải trước mô hình %s (nếu chưa có trong cache HF)", model)
    snapshot_download(model, allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.tiktoken"])


class VllmFleet:
    """
    Đội server vLLM + client cân tải. Dùng như context manager: `with VllmFleet(...) as fleet: fleet.chat(messages)`.

    Args:
        model:           Tên / đường dẫn mô hình (vd "Qwen/Qwen3-8B").
        gpus:            Danh sách GPU được dùng.
        gpus_per_server: 1 = mỗi GPU một server; 2 = mỗi cặp GPU một server (tensor parallel 2).
        base_port:       Cổng của server đầu; server k dùng base_port + k.
        vllm_bin:        Lệnh vLLM (mặc định "vllm", cần `source /home/jovyan/dinh/env.sh`).
        log_dir:         Thư mục ghi log từng server (`vllm_<k>.log`).
        endpoints:       Danh sách URL gốc (vd "http://host:8200/v1") của server chạy sẵn; có thì không dựng server.
    """

    def __init__(self, model: str, gpus: list[int], gpus_per_server: int = 1, base_port: int = 8200, vllm_bin: str = "vllm",
                 log_dir: Path | None = None, max_model_len: int = 8192, gpu_mem: float = 0.90, max_num_seqs: int = 128,
                 endpoints: list[str] | None = None, extra_args: tuple[str, ...] = ()) -> None:
        """Lưu cấu hình; chưa dựng gì (xem start)."""
        if gpus_per_server < 1 or (not endpoints and len(gpus) % gpus_per_server):
            raise ValueError(f"{len(gpus)} GPU không chia hết cho gpus_per_server={gpus_per_server}")
        self.model, self.gpus, self.gpus_per_server, self.base_port = model, gpus, gpus_per_server, base_port
        self.vllm_bin, self.log_dir = vllm_bin, log_dir
        self.max_model_len, self.gpu_mem, self.max_num_seqs, self.extra_args = max_model_len, gpu_mem, max_num_seqs, extra_args
        self.urls: list[str] = list(endpoints or [])
        self._external = bool(endpoints)
        self.procs: list[subprocess.Popen] = []
        self._inflight: list[int] = []
        self._lock = threading.Lock()
        self._local = threading.local()
        self._schema_ok = True

    # ---- vòng đời -------------------------------------------------------------------------------------------------------------
    def command(self, k: int, group: list[int]) -> list[str]:
        """Lệnh dựng server thứ k trên nhóm GPU `group`."""
        cmd = [self.vllm_bin, "serve", self.model, "--port", str(self.base_port + k), "--served-model-name", SERVED_NAME,
               "--max-model-len", str(self.max_model_len), "--gpu-memory-utilization", str(self.gpu_mem), "--max-num-seqs", str(self.max_num_seqs),
               "--enable-prefix-caching", "--dtype", "bfloat16"]
        if len(group) > 1:
            cmd += ["--tensor-parallel-size", str(len(group))]
        return cmd + list(self.extra_args)

    def start(self) -> "VllmFleet":
        """Dựng mọi server (song song) và chờ sẵn sàng; không làm gì nếu dùng endpoints có sẵn."""
        if not self._external:
            prefetch_model(self.model)
            if self.log_dir:
                self.log_dir.mkdir(parents=True, exist_ok=True)
            groups = [self.gpus[i:i + self.gpus_per_server] for i in range(0, len(self.gpus), self.gpus_per_server)]
            atexit.register(self.stop)
            for k, group in enumerate(groups):
                env = dict(os.environ, CUDA_VISIBLE_DEVICES=",".join(map(str, group)))
                env.setdefault("VLLM_USE_FLASHINFER_SAMPLER", "0")  # như ocr_bakeoff: tránh biên dịch JIT FlashInfer cần ninja + nvcc
                log = open((self.log_dir or Path(".")) / f"vllm_{k}.log", "ab")  # noqa: SIM115 — đóng khi server tắt
                cmd = self.command(k, group)
                logger.info("Dựng server %d trên GPU %s: %s", k, group, " ".join(cmd))
                self.procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True, preexec_fn=_die_with_parent))
                self.urls.append(f"http://127.0.0.1:{self.base_port + k}/v1")
            try:
                with ThreadPoolExecutor(max_workers=len(self.procs)) as pool:
                    list(pool.map(lambda a: wait_ready(a[0], timeout=READY_TIMEOUT, proc=a[1]), zip(self.urls, self.procs)))
            except BaseException:
                self.stop()  # `with` không gọi __exit__ khi __enter__ lỗi: tắt các server đã dựng, không để GPU bị giữ
                raise
        self._inflight = [0] * len(self.urls)
        logger.info("Đội vLLM sẵn sàng: %d server (%s)", len(self.urls), ", ".join(self.urls))
        return self

    def stop(self) -> None:
        """Tắt mọi server do đội này dựng (idempotent)."""
        for p in self.procs:
            stop_server(p)
        self.procs = []

    def __enter__(self) -> "VllmFleet":
        """Dựng server khi vào khối with."""
        return self.start()

    def __exit__(self, *exc) -> None:
        """Tắt server khi ra khỏi khối with."""
        self.stop()

    # ---- client ---------------------------------------------------------------------------------------------------------------
    def _session(self) -> requests.Session:
        """Phiên HTTP riêng của luồng hiện tại (requests.Session không an toàn khi dùng chung giữa luồng)."""
        if not hasattr(self._local, "s"):
            self._local.s = requests.Session()
        return self._local.s

    def _acquire(self, avoid: set[int]) -> int:
        """Chọn server ít yêu cầu chạy dở nhất (tránh các server vừa lỗi nếu còn lựa chọn khác) và đánh dấu một yêu cầu chạy dở."""
        with self._lock:
            order = sorted(range(len(self.urls)), key=lambda i: (i in avoid, self._inflight[i]))
            self._inflight[order[0]] += 1
            return order[0]

    def _release(self, i: int) -> None:
        """Trả lại một yêu cầu chạy dở của server i."""
        with self._lock:
            self._inflight[i] -= 1

    def chat(self, messages: list[dict], max_tokens: int = 120, schema: dict | None = None, timeout: float = 600, attempts: int = 3,
             think: bool = False) -> str:
        """
        Gửi một hội thoại, trả về nội dung trả lời (temperature 0).

        Args:
            schema: JSON schema của đáp án (response_format); None hoặc server không hỗ trợ thì trả lời tự do.
            think:  Bật chế độ suy nghĩ của Qwen3 (tầng kiểm lại); chỉ trả phần sau `</think>`, không dùng schema. Suy nghĩ bị cắt vì hết
                    max_tokens thì trả chuỗi rỗng (người gọi coi là đáp án hỏng).
            attempts: Số lần thử (mỗi lần ưu tiên server khác khi lỗi mạng / 5xx).

        Raises:
            RuntimeError: hết số lần thử.
        """
        last: Exception | None = None
        avoid: set[int] = set()
        for _ in range(attempts):
            i = self._acquire(avoid)
            body = {"model": SERVED_NAME, "messages": messages, "max_tokens": max_tokens, "temperature": 0.0,
                    "chat_template_kwargs": {"enable_thinking": think}}
            if schema is not None and self._schema_ok and not think:
                body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema, "strict": True}}
            try:
                r = self._session().post(f"{self.urls[i]}/chat/completions", json=body, timeout=timeout)
                if r.status_code == 400 and "response_format" in body:
                    logger.warning("Server %s từ chối response_format (%s): tắt json_schema cho cả đội", self.urls[i], r.text[:200])
                    self._schema_ok = False
                    last = RuntimeError(r.text[:200])
                    continue
                if r.status_code >= 500:
                    raise requests.RequestException(f"HTTP {r.status_code}: {r.text[:200]}")
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"] or ""
                if think:
                    return content.rsplit("</think>", 1)[1] if "</think>" in content else ""
                return content
            except requests.RequestException as exc:
                last = exc
                avoid.add(i)
                time.sleep(1)
            finally:
                self._release(i)
        raise RuntimeError(f"vLLM lỗi sau {attempts} lần thử: {last}")
