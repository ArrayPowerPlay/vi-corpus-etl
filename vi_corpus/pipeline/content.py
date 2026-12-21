"""
Stage `content` (5b, NS-53 / NS-55, K-34 / K-35): lọc nội dung người lớn / cờ bạc, chạy SAU dedup, TRƯỚC embed / finalize.

Tầng 1 (có code): mã cứng theo MẬT ĐỘ cụm từ, CPU, cả kho. Danh sách cụm từ + ngưỡng ở `configs/content/keywords.json` (có `version`; nội dung
file được băm vào vân tay stage, nên sửa danh sách / ngưỡng thì stage này và các stage sau chạy lại, dedup giữ nguyên).
- Mỗi nhóm (`gambling`, `adult`) có cụm `strong` (trọng số 1: gần như chỉ gặp ở trang cờ bạc / khiêu dâm, vd "nhà cái", "soi kèo",
  tên nhà cái, từ tục) và `medium` (trọng số 0,5: hay gặp ở trang đó nhưng cũng gặp ở tin tức / y học / luật, vd "cá độ", "casino",
  "thủ dâm"). Từ đơn mơ hồ ("lô", "đề", "kèo", "chơi", "dâm") KHÔNG có trong danh sách.
- So khớp trên chữ thường, theo ranh giới từ (không khớp giữa từ), khoảng trắng giữa các tiếng là `\\s+`.
- Một đơn vị (đoạn, hoặc cả văn bản = mọi đoạn cùng parent_doc_id) bị đánh dấu nhóm X khi đủ cả 5 điều kiện:
  điểm (tổng trọng số lần khớp) >= `min_score`; số cụm KHÁC NHAU >= `min_distinct`; số cụm strong khác nhau >= `min_strong`;
  mật độ = điểm x 1000 / max(số từ, `word_floor`) >= `density`; mật độ RIÊNG cụm strong (số lần khớp strong x 1000 / cùng mẫu số)
  >= `strong_density`. Đòi nhiều cụm khác nhau để tin tức nhắc lại một từ ("cá độ") không bị loại; đòi mật độ strong để bài y học
  dày từ medium ("dương vật", "cương cứng") mà chỉ dính một cụm strong không bị loại.
- Đoạn bị loại khi chính nó, hoặc văn bản chứa nó, bị đánh dấu: `status` `kept` -> `rejected:content`, thêm reason code
  `content_gambling` / `content_adult` vào `reason_codes`. Chỉ đụng bản ghi đang `kept`.
- Có >= `context_min` lần khớp cụm ngữ cảnh của nhóm (tin pháp luật, bài y học) và mật độ cụm ngữ cảnh >= `context_density` thì hai
  ngưỡng mật độ nhân `context_factor` (tin triệt phá sòng bạc, bài sức khoẻ sinh sản được dễ hơn).
- Nguồn trong `exempt_sources` (nguồn tuyển chọn: luật, bản án, bài báo khoa học, giáo trình, sách, wiki, hội thoại sea_instruct) không bị chấm: đo trên mẫu
  anle thì bản án về tội đánh bạc dày cụm "cá độ bóng đá", "tiền cược" không kém trang cá cược. Stage thực chất nhắm nguồn web
  (fineweb2_vi, SEA).
Lớp riêng theo nguồn (`vi_corpus.fineweb2.junk`, chỉ fineweb2_vi): rác web (bài bị máy thay từ đồng nghĩa, chữ giả, trang spam, trang cờ bạc /
khiêu dâm nhận theo URL). Chỉ vào vân tay khi --mix có nguồn đó, nên kết quả của nguồn khác (SEA) không đổi.
Tầng 2 (thù ghét / công kích, bộ phân loại nhỏ) và tầng 3 (LLM judge đo độ chính xác, K-06): CHƯA code; chỗ móc là `TIERS`
(thêm hàm (rows, cfg) -> thống kê, đổi status giống tầng 1).

Không ghi lại cả bản ghi: stage chỉ ghi file nhỏ `05b_content.parquet` (doc_id, nhóm bị đánh dấu, điểm) cho các đoạn có khớp, rồi
runner áp file đó lên bản ghi của `05_dedup.parquet` (đĩa: vài MB thay vì nhân đôi 05_dedup). `apply_verdict` (dedup vòng 2) chỉ đổi
bản ghi `kept` nên không làm sống lại `rejected:content`.
"""

import hashlib
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from vi_corpus.fineweb2 import junk as fineweb2_junk
from vi_corpus.hplt2.doorway import DOORWAY_VERSION
from vi_corpus.medical_vi import provider as medical_provider
from vi_corpus.hplt3.spam import SPAM_VERSION as HPLT3_SPAM_VERSION

# Nguồn y tế KHÔNG bị chấm từ khoá người lớn / cờ bạc: bài sức khoẻ sinh sản, bệnh tình dục, thuốc là dương tính giả (bẫy đã gặp, QUY_TRINH_XU_LY_NGUON mục 12). Đặt ở code, không ở
# keywords.json, để mã băm file đó (nằm trong vân tay content của MỌI nguồn) không đổi. Loại trang quảng cáo cơ sở y tế do vi_corpus/medical_vi/provider.py.
EXTRA_EXEMPT = frozenset({"medical_vi"})
CONTENT_VERSION = "1"  # đổi luật trong code (cách khớp, cách gộp theo văn bản) thì nâng số này
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_KEYWORDS = REPO_ROOT / "configs" / "content" / "keywords.json"
STATUS = "rejected:content"
STRONG, MEDIUM = 1.0, 0.5

SIDE_SCHEMA = pa.schema([
    ("doc_id", pa.string()),
    ("parent_doc_id", pa.string()),
    ("source_key", pa.string()),
    ("flags", pa.list_(pa.string())),  # nhóm làm đoạn bị loại (theo đoạn hoặc theo văn bản); rỗng = có khớp nhưng chưa tới ngưỡng
    ("scores", pa.string()),  # JSON {nhóm: {score, distinct, strong, density, strong_density, context, doc_density, terms}} để đọc tay / chỉnh ngưỡng
])


# Nguồn miễn thêm bằng code (không sửa keywords.json: mã băm file đó nằm trong vân tay stage content của mọi nguồn đã chạy, NS-96).
# Chỉ cbba_toaan miễn; tcvn_qcvn KHÔNG miễn (chủ dự án 2026-12-18: mọi nguồn mới đi qua stage content để sau này thêm bộ lọc mới thì tự áp dụng, NS-123).
CODE_EXEMPT = frozenset({"cbba_toaan"})


class Lexicon:
    """Danh sách cụm từ + ngưỡng của mọi nhóm, đọc từ file JSON (xem configs/content/keywords.json)."""

    def __init__(self, data: dict) -> None:
        """Dựng biểu thức khớp từ dict cấu hình."""
        self.version = str(data["version"])
        self.word_floor = int(data.get("word_floor", 150))
        self.exempt = frozenset(data.get("exempt_sources", ())) | CODE_EXEMPT  # nguồn tuyển chọn (luật, bài báo khoa học, sách): không chấm
        self.categories: dict[str, dict] = {}
        weights: dict[str, tuple[str, float, bool]] = {}
        self.context: dict[str, re.Pattern] = {}
        for name, cat in data["categories"].items():
            self.categories[name] = {k: v for k, v in cat.items() if k not in ("strong", "medium", "context")}
            if cat.get("context"):
                self.context[name] = _compile(_key(t) for t in cat["context"])
            for level, w in (("strong", STRONG), ("medium", MEDIUM)):
                for term in cat.get(level, []):
                    key = _key(term)
                    if key in weights:
                        raise ValueError(f"cụm {term!r} có ở hai nơi trong danh sách nội dung")
                    weights[key] = (name, w, level == "strong")
        self.weights = weights
        self.pattern = _compile(weights) if weights else None

    def hits(self, text: str) -> dict[str, Counter]:
        """Số lần khớp theo nhóm -> {cụm: số lần} (khớp dài nhất trước, không chồng nhau)."""
        out: dict[str, Counter] = {}
        if not self.pattern or not text:
            return out
        for m in self.pattern.finditer(text.lower()):
            key = _key(m.group(0))
            out.setdefault(self.weights[key][0], Counter())[key] += 1
        return out

    def context_hits(self, text: str, names) -> dict[str, int]:
        """Số lần khớp cụm NGỮ CẢNH (tin tức pháp luật, y học...) của các nhóm `names` có danh sách ngữ cảnh."""
        low = text.lower()
        return {n: len(self.context[n].findall(low)) for n in names if n in self.context}

    def measure(self, terms: Counter, words: int, context: int = 0) -> dict:
        """
        Số đo một nhóm của một đơn vị từ số lần khớp theo cụm: điểm, số cụm khác nhau, số cụm strong khác nhau, mật độ / 1000 từ (mọi cụm
        và riêng strong), số lần khớp cụm ngữ cảnh.
        """
        score = sum(self.weights[t][1] * n for t, n in terms.items())
        strong_hits = sum(n for t, n in terms.items() if self.weights[t][2])
        base = max(words, self.word_floor)
        return {"score": score, "distinct": len(terms), "strong": sum(self.weights[t][2] for t in terms),
                "density": round(score * 1000 / base, 2), "strong_density": round(strong_hits * 1000 / base, 2), "context": context,
                "context_density": round(context * 1000 / base, 2)}

    def flagged(self, name: str, m: dict) -> bool:
        """
        Số đo `m` của nhóm `name` có đủ ngưỡng để loại không. Có >= `context_min` lần khớp cụm ngữ cảnh (tin tức pháp luật, bài y học) VÀ mật
        độ cụm ngữ cảnh >= `context_density` thì hai ngưỡng mật độ nhân `context_factor`: bài báo về vụ triệt phá cờ bạc, bài sức khoẻ sinh
        sản phải dày hơn hẳn mới bị loại. Dùng mật độ (không chỉ số lần) để truyện dài gộp theo văn bản không được miễn chỉ vì dài.
        """
        c = self.categories[name]
        ctx = m.get("context", 0) >= c.get("context_min", 10**9) and m.get("context_density", 0.0) >= c.get("context_density", 0.0)
        k = c.get("context_factor", 1.0) if ctx else 1.0
        return (m["score"] >= c["min_score"] and m["distinct"] >= c["min_distinct"] and m["strong"] >= c["min_strong"]
                and m["density"] >= k * c["density"] and m["strong_density"] >= k * c.get("strong_density", 0.0))


def _key(term: str) -> str:
    """Khoá chuẩn của một cụm: chữ thường, khoảng trắng gộp một."""
    return " ".join(term.lower().split())


def _compile(keys) -> re.Pattern:
    """Biểu thức khớp một trong các cụm (khoá chuẩn), theo ranh giới từ, khoảng trắng giữa các tiếng là \\s+, cụm dài thử trước."""
    alts = sorted((r"\s+".join(re.escape(p) for p in k.split(" ")) for k in keys), key=len, reverse=True)
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)")


@lru_cache(maxsize=4)
def _load(path: str, digest: str) -> Lexicon:
    """Đọc và dựng Lexicon (nhớ theo đường dẫn + mã băm nội dung)."""
    return Lexicon(json.loads(Path(path).read_text(encoding="utf-8")))


def keywords_path(cfg) -> Path:
    """File danh sách cụm từ của lần chạy (cfg.content_keywords, mặc định configs/content/keywords.json)."""
    return Path(getattr(cfg, "content_keywords", None) or DEFAULT_KEYWORDS)


def lexicon_for(cfg) -> Lexicon:
    """Lexicon theo cấu hình chạy."""
    path = keywords_path(cfg)
    return _load(str(path), file_digest(path))


def file_digest(path: Path) -> str:
    """Mã băm nội dung file danh sách (vào vân tay stage, không phụ thuộc đường dẫn)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def identity(cfg) -> dict:
    """Phần của vân tay stage content: phiên bản code, phiên bản + mã băm danh sách, tầng đang bật."""
    path = keywords_path(cfg)
    out = {"version": CONTENT_VERSION, "keywords": [lexicon_for(cfg).version, file_digest(path)], "tiers": list(TIERS)}
    if fineweb2_junk.SOURCES & set(getattr(cfg, "mix", {})):  # lớp riêng của fineweb2_vi: chỉ vào vân tay khi mix có nguồn đó
        out["fineweb2_junk"] = fineweb2_junk.identity(file_digest)
    if {"hplt2_vi", "hplt3_vi"} & set(getattr(cfg, "mix", {})):  # luật trang cửa sinh tự động: chỉ của hai nguồn HPLT
        out["hplt2_doorway"] = DOORWAY_VERSION
    if medical_provider.SOURCES & set(getattr(cfg, "mix", {})):  # luật trang quảng cáo cơ sở y tế + miễn từ khoá: chỉ của medical_vi
        out["medical_provider"] = medical_provider.PROVIDER_VERSION
    if "hplt3_vi" in getattr(cfg, "mix", {}):  # luật spam chèn từ khoá / tên miền nhà cái: chỉ của hplt3_vi
        out["hplt3_spam"] = HPLT3_SPAM_VERSION
    return out


def _words(text: str) -> int:
    """Số từ (tách theo khoảng trắng)."""
    return len(text.split())


def scan_rows(rows: list[dict], lex: Lexicon) -> list[dict]:
    """
    Chấm mọi bản ghi `kept`: trả các dòng SIDE_SCHEMA cho đoạn có ít nhất một lần khớp (đoạn không khớp không ghi).

    Văn bản = các đoạn cùng parent_doc_id (hoặc doc_id khi không cắt); số đo của văn bản cộng dồn mọi đoạn còn `kept` của nó.
    Bản ghi của nguồn trong `exempt_sources` (bản án về tội đánh bạc, văn bản luật về xổ số, bài báo xã hội học về tệ nạn...) bỏ qua.
    """
    per_chunk: dict[int, tuple[dict[str, Counter], dict[str, int]]] = {}
    doc_terms: dict[str, dict[str, Counter]] = {}
    doc_ctx: dict[str, Counter] = {}
    doc_words: Counter = Counter()
    for i, r in enumerate(rows):
        if r["status"] != "kept" or r["source_key"] in lex.exempt or r["source_key"] in EXTRA_EXEMPT:
            continue
        doc = r.get("parent_doc_id") or r["doc_id"]
        doc_words[doc] += r.get("word_count") or _words(r["text"] or "")
        h = lex.hits(r["text"] or "")
        if h:
            ctx = lex.context_hits(r["text"], h)  # chỉ tìm cụm ngữ cảnh ở đoạn có khớp (rẻ)
            per_chunk[i] = (h, ctx)
            agg = doc_terms.setdefault(doc, {})
            for name, terms in h.items():
                agg.setdefault(name, Counter()).update(terms)
            doc_ctx.setdefault(doc, Counter()).update(ctx)
    doc_flags: dict[str, set[str]] = {}
    doc_measure: dict[str, dict[str, dict]] = {}
    for doc, cats in doc_terms.items():
        doc_measure[doc] = {name: lex.measure(terms, doc_words[doc], doc_ctx[doc][name]) for name, terms in cats.items()}
        doc_flags[doc] = {name for name, m in doc_measure[doc].items() if lex.flagged(name, m)}
    out = []
    for i, (h, ctx) in per_chunk.items():
        r = rows[i]
        doc = r.get("parent_doc_id") or r["doc_id"]
        words = r.get("word_count") or _words(r["text"] or "")
        flags, scores = set(doc_flags.get(doc, ())), {}
        for name, terms in h.items():
            m = lex.measure(terms, words, ctx.get(name, 0))
            if lex.flagged(name, m):
                flags.add(name)
            scores[name] = {**m, "doc_density": doc_measure[doc][name]["density"], "terms": dict(terms.most_common(8))}
        out.append({"doc_id": r["doc_id"], "parent_doc_id": r.get("parent_doc_id"), "source_key": r["source_key"],
                    "flags": sorted(flags), "scores": json.dumps(scores, ensure_ascii=False)})
    # đoạn không có lần khớp nào nhưng thuộc văn bản bị đánh dấu cũng bị loại theo văn bản
    seen = {o["doc_id"] for o in out}
    for r in rows:
        doc = r.get("parent_doc_id") or r["doc_id"]
        if r["status"] == "kept" and doc_flags.get(doc) and r["doc_id"] not in seen:
            out.append({"doc_id": r["doc_id"], "parent_doc_id": r.get("parent_doc_id"), "source_key": r["source_key"],
                        "flags": sorted(doc_flags[doc]), "scores": "{}"})
    return out


def reason_code(lex: Lexicon, name: str) -> str:
    """Reason code của một nhóm (vd content_gambling)."""
    return lex.categories.get(name, {}).get("reason", f"content_{name}")  # nhóm của lớp riêng theo nguồn không nằm trong lexicon


def apply_side(rows: list[dict], side: list[dict], lex: Lexicon) -> dict:
    """
    Áp kết quả stage content lên bản ghi (sửa tại chỗ): đoạn `kept` có trong `side` với `flags` khác rỗng thành `rejected:content` và
    nhận thêm reason code của từng nhóm. Trả thống kê {rejected, by_reason, by_source}.
    """
    flags: dict[str, list[str]] = {}
    for s in side:  # nhiều tầng có thể ghi cùng một đoạn: gộp nhóm
        if s["flags"]:
            flags.setdefault(s["doc_id"], []).extend(f for f in s["flags"] if f not in flags.get(s["doc_id"], []))
    by_reason, by_source = Counter(), Counter()
    rejected = 0
    for r in rows:
        f = flags.get(r["doc_id"])
        if not f or r["status"] != "kept":
            continue
        codes = [reason_code(lex, name) for name in f]
        r["status"] = STATUS
        r["reason_codes"] = list(r.get("reason_codes") or []) + [c for c in codes if c not in (r.get("reason_codes") or [])]
        rejected += 1
        by_reason.update(codes)
        by_source[r["source_key"]] += 1
    return {"rejected": rejected, "by_reason": dict(by_reason), "by_source": dict(by_source)}


def tier_keywords(rows: list[dict], cfg) -> tuple[list[dict], dict]:
    """Tầng 1: mã cứng theo mật độ cụm từ. Trả (dòng file phụ, thống kê)."""
    lex = lexicon_for(cfg)
    side = scan_rows(rows, lex)
    return side, {"keywords_version": lex.version, "matched_chunks": len(side)}


# Các tầng theo thứ tự. Tầng 2 (thù ghét / công kích) và tầng 3 (LLM judge) chưa có code: thêm hàm cùng dạng vào đây.
TIERS = {"keywords": tier_keywords}


def run_content(rows: list[dict], cfg) -> tuple[list[dict], dict]:
    """Chạy mọi tầng trên bản ghi của 05_dedup; trả (dòng file phụ, thống kê). Không đổi `rows`."""
    side: list[dict] = []
    stats: dict = {}
    for name, fn in TIERS.items():
        part, st = fn(rows, cfg)
        side.extend(part)
        stats[name] = st
    if any(r["source_key"] in fineweb2_junk.SOURCES for r in rows):
        part = fineweb2_junk.scan(rows, fineweb2_junk.rules(file_digest), lexicon_for(cfg))
        side.extend(part)
        stats["fineweb2_junk"] = {"flagged_chunks": len(part)}
    if any(r["source_key"] in medical_provider.SOURCES for r in rows):
        part = medical_provider.scan(rows)
        side.extend(part)
        stats["medical_provider"] = {"flagged_chunks": len(part)}
    return side, stats


def write_side(path: Path, side: list[dict]) -> int:
    """Ghi file phụ 05b_content.parquet nguyên tử; trả số dòng."""
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(pa.Table.from_pylist(side, schema=SIDE_SCHEMA), tmp, compression="zstd")
    tmp.replace(path)
    return len(side)


def read_side(path: Path) -> list[dict]:
    """Đọc file phụ 05b_content.parquet."""
    return pq.read_table(path).to_pylist()
