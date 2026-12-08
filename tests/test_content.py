"""
Test stage content (5b, NS-55 / K-34 / K-35): khớp cụm từ theo ranh giới từ, luật mật độ 5 điều kiện, cụm ngữ cảnh, loại theo cả
văn bản, nguồn được miễn, áp file phụ chỉ lên bản ghi `kept`, verdict dedup vòng 2 không làm sống lại `rejected:content`, và stage
trong runner (vân tay riêng, không làm chạy lại dedup, --keep-stale khi dữ liệu thô đã mất). Không cần mạng.
"""

import json
import shutil

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from tests.test_finalize_parsers import prose
from tests.test_pipeline import SOURCES, make_cfg
from vi_corpus.pipeline import content
from vi_corpus.pipeline.dedup_global import apply_verdict
from vi_corpus.pipeline.runner import fingerprints, run_pipeline

LEX = {
    "version": "t1",
    "word_floor": 100,
    "exempt_sources": ["phap_luat"],
    "categories": {
        "gambling": {
            "reason": "content_gambling", "density": 6.0, "min_score": 3.0, "min_distinct": 2, "min_strong": 1,
            "strong_density": 3.0, "context_min": 2, "context_density": 2.0, "context_factor": 2.0,
            "context": ["công an", "khởi tố", "điều tra"],
            "strong": ["nhà cái", "nhà cái uy tín", "soi kèo", "lô đề", "cá cược"],
            "medium": ["cá độ", "casino", "đánh bạc"],
        },
    },
}


def _row(doc_id, text, parent=None, status="kept", source="fineweb2_vi"):
    """Bản ghi tối thiểu cho scan_rows / apply_side."""
    return {"doc_id": doc_id, "parent_doc_id": parent, "source_key": source, "status": status, "text": text,
            "word_count": len(text.split()), "reason_codes": [], "dedup_family_id": doc_id}


def _filler(n):
    """n từ trung tính."""
    return " ".join(["người dân thành phố phát triển kinh tế"] * (n // 6))


def _flags(rows, lex=None):
    """{doc_id: flags} của các đoạn có khớp."""
    return {s["doc_id"]: s["flags"] for s in content.scan_rows(rows, lex or content.Lexicon(LEX))}


def test_khop_theo_ranh_gioi_tu_va_cum_dai_nhat():
    """Không khớp giữa từ; cụm dài hơn thắng cụm ngắn chồng lên nó; khoảng trắng / xuống dòng giữa các tiếng vẫn khớp."""
    lex = content.Lexicon(LEX)
    assert lex.hits("vấn đề lô đềx và anh nhà cáibạn") == {}
    h = lex.hits("Nhà Cái Uy Tín số một, nhà\ncái khác")
    assert h["gambling"] == {"nhà cái uy tín": 1, "nhà cái": 1}


def test_cum_trung_lap_bao_loi():
    """Một cụm có ở hai danh sách là lỗi cấu hình."""
    bad = json.loads(json.dumps(LEX))
    bad["categories"]["gambling"]["medium"].append("soi kèo")
    with pytest.raises(ValueError):
        content.Lexicon(bad)


def test_luat_mat_do():
    """Trang soi kèo bị loại; tin tức nhắc một cụm vài lần (thiếu cụm khác nhau) và đoạn dài loãng thì không."""
    spam = "Soi kèo hôm nay tại nhà cái uy tín, cá cược an toàn, nhà cái trả thưởng nhanh. " + _filler(120)
    news = "Đội tuyển thắng trận, cá độ bị cấm. Cá độ là vi phạm, cá độ gây hại. " + _filler(120)
    long_ = "Bài viết có câu nhà cái và cá cược một lần. " + _filler(2000)
    flags = _flags([_row("a", spam), _row("b", news), _row("c", long_)])
    assert flags["a"] == ["gambling"]
    assert flags["b"] == [] and flags["c"] == []


def test_cum_ngu_canh_noi_nguong():
    """Tin công an triệt phá đường dây cá cược (đủ dày cụm ngữ cảnh) được nới ngưỡng gấp đôi nên không bị loại."""
    core = "Đường dây cá cược qua nhà cái và casino, đánh bạc trái phép. "
    ctx = "Công an khởi tố vụ án, cơ quan điều tra làm rõ. Công an tạm giữ. "
    base = _filler(300)
    plain, news = _row("p", core + base), _row("n", core + ctx + base)
    m_plain = content.Lexicon(LEX).measure(content.Lexicon(LEX).hits(plain["text"])["gambling"], plain["word_count"])
    assert m_plain["density"] >= 6.0  # không có ngữ cảnh thì đủ ngưỡng
    flags = _flags([plain, news])
    assert flags["p"] == ["gambling"] and flags["n"] == []


def test_loai_theo_ca_van_ban_va_mien_nguon():
    """Đoạn không có từ khoá thuộc văn bản bị đánh dấu cũng bị loại; nguồn được miễn và bản ghi không `kept` bị bỏ qua."""
    spam = "Soi kèo nhà cái, lô đề, cá cược, nhà cái uy tín, soi kèo. " + _filler(60)
    rows = [_row("d#c0", spam, parent="d"), _row("d#c1", _filler(60), parent="d"),
            _row("e", spam, source="phap_luat"), _row("f", spam, status="rejected:quality")]
    flags = _flags(rows)
    assert flags == {"d#c0": ["gambling"], "d#c1": ["gambling"]}


def test_ap_file_phu_chi_dong_vao_kept_va_verdict_khong_hoi_sinh(tmp_path):
    """apply_side chỉ đổi đoạn `kept`, thêm reason code; sau đó apply_verdict không đổi lại `rejected:content`."""
    lex = content.Lexicon(LEX)
    rows = [_row("a", "x"), _row("b", "y", status="rejected:duplicate"), _row("c", "z")]
    side = [{"doc_id": "a", "flags": ["gambling"]}, {"doc_id": "b", "flags": ["gambling"]}, {"doc_id": "c", "flags": []}]
    st = content.apply_side(rows, side, lex)
    assert st == {"rejected": 1, "by_reason": {"content_gambling": 1}, "by_source": {"fineweb2_vi": 1}}
    assert [r["status"] for r in rows] == ["rejected:content", "rejected:duplicate", "kept"]
    assert rows[0]["reason_codes"] == ["content_gambling"]
    verdict = tmp_path / "v.parquet"
    pq.write_table(pa.Table.from_pylist([{"doc_id": d, "status": "kept", "dup_kind": None, "dup_of": None, "dedup_family_id": "F"}
                                         for d in "abc"]), verdict)
    apply_verdict(rows, verdict)
    assert rows[0]["status"] == "rejected:content"


def _root(tmp_path):
    """Data root giả sea_pile_v2: 12 bài thường + 1 bài cờ bạc."""
    d = tmp_path / "raw/sea_vi/sea_pile_v2/vi"
    d.mkdir(parents=True)
    texts = [prose(25, i) for i in range(12)]
    texts.append(prose(10, 99) + " Soi kèo nhà cái uy tín hôm nay, cá cược bóng đá, nhà cái trả thưởng, lô đề, soi kèo. " + prose(10, 98))
    pq.write_table(pa.table({"text": texts}), d / "a.parquet")
    return tmp_path


def test_stage_content_trong_runner(tmp_path):
    """
    Stage content ghi 05b_content.parquet, finalize bỏ đoạn bị loại khỏi clean, audit có mục content; đổi file danh sách chỉ đổi vân tay
    từ content trở đi và chạy lại không đụng 05_dedup.
    """
    root = _root(tmp_path)
    kw = tmp_path / "kw.json"
    kw.write_text(json.dumps(LEX, ensure_ascii=False), encoding="utf-8")
    cfg = make_cfg(mix={"sea_pile_v2": 13}, embed_spec=None, content_keywords=str(kw), build_knowledge=False)
    run = root / "run"
    m = run_pipeline(SOURCES, root, run, cfg, with_report=False)
    assert (run / "05b_content.parquet").exists()
    assert m["content"]["rejected"] >= 1 and m["content"]["by_reason"] == {"content_gambling": m["content"]["rejected"]}
    clean = pq.read_table(run / "clean.parquet").column("text").to_pylist()
    assert not any("Soi kèo" in t for t in clean) and len(clean) >= 10
    audit = json.loads((run / "audit.json").read_text(encoding="utf-8"))
    assert audit["content"]["sea_pile_v2"]["content_gambling"] == m["content"]["rejected"]
    assert audit["funnel"]["sea_pile_v2"]["rejected:content"] == m["content"]["rejected"]

    ded = (run / "05_dedup.parquet").stat().st_mtime_ns
    side = (run / "05b_content.parquet").stat().st_mtime_ns
    run_pipeline(SOURCES, root, run, cfg, with_report=False)  # chạy lại: dùng lại file phụ
    assert (run / "05b_content.parquet").stat().st_mtime_ns == side

    looser = json.loads(json.dumps(LEX))
    looser["categories"]["gambling"]["density"] = 1000.0
    kw2 = tmp_path / "kw2.json"
    kw2.write_text(json.dumps(looser), encoding="utf-8")
    cfg2 = make_cfg(mix={"sea_pile_v2": 13}, embed_spec=None, content_keywords=str(kw2), build_knowledge=False)
    a, b = fingerprints(SOURCES, root, cfg), fingerprints(SOURCES, root, cfg2)
    assert [k for k in a if a[k] != b[k]] == ["content", "embed", "reduce"]
    m2 = run_pipeline(SOURCES, root, run, cfg2, with_report=False)
    assert (run / "05_dedup.parquet").stat().st_mtime_ns == ded
    assert m2["content"]["rejected"] == 0
    assert len(pq.read_table(run / "clean.parquet")) == len(clean) + m["content"]["rejected"]


def test_content_keep_stale_khi_mat_du_lieu_tho(tmp_path):
    """Đường FP-03 (SEA đã xoá raw): run có sẵn 05_dedup, chưa có content; --keep-stale vẫn chạy được content + finalize."""
    root = _root(tmp_path)
    cfg = make_cfg(mix={"sea_pile_v2": 13}, embed_spec=None, build_knowledge=False)
    run = root / "run"
    run_pipeline(SOURCES, root, run, cfg, until="dedup")
    shutil.rmtree(root / "raw")
    with pytest.raises(RuntimeError):
        run_pipeline(SOURCES, root, run, cfg, with_report=False)
    m = run_pipeline(SOURCES, root, run, cfg, with_report=False, keep_stale=True)
    assert (run / "05b_content.parquet").exists() and (run / "clean.parquet").exists()
    assert m["content"]["rejected"] >= 1
