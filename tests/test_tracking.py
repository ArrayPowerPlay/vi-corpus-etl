"""Kiểm vi_corpus/common/tracking.py (không gọi server MLflow)."""

import pytest

from vi_corpus.common import tracking


def test_numbers_flattens_only_numbers():
    """Chỉ giữ số, khoá nối bằng dấu chấm, bỏ chuỗi / None / khoá `_`."""
    data = {"a": {"b": 1, "c": None, "d": "x", "_e": 2}, "f": 0.5}
    assert tracking.numbers(data) == {"a.b": 1.0, "f": 0.5}


def test_disabled_yields_none(monkeypatch):
    """MLFLOW_DISABLE=1 thì không ghi."""
    monkeypatch.setenv("MLFLOW_DISABLE", "1")
    with tracking.mlflow_run("r", "t") as ml:
        assert ml is None


def test_missing_config_fails_before_training(monkeypatch):
    """Thiếu cấu hình thì báo lỗi ngay khi mở run."""
    monkeypatch.setattr(tracking, "load_dotenv", lambda *a, **k: False)
    monkeypatch.delenv("MLFLOW_DISABLE", raising=False)
    for name in tracking.REQUIRED:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="VNPTAI_CODE"):
        with tracking.mlflow_run("r", "t"):
            pass
