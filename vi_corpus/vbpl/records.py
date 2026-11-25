"""
Adapter ingest cho `phap_luat` (bảng đã gộp site + HF) và `phap_luat_legacy` (V-26, NS-38).

- `phap_luat`: đọc `processed/phap_luat/phap_luat_merged.parquet`, chỉ lấy dòng có chữ (`source_used` là `site` hoặc `hf`),
  đổi `content_html` sang chữ có giữ đoạn văn (khác `reader.html_to_text` gộp hết khoảng trắng để đo độ dài).
  Dòng `pdf_ocr` chưa có chữ (chờ OCR GPU, V-17) và dòng `none` bị bỏ ở đây.
- `phap_luat_legacy`: đọc `raw/phap_luat_legacy/legacy/content.parquet` (chữ thuần) nối `metadata.parquet` theo `id`.
  ID legacy KHÔNG cùng hệ với ID hiện tại (check_legacy: 118.390 ID trùng, chỉ 3 cùng số hiệu) nên là nguồn riêng.
Cả hai trả bản ghi theo schema chung, `meta` chứa dấu vết (ID, nguồn đã chọn, cờ, số hiệu...). Dedup lọc phần trùng sau.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Iterator
from pathlib import Path

import pyarrow.parquet as pq

from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.schema import make_doc_id, text_sha256

MERGED_REL = "processed/phap_luat/phap_luat_merged.parquet"
LEGACY_DIR_REL = "raw/phap_luat_legacy/legacy"
TEXT_SOURCES = ("site", "hf")  # `source_used` có chữ ngay trong bảng gộp
_BLOCK = {"p", "div", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article",
          "blockquote", "pre", "center"}
_DROP = ("head", "style", "script", "noscript")
_SPACES = re.compile(r"[ \t ​]+")
_BLANKS = re.compile(r"\n{3,}")


def html_to_paragraphs(html: str) -> str:
    """
    Đổi HTML sang chữ giữ đoạn văn: khối (p, div, tr, li, tiêu đề...) và `<br>` thành xuống dòng, ô bảng ngăn bằng " | ".

    Dòng được bỏ khoảng trắng thừa, tối đa một dòng trống liên tiếp. Rỗng nếu HTML rỗng hoặc hỏng.
    """
    if not html or not html.strip():
        return ""
    from lxml import html as lhtml

    try:
        root = lhtml.fromstring(html)
    except Exception:  # noqa: BLE001 — HTML hỏng thì coi như không có chữ
        return ""
    for el in list(root.iter(*_DROP)):
        el.drop_tree()
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        tag = el.tag.lower()
        if tag == "br":
            el.tail = "\n" + (el.tail or "")
        elif tag in ("td", "th"):
            el.tail = " | " + (el.tail or "")
        elif tag in _BLOCK:
            el.tail = "\n" + (el.tail or "")
    lines = [_SPACES.sub(" ", ln).strip(" |").strip() for ln in root.text_content().replace("\r", "").split("\n")]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def _record(spec: SourceSpec, rel: str, index: int, text: str, meta: dict, with_meta: bool) -> dict:
    """Bản ghi schema chung của một văn bản pháp luật; các trường stage sau điền để None / rỗng."""
    rec = {
        "doc_id": make_doc_id(spec.key, rel, index),
        "source_key": spec.key,
        "source_path": rel,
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
        rec["meta"] = json.dumps(meta, ensure_ascii=False)
    return rec


def _merged_path(data_root: Path) -> Path:
    """Đường dẫn bảng gộp."""
    return data_root / MERGED_REL


def _merged_eligible(path: Path) -> list[int]:
    """Chỉ số dòng của bảng gộp có chữ (`source_used` thuộc TEXT_SOURCES), theo thứ tự file."""
    used = pq.read_table(path, columns=["source_used"]).column("source_used").to_pylist()
    return [i for i, u in enumerate(used) if u in TEXT_SOURCES]


def _merged_records(spec: SourceSpec, data_root: Path, indexes: list[int], with_meta: bool) -> Iterator[dict]:
    """Sinh bản ghi cho các dòng `indexes` của bảng gộp (đọc cột cần thiết một lần, đổi HTML từng dòng)."""
    path = _merged_path(data_root)
    t = pq.read_table(path, columns=["id", "source_used", "content_html", "site_sha256", "hf_sha256", "flag"])
    ids, used, html = t.column("id"), t.column("source_used"), t.column("content_html")
    s_sha, h_sha, flag = t.column("site_sha256"), t.column("hf_sha256"), t.column("flag")
    for i in indexes:
        text = html_to_paragraphs(html[i].as_py() or "")
        if not text:
            continue
        meta = {"vbpl_id": ids[i].as_py(), "source_used": used[i].as_py(), "flag": flag[i].as_py(),
                "site_sha256": s_sha[i].as_py(), "hf_sha256": h_sha[i].as_py()}
        yield _record(spec, MERGED_REL, i, text, meta, with_meta)


def _legacy_table(data_root: Path):
    """Đọc legacy: (bảng content, dict id -> dòng metadata)."""
    base = data_root / LEGACY_DIR_REL
    content = pq.read_table(base / "content.parquet")
    meta = {str(r["id"]): r for r in pq.read_table(base / "metadata.parquet").to_pylist()}
    return content, meta


def _legacy_records(spec: SourceSpec, data_root: Path, indexes: list[int] | None, with_meta: bool) -> Iterator[dict]:
    """Sinh bản ghi legacy cho các dòng `indexes` (None = tất cả), bỏ dòng không có chữ."""
    content, meta = _legacy_table(data_root)
    rel = f"{LEGACY_DIR_REL}/content.parquet"
    ids, texts = content.column("id"), content.column("content")
    for i in (range(content.num_rows) if indexes is None else indexes):
        text = (texts[i].as_py() or "").strip()
        if not text:
            continue
        lid = str(ids[i].as_py())
        m = meta.get(lid) or {}
        info = {"legacy_id": lid, **{k: m.get(k) for k in ("document_number", "title", "legal_type", "issuance_date",
                                                           "effect_status", "issuing_authority")}}
        yield _record(spec, rel, i, text, info, with_meta)


def iter_records(spec: SourceSpec, data_root: Path, with_meta: bool = False) -> Iterator[dict]:
    """Sinh mọi bản ghi có chữ của `phap_luat` hoặc `phap_luat_legacy` (theo `spec.key`)."""
    if spec.key == "phap_luat_legacy":
        yield from _legacy_records(spec, data_root, None, with_meta)
    else:
        yield from _merged_records(spec, data_root, _merged_eligible(_merged_path(data_root)), with_meta)


def sample_records(spec: SourceSpec, data_root: Path, n: int, seed: int | str) -> list[dict]:
    """
    Lấy `n` bản ghi ngẫu nhiên (theo seed) của `phap_luat` / `phap_luat_legacy`; ít hơn n thì lấy hết, theo thứ tự file.

    Chỉ đổi HTML sang chữ cho dòng được chọn.
    """
    rng = random.Random(f"{seed}:{spec.key}")
    if spec.key == "phap_luat_legacy":
        total = pq.ParquetFile(data_root / LEGACY_DIR_REL / "content.parquet").metadata.num_rows
        pool = list(range(total))
    else:
        pool = _merged_eligible(_merged_path(data_root))
    picked = sorted(rng.sample(pool, n)) if n < len(pool) else pool
    if spec.key == "phap_luat_legacy":
        return list(_legacy_records(spec, data_root, picked, with_meta=True))
    return list(_merged_records(spec, data_root, picked, with_meta=True))
