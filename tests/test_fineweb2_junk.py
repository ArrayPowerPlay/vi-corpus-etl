"""Kiểm phần riêng của fineweb2_vi: sửa chữ giả lúc ingest (vi_corpus.fineweb2.clean) và lọc rác web ở stage content (vi_corpus.fineweb2.junk)."""

import json

from vi_corpus.fineweb2 import junk
from vi_corpus.fineweb2.clean import obfuscated_words, restore_lookalikes
from vi_corpus.pipeline import content
from vi_corpus.pipeline.config import PROFILES, RunConfig, SourceProfile
from vi_corpus.pipeline.quality import score_metrics


def _row(doc_id: str, text: str, url: str = "https://vi.example.org/bai-viet", source: str = "fineweb2_vi", parent: str | None = None) -> dict:
    """Bản ghi tối thiểu sau dedup."""
    return {"doc_id": doc_id, "parent_doc_id": parent, "source_key": source, "status": "kept", "text": text,
            "word_count": len(text.split()), "meta": json.dumps({"url": url}), "reason_codes": []}


def _scan(rows: list[dict]) -> dict[str, list[str]]:
    """Chạy lớp lọc rác với luật mặc định; trả {doc_id: flags}."""
    lex = content.lexicon_for(RunConfig(mix={"fineweb2_vi": 1}))
    return {s["doc_id"]: s["flags"] for s in junk.scan(rows, junk.rules(content.file_digest), lex)}


def test_restore_lookalikes_only_when_several_words():
    """Đổi chữ giả về Latinh khi >= 3 từ bị giả; một từ lẻ và từ thuần Kirin giữ nguyên."""
    text = "Hãу ѕắm ngaу một chiếc ᴠáу đẹp. Москва"
    new, n = restore_lookalikes(text)
    assert new == "Hãy sắm ngay một chiếc váy đẹp. Москва" and n == 4
    assert restore_lookalikes("chỉ một từ ѕố lẻ")[0] == "chỉ một từ ѕố lẻ"
    assert restore_lookalikes("βcaroten và μmol là ký hiệu")[1] == 0


def test_obfuscated_words_needs_vietnamese_letters():
    """Chỉ đếm từ vừa có chữ lạ vừa có chữ có dấu tiếng Việt (không đếm phiên âm, tên Hy Lạp)."""
    assert obfuscated_words("ռgười τhể ᴄũng") == 3
    assert obfuscated_words("Σωκράτης ʃ ŋ") == 0


def test_spun_text_flagged_normal_text_not():
    """Bài bị máy thay từ đồng nghĩa bị loại; bài thường có một cụm 'weak' lẻ thì không."""
    spun = ("Đây là phiên phiên bản mới, bạn dạng thân của nó đơn giản và giản dị. " * 3 + "nội dung " * 200).strip()
    normal = ("Rượu cồn được dùng để sát trùng vết thương. " + "nội dung bình thường " * 100).strip()
    flags = _scan([_row("fineweb2_vi:a:1", spun), _row("fineweb2_vi:a:2", normal)])
    assert flags == {"fineweb2_vi:a:1": ["spun"]}


def test_gambling_url_needs_strong_term():
    """Trang trên tên miền cờ bạc bị loại khi chữ có >= 1 cụm strong; tin bóng đá không có cụm nào thì giữ."""
    text = "Hướng dẫn chơi game bài trực tuyến cho người mới. " + "nội dung " * 200
    plain = "Trận đấu tối qua kết thúc với tỷ số 2-1. " + "nội dung " * 200
    flags = _scan([_row("fineweb2_vi:a:1", text, "https://abc.w88vn.com/huong-dan"),
                   _row("fineweb2_vi:a:2", plain, "https://abc.w88vn.com/tin-bong-da"),
                   _row("fineweb2_vi:a:3", text, "https://vnexpress.net/game")])
    assert flags == {"fineweb2_vi:a:1": ["gambling_url"]}


def test_adult_url_path_and_whole_document():
    """Đường dẫn 'bonporn' + một cụm strong: loại cả văn bản (mọi đoạn cùng parent_doc_id)."""
    url = "https://trans-free.ru/bonporn/truyen-ba"
    rows = [_row("fineweb2_vi:a:1#c0", "Đọc truyện 18+ mới nhất. " + "chữ " * 300, url, parent="fineweb2_vi:a:1"),
            _row("fineweb2_vi:a:1#c1", "chữ " * 300, url, parent="fineweb2_vi:a:1")]
    assert _scan(rows) == {"fineweb2_vi:a:1#c0": ["adult_url"], "fineweb2_vi:a:1#c1": ["adult_url"]}


def test_other_sources_untouched():
    """Lớp lọc rác chỉ chấm fineweb2_vi: bản ghi SEA không bị đụng, và vân tay content của run không có fineweb2_vi không đổi."""
    spun = "phiên phiên bản bạn dạng thân đơn giản và giản dị " * 20
    assert _scan([_row("sea_pile_v2:a:1", spun, source="sea_pile_v2")]) == {}
    assert "fineweb2_junk" not in content.identity(RunConfig(mix={"sea_pile_v2": 1}))
    assert "fineweb2_junk" in content.identity(RunConfig(mix={"fineweb2_vi": 1}))


def test_run_content_reason_codes():
    """run_content + apply_side: đoạn bị lớp rác đánh dấu thành rejected:content với reason content_spun."""
    cfg = RunConfig(mix={"fineweb2_vi": 1})
    rows = [_row("fineweb2_vi:a:1", ("phiên phiên bản bạn dạng thân văn phiên bản " * 5) + "chữ " * 200)]
    side, stats = content.run_content(rows, cfg)
    applied = content.apply_side(rows, side, content.lexicon_for(cfg))
    assert rows[0]["status"] == "rejected:content" and rows[0]["reason_codes"] == ["content_spun"]
    assert applied["rejected"] == 1 and stats["fineweb2_junk"]["flagged_chunks"] == 1


def test_nodiac_threshold_per_profile():
    """fineweb2_vi dùng ngưỡng lost_diacritics 0,05; hồ sơ mặc định vẫn 0,02."""
    m = {"words": 300, "alpha": 0.8, "replacement": 0.0, "rep_trigram": 0.0, "dup_line": 0.0, "digit": 0.0, "symbol": 0.1, "upper": 0.05,
         "mean_word_len": 4.0, "url": 0.0, "boilerplate_line": 0.0, "lines": 3, "short_line": 0.0, "bullet": 0.0, "end_punct": 1.0, "unaccented": 0.03}
    assert "lost_diacritics" in score_metrics(m, "vi", SourceProfile())[1]
    assert "lost_diacritics" not in score_metrics(m, "vi", PROFILES["fineweb2_vi"])[1]


def test_doorway_spam_path_and_template():
    """Trang cửa sinh tự động (dạng đường dẫn) và câu khuôn spam bị loại; đường dẫn bài thường không."""
    text = "bầu trời của em anime\ncủa Theo thông tin mới nhất các trận đấu. " + "chữ " * 200
    flags = _scan([_row("fineweb2_vi:a:1", text, "http://freeimageparking.com/nku/ff118cd0910.html"),
                   _row("fineweb2_vi:a:2", "soi lô是央视新闻结合多年的产业研究专业经验 " + "chữ " * 200),
                   _row("fineweb2_vi:a:3", text, "https://vntaiwan.catholic.org.tw/22news/22news0474.htm")])
    assert flags == {"fineweb2_vi:a:1": ["spam"], "fineweb2_vi:a:2": ["spam"]}
