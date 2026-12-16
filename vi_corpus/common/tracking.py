"""
Ghi training / thí nghiệm lên MLflow của công ty (NS-107).

Cấu hình đọc từ biến môi trường, thiếu thì lấy ở `.env` gốc repo (không ghi đè biến đã có): VNPTAI_CODE (mã quản lý dự án, dùng làm tên experiment),
MLFLOW_TRACKING_URI, MLFLOW_TRACKING_USERNAME, MLFLOW_TRACKING_PASSWORD. Thiếu biến nào thì dừng ngay trước khi train, không chạy rồi mới mất log.
Đặt MLFLOW_DISABLE=1 để cố ý không ghi (test, máy không có mạng). Chỉ ghi tham số và số đo: không ghi đường dẫn, văn bản dữ liệu hay file.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED = ("VNPTAI_CODE", "MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_USERNAME", "MLFLOW_TRACKING_PASSWORD")


def numbers(data: dict, prefix: str = "", depth: int = 3) -> dict[str, float]:
    """Các giá trị số trong dict lồng nhau (tối đa `depth` tầng), khoá nối bằng dấu chấm; bỏ khoá bắt đầu bằng `_`, None và chuỗi."""
    out: dict[str, float] = {}
    for key, value in data.items():
        if str(key).startswith("_"):
            continue
        name = f"{prefix}{key}"
        if isinstance(value, dict) and depth > 1:
            out.update(numbers(value, f"{name}.", depth - 1))
        elif isinstance(value, (int, float)):
            out[name] = float(value)
    return out


@contextmanager
def mlflow_run(run_name: str, task_name: str) -> Iterator[object | None]:
    """Mở một run trong experiment VNPTAI_CODE, gắn tag `vnptai.task_name`; trả về module mlflow, hoặc None khi MLFLOW_DISABLE=1."""
    load_dotenv(REPO_ROOT / ".env", override=False)
    if os.getenv("MLFLOW_DISABLE") == "1":
        yield None
        return
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Thiếu cấu hình MLflow: {', '.join(missing)} (đặt trong .env hoặc biến môi trường; MLFLOW_DISABLE=1 để không ghi)")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow  # nạp chậm: chỉ khi thật sự ghi

    mlflow.set_experiment(os.environ["VNPTAI_CODE"])
    with mlflow.start_run(run_name=run_name):
        mlflow.set_tag("vnptai.task_name", task_name)
        yield mlflow
