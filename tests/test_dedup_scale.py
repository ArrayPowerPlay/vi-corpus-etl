"""Kiểm dedup vòng 2 cho kho lớn (vi_corpus.pipeline.dedup_scale) cho ra đúng verdict như bản cũ (dedup_global)."""

import random

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.schema import text_sha256
from vi_corpus.pipeline import dedup_scale
from vi_corpus.pipeline.config import RunConfig
from vi_corpus.pipeline.dedup import INDEX_SCHEMA, NUM_PERM, minhash_bytes
from vi_corpus.pipeline.dedup_global import global_verdict, read_index
from vi_corpus.pipeline.dedup_scale import official_files, run_scale

WORDS = ["học", "sinh", "nghiên", "cứu", "luật", "đất", "nước", "người", "việc", "năm", "trường", "số", "quy", "định", "kinh", "tế", "xã", "hội"]


def _text(seed: int, n: int = 120) -> str:
    """Văn bản giả ổn định theo seed."""
    r = random.Random(seed)
    return " ".join(f"{r.choice(WORDS)}{r.randrange(50)}" for _ in range(n))


def _row(doc: str, source: str, text: str, run: str, score: float, stamp: str, alive: bool = True, ident=None, group: str = "cpt") -> dict:
    """Một dòng kho dấu vân tay."""
    if not alive:
        return {"doc_id": doc, "source_key": source, "dedup_group": group, "alive": False, "run": run, "written_at": stamp}
    return {"doc_id": doc, "source_key": source, "dedup_group": group, "doc_sha256": text_sha256(text), "minhash": minhash_bytes(text),
            "quality_score": score, "priority": 0, "n_chunks": 1, "token_count": 1, "rights_status": "unknown", "ident": ident,
            "alive": True, "run": run, "written_at": stamp}


def test_scale_khop_ban_cu(tmp_path):
    """Trùng chính xác, gần trùng, bia mộ, dòng mới nhất thắng, ngưỡng theo định danh, bucket lớn: verdict của hai bản giống hệt nhau."""
    rows: dict[tuple[str, str], list[dict]] = {}
    add = lambda src, run, row: rows.setdefault((src, run), []).append(row)  # noqa: E731
    for i in range(300):
        src = ("sea_pile_v2", "vjol", "phap_luat")[i % 3]
        base = _text(i % 90)
        if i % 4 == 1:
            base = base + " thêm" + str(i)  # gần trùng
        ident = (f"{i % 7}|2020|2020-01-0{1 + i % 2}" if src == "phap_luat" else None)
        add(src, f"{src}_full_s{i % 2}of2", _row(f"{src}:{i}", src, base, f"{src}_full_s{i % 2}of2", float(60 + i % 40), "2026-01-01", ident=ident))
    for i in range(80):  # bucket lớn hơn MAX_BUCKET_PAIRS
        add("vjol", "vjol_full_s0of2", _row(f"vjol:b{i}", "vjol", _text(999), "vjol_full_s0of2", float(i), "2026-01-01"))
    add("vjol", "vjol_full_s1of2", _row("vjol:1", "vjol", "", "vjol_full_s1of2", 0.0, "2026-02-01", alive=False))  # bia mộ mới hơn
    add("sea_pile_v2", "sea_pile_v2_full_s1of2", _row("sea_pile_v2:0", "sea_pile_v2", _text(5), "sea_pile_v2_full_s1of2", 99.0, "2026-03-01"))
    add("sea_pile_v2", "thu_nghiem", _row("sea_pile_v2:999", "sea_pile_v2", _text(1), "thu_nghiem", 100.0, "2026-03-01"))
    for i in range(10):
        add("sea_instruct_2602", "sea_instruct_2602_full_s0of2", _row(f"sft:{i}", "sea_instruct_2602", _text(i % 3), "sea_instruct_2602_full_s0of2",
                                                                     50.0, "2026-01-01", group="sft"))
    rows[("vjol", "vjol_full_s9of10")] = []  # phần không có văn bản nào
    index = tmp_path / "dedup_index"
    for (src, run), part in rows.items():
        (index / src).mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(part, schema=INDEX_SCHEMA), index / src / f"{run}.parquet")
    cfg = RunConfig(mix={})
    files = official_files(index, r"_full_s")
    assert len(files) == len(rows) - 1
    (index / "sea_pile_v2" / "thu_nghiem.parquet").unlink()
    old, ostats = global_verdict(read_index(index, with_dropped=True), cfg.fuzzy_threshold, cfg.priority, "tag", cfg.ident_thresholds)
    stats = run_scale(files, tmp_path / "out", cfg.fuzzy_threshold, cfg.priority, cfg.ident_thresholds, workers=2)
    key = lambda v: (v["status"], v["dup_kind"], v["dup_of"], v["dedup_family_id"], v["family_size"])  # noqa: E731
    want = {(v["dedup_group"], v["doc_id"]): key(v) for v in old}
    got = {}
    for p in (tmp_path / "out").glob("*.parquet"):
        for v in pq.read_table(p).to_pylist():
            got[(v["dedup_group"], v["doc_id"])] = key(v)
    assert got == want
    assert pq.read_table(tmp_path / "out" / "vjol_full_s9of10.parquet").num_rows == 0
    assert any(v[0] == "duplicate" and v[1] == "fuzzy" for v in got.values()) and any(v[0] == "dropped" for v in got.values())
    assert stats["cpt"]["exact"] == ostats["cpt"]["exact"] and stats["cpt"]["fuzzy"] == ostats["cpt"]["fuzzy"]


def test_van_ban_khong_chu_ky_chi_trung_y_het(tmp_path):
    """
    NS-80: bài wiki ngắn (không chữ ký MinHash) không bị loại qua bắc cầu wiki A == web A ~ web B == wiki B; chỉ bản y hệt bị loại.
    Hai bản dedup vòng 2 (global_verdict, run_scale) ra cùng verdict.
    """
    a = _text(7)
    b = a + " khác"  # gần trùng với a
    wiki = [("finewiki_vi:A", a), ("finewiki_vi:B", b), ("finewiki_vi:A2", a)]
    sea = [("sea_pile_v2:a", a), ("sea_pile_v2:b", b)]
    index = tmp_path / "dedup_index"
    for src, docs in (("finewiki_vi", wiki), ("sea_pile_v2", sea)):
        (index / src).mkdir(parents=True, exist_ok=True)
        part = [_row(d, src, t, f"{src}_full_s0of1", 90.0, "2026-01-01") for d, t in docs]
        if src == "finewiki_vi":
            for r in part:
                r["minhash"] = None  # fuzzy_min_words: không chữ ký
        pq.write_table(pa.Table.from_pylist(part, schema=INDEX_SCHEMA), index / src / f"{src}_full_s0of1.parquet")
    cfg = RunConfig(mix={})
    old, _ = global_verdict(read_index(index, with_dropped=True), cfg.fuzzy_threshold, cfg.priority, "tag", cfg.ident_thresholds)
    run_scale(official_files(index, r"_full_s"), tmp_path / "out", cfg.fuzzy_threshold, cfg.priority, cfg.ident_thresholds, workers=1)
    key = lambda v: (v["status"], v["dup_kind"], v["dup_of"])  # noqa: E731
    want = {v["doc_id"]: key(v) for v in old}
    got = {v["doc_id"]: key(v) for p in (tmp_path / "out").glob("*.parquet") for v in pq.read_table(p).to_pylist()}
    assert got == want
    assert want["finewiki_vi:A"][0] == "kept" and want["finewiki_vi:B"][0] == "kept"
    assert want["finewiki_vi:A2"] == ("duplicate", "exact", "finewiki_vi:A")
    assert want["sea_pile_v2:a"][:2] == ("duplicate", "exact") and want["sea_pile_v2:b"] == ("duplicate", "exact", "finewiki_vi:B")


def test_fuzzy_pairs_khong_doi_theo_co_khoi(monkeypatch):
    """Tính độ giống theo khối (VERIFY_BLOCK nhỏ, nhiều khối, khối cuối lẻ) phải ra đúng các cặp như tính một lần."""
    rng = np.random.default_rng(0)
    sigs = np.repeat(rng.integers(0, 2**32, size=(20, NUM_PERM), dtype=np.uint32), 4, axis=0)
    for i in range(len(sigs)):  # mỗi hàng đổi một số vị trí khác nhau để độ giống nằm cả hai phía ngưỡng
        sigs[i, : i % 4 * 12] = rng.integers(0, 2**32, size=i % 4 * 12, dtype=np.uint32)
    idents = {i: f"{i // 4}|2020|01-01" for i in range(0, len(sigs), 2)}
    args = (sigs, idents, 0.8, (0.7, 0.85, 0.99), 1)
    one_block = dedup_scale.fuzzy_pairs(*args)
    monkeypatch.setattr(dedup_scale, "VERIFY_BLOCK", 7)
    many_blocks = dedup_scale.fuzzy_pairs(*args)
    assert len(one_block) > 0
    np.testing.assert_array_equal(many_blocks, one_block)
