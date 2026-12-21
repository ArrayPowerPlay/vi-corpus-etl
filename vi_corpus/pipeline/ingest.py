"""
Stage ingest: lấy mẫu từ data/raw và đưa về schema chung, không sửa file gốc.

- Nguồn text (SEA, parquet / jsonl.gz): chọn ngẫu nhiên (theo seed) một số file, mỗi file lấy `rows_per_file` dòng
  ngẫu nhiên, cho đến khi đủ số mẫu. Parquet chỉ đọc cột text và chỉ chuyển thành dict các dòng được chọn; jsonl.gz
  dùng reservoir sampling một lượt (gzip không truy cập ngẫu nhiên được). Bộ nhớ không phụ thuộc cỡ file.
- Nguồn sách (stbook, giao_trinh, vjol): đọc cả sách (đã OCR / trích text ở interim/); số mẫu được cắt xuống ở stage chunk,
  vì "mẫu" của nguồn này là một đoạn chứ không phải cả cuốn.
"""

import gzip
import json
import logging
import random
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.common.registry import SourceSpec
from vi_corpus.bkai_news.clean import clean_news
from vi_corpus.tmnam20_news.clean import clean_tmnam20
from vi_corpus.ccnews.clean import clean_ccnews
from vi_corpus.fineweb2.clean import restore_lookalikes
from vi_corpus.hplt2.clean import clean_hplt2
from vi_corpus.medical_vi.clean import clean_medical, page_kind
from vi_corpus.hplt3.clean import clean_hplt3
from vi_corpus.pipeline.config import TAKE_ALL, RunConfig
from vi_corpus.sea.reader import _iter_rows, row_to_record, source_files

logger = logging.getLogger("vi_corpus")

# Phiên bản code của stage ingest, nằm trong vân tay stage (F-04): nâng khi đổi iter_records / row_to_record / cột meta
# để 01_ingest.parquet cũ tự chạy lại. 2 = lần đầu đưa vào vân tay (meta stbook có page_lines_removed, commit 24bc92a).
INGEST_VERSION = "11"  # 11 = V-33: legacy cùng quy ước dòng trống với site; VS-06: cfg.shard chỉ vào vân tay khi được đặt nên không đổi số này  # 3 = J-28: VJOL che số điện thoại chỉ khi đúng dạng số điện thoại (không che số liệu bảng)
# 4 = J-33: VJOL khôi phục "ư" (font gạch nối), lọc câu rác VLM, bỏ trang ban biên tập, cắt tiêu đề tạp chí ở mọi vị trí, năm 1970 coi là thiếu
# 5 = J-35: khôi phục "ư" thêm dạng liền chữ không cần ngưỡng cả bài, dạng bỏ "-" thừa ("t-ướng"), dạng "đ- ược"; cắt tiêu đề "Tạp chí X số N - năm" ở mọi vị trí
# 6 = J-37: khôi phục "ư" thêm "V- ơng" viết hoa, " - ơng" / " - ớc", "- u", "nh- “", "xư a" / "nư óc" / "hư ớng" (ư tách rời); cắt tiêu đề tạp chí ở đầu bài (strip_front_headers)
# 8 = J-57: khôi phục "ư" gỡ chỗ "ph-ơng" mơ hồ bằng bằng chứng dấu thanh cả bài và bộ chọn LM (cfg.hyphen_lm_model)
# 7 = J-42: khôi phục "ư" bỏ chỗ mơ hồ ("M- ơng": Mương / Mường), cắt tiêu đề tạp chí ở mọi vị trí trong dòng (strip_mid_headers), bỏ dòng rác (strip_junk_lines), meta.repairs


def _sample_parquet(path: Path, col: str, k: int, rng: random.Random) -> list[tuple[int, dict]]:
    """
    Lấy k dòng ngẫu nhiên của một file parquet: chọn chỉ số từ metadata, rồi đọc từng lô và chỉ chuyển các dòng đã chọn.

    Returns:
        Danh sách (số thứ tự dòng trong file, {col: giá trị}), tăng dần theo số thứ tự.
    """
    pf = pq.ParquetFile(path)
    total = pf.metadata.num_rows
    wanted = sorted(rng.sample(range(total), min(k, total)))
    out, offset, w = [], 0, 0
    for batch in pf.iter_batches(batch_size=1000, columns=[col]):
        local = []
        while w < len(wanted) and wanted[w] < offset + batch.num_rows:
            local.append(wanted[w] - offset)
            w += 1
        if local:
            rows = batch.take(pa.array(local)).to_pylist()
            out.extend((offset + i, r) for i, r in zip(local, rows))
        offset += batch.num_rows
        if w == len(wanted):
            break
    return out


def _sample_jsonl_gz(path: Path, k: int, rng: random.Random) -> list[tuple[int, dict]]:
    """Lấy k dòng ngẫu nhiên của file jsonl.gz bằng reservoir sampling; chỉ parse JSON các dòng được chọn."""
    reservoir: list[tuple[int, str]] = []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        i = -1
        for line in f:
            if not line.strip():
                continue
            i += 1
            if len(reservoir) < k:
                reservoir.append((i, line))
            else:
                j = rng.randint(0, i)
                if j < k:
                    reservoir[j] = (i, line)
    return sorted((i, json.loads(line)) for i, line in reservoir)


def shard_files(files: list[Path], shard: tuple[int, int] | None) -> list[Path]:
    """
    Các file của phần I trong N phần (H-01): file thứ k (theo thứ tự đã sắp xếp) thuộc phần `k % N`.

    Các phần không giao nhau và hợp lại đủ tập; N lớn hơn số file thì các phần cuối rỗng. shard=None trả về tất cả.
    """
    if not shard:
        return files
    i, n = shard
    return files[i::n]


def iter_text_source(spec: SourceSpec, data_root: Path, cfg: RunConfig) -> Iterator[dict]:
    """
    Đọc HẾT mọi dòng của các file thuộc phần `cfg.shard` (hoặc cả nguồn khi không chia phần) của nguồn text SEA (H-02).

    Đọc từng lô (`iter_batches` cho parquet, stream cho jsonl.gz), không nạp cả file vào RAM; thứ tự file cố định nên chạy lại ra cùng kết quả.
    """
    for path in shard_files(source_files(spec, data_root), cfg.shard):
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        for i, row in enumerate(_iter_rows(path, spec.fmt)):
            yield row_to_record(spec, rel, i, row, with_meta=True)


def _clean_source_text(spec: SourceSpec, rec: dict, row: dict | None = None) -> None:
    """Làm sạch ký tự riêng theo nguồn (sửa tại chỗ): fineweb2_vi đổi chữ giả về chữ Latinh (vi_corpus.fineweb2.clean), bkai_news bỏ khối chân bài (vi_corpus.bkai_news.clean), tmnam20_news bỏ rác của 8 báo (vi_corpus.tmnam20_news.clean); source_sha256 vẫn là của chữ gốc."""
    if spec.key == "fineweb2_vi":
        rec["text"], _ = restore_lookalikes(rec["text"] or "")
    elif spec.key == "bkai_news":
        rec["text"] = clean_news(rec["text"] or "")
    elif spec.key == "tmnam20_news":
        rec["text"] = clean_tmnam20(rec["text"] or "")
    elif spec.key == "hplt2_vi":
        rec["text"] = clean_hplt2(rec["text"] or "")
    elif spec.key == "ccnews_vi":  # khuôn đầu / cuối bài theo báo + ghép tiêu đề (vi_corpus.ccnews.clean); cần cột publisher, title của dòng
        rec["text"] = clean_ccnews(rec["text"] or "", (row or {}).get("publisher"), (row or {}).get("title"))
    elif spec.key == "medical_vi":
        rec["text"] = clean_medical(rec["text"] or "")
    elif spec.key == "hplt3_vi":
        rec["text"] = clean_hplt3(rec["text"] or "")


# Cột đi vào `meta` của nguồn parquet_rg; nguồn không có ở đây dùng url / date / dump (fineweb2_vi). bkai_news: id bản ghi, link tương đối, ngày đăng.
META_COLUMNS = {"bkai_news": ("id", "link", "publish"), "tmnam20_news": ("url",), "hplt2_vi": ("u", "ts", "collection", "id", "doc_scores"),
                "medical_vi": ("title",),
                "ccnews_vi": ("requested_url", "published_date", "title", "publisher", "sitename", "crawl_date", "language_score", "warc_path"),
                "hplt3_vi": ("u", "ts", "crawl_id", "id", "wds", "register", "cluster_size")}  # tmnam20_news: url (rỗng ở 4 / 8 báo) + site (tên thư mục báo, thêm ở iter_row_group_source)


def _row_meta(spec: SourceSpec, row: dict, cols: list[str]) -> dict:
    """Meta của một dòng parquet_rg: các cột `cols` trừ cột text; bkai_news đổi `publish` ({"$date": ...}) thành `date` (chuỗi ISO)."""
    meta = {c: row[c] for c in cols if c != spec.text_col}
    if spec.key == "bkai_news" and "publish" in meta:
        published = meta.pop("publish")
        meta["date"] = published.get("$date") if isinstance(published, dict) else published
    if spec.key == "ccnews_vi":  # cùng tên khoá url / date với các nguồn web khác; warc = tên file WARC của Common Crawl (truy nguồn)
        meta = {"url": meta.get("requested_url"), "date": meta.get("published_date"), "title": meta.get("title"), "publisher": meta.get("publisher"),
                "sitename": meta.get("sitename"), "crawl_date": meta.get("crawl_date"), "lang_score": round(meta["language_score"], 3) if meta.get("language_score") is not None else None,
                "warc": (meta.get("warc_path") or "").rsplit("/", 1)[-1]}
    if spec.key == "hplt2_vi":  # cùng tên khoá url / date / dump với các nguồn web khác; wds = điểm tổng của web-docs-scorer
        ts, scores = meta.pop("ts", None), meta.pop("doc_scores", None)
        meta = {"url": meta.get("u"), "date": ts.isoformat() if ts else None, "dump": meta.get("collection"), "id": meta.get("id"),
                "wds": round(scores[0], 1) if scores else None}
    if spec.key == "hplt3_vi":  # register = nhãn thể loại web của HPLT (chỉ ghi, không lọc theo nhãn); cluster = số bản gần trùng HPLT đã gộp
        wds = meta.pop("wds", None)
        meta = {"url": meta.get("u"), "date": meta.get("ts"), "dump": meta.get("crawl_id"), "id": meta.get("id"),
                "wds": round(wds, 1) if wds is not None else None, "register": meta.get("register"), "cluster": meta.get("cluster_size")}
    return meta


def iter_row_group_source(spec: SourceSpec, data_root: Path, cfg: RunConfig) -> Iterator[dict]:
    """
    Đọc hết nguồn parquet có ít file nhưng mỗi file rất nhiều row group (fineweb2_vi): row group thứ k (đếm liên tục qua mọi file) thuộc phần k % N.

    doc_id dùng số thứ tự dòng trong file nên không phụ thuộc số phần. `url`, `date`, `dump` giữ trong `meta` để truy nguồn.
    """
    i_shard, n_shard = cfg.shard or (0, 1)
    k = 0
    for path in source_files(spec, data_root):
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        pf = pq.ParquetFile(path)
        cols = [c for c in (spec.text_col, *META_COLUMNS.get(spec.key, ("url", "date", "dump"))) if c in pf.schema_arrow.names]
        offset = 0
        for group in range(pf.metadata.num_row_groups):
            rows = pf.metadata.row_group(group).num_rows
            if k % n_shard == i_shard:
                for i, row in enumerate(pf.read_row_group(group, columns=cols).to_pylist()):
                    rec = row_to_record(spec, rel, offset + i, row)
                    kind = page_kind(unicodedata.normalize("NFC", rec["text"])) if spec.key == "medical_vi" else ""  # tính từ chữ GỐC (còn dòng tiêu đề mục), trước khi làm sạch
                    _clean_source_text(spec, rec, row)
                    meta = _row_meta(spec, row, cols)
                    if spec.key == "tmnam20_news":
                        meta["site"] = path.parent.name  # url trống ở baochinhphu / qdnd / vietnamnet / zingnews: tên thư mục là cách duy nhất biết bài của báo nào
                    if spec.key == "medical_vi":
                        meta["page_kind"] = kind  # "profile" / "clinic" / "": stage content loại hai loại trang đầu (vi_corpus/pipeline/content.py)
                    rec["meta"] = json.dumps(meta, ensure_ascii=False)
                    yield rec
            offset += rows
            k += 1


def sample_text_source(spec: SourceSpec, data_root: Path, n: int, cfg: RunConfig) -> list[dict]:
    """
    Lấy n bản ghi ngẫu nhiên (theo cfg.seed) từ một nguồn text, trải đều trên nhiều file.

    Nếu nguồn có ít hơn n dòng thì trả về tất cả những gì có (log cảnh báo). Khi n >= TAKE_ALL (`--take-all`) và hồ sơ
    nguồn có `take_all` thì đọc hết các file của phần `cfg.shard` (H-02).
    """
    if spec.fmt == "anle":  # AL-06: chữ từ PDF (checkpoint) + nhãn ViLA
        from vi_corpus.anle.records import sample_records as anle_sample
        return anle_sample(spec, data_root, n, cfg.seed, ids=read_ids_file(cfg.ids_file, spec.key))
    if spec.fmt == "cbba":  # CB-02: bản án cbba, làm sạch ở adapter; chia phần theo lô 2.000 dòng
        from vi_corpus.cbba.records import sample_records as cbba_sample
        return cbba_sample(spec, data_root, n, cfg.seed, shard=cfg.shard, ids=read_ids_file(cfg.ids_file, spec.key))
    if spec.fmt == "tcvn":  # TV-02: tiêu chuẩn TCVN / QCVN, làm sạch ở adapter; chia phần theo lô 200 dòng
        from vi_corpus.tcvn.records import sample_records as tcvn_sample
        return tcvn_sample(spec, data_root, n, cfg.seed, shard=cfg.shard, ids=read_ids_file(cfg.ids_file, spec.key))
    if spec.fmt == "finewiki":  # WK-02: FineWiki, một dòng mỗi page_id (WK-03), làm sạch + dò bài cụt; chia phần theo row group
        from vi_corpus.finewiki.records import sample_records as wiki_sample
        return wiki_sample(spec, data_root, n, cfg)
    if spec.fmt == "parquet_rg" and n >= TAKE_ALL:
        return list(iter_row_group_source(spec, data_root, cfg))
    if spec.key == "ccnews_vi":  # cần cột publisher, title của từng dòng để làm sạch: đường lấy mẫu ngẫu nhiên không đưa cột đó, nên không cho chạy ngầm với chữ chưa sạch
        raise ValueError("ccnews_vi chỉ chạy được với --take-all (và --total >= TAKE_ALL); chạy mẫu thì dùng scripts/ccnews/make_sample.py rồi --take-all")
    files = source_files(spec, data_root)
    if not files:
        logger.warning("Nguồn %s: không thấy file dữ liệu ở %s", spec.key, spec.path)
        return []
    if spec.fmt in ("parquet", "jsonl.gz") and n >= TAKE_ALL and cfg.profile(spec.key).take_all:  # H-02: lấy hết, theo phần
        return list(iter_text_source(spec, data_root, cfg))
    files = shard_files(files, cfg.shard) if spec.fmt in ("parquet", "jsonl.gz") else files
    if spec.fmt in ("phap_luat", "phap_luat_legacy"):  # V-26: bảng gộp / legacy, đổi HTML sang chữ có giữ đoạn
        from vi_corpus.vbpl.records import sample_records
        return sample_records(spec, data_root, n, cfg.seed, ids=read_ids_file(cfg.ids_file, spec.key), shard=cfg.shard)
    rng = random.Random(f"{cfg.seed}:{spec.key}")
    rng.shuffle(files)
    records: list[dict] = []
    for path in files:
        if len(records) >= n:
            break
        k = min(cfg.rows_per_file, n - len(records))
        picked = (_sample_parquet(path, spec.text_col, k, rng) if spec.fmt in ("parquet", "parquet_rg")
                  else _sample_jsonl_gz(path, k, rng))
        rel = str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path)
        for i, row in picked:
            rec = row_to_record(spec, rel, i, row, with_meta=True)
            _clean_source_text(spec, rec)
            records.append(rec)
    if len(records) < n:
        logger.warning("Nguồn %s: chỉ lấy được %d/%d mẫu", spec.key, len(records), n)
    return records


def iter_book_source(spec: SourceSpec, data_root: Path, cfg: RunConfig | None = None) -> Iterator[dict]:
    """Sinh bản ghi từng cuốn sách / tài liệu của nguồn dài (stbook đã làm sạch theo trang; giao_trinh, vjol đã làm sạch sẵn)."""
    shard = cfg.shard if cfg is not None else None
    if shard and spec.key not in ("vjol", "vista", "finepdfs_edu_vi", "finepdfs_vi", "stbook"):
        raise ValueError(f"--shard chỉ hỗ trợ nguồn vjol, vista, stbook và finepdfs_*, không hỗ trợ {spec.key}")
    if spec.key == "stbook":  # chia phần theo cuốn (băm tên file OCR); dedup giữa các phần ở vòng 2 toàn cục
        from vi_corpus.stbook.ocr_books import iter_records
        yield from iter_records(spec, data_root, clean=True, with_meta=True, shard=shard)
    elif spec.key == "giao_trinh":
        from vi_corpus.giao_trinh.records import iter_records
        yield from iter_records(spec, data_root, with_meta=True)
    elif spec.key == "tulieuvankien":
        from vi_corpus.tulieuvankien.records import iter_records
        yield from iter_records(spec, data_root, with_meta=True, ids=read_ids_file(cfg.ids_file if cfg else None, spec.key))
    elif spec.key in ("finepdfs_edu_vi", "finepdfs_vi"):  # F1: chẻ trang theo page_ends; chia phần theo row group; không --take-all thì lấy mẫu theo ngân sách token
        from vi_corpus.finepdfs.records import SAMPLE_OVERSHOOT, iter_records
        n = cfg.mix.get(spec.key, TAKE_ALL) if cfg is not None else TAKE_ALL
        budget = None if n >= TAKE_ALL else n * cfg.chunk_target_tokens * SAMPLE_OVERSHOOT
        yield from iter_records(spec, data_root, with_meta=True, shard=shard, token_budget=budget, seed=cfg.seed if cfg is not None else 42)
    elif spec.key == "vjol":
        from vi_corpus.vjol.records import iter_records
        chooser = None
        if cfg is not None and cfg.hyphen_lm_model:
            from vi_corpus.vjol.hyphen_lm import LmChooser
            chooser = LmChooser(cfg.hyphen_lm_model, cfg.hyphen_lm_device)
        yield from iter_records(spec, data_root, with_meta=True, hyphen_chooser=chooser, shard=shard)
    elif spec.key == "vista":
        from vi_corpus.vista.records import iter_records
        chooser = None
        if cfg is not None and cfg.hyphen_lm_model:
            from vi_corpus.vjol.hyphen_lm import LmChooser
            chooser = LmChooser(cfg.hyphen_lm_model, cfg.hyphen_lm_device)
        yield from iter_records(spec, data_root, with_meta=True, hyphen_chooser=chooser, shard=shard)
    else:
        raise ValueError(f"Chưa có adapter nguồn sách cho {spec.key}")


def input_files(spec: SourceSpec, data_root: Path, chunked: bool, shard: tuple[int, int] | None = None) -> list[Path]:
    """
    Các file đầu vào stage ingest đọc cho một nguồn (dùng tính vân tay đầu vào, G-02): file parquet / jsonl.gz của nguồn
    text; file kết quả OCR (stbook) hoặc checkpoint trích text (giao_trinh, vjol; vjol thêm file metadata nối vào bản ghi)
    của nguồn sách.
    """
    if spec.key == "anle":  # AL-06: checkpoint trích chữ + parquet nhãn ViLA
        from vi_corpus.anle.layout import METADATA_REL, TEXT_DIR
        from vi_corpus.vjol.extract import SYLLABLES_REL
        extra = [data_root / "raw" / "anle" / METADATA_REL, data_root / SYLLABLES_REL]  # tập âm tiết quyết định trang nào bị bỏ vì lệch dấu
        return sorted((data_root / TEXT_DIR).glob("*.json")) + [p for p in extra if p.is_file()]
    if spec.key == "cbba_toaan":  # parquet của ViLA + hai bảng quyết định bước ghép chữ tách (thiếu / đổi bảng thì ingest chạy lại)
        from vi_corpus.cbba.clean import FREQ_PATH
        from vi_corpus.vjol.extract import SYLLABLES_REL
        return source_files(spec, data_root) + [p for p in (data_root / SYLLABLES_REL, FREQ_PATH) if p.is_file()]
    if spec.fmt == "finewiki":  # WK-02: mọi phần đều quét page_id của MỌI file (chọn dòng thắng toàn cục) nên vân tay gồm cả hai file
        from vi_corpus.finewiki.records import parquet_files as wiki_files
        return wiki_files(spec, data_root)
    if not chunked:
        files = source_files(spec, data_root)
        return shard_files(files, shard) if spec.fmt in ("parquet", "jsonl.gz") else files
    if spec.key in ("finepdfs_edu_vi", "finepdfs_vi"):  # parquet của HF + kết quả bộ lọc chủ đề (đổi lựa chọn lọc thì ingest tự chạy lại)
        from vi_corpus.finepdfs.layout import SELECTED_REL, TOPICS_REL, parquet_files
        extra = [data_root / SELECTED_REL, data_root / TOPICS_REL]
        return parquet_files(spec, data_root) + [p for p in extra if p.is_file()]
    if spec.key == "stbook":  # kết quả OCR + bố cục trang (gạch chú thích, ST-02) của các cuốn thuộc phần: tính lại bố cục thì ingest chạy lại
        from vi_corpus.stbook.layout import LAYOUT_DIR
        from vi_corpus.stbook.ocr_books import ocr_files
        books = ocr_files(data_root, shard)
        layouts = [data_root / LAYOUT_DIR / p.parent.name / p.name for p in books]
        return books + [p for p in layouts if p.is_file()]
    if spec.key == "giao_trinh":
        from vi_corpus.giao_trinh.extract import TEXT_DIR
        return sorted((data_root / TEXT_DIR).glob("*.json"))
    if spec.key == "tulieuvankien":
        from vi_corpus.tulieuvankien.extract import INDEX_REL, TEXT_DIR
        index = data_root / INDEX_REL
        return sorted((data_root / TEXT_DIR).glob("*.json")) + ([index] if index.is_file() else [])
    if spec.key == "vjol":
        from vi_corpus.vjol.extract import SYLLABLES_REL, TEXT_DIR
        from vi_corpus.vjol.records import METADATA_REL
        metadata = data_root / spec.path / METADATA_REL
        syllables = data_root / SYLLABLES_REL  # tập âm tiết quyết định chỗ nào khôi phục được "ư" (J-33 A)
        return sorted((data_root / TEXT_DIR).glob("*.json")) + [p for p in (metadata, syllables) if p.is_file()]
    if spec.key == "vista":
        from vi_corpus.vista.layout import METADATA_REL, TEXT_DIR
        from vi_corpus.vjol.extract import SYLLABLES_REL
        metadata = data_root / spec.path / METADATA_REL
        syllables = data_root / SYLLABLES_REL
        return sorted((data_root / TEXT_DIR).glob("*.json")) + [p for p in (metadata, syllables) if p.is_file()]
    return []


def read_ids_file(path: str | None, source_key: str) -> set[str] | None:
    """
    ID của một nguồn trong file `--ids-file` (mỗi dòng `<nguồn>:<id>`, dòng trống và dòng bắt đầu bằng # bị bỏ qua).

    Returns:
        Tập ID, hoặc None nếu không đặt file (lấy mẫu ngẫu nhiên). Nguồn không có dòng nào trong file thì trả tập rỗng.
    """
    if not path:
        return None
    out: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        key, _, doc_id = line.strip().partition(":")
        if key == source_key and doc_id:
            out.add(doc_id)
    return out


def ingest(specs: dict[str, SourceSpec], data_root: Path, cfg: RunConfig) -> list[dict]:
    """
    Chạy stage ingest cho mọi nguồn trong cfg.mix, trả về bản ghi (chưa chuẩn hóa).

    Nguồn sách trả về nguyên cuốn (xem chunk). Nguồn không có trong registry thì báo lỗi ngay.

    Raises:
        KeyError: nếu cfg.mix có nguồn không có trong registry.
    """
    records: list[dict] = []
    for key, n in cfg.mix.items():
        spec = specs[key]
        if cfg.profile(key).chunked:
            rows = list(iter_book_source(spec, data_root, cfg))
            if not rows:
                logger.warning("Nguồn %s: chưa có sách nào (đã OCR / trích text chưa?)", key)
        else:
            rows = sample_text_source(spec, data_root, n, cfg)
        logger.info("ingest %-18s %6d bản ghi", key, len(rows))
        records.extend(rows)
    return records
