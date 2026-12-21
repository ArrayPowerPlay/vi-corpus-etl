"""
Runner của pipeline: nối các stage, mỗi stage ghi Parquet riêng vào <run_dir>, có checkpoint theo stage.

    run_dir/
      01_ingest.parquet      lấy mẫu từ raw/ (sách: nguyên cuốn)
      02_prepare.parquet     chuẩn hóa Unicode, xoá dòng lặp (D-04), cắt đoạn theo token (D-10), đếm từ / token (D-01)
      03_language.parquet    + language, lang_score, lang_mix (fastText theo đoạn, D-02)
      04_quality.parquet     + điểm, band, reason code, số đo thô
      05_dedup.parquet       + rights_gate, status, họ trùng (TẤT CẢ bản ghi, kể cả bị loại)
      05b_content.parquet    stage content (NS-55): file NHỎ (doc_id, nhóm bị đánh dấu, điểm) của đoạn có khớp từ khoá người lớn / cờ bạc;
                             runner áp nó lên bản ghi của 05_dedup (kept -> rejected:content) mỗi lần đọc, không ghi lại cả bản ghi
      06_embeddings.parquet  (doc_id, embedding) để vẽ bản đồ (mọi bản ghi, hoặc chỉ bản giữ lại nếu embed_scope=kept)
      07_reduced.parquet     (doc_id, pca, umap, cluster_id)
      clean.parquet, knowledge_units.parquet, cpt_segments.parquet, audit.json, manifest.json, report.html  (finalize)
    <data_root>/state/dedup_index/<nguồn>/<run>.parquet   kho dấu vân tay dedup vòng 1 (D-09), ghi ở stage dedup

Vân tay stage (G-02): mỗi stage có vân tay = băm(tham số của stage + phiên bản code + vân tay stage trước; ingest thì
thay vân tay stage trước bằng danh sách file đầu vào và kích thước). Vân tay ghi vào manifest["fingerprints"].
Khi chạy lại: stage đã có file và vân tay khớp thì bỏ qua; lệch (đổi tokenizer, ngưỡng, bộ nhúng, dữ liệu đầu vào...)
thì xoá kết quả stage đó cùng các stage sau rồi chạy lại, trừ khi keep_stale=True (cố ý dùng kết quả cũ, có cảnh báo).
Run cũ chưa có vân tay: cảnh báo một lần và dùng kết quả cũ.
Vân tay chỉ phụ thuộc hồ sơ / ưu tiên của các nguồn TRONG --mix và không phụ thuộc cách viết --data-root, nên sửa hồ sơ
nguồn này không làm chạy lại nguồn khác. Vân tay ghi theo cách băm cũ (băm hồ sơ mọi nguồn) vẫn được nhận và tự đổi sang
cách mới ở lần chạy kế tiếp (match_fingerprints).
Dữ liệu thô của một nguồn không còn (bị xoá / chuyển đi) thì DỪNG, không xoá hay tính lại gì; --keep-stale để finalize từ kết quả đã có.

force_from xoá từ stage đó trở đi; `until` dừng sau một stage (chạy từng bước). Ba stage language / quality / embed chạy
song song nhiều CPU / GPU nếu truyền `backend` (vi_corpus.pipeline.curator.CuratorBackend; embed tfidf luôn tuần tự vì
phải fit trên toàn corpus); không có backend thì chạy trong tiến trình này. manifest.json lưu cấu hình, vân tay, thời
gian và thống kê từng stage. Các stage còn lại là hàm thuần trên list[dict].
"""

import hashlib
import json
import logging
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from vi_corpus.common.registry import SourceSpec
from vi_corpus.common.state import write_json_atomic
from vi_corpus.pipeline import (
    audit,
    chunk,
    contamination,
    content,
    dedup,
    embed,
    io,
    knowledge,
    language,
    lines,
    normalize,
    quality,
    reduce,
    spans,
)
from vi_corpus.bkai_news.clean import CLEAN_VERSION as CLEAN_VERSION_BKAI
from vi_corpus.cbba.clean import CLEAN_VERSION as CLEAN_VERSION_CBBA
from vi_corpus.tcvn.clean import CLEAN_VERSION as CLEAN_VERSION_TCVN
from vi_corpus.tmnam20_news.clean import CLEAN_VERSION as CLEAN_VERSION_TMNAM20
from vi_corpus.ccnews.clean import clean_fingerprint as ccnews_fingerprint
from vi_corpus.fineweb2.clean import CLEAN_VERSION as CLEAN_VERSION_FINEWEB2
from vi_corpus.hplt2.clean import version as hplt2_clean_version
from vi_corpus.medical_vi.clean import version as medical_clean_version
from vi_corpus.hplt3.clean import version as hplt3_clean_version
from vi_corpus.pipeline.config import RunConfig
from vi_corpus.pipeline.ingest import INGEST_VERSION, ingest, input_files
from vi_corpus.pipeline.tokens import get_counter

logger = logging.getLogger("vi_corpus")

# content (5b, NS-55) nằm sau dedup nên thêm / sửa nó không làm chạy lại ingest -> dedup; tên file 06_embeddings, 07_reduced giữ nguyên.
STAGES = ("ingest", "prepare", "language", "quality", "dedup", "content", "embed", "reduce", "finalize")
_FILES = {"ingest": "01_ingest.parquet", "prepare": "02_prepare.parquet", "language": "03_language.parquet",
          "quality": "04_quality.parquet", "dedup": "05_dedup.parquet", "content": "05b_content.parquet", "embed": "06_embeddings.parquet",
          "reduce": "07_reduced.parquet"}
_FINAL_FILES = ("clean.parquet", "knowledge_units.parquet", "cpt_segments.parquet", "audit.json", "report.html")
_STALE_FINAL_FILES = ("cpt_blocks.parquet",)  # đầu ra của bản cũ (trước T-07), finalize xoá để không bị dùng nhầm


def peak_rss_mb() -> int:
    """RAM đỉnh của tiến trình này tính đến giờ (MB, ru_maxrss của Linux tính bằng KB); để biết một lần chạy lớn cần bao nhiêu RAM (VS-06)."""
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


def _files_of(stage: str) -> list[str]:
    """Các file kết quả của một stage trong run_dir."""
    return list(_FINAL_FILES) if stage == "finalize" else [_FILES[stage]]


def _digest(obj) -> str:
    """Băm ngắn (16 ký tự hex) của một đối tượng JSON được."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


# Trường SourceProfile mà mỗi stage đọc: vân tay của stage chỉ băm các trường này, để chỉnh ngưỡng chất lượng (R-11)
# không làm chạy lại prepare / language (tokenizer, fastText trên mọi bản ghi).
INVENTORY_THREADS = 64  # số luồng stat file đầu vào khi lập vân tay (ổ mạng chậm theo từng file, nhanh khi song song)

PROFILE_FIELDS = {"ingest": ("chunked",), "prepare": ("chunked", "split_long", "in_doc_line_clean", "cross_line_clean", "keep_table_cells"),
                  "quality": ("min_words", "max_words", "min_alpha", "web_checks", "allowed_langs", "min_lang_score",
                              "odd_words", "perplexity", "rep_soft", "rep_hard", "rep_raw_hard", "digit_soft", "symbol_soft", "junk_min_share", "garbled_check", "nodiac_hard", "prose_gate"),
                  "dedup": ("dedup_group", "dedup_ident", "fuzzy_min_words")}


# Trường hồ sơ thêm sau (V-32): chỉ vào vân tay khi khác mặc định, để vân tay các lần chạy cũ của nguồn khác không đổi.
OPTIONAL_PROFILE_FIELDS = {"rep_soft": 0.3, "rep_hard": 0.5, "rep_raw_hard": 0.8, "digit_soft": 0.3, "symbol_soft": 0.35, "dedup_ident": False, "junk_min_share": 0.0, "garbled_check": True, "fuzzy_min_words": 0, "prose_gate": False, "nodiac_hard": 0.02}


# Chỉ còn dùng để dựng lại vân tay theo cách băm cũ (_OldScheme): các nguồn này khi đó chỉ được băm khi có trong --mix.
ON_DEMAND_PROFILES = frozenset({"anle", "finepdfs_edu_vi", "finepdfs_vi", "fineweb2_vi", "finewiki_vi", "bkai_news", "tmnam20_news", "hplt2_vi", "cbba_toaan", "ccnews_vi", "medical_vi", "tcvn_qcvn", "hplt3_vi"})


@dataclass(frozen=True)
class _OldScheme:
    """
    Cách băm vân tay trước 2026-12-08: băm cả hồ sơ / ưu tiên của nguồn NGOÀI --mix và chuỗi đường dẫn file phụ trợ.

    Giữ các giá trị "ngoài lề" đó (không ảnh hưởng kết quả của lần chạy) để dựng lại vân tay của run cũ; nguồn trong --mix và mọi
    tham số khác luôn lấy theo cấu hình hiện tại, nên thay đổi thật vẫn bị phát hiện.
    """

    profiles: dict  # nguồn -> SourceProfile, hoặc dict đọc từ manifest["config"]["profiles"]
    priority: dict
    syllables: str | None
    unaccented: str | None


def _old_schemes(cfg: RunConfig, manifest: dict) -> list[_OldScheme]:
    """
    Các bộ giá trị cũ cần thử: theo code hiện tại, theo manifest["config"] (lần finalize gần nhất) và theo
    manifest["fingerprint_config"] (bản giữ lại khi còn vân tay chưa quy đổi được, xem _save_converted).
    """
    schemes = [_OldScheme(cfg.profiles, cfg.source_priority, cfg.syllables, cfg.unaccented)]
    for key in ("config", "fingerprint_config"):
        saved = manifest.get(key)
        if saved and "profiles" in saved:
            schemes.append(_OldScheme(saved["profiles"], saved.get("source_priority", {}), saved.get("syllables"), saved.get("unaccented")))
    return schemes


def _profile_fields(profile, fields: tuple[str, ...]) -> dict:
    """Các trường `fields` của một hồ sơ (SourceProfile hoặc dict); trường thêm sau chỉ tính khi khác mặc định."""
    values = profile if isinstance(profile, dict) else vars(profile)
    return {f: values[f] for f in fields
            if f in values and (f not in OPTIONAL_PROFILE_FIELDS or values[f] != OPTIONAL_PROFILE_FIELDS[f])}


def _profiles(cfg: RunConfig, stage_name: str, old: _OldScheme | None = None) -> dict:
    """Các trường hồ sơ nguồn mà stage này đọc, theo từng nguồn trong cfg.mix (để băm vân tay); `old`: theo cách băm cũ."""
    fields = PROFILE_FIELDS.get(stage_name, ())
    if old is None:
        return {k: _profile_fields(cfg.profile(k), fields) for k in sorted(cfg.mix)}
    keys = (set(old.profiles) - set(cfg.mix) - ON_DEMAND_PROFILES) | (set(cfg.mix) & set(cfg.profiles))
    return {k: _profile_fields(cfg.profiles[k] if k in cfg.mix else old.profiles[k], fields) for k in sorted(keys)}


def _priority(cfg: RunConfig, old: _OldScheme | None = None) -> dict:
    """Ưu tiên giữ bản trùng của các nguồn trong cfg.mix; `old`: theo cách băm cũ (cả nguồn ngoài mix)."""
    mine = {k: v for k, v in cfg.source_priority.items() if k in cfg.mix}
    if old is None:
        return mine
    return {**{k: v for k, v in old.priority.items() if k not in cfg.mix and k not in ON_DEMAND_PROFILES}, **mine}


def _aux_identity(identity: list | None, old_path: str | None, old: _OldScheme | None) -> list | None:
    """
    Dấu nhận dạng file phụ trợ [tên, kích thước], không phụ thuộc thư mục (data/... hay đường dẫn tuyệt đối là một).

    Cách băm cũ dùng cả chuỗi đường dẫn: lấy chuỗi đã lưu (`old_path`) nếu cùng tên file.
    """
    if identity is None:
        return None
    path, size = identity
    if old is None:
        return [Path(path).name, size]
    same = old_path and Path(old_path).name == Path(path).name
    return [str(Path(old_path)) if same else path, size]


def _finepdfs_version() -> str:
    """Phiên bản adapter FinePDFs (vi_corpus.finepdfs.records.RECORDS_VERSION), nhập muộn để nguồn khác không phải nạp module."""
    from vi_corpus.finepdfs.records import RECORDS_VERSION
    return RECORDS_VERSION


def _stbook_clean_version() -> str:
    """
    Phiên bản bộ làm sạch stbook (vi_corpus.stbook.clean.CLEAN_VERSION) và bộ đọc bố cục trang (vi_corpus.stbook.layout.LAYOUT_VERSION),
    nhập muộn để nguồn khác không phải nạp module.
    """
    from vi_corpus.stbook.clean import CLEAN_VERSION
    from vi_corpus.stbook.layout import LAYOUT_VERSION
    return f"{CLEAN_VERSION}+layout{LAYOUT_VERSION}"


def _anle_clean_version() -> str:
    """Phiên bản làm sạch của adapter anle (vi_corpus.anle.records.CLEAN_VERSION), nhập muộn để nguồn khác không phải nạp module."""
    from vi_corpus.anle.records import CLEAN_VERSION
    return CLEAN_VERSION


def _finewiki_version() -> str:
    """Phiên bản adapter finewiki_vi (adapter + luật làm sạch + bộ dò bài cụt, vi_corpus.finewiki.records.adapter_version), nhập muộn để nguồn khác không phải nạp module."""
    from vi_corpus.finewiki.records import adapter_version
    return adapter_version()


def _prose_gate_version() -> str:
    """Phiên bản bộ cứu đoạn bảng / danh sách của finewiki_vi (vi_corpus.finewiki.gate.GATE_VERSION), nhập muộn."""
    from vi_corpus.finewiki.gate import GATE_VERSION
    return GATE_VERSION


def stage_params(name: str, cfg: RunConfig, old: _OldScheme | None = None) -> dict:
    """
    Tham số (và phiên bản code) quyết định kết quả của một stage; đổi bất kỳ giá trị nào thì stage đó và các stage sau
    phải chạy lại. Mỗi stage chỉ ghi các tham số nó thật sự đọc (xem PROFILE_FIELDS). `old`: theo cách băm cũ.
    """
    return {
        "ingest": lambda: {"version": INGEST_VERSION, "mix": cfg.mix, "seed": cfg.seed, "rows_per_file": cfg.rows_per_file,
                           "profiles": _profiles(cfg, "ingest", old), "hyphen_lm": cfg.hyphen_lm_model,
                           **({"shard": list(cfg.shard)} if cfg.shard else {}),
                           **({"finepdfs": _finepdfs_version()} if any(k.startswith("finepdfs") for k in cfg.mix) else {}),  # đổi chẻ trang / meta của adapter thì ingest chạy lại
                           **({"stbook_clean": _stbook_clean_version()} if "stbook" in cfg.mix else {}),  # đổi vi_corpus/stbook/clean.py thì ingest chạy lại
                           **({"anle_clean": _anle_clean_version()} if "anle" in cfg.mix else {}),  # AL-04..06: đổi clean.py / pii.py thì ingest chạy lại
                           **({"finewiki": _finewiki_version()} if "finewiki_vi" in cfg.mix else {}),  # WK-02: đổi vi_corpus/finewiki/clean.py / truncation.py thì ingest chạy lại
                           **({"bkai_clean": CLEAN_VERSION_BKAI} if "bkai_news" in cfg.mix else {}),  # đổi vi_corpus/bkai_news/clean.py thì ingest chạy lại
                           **({"ccnews_clean": ccnews_fingerprint()} if "ccnews_vi" in cfg.mix else {}),  # đổi luật / khuôn của ccnews_vi thì ingest chạy lại; nguồn khác không đổi
                           **({"tmnam20_clean": [CLEAN_VERSION_TMNAM20, CLEAN_VERSION_BKAI]} if "tmnam20_news" in cfg.mix else {}),  # luật của tmnam20 gọi luật chung của bkai_news: đổi một trong hai thì ingest tmnam20 chạy lại
                           **({"fineweb2_clean": CLEAN_VERSION_FINEWEB2} if "fineweb2_vi" in cfg.mix else {}),  # đổi vi_corpus/fineweb2/clean.py thì ingest chạy lại
                           **({"cbba_clean": CLEAN_VERSION_CBBA} if "cbba_toaan" in cfg.mix else {}),  # đổi vi_corpus/cbba/clean.py thì ingest chạy lại
                           **({"tcvn_clean": CLEAN_VERSION_TCVN} if "tcvn_qcvn" in cfg.mix else {}),  # đổi vi_corpus/tcvn/clean.py thì ingest chạy lại
                           **({"hplt2_clean": hplt2_clean_version()} if "hplt2_vi" in cfg.mix else {}),  # đổi vi_corpus/hplt2/clean.py thì ingest chạy lại
                           **({"medical_clean": medical_clean_version()} if "medical_vi" in cfg.mix else {}),  # đổi vi_corpus/medical_vi/clean.py thì ingest chạy lại
                           **({"hplt3_clean": hplt3_clean_version()} if "hplt3_vi" in cfg.mix else {}),  # đổi luật của hplt3_vi (hoặc luật dùng chung với hplt2) thì ingest chạy lại
                           **({"ids_file": hashlib.sha256(Path(cfg.ids_file).read_bytes()).hexdigest()} if cfg.ids_file else {})},  # chỉ khi đặt, để vân tay các lần chạy cũ không đổi (VS-06)
        "prepare": lambda: {"normalizer": normalize.NORMALIZER_VERSION, "lines": lines.LINES_VERSION,
                            "chunk": chunk.CHUNK_VERSION, "minhash": dedup.MINHASH_VERSION, "tokenizer": cfg.tokenizer,
                            "chunk_tokens": [cfg.chunk_target_tokens, cfg.chunk_max_tokens, cfg.chunk_min_tokens],
                            "line": [cfg.line_short_words, cfg.line_repeat_min, cfg.cross_line_min_docs,
                                     cfg.cross_line_min_frac], "mix": cfg.mix, "seed": cfg.seed,
                            "profiles": _profiles(cfg, "prepare", old)},
        "language": lambda: {"version": language.LANG_VERSION, "spans": spans.SPANS_VERSION, "model": cfg.lang_model,
                             "segments": cfg.lang_max_segments},
        "quality": lambda: {"version": quality.QUALITY_VERSION, "spans": spans.SPANS_VERSION,
                            "vocab": _aux_identity(quality.vocab_identity(cfg), old and old.syllables, old),
                            "unaccented": _aux_identity(quality.unaccented_identity(cfg), old and old.unaccented, old),
                            "perplexity": [cfg.perplexity_model, quality.PPL_HIGH] if cfg.perplexity_model else None,
                            **({"prose_gate": _prose_gate_version()} if any(cfg.profile(k).prose_gate for k in cfg.mix) else {}),  # WK-13, chỉ khi bật
                            "profiles": _profiles(cfg, "quality", old)},
        "dedup": lambda: {"version": dedup.DEDUP_VERSION, "minhash": dedup.MINHASH_VERSION, "keep_bands": cfg.keep_bands,
                          "rights_gate": cfg.rights_gate, "fuzzy": cfg.fuzzy_threshold,
                          "priority": _priority(cfg, old),
                          "profiles": _profiles(cfg, "dedup", old),
                          "contained": [cfg.contained_frac, cfg.contained_min_paras, cfg.para_min_words],
                          # chỉ khi có nguồn dedup theo ident, để vân tay lần chạy của nguồn khác không đổi (V-33)
                          **({"ident": [*cfg.ident_thresholds, cfg.ident_contained_frac]} if any(cfg.profile(k).dedup_ident for k in cfg.mix) else {})},
        "content": lambda: content.identity(cfg),
        "embed": lambda: {"spec": cfg.embed_spec, "prompt": cfg.embed_prompt, "max_seq": cfg.embed_max_seq,
                          "scope": cfg.embed_scope},
        "reduce": lambda: {"space": cfg.cluster_space, "min_cluster_size": cfg.hdbscan_min_cluster_size,
                           "min_samples": cfg.hdbscan_min_samples, "prefer_gpu": cfg.prefer_gpu},
    }[name]()


def input_inventory(specs: dict[str, SourceSpec], data_root: Path, cfg: RunConfig) -> list:
    """Danh sách [nguồn, đường dẫn tương đối, kích thước] mọi file đầu vào của ingest (vân tay đầu vào)."""
    entries = [(key, path) for key in sorted(cfg.mix) for path in input_files(specs[key], data_root, cfg.profile(key).chunked, cfg.shard)]
    # stat từng file trên ổ mạng mất ~10 ms; VJOL / VISTA có hàng trăm nghìn checkpoint nên stat song song bằng luồng (kết quả giữ nguyên thứ tự)
    with ThreadPoolExecutor(max_workers=INVENTORY_THREADS) as pool:
        sizes = list(pool.map(lambda e: e[1].stat().st_size, entries))
    return [[key, str(path.relative_to(data_root)) if path.is_relative_to(data_root) else str(path), size]
            for (key, path), size in zip(entries, sizes)]


def _chain(inventory_digest: str, cfg: RunConfig, old: _OldScheme | None = None) -> dict[str, str]:
    """Nối vân tay các stage (trừ finalize) bắt đầu từ vân tay đầu vào."""
    out: dict[str, str] = {}
    prev = inventory_digest
    for name in STAGES[:-1]:
        prev = out[name] = _digest({"stage": name, "params": stage_params(name, cfg, old), "input": prev})
    return out


def fingerprints(specs: dict[str, SourceSpec], data_root: Path, cfg: RunConfig) -> dict[str, str]:
    """Vân tay mong đợi của mọi stage (trừ finalize, luôn chạy lại) theo cấu hình và dữ liệu đầu vào hiện tại."""
    return _chain(_digest(input_inventory(specs, data_root, cfg)), cfg)


def match_fingerprints(specs: dict[str, SourceSpec], data_root: Path, cfg: RunConfig, manifest: dict) -> tuple[dict, dict, list[str]]:
    """
    Trả (vân tay mong đợi, vân tay đã lưu của manifest sau khi quy đổi, nguồn mất dữ liệu thô); chỉ đọc, không ghi gì.

    Vân tay đã lưu khớp theo cách băm cũ được thay bằng vân tay mong đợi; vân tay lệch thật giữ nguyên. Nguồn mất dữ liệu thô =
    lần ingest trước có bản ghi mà nay không còn file đầu vào nào (khi đó vân tay không kiểm được).
    """
    entries = input_inventory(specs, data_root, cfg)
    present = {e[0] for e in entries}
    lost = sorted(k for k, n in manifest.get("ingest", {}).get("per_source", {}).items() if n and k in cfg.mix and k not in present)
    inventory = _digest(entries)
    expected = _chain(inventory, cfg)
    stored = dict(manifest.get("fingerprints", {}))
    for scheme in _old_schemes(cfg, manifest):
        before = _chain(inventory, cfg, scheme)
        stored = {k: expected[k] if v == before.get(k) else v for k, v in stored.items()}
    return expected, stored, lost


def _save_converted(run_dir: Path, expected: dict[str, str], stored: dict[str, str]) -> None:
    """
    Ghi vân tay đã quy đổi vào manifest (kể cả mục dedup_index) TRƯỚC khi finalize ghi đè manifest["config"]. Còn vân tay
    chưa quy đổi được (lệch thật, hoặc dữ liệu thô tạm thời không có) thì giữ cấu hình cũ ở manifest["fingerprint_config"].
    """
    manifest = io.read_manifest(run_dir)
    before = manifest.get("fingerprints", {})
    keep_config = ("config" in manifest and "fingerprint_config" not in manifest
                   and any(v != expected.get(k) for k, v in stored.items()))
    if keep_config:
        manifest["fingerprint_config"] = manifest["config"]
    if stored == before:
        if keep_config:
            write_json_atomic(run_dir / "manifest.json", manifest)
        return
    index = manifest.get("dedup_index")
    if index and index.get("fingerprint") == before.get("dedup"):
        index["fingerprint"] = stored.get("dedup")
    manifest["fingerprints"] = stored
    write_json_atomic(run_dir / "manifest.json", manifest)
    logger.info("Đổi vân tay theo cách băm cũ sang cách mới: %s", ", ".join(k for k in stored if stored[k] != before[k]))


def _delete_from(run_dir: Path, stage_name: str) -> None:
    """Xoá file kết quả từ stage này trở đi."""
    for name in STAGES[STAGES.index(stage_name):]:
        for f in _files_of(name):
            (run_dir / f).unlink(missing_ok=True)


def check_fingerprints(run_dir: Path, expected: dict[str, str], keep_stale: bool) -> None:
    """
    So vân tay đã lưu với vân tay mong đợi; stage đầu tiên có file mà lệch vân tay thì xoá nó và mọi stage sau
    (trừ khi keep_stale). Stage có file nhưng chưa có vân tay (run cũ): cảnh báo một lần, giữ nguyên.
    """
    stored = io.read_manifest(run_dir).get("fingerprints", {})
    legacy = []
    for name in STAGES[:-1]:
        if not (run_dir / _FILES[name]).exists():
            continue
        if name not in stored:
            legacy.append(name)
        elif stored[name] != expected[name]:
            if keep_stale:
                logger.warning("[%s] cấu hình / đầu vào đã đổi so với kết quả cũ (vân tay %s != %s) nhưng --keep-stale: "
                               "dùng lại kết quả cũ", name, stored[name], expected[name])
                continue
            logger.warning("[%s] cấu hình / đầu vào đã đổi (vân tay %s -> %s): chạy lại từ stage này", name,
                           stored[name], expected[name])
            _delete_from(run_dir, name)
            return
    if legacy:
        logger.warning("Run cũ chưa có vân tay cho stage %s: dùng lại kết quả cũ, KHÔNG kiểm được cấu hình có đổi hay "
                       "không (chạy lại với --force-from <stage> nếu đã đổi tham số)", ", ".join(legacy))


def run_pipeline(specs: dict[str, SourceSpec], data_root: Path, run_dir: Path, cfg: RunConfig,
                 force_from: str | None = None, with_report: bool = True, until: str | None = None,
                 backend=None, keep_stale: bool = False) -> dict:
    """
    Chạy pipeline, trả về manifest của lần chạy.

    Args:
        specs:       Registry nguồn.
        data_root:   Thư mục gốc dữ liệu (raw/, interim/, state/).
        run_dir:     Thư mục kết quả của lần chạy này (tên thư mục là tên lần chạy trong kho dấu vân tay dedup).
        cfg:         Cấu hình chạy.
        force_from:  Tên stage; xoá kết quả từ stage này trở đi và chạy lại.
        with_report: Sinh bản đồ embedding và report.html ở stage finalize.
        until:       Dừng sau stage này (chạy từng bước). None = chạy hết.
        backend:     Bộ chạy song song (CuratorBackend) cho language / quality / embed; None = tuần tự trong tiến trình này.
        keep_stale:  Dùng lại kết quả stage dù vân tay lệch (chỉ cảnh báo).

    Raises:
        ValueError: nếu force_from hoặc until không phải tên stage.
        RuntimeError: dữ liệu thô của một nguồn không còn (trừ khi keep_stale, không force_from và còn file kết quả).
    """
    for name in (force_from, until):
        if name and name not in STAGES:
            raise ValueError(f"{name!r} không phải stage; các stage: {STAGES}")
    last = STAGES.index(until) if until else len(STAGES) - 1
    run_dir.mkdir(parents=True, exist_ok=True)
    expected, stored, lost = match_fingerprints(specs, data_root, cfg, io.read_manifest(run_dir))
    if lost and (force_from or not keep_stale or not any((run_dir / f).exists() for f in _FILES.values())):
        raise RuntimeError(f"{run_dir.name}: dữ liệu thô của {', '.join(lost)} không còn trong {data_root}; không xoá hay tính lại gì. "
                           "Khôi phục dữ liệu thô, hoặc thêm --keep-stale (không kèm --force-from) để finalize từ kết quả đã có.")
    if force_from:
        _delete_from(run_dir, force_from)
    _save_converted(run_dir, expected, stored)
    check_fingerprints(run_dir, expected, keep_stale)
    counter = get_counter(cfg.tokenizer)

    def save_fingerprint(name: str) -> None:
        """Ghi vân tay của stage vừa chạy vào manifest."""
        manifest = io.read_manifest(run_dir)
        manifest.setdefault("fingerprints", {})[name] = expected[name]
        write_json_atomic(run_dir / "manifest.json", manifest)

    def stage(name: str, fn) -> list[dict]:
        """Chạy một stage ghi bản ghi nếu chưa có file kết quả, ngược lại đọc lại; ghi thống kê + vân tay vào manifest."""
        path = run_dir / _FILES[name]
        if path.exists():
            logger.info("[%s] đã có %s, bỏ qua", name, path.name)
            return io.read_rows(path)
        t0 = time.time()
        rows, stats = fn()
        save_fingerprint(name)  # ghi trước file kết quả: chết giữa chừng thì file chưa có, stage chạy lại
        n = io.write_rows(path, rows)
        io.update_manifest(run_dir, name, {"rows": n, "seconds": round(time.time() - t0, 1), "peak_rss_mb": peak_rss_mb(), **stats})
        logger.info("[%s] %d bản ghi (%.1fs, RAM đỉnh %d MB) %s", name, n, time.time() - t0, peak_rss_mb(),
                    {k: v for k, v in stats.items() if k != "lines"})
        return rows

    def do_ingest():
        """Stage ingest."""
        rows = ingest(specs, data_root, cfg)
        return rows, {"per_source": {k: sum(r["source_key"] == k for r in rows) for k in cfg.mix}}

    def do_prepare(rows):
        """Stage prepare: chuẩn hóa -> xoá dòng lặp trong văn bản -> liên văn bản -> cắt đoạn -> đếm token."""
        page_removed: dict[str, int] = {}
        for r in rows:
            removed = io.loads(r.get("meta")).get("page_lines_removed") or 0
            page_removed[r["source_key"]] = page_removed.get(r["source_key"], 0) + removed
        rows, nstats = normalize.normalize_rows(rows)
        rows, lstats = lines.clean_rows(rows, cfg)
        lstats["page_lines_removed"] = page_removed  # D-04 mục B (clean_pages lúc ingest)
        rows, cstats = chunk.chunk_rows(rows, cfg, counter)
        return rows, {"normalize": nstats, "lines": lstats, "chunk": cstats}

    def do_language(rows):
        """Stage language (song song nếu có backend)."""
        rows = (backend.language(rows, cfg) if backend
                else language.annotate_language(rows, cfg.lang_model, cfg.lang_max_segments))
        return rows, {**language.language_stats(rows), "model": cfg.lang_model}

    def do_quality(rows):
        """Stage quality (song song nếu có backend)."""
        rows = backend.quality(rows, cfg) if backend else quality.annotate_quality(rows, cfg)
        odd = quality.annotate_odd_words(rows, cfg)  # J-22 (3) C: cần đếm số bài chứa từ, nên chạy tuần tự trên cả lần chạy
        ppl = quality.annotate_perplexity(rows, cfg)  # J-25 D3: cần odd_word đã điền, GPU nhỏ; bỏ qua khi perplexity_model chưa đặt
        return rows, {**quality.quality_stats(rows), "odd_words": odd, "perplexity": ppl}

    def do_dedup(rows):
        """Stage dedup vòng 1 + ghi kho dấu vân tay (D-09); không ghi kho thì xoá kho cũ của lần chạy (đã hết hiệu lực)."""
        rows, stats = dedup.dedup_rows(rows, cfg)
        if cfg.dedup_index:
            stats["index"] = write_dedup_index(rows, expected["dedup"])
        else:
            drop_dedup_index()
        return rows, stats

    def write_dedup_index(rows, dedup_fp: str | None) -> dict[str, int]:
        """
        Ghi kho dấu vân tay vòng 1 của lần chạy này (mọi nguồn trong mix, kể cả nguồn không còn văn bản nào) và ghi vào
        manifest["dedup_index"] vân tay của 05_dedup.parquet mà kho được dựng từ đó.
        """
        written = dedup.write_index(data_root, dedup.index_rows(rows, cfg, run_dir.name), run_dir.name, cfg.mix)
        io.update_manifest(run_dir, "dedup_index", {"fingerprint": dedup_fp, "sources": written})
        return written

    def drop_dedup_index() -> None:
        """Xoá kho dấu vân tay của lần chạy này và mục manifest["dedup_index"]."""
        n = dedup.remove_index(data_root, run_dir.name)
        manifest = io.read_manifest(run_dir)
        if manifest.pop("dedup_index", None) is not None or n:
            write_json_atomic(run_dir / "manifest.json", manifest)
            logger.info("[dedup] xoá %d file kho dấu vân tay cũ của lần chạy %s", n, run_dir.name)

    if not (run_dir / _FILES["dedup"]).exists():  # kết quả dedup đã bị xoá (đổi tham số, --force-from): kho cũ hết hiệu lực
        drop_dedup_index()
    chain = (("ingest", do_ingest), ("prepare", do_prepare), ("language", do_language), ("quality", do_quality), ("dedup", do_dedup))
    # Mỗi file stage chứa đủ bản ghi của stage trước, nên bắt đầu từ file MỚI NHẤT còn lại: stage trước nó không đọc cũng không tính lại (file có thể đã xoá để
    # tiết kiệm đĩa). Vân tay nối chuỗi nên đổi đầu vào / tham số của stage trước vẫn làm file mới nhất bị xoá ở check_fingerprints.
    start = max((i for i, (name, _) in enumerate(chain) if (run_dir / _FILES[name]).exists()), default=0)
    if start > last:
        return io.read_manifest(run_dir)
    rows: list[dict] = []
    for i, (name, fn) in enumerate(chain[start:], start):
        if i > last:
            return io.read_manifest(run_dir)
        rows = stage(name, fn) if name == "ingest" else stage(name, lambda fn=fn, rows=rows: fn(rows))
        if cfg.drop_intermediate:  # file stage này đã ghi xong (nguyên tử): các bản của stage trước thừa
            for prev, _ in chain[:i]:
                (run_dir / _FILES[prev]).unlink(missing_ok=True)
    manifest = io.read_manifest(run_dir)
    dedup_fp = manifest.get("fingerprints", {}).get("dedup")
    index_info = manifest.get("dedup_index")
    if cfg.dedup_index and (index_info is None or index_info.get("fingerprint") != dedup_fp
                            or not dedup.has_index(data_root, run_dir.name)):
        # kho thiếu hoặc dựng từ 05_dedup cũ (vd dedup từng chạy với --no-dedup-index, run cũ chưa có mục này)
        logger.info("[dedup] kho dấu vân tay chưa khớp 05_dedup.parquet, ghi lại: %s", write_dedup_index(rows, dedup_fp))

    if last >= STAGES.index("content"):
        content_stage(run_dir, rows, cfg, lambda: save_fingerprint("content"))

    emb_path, red_path = run_dir / _FILES["embed"], run_dir / _FILES["reduce"]
    if cfg.embed_spec and last >= STAGES.index("embed"):
        if emb_path.exists():
            logger.info("[embed] đã có %s, bỏ qua", emb_path.name)
        else:
            t0 = time.time()
            targets = rows if cfg.embed_scope == "all" else [r for r in rows if r["status"] == "kept"]
            items = backend.embed(targets, cfg) if backend and cfg.embed_spec.startswith("hf:") else embed.embed_rows(
                targets, cfg.embed_spec, cfg.embed_device, cfg.embed_prompt, cfg.embed_batch_size, cfg.embed_max_seq)
            save_fingerprint("embed")
            embed.write_embeddings(emb_path, items)
            io.update_manifest(run_dir, "embed", {"rows": len(items), "spec": cfg.embed_spec, "scope": cfg.embed_scope,
                                                  "seconds": round(time.time() - t0, 1)})
            logger.info("[embed] %d vector (%.1fs)", len(items), time.time() - t0)
    if cfg.embed_spec and last >= STAGES.index("reduce"):
        if red_path.exists():
            logger.info("[reduce] đã có %s, bỏ qua", red_path.name)
        else:
            t0 = time.time()
            ids, matrix = embed.read_embeddings(emb_path)
            reduced, info = reduce.reduce_embeddings(ids, matrix, cfg.prefer_gpu, cfg.cluster_space,
                                                     cfg.hdbscan_min_cluster_size, cfg.hdbscan_min_samples)
            save_fingerprint("reduce")
            reduce.write_reduced(red_path, reduced)
            io.update_manifest(run_dir, "reduce", {"rows": len(reduced), "seconds": round(time.time() - t0, 1),
                                                   "clusters": info["clusters"], "umap": info["umap"], "cluster": info})
            logger.info("[reduce] %d điểm, %d cụm, nhiễu %.1f%% (%.1fs)", len(reduced), info["clusters"],
                        100 * info["noise_rate"], time.time() - t0)
    if last < STAGES.index("finalize"):
        return io.read_manifest(run_dir)
    return finalize(rows, run_dir, cfg, counter, with_report, red_path)


def content_stage(run_dir: Path, rows: list[dict], cfg: RunConfig, save_fingerprint) -> dict:
    """
    Stage content (5b, NS-55): chưa có 05b_content.parquet thì chấm bản ghi `kept` (vi_corpus.pipeline.content) và ghi file phụ đó + vân tay +
    thống kê; rồi luôn áp file phụ lên `rows` (sửa tại chỗ, kept -> rejected:content). 05_dedup.parquet không bị ghi lại, nên dedup giữ nguyên.

    Returns:
        Thống kê lần áp (số đoạn bị loại theo reason code / nguồn).
    """
    path = run_dir / _FILES["content"]
    lex = content.lexicon_for(cfg)
    if path.exists():
        logger.info("[content] đã có %s, bỏ qua", path.name)
        return content.apply_side(rows, content.read_side(path), lex)
    t0 = time.time()
    side, stats = content.run_content(rows, cfg)
    save_fingerprint()  # ghi trước file kết quả: chết giữa chừng thì file chưa có, stage chạy lại
    n = content.write_side(path, side)
    applied = content.apply_side(rows, side, lex)
    io.update_manifest(run_dir, "content", {"rows": n, "seconds": round(time.time() - t0, 1), "peak_rss_mb": peak_rss_mb(),
                                            "statuses": dict(Counter(r["status"] for r in rows)), **stats, **applied})
    logger.info("[content] %d đoạn có khớp từ khoá, loại %d (%s) (%.1fs)", n, applied["rejected"], applied["by_reason"], time.time() - t0)
    return applied


def finalize(rows: list[dict], run_dir: Path, cfg: RunConfig, counter, with_report: bool, red_path: Path) -> dict:
    """
    Stage finalize: (tuỳ chọn) áp verdict dedup vòng 2, ghi clean (và knowledge unit / segment CPT nếu cfg.build_knowledge), audit, report.

    cpt_blocks.parquet của bản cũ (nếu còn) bị xoá để không bị dùng nhầm (T-07).

    Luôn chạy lại (rẻ), không có vân tay.
    """
    for f in _FINAL_FILES + _STALE_FINAL_FILES:
        (run_dir / f).unlink(missing_ok=True)
    stats: dict = {}
    if cfg.global_verdict:
        from vi_corpus.pipeline.dedup_global import apply_verdict
        verdict = Path(cfg.global_verdict)
        if verdict.is_dir():  # verdict chia theo lần chạy (scripts/dedup_global_scale.py): mỗi phần chỉ đọc phần của mình
            verdict = verdict / f"{run_dir.name}.parquet"
        stats["global_verdict"] = {"path": str(verdict), **apply_verdict(rows, verdict)}
    kept = [r for r in rows if r["status"] == "kept"]
    n_clean = io.write_rows(run_dir / "clean.parquet", kept)
    if cfg.build_knowledge:
        units = knowledge.build_units(rows, counter)
        n_units = knowledge.write_units(run_dir / "knowledge_units.parquet", units)
        n_segments = knowledge.write_segments(run_dir / "cpt_segments.parquet", knowledge.build_cpt_segments(rows))
    else:  # chỉ tới xong dedup: không knowledge unit, không segment CPT
        units, n_units, n_segments = [], 0, 0
    bench = contamination.load_benchmarks(Path(cfg.benchmarks_dir) if cfg.benchmarks_dir else None)
    compare = {}
    for spec in cfg.compare_tokenizers:
        compare[spec] = sum(get_counter(spec).count_batch([r["text"] or "" for r in kept]))
    report = audit.audit_rows(rows, cfg.tokenizer, contamination.scan(rows, bench), compare)
    write_json_atomic(run_dir / "audit.json", report)
    io.update_manifest(run_dir, "finalize", {
        "clean_rows": n_clean, "knowledge_units": n_units, "cpt_segments": n_segments,
        "candidates": sum(u["unit_type"] == "cpt" for u in units),
        "instructions": sum(u["unit_type"] == "sft" for u in units), **stats})
    io.update_manifest(run_dir, "config", cfg.to_dict())
    logger.info("[finalize] clean=%d, knowledge units=%d, segment CPT=%d, lineage(kept)=%.1f%%", n_clean, n_units, n_segments,
                100 * report["lineage_rate_kept"])
    manifest = io.read_manifest(run_dir)
    if with_report:
        from vi_corpus.pipeline.report import write_report
        from vi_corpus.pipeline.viz import build_embedding_section
        embedding_html = (build_embedding_section(rows, reduce.read_reduced(red_path),
                                                  manifest.get("reduce", {}).get("cluster"))
                          if red_path.exists() else None)
        write_report(run_dir, rows, report, manifest, embedding_html)
    return manifest
