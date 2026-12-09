"""
Kiểm bước giao hàng cuốn chiếu (scripts/hf/stream_deliver.py) với finalize giả và đích giả: chỉ xoá stage khi MinIO đã nhận đúng cỡ, đẩy bù HF từ MinIO,
phần rỗng không đẩy, chạy lại thì bỏ qua phần đã xong.
"""

import shutil
import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "hf"))

import export_pipeline  # noqa: E402
import stream_deliver as sd  # noqa: E402
from vi_corpus.common.state import read_json, write_json_atomic  # noqa: E402


def make_rows(n: int) -> pa.Table:
    """Bảng clean giả có đủ cột của lược đồ xuất."""
    values = {pa.string(): "a", pa.int64(): 1, pa.float64(): 0.5, pa.list_(pa.string()): ["x"]}
    return pa.table({f.name: pa.array([values[f.type]] * n, type=f.type) for f in export_pipeline.SCHEMA if f.name != "split_bucket"})


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Ba phần (phần 2 rỗng), MinIO là thư mục cục bộ, HF là danh sách; finalize giả ghi clean.parquet."""
    root, remote = tmp_path / "data", tmp_path / "minio"
    sizes = {0: 5, 1: 3, 2: 0}
    for i in sizes:
        run = root / "processed" / "pipeline_runs" / sd.run_name("src", i, 3)
        run.mkdir(parents=True)
        (run / "05_dedup.parquet").write_bytes(b"stage")
    (tmp_path / "verdict").mkdir()
    w = {"root": root, "remote": remote, "hf": [], "finalized": [], "hf_down": False, "minio_truncate": False}

    def finalize(args, source, i):
        w["finalized"].append(i)
        run = root / "processed" / "pipeline_runs" / sd.run_name(source, i, 3)
        pq.write_table(make_rows(sizes[i]), run / "clean.parquet")
        write_json_atomic(run / "manifest.json", {"finalize": {"clean_rows": sizes[i]}})

    def push_minio(files, _remote, source):
        for f in files:
            dst = remote / source / f.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, dst)
            if w["minio_truncate"]:
                dst.write_bytes(b"x")

    def push_hf(files, _repo, _source):
        if w["hf_down"]:
            raise RuntimeError("hết hạn mức")
        assert all(f.exists() for f in files)
        w["hf"] += [f.name for f in files]

    monkeypatch.setattr(sd, "finalize_shard", finalize)
    monkeypatch.setattr(sd, "push_minio", push_minio)
    monkeypatch.setattr(sd, "push_hf", push_hf)
    monkeypatch.setattr(sd, "minio_sizes", lambda _r, s: {p.name: p.stat().st_size for p in (remote / s).glob("*")})
    monkeypatch.setattr(sd, "fetch_minio", lambda _r, s, n, dst: (dst.parent.mkdir(parents=True, exist_ok=True), shutil.copy(remote / s / n, dst)))

    def run(*extra):
        args = sd.parse_args(["--data-root", str(root), "--out", str(tmp_path / "out"), "--sources", "src", "--verdict", str(tmp_path / "verdict"),
                              "--shards", "3", "--jobs", "2", "--batch", "2", "--min-free-gb", "0", *extra])
        args.out.mkdir(exist_ok=True)
        d = sd.Deliverer(args)
        d.run_source("src")
        return d

    w["run"], w["out"] = run, tmp_path / "out"
    return w


def stages(w) -> int:
    """Số file 05_dedup còn lại."""
    return len(list(w["root"].glob("processed/pipeline_runs/*/05_dedup.parquet")))


def test_deliver_frees_disk_and_resumes(world):
    """Đẩy đủ hai đích thì xoá stage, clean và file xuất; phần rỗng không đẩy; chạy lại không finalize lại."""
    d = world["run"]("--minio", "--hf", "--free-stages")
    assert not d.failed and stages(world) == 0
    assert sorted(world["hf"]) == ["train-00000-of-00003.parquet", "train-00001-of-00003.parquet"]
    assert not list(world["out"].rglob("*.parquet")) and not list(world["root"].rglob("clean.parquet"))
    world["finalized"].clear()
    assert not world["run"]("--minio", "--hf", "--free-stages").failed and world["finalized"] == []


def test_bad_minio_size_keeps_stage(world):
    """MinIO nhận thiếu thì không xoá stage nào của phần có dữ liệu."""
    world["minio_truncate"] = True
    d = world["run"]("--minio", "--free-stages")
    assert "src:minio" in d.failed
    state = read_json(world["root"] / "state" / "deliver" / "src.json")
    assert not any(e.get("freed") for e in state.values() if e["rows"])


def test_hf_backfill_from_minio(world):
    """HF hỏng: vẫn giải phóng đĩa; lần sau tải từ MinIO đẩy bù, không finalize lại."""
    world["hf_down"] = True
    assert "src:hf" in world["run"]("--minio", "--hf", "--free-stages").failed
    assert stages(world) == 0 and not list(world["out"].rglob("*.parquet"))
    world["hf_down"] = False
    world["finalized"].clear()
    assert not world["run"]("--minio", "--hf", "--free-stages").failed
    assert world["finalized"] == [] and len(world["hf"]) == 2


def test_trial_run_keeps_everything(world):
    """Chạy thử (không đích): giữ stage và clean.parquet."""
    d = world["run"]("--only", "0", "--keep-clean")
    assert not d.failed and stages(world) == 3 and len(list(world["root"].rglob("clean.parquet"))) == 1
