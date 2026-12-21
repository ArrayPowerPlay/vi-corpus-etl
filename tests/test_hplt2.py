"""Kiểm phần riêng của nguồn hplt2_vi: luật làm sạch dòng, meta của adapter, lớp lọc rác web, hồ sơ và thứ tự ưu tiên."""

import json
from datetime import datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vi_corpus.common.registry import SOURCES
from vi_corpus.fineweb2 import junk
from vi_corpus.hplt2.clean import clean_hplt2
from vi_corpus.hplt2.doorway import is_doorway
from vi_corpus.pipeline import content
from vi_corpus.pipeline.config import PROFILES, SOURCE_PRIORITY, RunConfig
from vi_corpus.pipeline.ingest import iter_row_group_source


def test_clean_drops_ui_lines_and_empty_bullets():
    """Chỉ dòng giao diện và gạch đầu rỗng bị bỏ; dòng có nội dung giữ nguyên, kể cả khi chứa cụm giao diện ở giữa câu."""
    text = "\n".join([
        "Cách làm bánh chưng", "-", "- ", "- Lá dong, gạo nếp.", "Đăng ký: Đăng Nhận xét (Atom)", "- Bạn Không thể Gửi trả lời",
        "Bình luận(0) Đăng nhập để gửi bình luận!", "[ad_1]", "Nội quy - Quy định", "Loading...",
        "Trang báo lỗi khi đang tải... nên người dùng phải chờ.", "Anh ấy nói bạn không thể gửi trả lời cho tin nhắn đó.",
    ])
    assert clean_hplt2(text).split("\n") == [
        "Cách làm bánh chưng", "- Lá dong, gạo nếp.", "Trang báo lỗi khi đang tải... nên người dùng phải chờ.",
        "Anh ấy nói bạn không thể gửi trả lời cho tin nhắn đó.",
    ]


def test_ingest_maps_meta_and_keeps_raw_hash(tmp_path):
    """Cột u / ts / collection / id / doc_scores vào meta dưới tên url / date / dump / id / wds; chữ được làm sạch, băm là của chữ gốc."""
    folder = tmp_path / "raw" / "hplt2_vi" / "vie_Latn_1"
    folder.mkdir(parents=True)
    raw = "Tiêu đề\n-\nNội dung bài viết."
    pq.write_table(pa.table({"u": ["http://a.vn/x"], "ts": [datetime(2021, 8, 3, 22, 56, 50)], "collection": ["cc21"], "id": ["abc"],
                             "doc_scores": [[7.6000001, 10.0]], "text": [raw]}), folder / "train-00000.parquet")
    (rec,) = list(iter_row_group_source(SOURCES["hplt2_vi"], tmp_path, RunConfig(mix={"hplt2_vi": 1})))
    assert rec["text"] == "Tiêu đề\nNội dung bài viết."
    assert json.loads(rec["meta"]) == {"url": "http://a.vn/x", "date": "2021-08-03T22:56:50", "dump": "cc21", "id": "abc", "wds": 7.6}
    assert rec["source_path"] == "raw/hplt2_vi/vie_Latn_1/train-00000.parquet"
    from vi_corpus.common.schema import text_sha256
    assert rec["source_sha256"] == text_sha256(raw)


def test_profile_priority_and_junk_layer():
    """hplt2_vi ưu tiên thấp nhất, chia phần được, và đi qua lớp lọc rác web ở stage content; vân tay nguồn khác không có khoá đó."""
    assert PROFILES["hplt2_vi"].junk_min_share == 0.05
    assert SOURCE_PRIORITY["hplt2_vi"] == max(v for k, v in SOURCE_PRIORITY.items() if k not in ("cbba_toaan", "medical_vi", "ccnews_vi", "hplt3_vi", "tcvn_qcvn"))  # ccnews_vi = 12, cbba_toaan = 14 (bản án, xếp sau để anle thắng khi trùng), medical_vi = 13
    assert "hplt2_vi" in junk.SOURCES
    assert "fineweb2_junk" in content.identity(RunConfig(mix={"hplt2_vi": 1}))
    assert "fineweb2_junk" not in content.identity(RunConfig(mix={"sea_pile_v2": 1}))
    assert "hplt2_doorway" in content.identity(RunConfig(mix={"hplt2_vi": 1}))
    assert "hplt2_doorway" not in content.identity(RunConfig(mix={"fineweb2_vi": 1}))



GOLDEN = [json.loads(line) for line in (Path(__file__).parent / "data" / "hplt2_golden.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("case", GOLDEN, ids=[c["note"] for c in GOLDEN])
def test_golden(case):
    """Ca vàng từ đọc tay: luật làm sạch dòng và luật URL trang cửa sinh tự động."""
    if case["kind"] == "doorway":
        assert is_doorway(case["url"]) is case["expect"]
    else:
        assert clean_hplt2(case["raw"]) == case["expect"]
