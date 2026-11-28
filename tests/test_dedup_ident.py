"""
Test dedup mờ theo định danh của văn bản pháp luật (V-33, NS-44): doc_ident, bậc ngưỡng, dedup_docs / dedup_rows với nguồn bật
SourceProfile.dedup_ident, và vòng 2 (global_verdict). Không cần mạng.
"""

import json
import random

import numpy as np

from tests.test_pipeline import _row, make_cfg
from vi_corpus.pipeline.dedup import dedup_docs, dedup_rows, doc_ident, ident_threshold, minhash
from vi_corpus.pipeline.dedup_global import global_verdict

T = (0.7, 0.85, 0.99)


def _words(n: int, seed: int = 1) -> list[str]:
    """n từ giả có thứ tự cố định, đủ khác nhau để shingle 5 từ gần như duy nhất."""
    rng = random.Random(seed)
    return [f"w{rng.randrange(10**6)}" for _ in range(n)]


def _variant(words: list[str], k: int) -> str:
    """Bản sao `words` đổi k từ cách đều nhau: mỗi từ đổi làm mất 5 shingle nên Jaccard ~ (N - 5k) / (N + 5k), N = 296 shingle (k=3: ~0,9; k=7: ~0,79; k=9: ~0,74)."""
    step = len(words) // (k + 1)
    swap = {step * (j + 1) for j in range(k)}
    return " ".join(f"x{i}" if i in swap else w for i, w in enumerate(words))


def _jaccard(a: str, b: str) -> float:
    """Jaccard ước lượng từ MinHash, cùng cách pipeline tính."""
    return float((minhash(a) == minhash(b)).mean())


def _doc(i: int, text: str, ident: str | None) -> dict:
    """Văn bản cho dedup_docs (cùng ưu tiên, nên chỉ số nhỏ = bản giữ)."""
    return {"doc_id": f"d{i}", "sha": f"sha{i}", "sig": minhash(text), "ident": ident}


def test_doc_ident_chiu_duoc_cach_viet_khac_nhau():
    """Số hiệu viết khác (QD/QĐ, thêm năm, dấu chấm) cho cùng ident; legacy và site đọc cùng dạng."""
    a = doc_ident({"so_hieu": "63/2016/QD-UBND", "ngay_ban_hanh": "21/09/2016"})
    assert a == "63|2016|2016-09-21"
    assert doc_ident({"so_hieu": "063/2016/QĐ-UBND,", "ngay_ban_hanh": "21/09/2016"}) == a
    assert doc_ident({"document_number": "63/2016/QĐ-UBND", "issuance_date": "2016-09-21T00:00:00"}) == a
    assert doc_ident({"so_hieu": "Luật", "ngay_ban_hanh": "21/09/2016"}) == ""  # không có chữ số
    assert doc_ident({"so_hieu": "1/QĐ", "ngay_ban_hanh": None}) == "" and doc_ident({}) == ""


def test_ident_threshold_cac_bac():
    """Cùng ngày -> 0,7; cùng số + năm lệch ngày -> 0,85; khác hoặc chưa rõ -> 0,99; ident None -> ngưỡng nền."""
    x = "63|2016|2016-09-21"
    assert ident_threshold(x, x, 0.8, T) == 0.7
    assert ident_threshold(x, "63|2016|2016-09-30", 0.8, T) == 0.85
    assert ident_threshold(x, "62|2016|2016-09-21", 0.8, T) == 0.99
    assert ident_threshold(x, "63|2017|2017-01-01", 0.8, T) == 0.99
    assert ident_threshold(x, "", 0.8, T) == 0.99 and ident_threshold("", "", 0.8, T) == 0.99
    assert ident_threshold(x, None, 0.8, T) == 0.8 and ident_threshold(None, None, 0.8, T) == 0.8


def test_van_ban_cung_khuon_khac_so_hieu_khong_bi_gop():
    """Hai văn bản khác số hiệu, Jaccard ~0,9 (cùng khuôn "Lệnh công bố Luật X"): ngưỡng cũ gộp nhầm, ngưỡng ident giữ riêng."""
    words = _words(300)
    a, b = " ".join(words), _variant(words, 3)
    assert 0.8 <= _jaccard(a, b) < 0.99
    docs = [_doc(0, a, "12|2005|2005-06-27"), _doc(1, b, "9|2005|2005-06-27")]
    assert dedup_docs(docs, 0.8)[0] == [0, 0]  # không ident: gộp (hành vi cũ)
    assert dedup_docs(docs, 0.8, T)[0] == [0, 1]  # có ident: giữ riêng


def test_cung_so_hieu_ngay_gop_tu_jaccard_thap_ma_lech_ngay_can_cao_hon():
    """Cùng số hiệu + năm: đúng ngày gộp ở Jaccard ~0,75; lệch ngày thì cần ~0,85."""
    words = _words(300, seed=2)
    a, b = " ".join(words), _variant(words, 7)
    j = _jaccard(a, b)
    assert 0.72 <= j < 0.85, j
    same_day = [_doc(0, a, "5|2010|2010-03-04"), _doc(1, b, "5|2010|2010-03-04")]
    other_day = [_doc(0, a, "5|2010|2010-03-04"), _doc(1, b, "5|2010|2010-03-09")]
    assert dedup_docs(same_day, 0.8, T)[0] == [0, 0]
    assert dedup_docs(other_day, 0.8, T)[0] == [0, 1]


def test_gan_nhu_giong_het_van_gop_du_khac_so_hieu():
    """Chữ gần như giống hệt (Jaccard >= 0,99, vd bản đăng trùng sai số hiệu) vẫn gộp."""
    words = _words(400, seed=3)
    a = " ".join(words)
    b = a + " them"  # thêm một từ: chỉ thêm một shingle
    assert _jaccard(a, b) >= 0.99
    docs = [_doc(0, a, "240|1993|1993-05-24"), _doc(1, b, "241|1993|1993-05-24")]
    assert dedup_docs(docs, 0.8, T)[0] == [0, 0]


def test_van_ban_khong_co_ident_dung_nguong_nen():
    """Cặp có một văn bản ngoài nguồn ident (None) dùng ngưỡng nền 0,8 như cũ."""
    words = _words(300, seed=4)
    a, b = " ".join(words), _variant(words, 3)
    docs = [_doc(0, a, "12|2005|2005-06-27"), _doc(1, b, None)]
    assert dedup_docs(docs, 0.8, T)[0] == [0, 0]


def test_vong_hai_dung_cot_ident_va_ngoai_le_khong_ident():
    """global_verdict: dòng kho có ident dùng bậc ngưỡng; dòng không có cột ident (kho cũ) dùng ngưỡng nền."""
    words = _words(300, seed=6)
    a, b = " ".join(words), _variant(words, 3)

    def item(i: int, text: str, ident: str | None) -> dict:
        row = {"doc_id": f"d{i}", "source_key": "phap_luat", "dedup_group": "cpt", "doc_sha256": f"s{i}", "quality_score": 80.0,
               "priority": 3, "alive": True, "minhash": minhash(text).astype(np.uint32).tobytes()}
        if ident is not None:
            row["ident"] = ident
        return row

    verdict, _ = global_verdict([item(0, a, "12|2005|2005-06-27"), item(1, b, "9|2005|2005-06-27")], 0.8, ident_thresholds=T)
    assert {v["doc_id"]: v["status"] for v in verdict} == {"d0": "kept", "d1": "kept"}
    verdict, _ = global_verdict([item(0, a, None), item(1, b, None)], 0.8, ident_thresholds=T)
    assert {v["doc_id"]: v["status"] for v in verdict} == {"d0": "kept", "d1": "duplicate"}


def test_dedup_rows_phap_luat_doc_ident_tu_meta():
    """dedup_rows với nguồn phap_luat: ident lấy từ meta JSON, hai văn bản cùng khuôn khác số hiệu không bị loại; cùng số hiệu + ngày thì bị loại."""
    words = _words(300, seed=7)
    a, b = " ".join(words), _variant(words, 3)
    cfg = make_cfg(mix={"phap_luat": 1})

    def row(i: int, text: str, so_hieu: str) -> dict:
        r = _row(f"phap_luat:{i}", text, key="phap_luat")
        r["meta"] = json.dumps({"so_hieu": so_hieu, "ngay_ban_hanh": "27/06/2005"})
        return r

    rows, stats = dedup_rows([row(0, a, "12/2005/L-CTN"), row(1, b, "09/2005/L-CTN")], cfg)
    assert [r["status"] for r in rows] == ["kept", "kept"], stats
    rows, _ = dedup_rows([row(0, a, "12/2005/L-CTN"), row(1, b, "12/2005/L-CTN")], cfg)
    assert [r["status"] for r in rows] == ["kept", "rejected:duplicate"]


def test_bao_ham_l1_noi_long_khi_cung_so_hieu_ngay():
    """Bản site cụt khớp 2/4 đoạn dài với bản legacy đầy đủ: bị loại (contained) khi cùng số hiệu + ngày, được giữ khi khác số hiệu."""
    def para(tag: str) -> str:
        return " ".join(f"{tag}{i}" for i in range(30))

    big = "\n\n".join(para(t) for t in "abcdefgh")
    stub = "\n\n".join((para("a"), para("b"), para("x"), para("y")))  # 2/4 đoạn trùng, hai đoạn kia khác (như đoạn bìa)

    def run(so_big: str) -> list[dict]:
        rows = []
        for did, text, so in (("big", big, so_big), ("small", stub, "5/2010/QĐ")):
            r = _row(did, text, key="phap_luat")
            r["meta"] = json.dumps({"so_hieu": so, "ngay_ban_hanh": "04/03/2010"})
            rows.append(r)
        return dedup_rows(rows, make_cfg(mix={"phap_luat": 1}))[0]

    same = {r["doc_id"]: r for r in run("5/2010/QĐ")}
    assert same["big"]["status"] == "kept" and same["small"]["status"] == "rejected:duplicate" and same["small"]["dup_kind"] == "contained"
    other = {r["doc_id"]: r for r in run("6/2010/QĐ")}
    assert other["small"]["status"] == "kept"
