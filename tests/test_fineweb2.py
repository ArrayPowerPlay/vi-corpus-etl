"""Kiểm cách đọc fineweb2_vi: chia phần theo row group phải phủ đủ, không trùng, doc_id không đổi theo số phần."""

import json

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SOURCES
from vi_corpus.pipeline.config import TAKE_ALL, RunConfig
from vi_corpus.pipeline.ingest import ingest


def _read(root, shard):
    """Chạy stage ingest cho một phần."""
    return ingest(SOURCES, root, RunConfig(mix={"fineweb2_vi": TAKE_ALL}, shard=shard))


def test_row_group_shards_cover_all_rows(tmp_path):
    """Hợp các phần bằng đúng toàn bộ dòng; meta giữ url."""
    base = tmp_path / SOURCES["fineweb2_vi"].path
    base.mkdir(parents=True)
    for f in range(2):
        rows = [{"text": f"văn bản {f}-{i}", "url": f"http://a/{f}/{i}", "date": "2020", "dump": "x"} for i in range(10)]
        pq.write_table(pa.Table.from_pylist(rows), base / f"000_{f:05d}.parquet", row_group_size=3)
    whole = _read(tmp_path, None)
    parts = [r for i in range(3) for r in _read(tmp_path, (i, 3))]
    assert len(whole) == 20
    assert sorted(r["doc_id"] for r in parts) == sorted(r["doc_id"] for r in whole)
    assert len({r["doc_id"] for r in whole}) == 20
    assert json.loads(whole[0]["meta"])["url"] == "http://a/0/0"


def _load_script(path: str, name: str):
    """Nạp một script trong scripts/ thành module (scripts không phải gói)."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1] / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_check_raw_shard_plan_khop_luat_ingest(tmp_path):
    """FW-02: kế hoạch chia phần của check_raw.py khớp đúng số văn bản ingest đọc được ở từng phần (row group k -> phần k % N)."""
    check = _load_script("scripts/fineweb2/check_raw.py", "fw_check_raw")
    base = tmp_path / SOURCES["fineweb2_vi"].path
    base.mkdir(parents=True)
    files, rg_rows = [], {}
    for f, n in enumerate((10, 7)):
        name = f"000_{f:05d}.parquet"
        pq.write_table(pa.Table.from_pylist([{"text": f"văn bản {f}-{i}", "url": "u"} for i in range(n)]), base / name, row_group_size=3)
        files.append({"file": name})
        meta = pq.ParquetFile(base / name).metadata
        rg_rows[name] = [meta.row_group(i).num_rows for i in range(meta.num_row_groups)]
    plan = check.shard_plan(files, 3, rg_rows)
    sizes = [len(_read(tmp_path, (i, 3))) for i in range(3)]
    assert plan["docs"] == [min(sizes), max(sizes)] and plan["empty"] == 0 and sum(sizes) == 17
    assert check.shard_plan(files, 10, rg_rows)["empty"] == 3  # 7 row group, 10 phần


def _verdict(path, rows):
    """Ghi một file verdict giả (cùng cột với dedup_global_scale.py)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist([{"doc_id": d, "source_key": d.split(":")[0], "dedup_group": "cpt", "status": st, "dup_kind": None,
                                          "dup_of": of, "dedup_family_id": "f", "family_size": 1} for d, st, of in rows]), path)


def test_compare_verdicts_thu_muc_va_file(tmp_path):
    """FW-07: đếm kept<->duplicate theo nguồn, nguồn của bản giữ lại, lần chạy chỉ có ở một bên; dạng một file cho cùng kết quả."""
    cmp = _load_script("scripts/compare_verdicts.py", "compare_verdicts")
    old_rows = [("sea_pile_v2:a:1", "kept", None), ("sea_pile_v2:a:2", "kept", None), ("sea_pile_v2:a:3", "duplicate", "sea_pile_v2:a:1"),
                ("sea_pile_v2:a:4", "kept", None)]
    new_rows = [("sea_pile_v2:a:1", "duplicate", "fineweb2_vi:z:9"), ("sea_pile_v2:a:2", "kept", None), ("sea_pile_v2:a:3", "kept", None),
                ("sea_pile_v2:a:4", "duplicate", "sea_pile_v2:a:3")]
    _verdict(tmp_path / "old/sea_pile_v2_full_s0of2.parquet", old_rows)
    _verdict(tmp_path / "new/sea_pile_v2_full_s0of2.parquet", new_rows)
    _verdict(tmp_path / "old/sea_pile_v2_full_s1of2.parquet", [("sea_pile_v2:b:1", "kept", None)])
    _verdict(tmp_path / "new/fineweb2_vi_full_s0of2.parquet", [("fineweb2_vi:z:9", "kept", None)])
    out = tmp_path / "diff.json"
    assert cmp.main(["--old", str(tmp_path / "old"), "--new", str(tmp_path / "new"), "--out", str(out), "--jobs", "1"]) == 0
    res = json.loads(out.read_text(encoding="utf-8"))
    s = res["summary"]["sea_pile_v2"]
    assert (s["kept_to_duplicate"], s["duplicate_to_kept"], s["changed"], s["kept_old"]) == (2, 1, 3, 3)
    assert res["kept_to_duplicate_by_source_of_dup_of"]["sea_pile_v2"] == {"fineweb2_vi": 1, "sea_pile_v2": 1}
    assert res["only_in_old"] == ["sea_pile_v2_full_s1of2.parquet"] and res["only_in_new"] == ["fineweb2_vi_full_s0of2.parquet"]
    assert {e["doc_id"] for e in res["examples"]["sea_pile_v2|kept|duplicate"]} == {"sea_pile_v2:a:1", "sea_pile_v2:a:4"}
    # dạng một file verdict.parquet: đọc theo nguồn
    _verdict(tmp_path / "o.parquet", old_rows)
    _verdict(tmp_path / "n.parquet", new_rows + [("fineweb2_vi:z:9", "kept", None)])
    assert cmp.main(["--old", str(tmp_path / "o.parquet"), "--new", str(tmp_path / "n.parquet"), "--sources", "sea_pile_v2",
                     "--out", str(out), "--jobs", "1"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["sea_pile_v2"]["kept_to_duplicate"] == 2
