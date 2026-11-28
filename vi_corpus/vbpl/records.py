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

import hashlib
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
HF_METADATA_REL = "raw/phap_luat/data/metadata.parquet"
HF_REPO = "th1nhng0/vietnamese-legal-documents"
TEXT_SOURCES = ("site", "hf")  # `source_used` có chữ ngay trong bảng gộp
_BLOCK = {"p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "blockquote", "pre",
          "center", "tr"}
_DROP = ("head", "style", "script", "noscript")
_MD_RULE = re.compile(r"^:?-{2,}:?$")
_SPACES = re.compile(r"[ \t\u00a0\u200b]+")
_HEADING = re.compile(r"^(Chương|CHƯƠNG|Mục|MỤC|Phần|PHẦN|Điều|ĐIỀU|Phụ lục|PHỤ LỤC)\b")
HTML_RENDER_VERSION = "2"  # 2 = V-30: bảng một hàng một dòng, dòng trống chỉ trước Chương / Mục / Điều, quanh bảng


def _clean_line(text: str) -> str:
    """Gộp khoảng trắng của một dòng."""
    return _SPACES.sub(" ", text).strip()


def _cell_text(cell) -> str:
    """Chữ của một ô bảng thành MỘT dòng (xuống dòng và đoạn trong ô thành dấu cách)."""
    return _clean_line(" ".join(t for t in cell.itertext()))


def html_to_paragraphs(html: str) -> str:
    """
    Đổi HTML sang chữ có cấu trúc cho văn bản pháp luật (V-30).

    - Mỗi khối (p, div, li, tiêu đề...) và `<br>` là một dòng; các dòng liền nhau trong một Điều cách nhau MỘT xuống dòng.
    - Dòng trống (ranh giới đoạn của stage chunk) chỉ chèn trước dòng bắt đầu bằng Chương / Mục / Phần / Điều / Phụ lục
      và quanh bảng, nên stage chunk cắt ở ranh giới Điều chứ không giữa khoản.
    - Bảng: mỗi hàng là MỘT dòng, các ô ngăn bằng " | " (kể cả ô chứa nhiều đoạn), nên bước xoá dòng lặp không xoá nhầm ô.
    Rỗng nếu HTML rỗng hoặc hỏng.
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
    lines: list[tuple[str, bool]] = []  # (dòng, là hàng bảng)
    cur: list[str] = []

    def flush() -> None:
        """Đẩy chữ đang gom thành một dòng."""
        line = _clean_line("".join(cur))
        cur.clear()
        if line:
            lines.append((line, False))

    def walk(el) -> None:
        """Duyệt cây theo thứ tự tài liệu, gom chữ vào dòng."""
        if not isinstance(el.tag, str):  # chú thích HTML, chỉ thị xử lý: bỏ
            return
        tag = el.tag.lower()
        if tag == "br":
            flush()
            return
        if tag == "table":
            flush()
            for tr in el.iter("tr"):
                if tr.getparent() is not None and tr.xpath("ancestor::table[1]")[0] is not el:
                    continue  # hàng của bảng lồng nhau đã nằm trong chữ của ô
                cells = [c for c in tr if isinstance(c.tag, str) and c.tag.lower() in ("td", "th")]
                row = " | ".join(t for t in (_cell_text(c) for c in cells) if t)
                if row:
                    lines.append((row, True))
            return
        block = tag in _BLOCK
        if block:
            flush()
        if el.text:
            cur.append(el.text)
        for child in el:
            walk(child)
            if child.tail:
                cur.append(child.tail)
        if block:
            flush()

    walk(root)
    flush()
    return _join_lines(lines)


def _join_lines(lines: list[tuple[str, bool]]) -> str:
    """
    Ghép các dòng (dòng, là hàng bảng) thành văn bản theo quy ước chung của hai nguồn site và legacy: các dòng cách nhau MỘT xuống dòng,
    dòng trống chỉ trước Chương / Mục / Phần / Điều / Phụ lục và khi chuyển giữa bảng và chữ thường. Cùng quy ước thì đoạn văn
    (ngăn bởi dòng trống) của hai nguồn khớp nhau, nên dedup L1 (bao hàm theo đoạn) so được bản site với bản legacy (V-33).
    """
    out: list[str] = []
    prev_table = False
    for line, is_table in lines:
        if out and ((is_table != prev_table) or _HEADING.match(line)):
            out.append("")
        out.append(line)
        prev_table = is_table
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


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


def _fmt_date(iso: str | None) -> str | None:
    """Ngày ISO của gateway ("2026-04-28T00:00:00") sang dd/mm/yyyy như metadata HF; giá trị khác giữ nguyên."""
    if iso and re.match(r"\d{4}-\d{2}-\d{2}", iso):
        return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"
    return iso


def _hf_metadata(data_root: Path) -> dict[str, dict]:
    """Metadata của dataset HF theo id (số hiệu, loại, cơ quan, ngày, hiệu lực...); rỗng nếu chưa tải."""
    path = data_root / HF_METADATA_REL
    if not path.is_file():
        return {}
    cols = ["id", "so_ky_hieu", "loai_van_ban", "co_quan_ban_hanh", "ngay_ban_hanh", "ngay_co_hieu_luc",
            "ngay_het_hieu_luc", "tinh_trang_hieu_luc", "linh_vuc", "pham_vi"]
    t = pq.read_table(path, columns=cols)
    return {str(r["id"]): r for r in t.to_pylist()}


def _gateway_metadata(data_root: Path, doc_id: str) -> dict:
    """Metadata từ JSON gateway đã crawl, cho ID không có trong dataset HF (chủ yếu văn bản mới ban hành)."""
    from vi_corpus.vbpl.reader import read_doc_data
    from vi_corpus.vbpl.storage import VbplPaths

    d = read_doc_data(VbplPaths.for_root(data_root), doc_id) or {}
    if not d:
        return {}
    return {"so_ky_hieu": d.get("docNum"), "loai_van_ban": (d.get("docType") or {}).get("name"),
            "co_quan_ban_hanh": d.get("agencyName"), "ngay_ban_hanh": _fmt_date(d.get("issueDate")),
            "ngay_co_hieu_luc": _fmt_date(d.get("effFrom")), "ngay_het_hieu_luc": _fmt_date(d.get("effTo")),
            "tinh_trang_hieu_luc": (d.get("effStatus") or {}).get("name"), "pham_vi": None, "linh_vuc": None}


def _legal_meta(data_root: Path, doc_id: str, hf: dict[str, dict]) -> dict:
    """
    Trường metadata pháp lý của một ID (G7): số hiệu, loại văn bản, cơ quan, ngày, hiệu lực, lĩnh vực, phạm vi.

    Lấy từ dataset HF nếu có, không thì từ JSON gateway. `hieu_luc` chỉ nằm trong meta (không vào văn bản huấn luyện, NS-40).
    `ngon_ngu_id` = "en" cho ID bản dịch `vbpqta_*`.
    """
    m = hf.get(doc_id) or _gateway_metadata(data_root, doc_id)
    none = lambda v: None if v in (None, "None", "") else v  # noqa: E731 — HF ghi chuỗi "None" cho thiếu
    return {"so_hieu": none(m.get("so_ky_hieu")), "loai_van_ban": none(m.get("loai_van_ban")),
            "co_quan_ban_hanh": none(m.get("co_quan_ban_hanh")), "ngay_ban_hanh": none(m.get("ngay_ban_hanh")),
            "ngay_co_hieu_luc": none(m.get("ngay_co_hieu_luc")), "ngay_het_hieu_luc": none(m.get("ngay_het_hieu_luc")),
            "hieu_luc": none(m.get("tinh_trang_hieu_luc")), "linh_vuc": none(m.get("linh_vuc")),
            "pham_vi": none(m.get("pham_vi")), "ngon_ngu_id": "en" if doc_id.startswith("vbpqta_") else "vi"}


def _merged_records(spec: SourceSpec, data_root: Path, indexes: list[int], with_meta: bool) -> Iterator[dict]:
    """
    Sinh bản ghi cho các dòng `indexes` (tăng dần) của bảng gộp, đọc theo lô nên RAM không tăng theo số dòng (G3).

    Chỉ dòng được chọn mới đổi HTML sang chữ và tra metadata.
    """
    path = _merged_path(data_root)
    hf = _hf_metadata(data_root) if with_meta else {}
    wanted = iter(indexes)
    nxt = next(wanted, None)
    cols = ["id", "source_used", "content_html", "site_sha256", "hf_sha256", "flag"]
    offset = 0
    for batch in pq.ParquetFile(path).iter_batches(batch_size=512, columns=cols):
        n = batch.num_rows
        rows = None
        while nxt is not None and nxt < offset + n:
            if rows is None:
                rows = batch.to_pydict()
            j = nxt - offset
            nxt = next(wanted, None)
            text = html_to_paragraphs(rows["content_html"][j] or "")
            if not text:
                continue
            doc_id = rows["id"][j]
            used = rows["source_used"][j]
            meta = {"vbpl_id": doc_id, "source_used": used, "flag": rows["flag"][j], "site_sha256": rows["site_sha256"][j],
                    "hf_sha256": rows["hf_sha256"][j], **_legal_meta(data_root, doc_id, hf),
                    "lineage_url": (f"https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/{doc_id}" if used == "site"
                                    else f"hf://datasets/{HF_REPO}#{doc_id}")}
            yield _record(spec, MERGED_REL, offset + j, text, meta, with_meta)
        offset += n
        if nxt is None:
            break


def clean_legacy_text(text: str) -> str:
    """
    Chuẩn hoá chữ legacy về cùng dạng với bản site: dòng bảng markdown `| a | | b |` thành `a | b` (bỏ ô trống và dòng phân cách
    `||||`, V-30 vòng 3), rồi ghép dòng theo quy ước của `_join_lines` (V-33): bản gốc có dòng trống giữa MỌI đoạn, còn bản site chỉ có
    dòng trống trước Chương / Mục / Điều và quanh bảng, nên nếu giữ nguyên thì hash đoạn văn của hai nguồn không bao giờ khớp và L1 không bắt được
    bản site nằm trong bản legacy (hoặc ngược lại).
    """
    lines: list[tuple[str, bool]] = []
    for line in text.split("\n"):
        is_table = line.lstrip().startswith("|")
        if is_table:
            cells = [c for c in (_clean_line(x) for x in line.strip().strip("|").split("|")) if c]
            line = "" if all(_MD_RULE.match(c) for c in cells) else " | ".join(cells)  # hàng phân cách markdown `---|---` là rác
        else:
            line = _clean_line(line)
        if line:  # dòng trống, dòng phân cách và hàng toàn ô trống: bỏ; dòng trống do _join_lines chèn lại
            lines.append((line, is_table))
    return _join_lines(lines)


def _legacy_meta(data_root: Path) -> dict[str, dict]:
    """Metadata legacy theo id (đọc cả bảng metadata, nhỏ: ~50 MB nén)."""
    t = pq.read_table(data_root / LEGACY_DIR_REL / "metadata.parquet")
    return {str(r["id"]): r for r in t.to_pylist()}


def _legacy_records(spec: SourceSpec, data_root: Path, indexes: list[int] | None, with_meta: bool) -> Iterator[dict]:
    """
    Sinh bản ghi legacy cho các dòng `indexes` (tăng dần; None = tất cả), bỏ dòng không có chữ.

    Đọc `content.parquet` theo lô (G3) để RAM không tăng theo cỡ file (3,5 GB nén).
    """
    meta = _legacy_meta(data_root)
    rel = f"{LEGACY_DIR_REL}/content.parquet"
    wanted = None if indexes is None else iter(indexes)
    nxt = next(wanted, None) if wanted is not None else 0
    offset = 0
    for batch in pq.ParquetFile(data_root / LEGACY_DIR_REL / "content.parquet").iter_batches(batch_size=512, columns=["id", "content"]):
        n = batch.num_rows
        rows = None
        while nxt is not None and nxt < offset + n:
            if rows is None:
                rows = batch.to_pydict()
            j = nxt - offset
            nxt = (nxt + 1) if wanted is None else next(wanted, None)
            text = clean_legacy_text((rows["content"][j] or "").strip())
            if not text:
                continue
            lid = str(rows["id"][j])
            m = meta.get(lid) or {}
            info = {"legacy_id": lid, **{k: m.get(k) for k in ("document_number", "title", "legal_type", "issuance_date",
                                                               "effect_status", "issuing_authority")},
                    "hieu_luc": m.get("effect_status"), "lineage_url": f"hf://datasets/{HF_REPO}#legacy:{lid}"}
            yield _record(spec, rel, offset + j, text, info, with_meta)
        offset += n
        if nxt is None:
            break


def iter_records(spec: SourceSpec, data_root: Path, with_meta: bool = False) -> Iterator[dict]:
    """Sinh mọi bản ghi có chữ của `phap_luat` hoặc `phap_luat_legacy` (theo `spec.key`)."""
    if spec.key == "phap_luat_legacy":
        yield from _legacy_records(spec, data_root, None, with_meta)
    else:
        yield from _merged_records(spec, data_root, _merged_eligible(_merged_path(data_root)), with_meta)


def in_id_shard(doc_id: str, shard: tuple[int, int] | None) -> bool:
    """
    True nếu văn bản có `id` này thuộc phần `shard` = (I, N) (V-28): 8 ký tự hex đầu của sha256(id) chia dư N bằng I.

    Băm theo `id` nên cùng một văn bản luôn ở cùng một phần giữa các lần chạy; `shard` None thì mọi văn bản đều thuộc.
    """
    return shard is None or int(hashlib.sha256(str(doc_id).encode("utf-8")).hexdigest()[:8], 16) % shard[1] == shard[0]


def sample_records(spec: SourceSpec, data_root: Path, n: int, seed: int | str, ids: set[str] | None = None,
                   shard: tuple[int, int] | None = None) -> list[dict]:
    """
    Lấy `n` bản ghi ngẫu nhiên (theo seed) của `phap_luat` / `phap_luat_legacy`; ít hơn n thì lấy hết, theo thứ tự file.

    Nếu `ids` được đặt (V-33, `--ids-file`) thì bỏ lấy mẫu và lấy đúng các văn bản có ID đó (`id` của bảng gộp; `id` legacy),
    theo thứ tự file; ID không có chữ thì bị bỏ.

    Nếu `shard` = (I, N) được đặt (V-28, `--shard`) thì chỉ giữ văn bản thuộc phần I trong N phần theo băm `id` (`in_id_shard`)
    trước khi lấy mẫu; các phần không giao nhau và hợp lại đủ tập. Kết hợp với n = TAKE_ALL (`--take-all`, V-27) để chạy cả kho
    thành N lần nhỏ vừa RAM.

    Chỉ đổi HTML sang chữ cho dòng được chọn.
    """
    legacy = spec.key == "phap_luat_legacy"
    path = data_root / LEGACY_DIR_REL / "content.parquet" if legacy else _merged_path(data_root)
    eligible = None if legacy else set(_merged_eligible(path))
    if ids is not None or shard is not None:
        col = pq.read_table(path, columns=["id"]).column("id").to_pylist()
        picked = [i for i, v in enumerate(col) if (ids is None or str(v) in ids) and (eligible is None or i in eligible)
                  and in_id_shard(str(v), shard)]
        if ids is None and n < len(picked):  # có shard, không có ids: vẫn lấy mẫu n trong phần này
            picked = sorted(random.Random(f"{seed}:{spec.key}").sample(picked, n))
    else:
        pool = list(range(pq.ParquetFile(path).metadata.num_rows)) if legacy else sorted(eligible)
        picked = sorted(random.Random(f"{seed}:{spec.key}").sample(pool, n)) if n < len(pool) else pool
    if legacy:
        return list(_legacy_records(spec, data_root, picked, with_meta=True))
    return list(_merged_records(spec, data_root, picked, with_meta=True))
