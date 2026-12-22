"""
Bản ghi schema chung (CORPUS_SCHEMA) của giáo trình, sinh từ kết quả trích text, và xuất Parquet.

Mỗi tài liệu (một sha256 file) một bản ghi. Text là các trang đã làm sạch (vi_corpus.common.pdf_text.clean_pages,
áp dụng lúc sinh bản ghi, không lưu vào interim) nối thành một văn bản. Chưa phân loại sách/slide, ngôn ngữ,
chất lượng (các trường language, quality_band... để trống cho các stage sau).

GB-11 (2026-12-10): trước khi làm sạch trang, khôi phục chữ "ư" mà font đời cũ vẽ thành "-" ("n-ớc", "tr-ờng", "Nh- ợc") bằng bộ sửa của VJOL
(vi_corpus.vjol.hyphen_fix.restore_u_in_pages, J-33..J-57, các lớp kiểm âm tiết thật / chỗ mơ hồ giữ nguyên). Lỗi nằm cả ở trang lớp chữ TCVN3 lẫn trang OCR
(ảnh trang cũng in "-"), nên sửa lúc sinh bản ghi thay vì lúc trích. Thiếu tập âm tiết thì bỏ bước này (ghi cảnh báo).
Chỉ bật cho tài liệu có ít nhất U_FONT_MIN_HITS chỗ "n-ớc" / "tr-ờng" (restore_u_giao_trinh): đo trên nguồn giao_trinh gốc, bật cho mọi tài liệu thì sách kỹ thuật /
tiếng Anh bị sửa nhầm hàng loạt ("V-A" vôn-ampe -> "VƯA", mạch "L-C" -> "LƯC", "x - u" -> "xưu").
"""

import json
import logging
import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path

from vi_corpus.common.parquet_export import export_parquet  # noqa: F401 — tên cũ vẫn import được từ đây
from vi_corpus.common.pdf_text import clean_pages
from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256
from vi_corpus.common.state import read_json
from vi_corpus.giao_trinh.extract import TEXT_DIR
from vi_corpus.vjol.hyphen_fix import font_hyphen_hits, restore_u_in_pages

logger = logging.getLogger("vi_corpus")
SYLLABLES_REL = "processed/ocr_bakeoff/syllables.json"  # tập âm tiết cho bộ khôi phục "ư"
U_FONT_MIN_HITS = 3  # số chỗ "n-ớc" / "tr-ờng" tối thiểu của tài liệu để bật bộ khôi phục "ư"

OUT_PATH = "processed/giao_trinh/giao_trinh.parquet"
# GB-12 (chủ dự án: "không kiểm tra các file luật, nghị định, thông tư, QCVN"): văn bản pháp luật lặp câu chữ theo khuôn ("a) Có tổ chức;",
# "Phạt tiền từ ... đồng đến ... đồng"), nên stage prepare / quality coi là lặp và cắt / loại oan. Nhận theo TÊN FILE (không theo thư mục): luật,
# bộ luật (BLHS), nghị định (NĐ-CP), thông tư (TT-), QCVN; bỏ qua sách / bài giảng / giáo trình nói về pháp luật (LEGAL_NAME_EXCLUDE).
# Bản ghi khớp có meta "doc_type": "legal" (vi_corpus.pipeline.lines.repeat_exempt).
LEGAL_NAME = re.compile(r"(?:^|[\W_])(?:(?:bộ\s*luật|luật|luat|blhs|nghị\s*định|nghi\s*dinh|n[đd]-?cp|thông\s*tư|thong\s*tu|qcvn)(?=[\W_\d]|$)"
                        r"|tt(?=[-_]))")
LEGAL_NAME_EXCLUDE = re.compile(r"giáo\s*trình|giao\s*trinh|bài\s*giảng|bai[\s_]*giang|đại\s*cương|chính\s*sách|đạo\s*đức|tôn\s*giáo")
# Định dạng mà mỗi dòng đã là một đoạn (slide, đoạn văn Word, khối HTML / EPUB): clean_pages không bỏ tiêu đề chạy
# và không ghép dòng (xem clean_pages, slides=True). PDF / DJVU thì làm sạch theo trang như sách.
LINE_PARAGRAPH_FORMATS = frozenset({"pptx", "ppt", "docx", "doc", "html", "epub"})


def restore_u_giao_trinh(pages: list[str], vocab: frozenset[str] | None) -> tuple[list[str], int]:
    """
    Khôi phục "ư" bị font vẽ thành "-" cho một tài liệu giáo trình, chỉ khi tài liệu có ít nhất U_FONT_MIN_HITS chỗ mang dấu hiệu chắc chắn (font_hyphen_hits).

    Returns:
        (các trang, số chỗ đã sửa); không đủ dấu hiệu hoặc thiếu tập âm tiết thì trả nguyên các trang và 0.
    """
    if not vocab or font_hyphen_hits(pages) < U_FONT_MIN_HITS:
        return pages, 0
    return restore_u_in_pages(pages, vocab)


def is_legal_doc(path: str) -> bool:
    """True nếu tên file (phần cuối đường dẫn) là văn bản pháp luật theo LEGAL_NAME và không phải sách / bài giảng (LEGAL_NAME_EXCLUDE)."""
    name = unicodedata.normalize("NFC", path.replace("\\", "/").rsplit("/", 1)[-1]).lower()
    return bool(LEGAL_NAME.search(name)) and not LEGAL_NAME_EXCLUDE.search(name)


def iter_records(spec: SourceSpec, data_root: Path, limit_files: int | None = None,
                 with_meta: bool = False) -> Iterator[dict]:
    """
    Sinh bản ghi CORPUS_SCHEMA từ interim/giao_trinh_text/, mỗi tài liệu một bản ghi.

    Bỏ qua checkpoint lỗi / bị skip / không có chữ. Trang needs_ocr (chưa OCR) bị bỏ vì text của chúng là rác; trang ocr_vlm bị loại (flagged) có text rỗng
    nên cũng không vào bản ghi (văn bản bị loại nằm ở rejected_text trong checkpoint).
    source_path là đường dẫn đầu tiên của file (các đường dẫn trùng nằm trong checkpoint). Slide, Word, HTML, EPUB
    (LINE_PARAGRAPH_FORMATS) mỗi dòng một đoạn và giữ mọi dòng; PDF / DJVU thì bỏ tiêu đề chạy và ghép dòng thành đoạn.

    Args:
        spec:        Nguồn giao_trinh trong registry.
        data_root:   Thư mục gốc dữ liệu.
        limit_files: Chỉ đọc N checkpoint đầu (chạy thử).
        with_meta:   Thêm khoá "meta" (JSON: định dạng, ngành, môn, số dòng tiêu đề bị clean_pages bỏ, số trang, số trang OCR VLM / bị flagged / còn needs_ocr; "doc_type": "legal" với văn bản pháp luật, GB-12; "u_restored": số chỗ khôi phục "ư", GB-11).
    """
    from vi_corpus.common.garbled import load_vocab

    vocab = load_vocab(data_root / SYLLABLES_REL)
    if vocab is None:
        logger.warning("Không thấy tập âm tiết %s: bỏ bước khôi phục chữ \"ư\" bị font vẽ thành \"-\"", data_root / SYLLABLES_REL)
    for path in sorted((data_root / TEXT_DIR).glob("*.json"))[:limit_files]:
        done = read_json(path)
        if not done or done.get("error") or done.get("skipped"):
            continue
        pages = [p["text"] for p in done["pages"] if p["method"] != "needs_ocr"]
        pages, u_restored = restore_u_giao_trinh(pages, vocab)
        page_stats: dict = {}
        text = clean_pages(pages, slides=done["format"] in LINE_PARAGRAPH_FORMATS, stats=page_stats)
        if not text:
            continue
        rec = {
            "doc_id": make_doc_id(spec.key, done["sha256"], 0),
            "source_key": spec.key,
            "source_path": done["paths"][0],
            "source_sha256": text_sha256(text),
            "text": text,
            "language": None,
            "domain": spec.domain,
            "license": spec.license,
            "owner": spec.owner,
            "rights_status": spec.rights_status,
            "quality_band": None,
            "reason_codes": [],
            "token_count": None,
            "dedup_family_id": None,
        }
        if with_meta:
            ocr = [p for p in done["pages"] if p["method"] == "ocr_vlm"]
            rec["meta"] = json.dumps({"format": done["format"], "nganh": done.get("nganh"), "mon": done.get("mon"),
                                      "page_lines_removed": page_stats.get("lines_removed", 0), "pages": len(done["pages"]),
                                      "ocr_pages": len(ocr), "ocr_flagged_pages": sum(p.get("status") == "flagged" for p in ocr),
                                      "needs_ocr_pages": sum(p["method"] == "needs_ocr" for p in done["pages"]),
                                      **({"u_restored": u_restored} if u_restored else {}),
                                      **({"doc_type": "legal"} if is_legal_doc(done["paths"][0]) else {})}, ensure_ascii=False)
        yield rec
