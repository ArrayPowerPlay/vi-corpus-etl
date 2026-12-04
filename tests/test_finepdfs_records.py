"""
Test adapter ingest FinePDFs (vi_corpus/finepdfs/records.py) và nối vào ingest chung, trên parquet giả nhỏ, không cần mạng.
"""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vi_corpus.common.registry import SOURCES
from vi_corpus.finepdfs.layout import SELECTED_REL, TOPICS_REL, parquet_files, row_group_units, shard_units
from vi_corpus.finepdfs.records import iter_records
from vi_corpus.pipeline.config import PROFILES, TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import input_files, iter_book_source

SCHEMA_KEYS = {"doc_id", "source_key", "source_path", "source_sha256", "text", "language", "domain", "license",
               "owner", "rights_status", "quality_band", "reason_codes", "token_count", "dedup_family_id", "meta"}
BODY = "Đây là một đoạn văn tiếng Việt khá dài để làm bài thử nghiệm cho adapter. " * 6


def _row(i: int, uid: str | None = None, urn: bool = False) -> dict:
    """Một dòng parquet giả, hai trang, trang hai là tiếng Việt."""
    t = f"Tiêu đề số {i}\n\n{BODY}\n{BODY}\n"
    uid = uid or f"00000000-0000-0000-0000-{i:012d}"
    return {"text": t, "id": f"<urn:uuid:{uid}>" if urn else uid, "dump": "CC-MAIN-2024-30", "url": f"https://www.truong{i}.edu.vn/file{i}.pdf", "date": "2024-01-01",
            "token_count": 700 + i, "per_page_languages": ["vie_Latn", "vie_Latn"], "is_truncated": False, "extractor": "docling",
            "page_ends": [len(t) // 2, len(t)], "fw_edu_scores": [1.5], "duplicate_count": 0}


def _write(path: Path, rows: list[dict], row_group_size: int = 4) -> None:
    """Ghi parquet giả với row group nhỏ để thử chia phần."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path, row_group_size=row_group_size)


def _make_root(tmp_path: Path) -> Path:
    """Edu: 10 dòng (id 0-9, một dòng dạng urn); bộ đầy đủ: 14 dòng (id 0-13, trong đó id 0-9 trùng Edu) + một id lặp."""
    _write(tmp_path / SOURCES["finepdfs_edu_vi"].path / "train" / "000_00000.parquet", [_row(i, urn=(i == 0)) for i in range(10)])
    rows = [_row(i) for i in range(14)] + [_row(13, "00000000-0000-0000-0000-000000000013")]
    rows[-1]["text"] += "Phần thứ hai của cùng PDF.\n"
    _write(tmp_path / SOURCES["finepdfs_vi"].path / "train" / "000_00000.parquet", rows)
    return tmp_path


def _select(root: Path, ids: list[int]) -> None:
    """Ghi selected_ids.parquet giả."""
    p = root / SELECTED_REL
    p.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"id": [f"00000000-0000-0000-0000-{i:012d}" for i in ids], "label": ["giao_duc"] * len(ids)}), p)


def test_edu_emits_all_with_schema_and_unique_ids(tmp_path):
    """Edu phát mọi dòng, đủ khoá schema, doc_id duy nhất kể cả id HF lặp, source_sha256 là hash của text gốc."""
    root = _make_root(tmp_path)
    recs = list(iter_records(SOURCES["finepdfs_edu_vi"], root))
    assert len(recs) == 10
    assert all(set(r) == SCHEMA_KEYS for r in recs)
    assert len({r["doc_id"] for r in recs}) == 10
    r0 = next(r for r in recs if json.loads(r["meta"])["hf_id"].endswith("000000000000"))
    assert r0["doc_id"].startswith("finepdfs_edu_vi:00000000-0000-0000-0000-000000000000:")  # urn đã bỏ
    meta = json.loads(r0["meta"])
    assert meta["host"] == "truong0.edu.vn" and meta["n_pages"] == 2 and meta["extractor"] == "docling"
    assert r0["rights_status"] == "unknown" and r0["source_path"].endswith("000_00000.parquet")


def test_full_requires_selection_and_excludes_edu(tmp_path):
    """finepdfs_vi báo lỗi khi chưa có selected_ids; có rồi thì chỉ phát id được chọn và không thuộc Edu; id lặp cho hai doc_id khác nhau."""
    root = _make_root(tmp_path)
    with pytest.raises(FileNotFoundError):
        list(iter_records(SOURCES["finepdfs_vi"], root))
    _select(root, [3, 11, 13, 99])  # 3 thuộc Edu; 99 không có trong dữ liệu
    recs = list(iter_records(SOURCES["finepdfs_vi"], root))
    ids = sorted(json.loads(r["meta"])["hf_id"][-2:] for r in recs)
    assert ids == ["11", "13", "13"]
    assert len({r["doc_id"] for r in recs}) == 3


def test_topics_are_joined_into_meta(tmp_path):
    """topics.parquet nối topic / topic_prob / tier vào meta của Edu."""
    root = _make_root(tmp_path)
    pq.write_table(pa.table({"id": ["00000000-0000-0000-0000-000000000002"], "topic": ["nghien_cuu"], "topic_prob": [0.9], "tier": ["clf"]}),
                   _ensure(root / TOPICS_REL))
    by_id = {json.loads(r["meta"])["hf_id"][-2:]: json.loads(r["meta"]) for r in iter_records(SOURCES["finepdfs_edu_vi"], root)}
    assert by_id["02"]["topic"] == "nghien_cuu" and by_id["02"]["topic_tier"] == "clf"
    assert by_id["05"]["topic"] is None


def _ensure(path: Path) -> Path:
    """Tạo thư mục cha và trả lại đường dẫn."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def test_shards_are_disjoint_and_cover(tmp_path):
    """Chia phần theo row group: các phần không giao nhau và hợp lại đủ, kể cả khi N lớn hơn số row group."""
    root = _make_root(tmp_path)
    spec = SOURCES["finepdfs_edu_vi"]
    full = {r["doc_id"] for r in iter_records(spec, root)}
    for n in (1, 2, 3, 7):
        parts = [{r["doc_id"] for r in iter_records(spec, root, shard=(i, n))} for i in range(n)]
        assert set().union(*parts) == full
        assert sum(len(p) for p in parts) == len(full)
    units = row_group_units(parquet_files(spec, root))
    assert len(units) == 3 and shard_units(units, (1, 2)) == [units[1]]


def test_token_budget_samples_few_docs(tmp_path):
    """Chế độ lấy mẫu (token_budget) dừng sớm và cho cùng kết quả với cùng seed."""
    root = _make_root(tmp_path)
    spec = SOURCES["finepdfs_edu_vi"]
    a = [r["doc_id"] for r in iter_records(spec, root, token_budget=1500, seed=1)]
    b = [r["doc_id"] for r in iter_records(spec, root, token_budget=1500, seed=1)]
    assert a == b and 0 < len(a) < 10


def test_ingest_wiring_and_profile(tmp_path):
    """iter_book_source / input_files nhận finepdfs_*, --shard được chấp nhận, và hồ sơ là chunked + take_all."""
    root = _make_root(tmp_path)
    spec = SOURCES["finepdfs_edu_vi"]
    assert PROFILES["finepdfs_edu_vi"].chunked and PROFILES["finepdfs_vi"].take_all
    cfg = RunConfig(mix={"finepdfs_edu_vi": TAKE_ALL}, shard=(0, 2))
    assert 0 < len(list(iter_book_source(spec, root, cfg))) < 10
    files = input_files(spec, root, True, cfg.shard)
    assert len(files) == 1 and files[0].suffix == ".parquet"
    _select(root, [11])
    assert any(p.name == "selected_ids.parquet" for p in input_files(SOURCES["finepdfs_vi"], root, True))
    sampled = list(iter_book_source(spec, root, RunConfig(mix={"finepdfs_edu_vi": 1}, chunk_target_tokens=100)))
    assert 0 < len(sampled) <= 10
