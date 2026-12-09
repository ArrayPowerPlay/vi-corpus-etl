"""
Test bộ lọc chủ đề FinePDFs (F2): nhãn / prompt, lấy mẫu, catalog, gán nhãn LLM (server giả), huấn luyện - chấm - chọn trên dữ liệu tổng hợp. Không cần GPU / mạng.
"""

import json
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from test_finepdfs_records import _make_root
from vi_corpus.common.registry import SOURCES
from vi_corpus.finepdfs import catalog as cat_mod
from vi_corpus.finepdfs.catalog import CATALOG_SCHEMA, KEYWORDS, catalog_dir, load_catalog, load_catalog_rows, scan_unit
from vi_corpus.finepdfs.layout import EDU_KEY, FULL_KEY, SELECTED_REL, TOPICS_REL, parquet_files, row_group_units
from vi_corpus.finepdfs.topic_embed import embeddings_dir
from vi_corpus.finepdfs.topic_labels import LABELS, build_messages, parse_answer, prompt_hash
from vi_corpus.finepdfs.topic_llm import label_docs, read_done, read_labels, split_for_verify
from vi_corpus.finepdfs.topic_model import GROUPS, pick_threshold, precision_recall, score_all, train
from vi_corpus.finepdfs.topic_sample import SAMPLES_REL, make_samples, read_sample, signal_score, stable_split, write_sample
from vi_corpus.finepdfs.topic_select import gray_ids, load_scores, measure, select, set_low_thresholds, wilson


def test_parse_answer_variants():
    """Đọc JSON có chữ thừa; nhãn lạ hoặc JSON hỏng trả về (khac, 0, '', False)."""
    assert parse_answer('Kết quả: {"label": "giao_duc", "confidence": 0.9, "reason": "bài giảng"} xong')[:2] == ("giao_duc", 0.9)
    assert parse_answer('{"label": "thể thao", "confidence": 1, "reason": ""}')[3] is False
    assert parse_answer("không phải json")[:2] == ("khac", 0.0) and parse_answer("")[3] is False
    assert parse_answer('{"label": "khac", "confidence": 7, "reason": "x"}')[1] == 1.0  # kẹp về [0, 1]


def test_prompt_is_stable_and_messages_contain_context():
    """prompt_hash ổn định; hội thoại có tên miền, độ dài, phần đầu và phần giữa."""
    assert prompt_hash() == prompt_hash() and len(prompt_hash()) == 12
    msgs = build_messages("a.edu.vn", 1234, "ĐẦU", "GIỮA")
    assert msgs[0]["role"] == "system" and "a.edu.vn" in msgs[1]["content"] and "GIỮA" in msgs[1]["content"]
    assert "PHẦN GIỮA" not in build_messages("h", 1, "đầu", "")[1]["content"]


def test_stable_split_fractions_and_signal_score():
    """Chia train / calib / test theo băm đúng tỉ lệ 50/25/25 và ổn định; điểm tín hiệu cộng đúng."""
    names = [stable_split(f"id{i}") for i in range(8000)]
    assert abs(names.count("train") / 8000 - 0.5) < 0.03 and abs(names.count("test") / 8000 - 0.25) < 0.03
    assert stable_split("x") == stable_split("x")

    class R:
        host, kw_luanvan, kw_tomtat, kw_tltk, kw_abstract, kw_dethi, kw_giaoan, fw_max = "khoa.hust.edu.vn", True, True, True, False, False, False, 3.0
    assert signal_score(R()) == 2 + 2 + 2 + 0 + 1


def test_pick_threshold_and_precision_recall():
    """Ngưỡng thấp nhất đạt precision mục tiêu; None khi không đạt; precision / recall tính đúng."""
    s = np.array([0.95, 0.9, 0.85, 0.8, 0.4, 0.3, 0.2, 0.1])
    y = np.array([1, 1, 1, 0, 1, 0, 0, 0])
    assert pick_threshold(s, y, 0.99, min_keep=2) == 0.85
    assert pick_threshold(s, y, 0.7, min_keep=2) == 0.4  # top-5: 4/5 = 0.8 >= 0.7
    assert pick_threshold(s, np.zeros(8, dtype=int), 0.5, min_keep=1) is None
    r = precision_recall(np.array([True, True, False, False]), np.array([True, False, True, False]))
    assert r["precision"] == 0.5 and r["recall"] == 0.5 and r["tp"] == 1


def test_wilson_interval_contains_proportion():
    """Khoảng Wilson chứa tỉ lệ mẫu và hẹp lại khi n lớn."""
    lo, hi = wilson(6, 300)
    assert lo < 0.02 < hi and wilson(0, 0) == (0.0, 0.0)
    assert (wilson(600, 30000)[1] - wilson(600, 30000)[0]) < (hi - lo)


def test_scan_unit_builds_catalog_part_and_loads(tmp_path):
    """scan_unit ghi một file catalog cho mỗi row group (idempotent); load_catalog / load_catalog_rows đọc lại; cờ từ khoá và host đúng."""
    root = _make_root(tmp_path)
    spec = SOURCES[EDU_KEY]
    files = parquet_files(spec, root)
    out = tmp_path / "part.parquet"
    path, n = scan_unit((EDU_KEY, str(files[0]), 0, str(out)))
    assert n == 4 and pq.read_schema(out).equals(CATALOG_SCHEMA)
    assert scan_unit((EDU_KEY, str(files[0]), 0, str(out)))[1] == 4  # lần hai bỏ qua
    t = pq.read_table(out).to_pylist()
    assert t[0]["host"] == "truong0.edu.vn" and t[0]["n_pages"] == 2 and t[0]["head"].startswith("Tiêu đề số 0")
    assert set(KEYWORDS) <= set(t[0])
    # dựng catalog đầy đủ qua build_catalog và đọc lại
    counts = cat_mod.build_catalog(root, jobs=2)
    assert counts == {EDU_KEY: 10, FULL_KEY: 15}
    assert load_catalog(root).num_rows == 25 and "head" not in load_catalog(root).column_names
    rows = load_catalog_rows(root, {"00000000-0000-0000-0000-000000000013"}, ["head"])
    assert rows.num_rows == 1  # id lặp chỉ lấy bản đầu


def test_make_samples_is_deterministic_and_disjoint(tmp_path):
    """Ba mẫu ghi ra samples/, cùng seed cho cùng kết quả; train_extra không chứa id của eval hoặc của Edu."""
    root = _make_root(tmp_path)
    cat_mod.build_catalog(root, jobs=2)
    a = make_samples(root, eval_n=5, extra_n=3, edu_n=2, seed=1)
    ev = read_sample(root, "eval")
    b = make_samples(root, eval_n=5, extra_n=3, edu_n=2, seed=1)
    assert a == b and ev == read_sample(root, "eval") and len(ev) == 5
    assert not set(read_sample(root, "train_extra")) & (set(ev) | set(load_catalog(root).filter(
        pa.compute.equal(load_catalog(root).column("source"), EDU_KEY)).column("id").to_pylist()))
    assert (root / SAMPLES_REL / "edu_check.parquet").is_file()


class FakeFleet:
    """Đội server giả: trả lời theo nội dung prompt, có thể trả JSON hỏng lần đầu hoặc ném lỗi mạng."""

    def __init__(self, bad_first: bool = False, fail: bool = False) -> None:
        """bad_first: lần gọi đầu của mỗi host trả chữ hỏng; fail: luôn ném RuntimeError."""
        self.urls = ["a", "b"]
        self.bad_first, self.fail, self.calls, self.seen = bad_first, fail, 0, set()

    def chat(self, messages, max_tokens=120, schema=None, **kw):
        """Trả `giao_duc` nếu prompt nhắc tới .edu.vn, ngược lại `khac`."""
        self.calls += 1
        if self.fail:
            raise RuntimeError("server chết")
        user = messages[1]["content"]
        if self.bad_first and user not in self.seen:
            self.seen.add(user)
            return "không phải json"
        label = "giao_duc" if ".edu.vn" in user else "khac"
        return json.dumps({"label": label, "confidence": 0.8, "reason": "thử"})


def _docs(n: int) -> list[dict]:
    """n văn bản giả cho label_docs: chẵn là .edu.vn."""
    return [{"id": f"id{i}", "host": "x.edu.vn" if i % 2 == 0 else "y.com", "token_count": 10, "head": f"nội dung {i}", "mid": ""} for i in range(n)]


def test_label_docs_resume_retry_and_parse_error(tmp_path):
    """Gán nhãn ghi JSONL; chạy lại bỏ qua id đã có; đáp án hỏng được hỏi lại một lần; lỗi server không ghi nhãn."""
    out = tmp_path / "labels.jsonl"
    f = FakeFleet(bad_first=True)
    s = label_docs(f, _docs(10), out, "fake", threads_per_server=2)
    assert s["labeled"] == 10 and s["parse_error"] == 0 and f.calls == 20  # mỗi văn bản hỏi lại một lần
    rows = {r["id"]: r["label"] for r in read_labels(out)}
    assert rows["id0"] == "giao_duc" and rows["id1"] == "khac"
    f2 = FakeFleet()
    s2 = label_docs(f2, _docs(12), out, "fake", threads_per_server=2)
    assert s2["skipped"] == 10 and s2["labeled"] == 2 and f2.calls == 2 and len(read_done(out)) == 12
    bad = tmp_path / "bad.jsonl"
    s3 = label_docs(FakeFleet(fail=True), _docs(5), bad, "fake", threads_per_server=1)
    assert s3["failed"] == 5 and s3["labeled"] == 0 and read_done(bad) == set()


def _synthetic_workspace(root: Path, n_full: int = 700, n_edu: int = 80, dim: int = 12, seed: int = 0) -> dict[str, str]:
    """
    Dựng catalog + embedding + mẫu tổng hợp: lớp theo chỉ số (i % 5), embedding = tâm lớp + nhiễu, id Edu là tập con của bộ đầy đủ.
    Trả về {id: nhãn thật} của cả bộ đầy đủ.
    """
    rng = np.random.default_rng(seed)
    centers = rng.normal(size=(5, dim)) * 3
    truth: dict[str, str] = {}
    for key, n, name in ((FULL_KEY, n_full, "train_000"), (EDU_KEY, n_edu, "train_000")):
        ids = [f"uuid-{i:05d}" for i in range(n)]
        cls = np.arange(n) % 5
        data = {f.name: [] for f in CATALOG_SCHEMA}
        for i, c in enumerate(cls):
            data["id"].append(ids[i]); data["source"].append(key); data["file"].append("f"); data["rg"].append(0); data["row"].append(i)
            data["host"].append(f"site{c}.edu.vn" if c < 2 else f"site{c}.com"); data["url"].append("u"); data["dump"].append("d")
            data["token_count"].append(1000 + i); data["extractor"].append("docling"); data["is_truncated"].append(False); data["n_pages"].append(5)
            data["nonvi_frac"].append(0.0); data["fw_max"].append(float(c)); data["fw_mean"].append(float(c)); data["text_chars"].append(5000)
            for k in KEYWORDS:
                data[k].append(False)
            data["head"].append(f"đầu {i}"); data["mid"].append("")
            truth[ids[i]] = LABELS[c] if key == FULL_KEY else truth.get(ids[i], LABELS[c])
        d = catalog_dir(root, key)
        d.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table(data, schema=CATALOG_SCHEMA), d / f"{name}.parquet")
        emb = (centers[cls] + rng.normal(size=(n, dim))).astype(np.float16)
        e = embeddings_dir(root) / key
        e.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.table({"id": ids, "emb": pa.FixedSizeListArray.from_arrays(pa.array(emb.reshape(-1), type=pa.float16()), dim)}), e / f"{name}.parquet")
    all_ids = [f"uuid-{i:05d}" for i in range(n_full)]
    write_sample(root, "eval", all_ids[:500], FULL_KEY, ["random"] * 500)
    write_sample(root, "train_extra", all_ids[500:600], FULL_KEY, ["signal3"] * 100)
    return truth


def test_train_score_select_end_to_end(tmp_path):
    """Huấn luyện trên nhãn thật của dữ liệu tổng hợp tách được lớp; score / adjudicate / select cho ra selected_ids và topics đúng quy tắc."""
    root = tmp_path
    truth = _synthetic_workspace(root)
    labels = {i: truth[i] for i in all_ids(0, 600)}
    model, report = train(root, labels)
    assert report["splits"]["test"] > 50 and set(report["groups"]) == set(GROUPS)
    assert report["groups"]["giao_duc"]["precision"] >= 0.85 and report["groups"]["nghien_cuu"]["recall"] >= 0.8
    assert report["keep_union_test"]["precision"] >= 0.9
    assert score_all(root, model) == 780
    scores = load_scores(root)
    assert {EDU_KEY, FULL_KEY} == set(scores.source) and (scores.s_giao_duc.between(0, 1)).all()
    model.lo = set_low_thresholds(scores, model.hi, 0.1)
    assert all(model.lo[g] <= model.hi[g] for g in GROUPS)
    gray = gray_ids(scores, model.hi, model.lo)
    edu = set(scores[scores.source == EDU_KEY].id)
    assert not set(gray) & edu
    tier2 = [{"id": i, "label": "giao_duc", "confidence": 0.7, "reason": "", "parse_error": False} for i in gray[:3]]
    rep = select(root, model.hi, tier2)
    sel = pq.read_table(root / SELECTED_REL).to_pandas()
    assert not set(sel.id) & edu and set(sel.label) <= {"giao_duc", "nghien_cuu"} and set(sel.tier) <= {"clf", "llm"}
    kept_truth = np.mean([truth[i] in ("giao_duc", "nghien_cuu") for i in sel.id])
    assert kept_truth >= 0.9 and rep["selected_docs"] == len(sel) > 100
    topics = pq.read_table(root / TOPICS_REL).to_pandas()
    assert set(topics[topics.source == "edu"].id) == edu and set(topics.topic) <= set(LABELS)
    # đo tỷ lệ nền từ nhãn LLM giả
    m = measure(root, [{"id": i, "label": truth[i], "parse_error": False, "confidence": 1.0} for i in all_ids(0, 500)])
    assert abs(m["labels"]["khac"]["share"] - 0.2) < 0.01 and "gate" in m


def all_ids(a: int, b: int) -> list[str]:
    """Id tổng hợp từ a đến b (không gồm b)."""
    return [f"uuid-{i:05d}" for i in range(a, b)]


def test_train_requires_two_classes(tmp_path):
    """Nhãn chỉ có một lớp thì báo lỗi rõ ràng thay vì huấn luyện vô nghĩa."""
    _synthetic_workspace(tmp_path)
    with pytest.raises(RuntimeError, match="một lớp"):
        train(tmp_path, {i: "khac" for i in all_ids(0, 600)})


def test_measure_refuses_gate_when_catalog_is_partial(tmp_path):
    """Có file parquet raw nhiều dòng hơn catalog thì cổng go/no-go là None (chưa phán), kèm lý do; không có raw thì vẫn phán như thường."""
    truth = _synthetic_workspace(tmp_path)
    labels = [{"id": i, "label": truth[i], "parse_error": False, "confidence": 1.0} for i in all_ids(0, 500)]
    assert measure(tmp_path, labels)["gate"]["go"] in (True, False)
    raw = tmp_path / SOURCES[FULL_KEY].path / "train" / "x.parquet"
    raw.parent.mkdir(parents=True)
    pq.write_table(pa.table({"id": [f"i{k}" for k in range(5000)]}), raw)  # raw lớn hơn catalog (700 dòng)
    res = measure(tmp_path, labels)
    assert res["gate"]["go"] is None and "catalog chỉ có" in res["gate"]["reason"] and res["expected_full_rows"] == 5000


def test_think_fallback_va_split_verify(tmp_path):
    """Tầng kiểm lại: nhãn bỏ chép thẳng, nhãn giữ được phán lại; đáp án suy nghĩ hỏng thì giữ nhãn tầng đầu; nhãn của prompt cũ được gán lại."""
    first = tmp_path / "eval.first.jsonl"
    final = tmp_path / "eval.jsonl"
    ph = prompt_hash()
    rows = [{"id": i, "label": lab, "confidence": 0.9, "prompt_hash": ph} for i, lab in (("a", "giao_duc"), ("b", "khac"), ("c", "nghien_cuu"))]
    first.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    final.write_text(json.dumps({"id": "a", "label": "khac", "prompt_hash": "cu"}) + "\n", encoding="utf-8")
    pending = split_for_verify(first, final)
    assert set(pending) == {"a", "c"}

    class FakeFleet:
        """Server giả: id `a` trả lời đúng định dạng, id `c` suy nghĩ bị cắt (chuỗi rỗng)."""

        urls = ["x"]

        def chat(self, messages, **kw):
            """Trả lời theo tên miền trong prompt."""
            assert kw["think"]
            return '{"label": "khac", "confidence": 0.8, "reason": "r"}' if "host-a" in messages[1]["content"] else ""

    docs = [{"id": i, "host": f"host-{i}", "token_count": 1, "head": "x", "mid": ""} for i in pending]
    stats = label_docs(FakeFleet(), docs, final, "m", 2, think=True, fallback=pending)
    got = {r["id"]: r for r in read_labels(final)}
    assert stats["labeled"] == 2
    assert got["a"]["label"] == "khac" and got["a"]["first_label"] == "giao_duc"
    assert got["b"]["label"] == "khac"
    assert got["c"]["label"] == "nghien_cuu" and got["c"]["verify_error"]
    assert split_for_verify(first, final) == {}


def test_big_ids():
    """Chỉ văn bản `finepdfs_vi` ngoài Edu, bộ phân loại định giữ và đủ dài mới được gửi kiểm lại."""
    import pandas as pd

    from vi_corpus.finepdfs.layout import EDU_KEY, FULL_KEY
    from vi_corpus.finepdfs.topic_model import GROUPS
    from vi_corpus.finepdfs.topic_select import big_ids

    rows = [("a", FULL_KEY, 0.9), ("b", FULL_KEY, 0.9), ("c", FULL_KEY, 0.1), ("d", FULL_KEY, 0.9), ("d", EDU_KEY, 0.9)]
    scores = pd.DataFrame([{"id": i, "source": s, **{f"s_{g}": v for g in GROUPS}} for i, s, v in rows])
    tokens = pd.Series({"a": 50000, "b": 10, "c": 50000, "d": 50000})
    assert big_ids(scores, {g: 0.5 for g in GROUPS}, tokens, 30000) == ["a"]


def test_excluded_domain():
    """Tên miền bị loại khớp cả miền con, không khớp nhầm trường đại học có tên gần giống."""
    from vi_corpus.finepdfs.topic_select import excluded_domain

    assert excluded_domain("http://www.hoavouu.com/images/a.pdf")
    assert excluded_domain("https://file.nhasachmienphi.com/x.pdf")
    assert not excluded_domain("https://hoasen.edu.vn/x.pdf")
    assert not excluded_domain("https://myquangduc.com/x.pdf")
    assert not excluded_domain(None)
