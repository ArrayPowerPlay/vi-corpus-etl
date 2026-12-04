"""
Test cho bộ kiểm tra nhanh nguồn ứng viên (vi_corpus.source_probe), không cần mạng: lấy mẫu parquet trên hệ thống file local,
số đo LaTeX hỏng, ghép trường, tổng hợp.
"""

import gzip
import json
import lzma
import random

import fsspec
import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.source_probe.measure import latex_stats, measure_records, summarize, summarize_extra
from vi_corpus.source_probe.sample import (make_record, pick_groups, sample_hf_parquet, sample_jsonl_stream,
                                           sample_local_parquet, sample_txt_xz_stream)
from vi_corpus.source_probe.specs import SPECS, ProbeSpec


def test_latex_hong_do_dich_may():
    """Khoảng trắng chen sau dấu "\\" (Google Translate) bị đếm; LaTeX lành thì không."""
    ok = latex_stats(r"Ta có $\frac{1}{2} \times 3$.")
    bad = latex_stats(r"$$ \ frac {dp} {dt} = k \ cdot p $$ và $x")
    assert ok == {"has_latex": True, "broken": 0, "odd_dollar": False}
    assert bad["broken"] == 2 and bad["odd_dollar"]
    assert not latex_stats("Văn bản thường, giá 5 đô.")["has_latex"]


def test_pick_groups_on_dinh_va_khong_trung():
    """Cùng seed cho cùng lựa chọn; không chọn trùng cặp; xin nhiều hơn tổng thì lấy hết."""
    a = pick_groups([3, 5, 2], 4, random.Random(1))
    assert a == pick_groups([3, 5, 2], 4, random.Random(1))
    assert len(set(a)) == 4 and all(gi < [3, 5, 2][fi] for fi, gi in a)
    assert len(pick_groups([1, 1], 10, random.Random(0))) == 2


def test_make_record_ghep_truong_hoi_dap():
    """Trường "a+b" được nối bằng dòng trống, trường rỗng bị bỏ; extra chỉ giữ cột có trong dòng."""
    spec = ProbeSpec("x", "hf_rows", "x", text_field="q_vi+a_vi", en_field="q_en+a_en", extra=("score", "missing"))
    rec = make_record(spec, {"q_vi": "Hỏi", "a_vi": "Đáp", "q_en": "Q", "a_en": "", "score": 3}, "r1")
    assert rec == {"id": "r1", "text": "Hỏi\n\nĐáp", "en": "Q", "extra": {"score": 3}}


def test_sample_parquet_local(tmp_path):
    """Đọc đúng số dòng, chỉ cột cần, trên nhiều file và row group (hệ thống file local thay cho HfFileSystem)."""
    for i in range(3):
        table = pa.table({"text": [f"văn bản {i}-{j}" for j in range(40)], "id": [f"{i}-{j}" for j in range(40)],
                          "score": list(range(40)), "junk": ["x"] * 40})
        pq.write_table(table, tmp_path / f"f{i}.parquet", row_group_size=10)
    spec = ProbeSpec("t", "hf_parquet", str(tmp_path), extra=("score",))
    rows = sample_hf_parquet(spec, 25, seed=7, fs=fsspec.filesystem("file"))
    assert len(rows) == 25 and len({r["id"] for r in rows}) == 25
    assert all(set(r["extra"]) == {"score"} for r in rows)
    assert rows == sample_hf_parquet(spec, 25, seed=7, fs=fsspec.filesystem("file"))


def test_measure_va_summarize_offline():
    """Đo bằng bộ nhận diện heuristic + đếm từ; tổng hợp có tỷ lệ chưa dịch và tỷ lệ LaTeX hỏng."""
    vi = "Đây là một đoạn văn bản tiếng Việt khá dài để kiểm tra chất lượng của các nguồn dữ liệu ứng viên mới. " * 8
    records = [{"id": "1", "text": vi, "en": "This is a test.", "extra": {"score": [1.0, 3.0]}},
               {"id": "2", "text": "This text was never translated into Vietnamese at all. " * 10, "en": "x", "extra": {}},
               {"id": "3", "text": vi + r" Công thức $\ frac{1}{2}$.", "en": "y", "extra": {"score": 5}}]
    rows = measure_records(records, lang_model="heuristic", tokenizer="words")
    s = summarize(rows)
    assert s["n"] == 3 and s["mt_untranslated_share"] == round(1 / 3, 3)
    assert s["latex_broken_share"] == 1.0
    assert s["extra"]["score"]["median"] == 3.5


def test_measure_nfc_va_tu_khoa_spam():
    """Văn bản NFD được đổi về NFC trước khi đo và bị đếm vào non_nfc_share; từ khoá cờ bạc / người lớn được cờ lên."""
    import unicodedata
    vi = "Đây là một đoạn văn bản tiếng Việt khá dài để kiểm tra chất lượng của các nguồn dữ liệu ứng viên mới. " * 8
    nfd = unicodedata.normalize("NFD", vi)
    records = [{"id": "1", "text": nfd, "extra": {}}, {"id": "2", "text": vi + " Nhà cái uy tín, soi cầu miễn phí.", "extra": {}}]
    rows = measure_records(records, lang_model="heuristic", tokenizer="words")
    assert rows[0]["nfc_changed"] and not rows[1]["nfc_changed"]
    assert rows[0]["bytes"] == len(vi.encode("utf-8"))  # đo trên bản NFC, không phải NFD
    assert not rows[0]["gambling_kw"] and rows[1]["gambling_kw"]
    s = summarize(rows)
    assert s["non_nfc_share"] == 0.5 and s["gambling_kw_share"] == 0.5


def test_summarize_extra_url_va_chuoi():
    """Cột url thành danh sách tên miền; cột chuỗi đếm giá trị."""
    out = summarize_extra([{"url": "https://www.a.vn/x", "extractor": "docling"}, {"url": "http://a.vn/y", "extractor": "rolmOCR"}])
    assert out["url_hosts_top"] == [("a.vn", 2)]
    assert summarize_extra([{"link": "/a/r/1.epi"}, {"link": "/b/r/2.epi"}])["url_hosts_top"] == [("", 2)]  # link tương đối: không có tên miền
    assert dict(out["extractor"]) == {"docling": 1, "rolmOCR": 1}


def test_specs_hop_le():
    """Mọi spec có kind được hỗ trợ; dữ liệu dịch máy có trường bản gốc."""
    kinds = ("hf_parquet", "hf_rows", "hplt", "local_parquet", "jsonl_stream", "txt_xz_stream")
    assert all(s.kind in kinds for s in SPECS.values())
    assert SPECS["vi_pubmed"].en_field == "en"


def test_sample_jsonl_stream_glob_gz_va_xz(tmp_path):
    """Đọc jsonl.gz / jsonl.xz cục bộ qua glob: lấy đúng n bản, giữ cột extra, cùng seed cho cùng mẫu."""
    for i, opener in enumerate((gzip.open, lzma.open)):
        path = tmp_path / f"s{i}.jsonl.{'gz' if i == 0 else 'xz'}"
        with opener(path, "wt", encoding="utf-8") as f:
            for j in range(50):
                f.write(json.dumps({"text": f"Văn bản {i}-{j}", "url": f"http://a.vn/{i}/{j}"}, ensure_ascii=False) + "\n")
    spec = ProbeSpec("x", "jsonl_stream", (str(tmp_path / "s*"),), extra=("url",))
    a = sample_jsonl_stream(spec, 10, seed=3)
    assert len(a) == 10 and all(r["extra"]["url"].startswith("http://a.vn/") for r in a)
    assert a == sample_jsonl_stream(spec, 10, seed=3)


def test_sample_txt_xz_stream_tach_van_ban_theo_dong_trong(tmp_path):
    """Kiểu CC-100: các văn bản cách nhau bằng dòng trống; dòng trống liên tiếp không sinh văn bản rỗng."""
    path = tmp_path / "vi.txt.xz"
    with lzma.open(path, "wt", encoding="utf-8") as f:
        for j in range(30):
            f.write(f"Dòng một {j}\nDòng hai {j}\n\n\n")
    spec = ProbeSpec("x", "txt_xz_stream", (str(path),))
    docs = sample_txt_xz_stream(spec, 5, seed=1)
    assert len(docs) == 5 and all(d["text"].count("\n") == 1 and d["text"].strip() for d in docs)


def test_sample_local_parquet_doc_thu_muc_dia(tmp_path):
    """local_parquet đọc parquet trên đĩa bằng cùng đường với hf_parquet."""
    pq.write_table(pa.table({"text": [f"vb {i}" for i in range(40)], "url": ["u"] * 40}), tmp_path / "a.parquet", row_group_size=10)
    spec = ProbeSpec("x", "local_parquet", str(tmp_path), extra=("url",))
    out = sample_local_parquet(spec, 8, seed=2)
    assert 0 < len(out) <= 8 and all(r["extra"] == {"url": "u"} for r in out)
