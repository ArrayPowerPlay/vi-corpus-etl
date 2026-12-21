"""
Lọc rác web cho fineweb2_vi, hplt2_vi và hplt3_vi ở stage content (chạy sau dedup, cùng file phụ 05b_content.parquet với lọc từ khoá người lớn / cờ bạc).

Bốn loại, đều tìm được bằng đọc tay mẫu (2026-12-08), cấu hình ở `configs/content/web_junk_fineweb2.json`:
- `spun` (reason `content_spun`): bài bị máy thay từ đồng nghĩa ("đơn giản và giản dị", "bạn dạng thân", "trường đoản cú", "bên trên iPhone"...), đọc không
  hiểu được. Đếm cụm "strong" / "weak" khác nhau và mật độ cụm trên 1000 từ; đạt một trong các luật `spin.rules` thì loại.
- `homoglyph` (reason `content_homoglyph`): chữ bị thay dày bằng chữ trông giống của bảng chữ khác ("ռgười", "τhể") mà lúc ingest không khôi phục
  được (vi_corpus/fineweb2/clean.py).
- `spam` (reason `content_spam`): trang spam chèn lặp "（www.tên-miền）" bằng ngoặc toàn chiều; trang cửa sinh tự động nhận theo dạng đường dẫn
  ("/nku/ff118cd0910.html", "/xml943503299.html", "/show/280Y0ad4.html") hoặc câu khuôn spam ("...结合多年的产业研究专业经验", "Link Truy Cập Không Bị Chặn").
- `gambling_url` / `adult_url` (reason `content_gambling_url`, `content_adult_url`): tên miền (hoặc đường dẫn: trang cửa sinh tự động của cờ bạc,
  "phim-sex", "porn" của khiêu dâm) là trang cờ bạc / khiêu dâm VÀ chữ có ít nhất một cụm "strong" của nhóm đó trong configs/content/keywords.json (dưới ngưỡng mật độ của bộ lọc từ khoá). Tin tức /
  pháp luật (>= 2 cụm ngữ cảnh) trên tên miền như vậy chỉ bị loại khi điểm đủ cao.
Một đơn vị = đoạn, hoặc cả văn bản (mọi đoạn còn `kept` cùng parent_doc_id); văn bản bị đánh dấu thì mọi đoạn của nó bị loại.
"""

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from vi_corpus.fineweb2.clean import obfuscated_words
from vi_corpus.hplt2.doorway import is_doorway
from vi_corpus.hplt3.spam import is_brand_host, is_injected_spam, is_keyword_stuffed, is_machine_translated, is_noise_injected, is_tag_page, is_vni_mojibake

JUNK_VERSION = "1"  # đổi luật trong code thì nâng số này
SOURCES = frozenset({"fineweb2_vi", "hplt2_vi", "hplt3_vi"})  # hplt2_vi: đo trên mẫu vòng 1, các đoạn bị gắn đều đúng là rác
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "configs" / "content" / "web_junk_fineweb2.json"
_PAREN_SPAM = re.compile(r"（\s*(?:www\.|https?://)[^）\n]{3,60}）")


class JunkRules:
    """Luật lọc rác đọc từ file JSON."""

    def __init__(self, data: dict) -> None:
        """Dựng biểu thức khớp từ dict cấu hình."""
        self.version = str(data["version"])
        spin = data["spin"]
        self.density_floor = int(spin["density_floor"])
        self.spin_rules = [(r["strong"], r["weak"], r["density"]) for r in spin["rules"]]
        self.strong = frozenset(spin["strong"])
        terms = sorted({*spin["strong"], *spin["weak"]}, key=len, reverse=True)
        self.spin_pattern = re.compile(r"(?<!\w)(?:" + "|".join(r"\s+".join(map(re.escape, t.split())) for t in terms) + r")(?!\w)")
        self.homoglyph = data["homoglyph"]
        self.paren_min = int(data["spam_paren"]["min_hits"])
        self.doorway_spam_path = re.compile(data["spam_paren"]["doorway_path"])
        self.template_spam = re.compile(data["spam_paren"]["template_text"])
        url = data["url"]
        self.gambling_host = re.compile(url["gambling_host"])
        self.doorway_path = re.compile(url["gambling_doorway_path"])
        self.adult_host = re.compile(url["adult_host"])
        self.adult_path = re.compile(url["adult_path"])
        self.url = url

    def spin_hits(self, text: str) -> Counter:
        """Số lần khớp theo cụm của bộ dò bài bị máy thay từ."""
        return Counter(" ".join(m.group(0).split()) for m in self.spin_pattern.finditer(text.lower()))

    def is_spun(self, hits: Counter, words: int) -> bool:
        """Số lần khớp `hits` trên `words` từ có đạt một luật nào không (đủ số cụm strong / weak KHÁC NHAU và mật độ)."""
        if not hits:
            return False
        strong = sum(t in self.strong for t in hits)
        weak = len(hits) - strong
        density = sum(hits.values()) * 1000 / max(words, self.density_floor)
        return any(strong >= s and weak >= w and density >= d for s, w, d in self.spin_rules)

    def is_homoglyph(self, obfuscated: int, words: int) -> bool:
        """Số từ bị giả chữ có đủ dày không."""
        return obfuscated >= self.homoglyph["min_words"] and obfuscated >= self.homoglyph["min_share"] * max(words, 1)

    def url_signals(self, url: str) -> tuple[bool, bool, bool]:
        """(tên miền cờ bạc, đường dẫn trang cửa sinh tự động, tên miền hoặc đường dẫn khiêu dâm) của một URL."""
        try:
            parts = urlsplit(url or "")
        except ValueError:
            return False, False, False
        host = parts.netloc.lower()
        adult = bool(self.adult_host.search(host) or self.adult_path.search(parts.path.lower()))
        return bool(self.gambling_host.search(host)), bool(self.doorway_path.search(parts.path)), adult


@lru_cache(maxsize=4)
def _load(path: str, digest: str) -> JunkRules:
    """Đọc và dựng JunkRules (nhớ theo đường dẫn + mã băm nội dung)."""
    return JunkRules(json.loads(Path(path).read_text(encoding="utf-8")))


def rules(digest_fn) -> JunkRules:
    """Luật mặc định; `digest_fn` là hàm băm nội dung file (content.file_digest)."""
    return _load(str(DEFAULT_CONFIG), digest_fn(DEFAULT_CONFIG))


def identity(digest_fn) -> dict:
    """Phần vân tay stage content của lớp lọc này: phiên bản code, phiên bản + mã băm file luật."""
    return {"version": JUNK_VERSION, "rules": [rules(digest_fn).version, digest_fn(DEFAULT_CONFIG)]}


def _url_of(row: dict) -> str:
    """URL của bản ghi trong cột meta (rỗng nếu không có)."""
    try:
        meta = json.loads(row.get("meta") or "{}")
    except (json.JSONDecodeError, TypeError):
        return ""
    return (meta.get("url") or "") if isinstance(meta, dict) else ""


def _register_of(row: dict) -> str:
    """Nhãn thể loại HPLT trong cột meta (rỗng nếu không có)."""
    try:
        meta = json.loads(row.get("meta") or "{}")
    except (json.JSONDecodeError, TypeError):
        return ""
    return str(meta.get("register") or "") if isinstance(meta, dict) else ""


def _path_of(url: str) -> str:
    """Đường dẫn của URL (rỗng nếu URL hỏng)."""
    try:
        return urlsplit(url or "").path
    except ValueError:
        return ""


def _url_flags(jr: JunkRules, lex, url: str, hits: dict, ctx: dict, words: int) -> set[str]:
    """Nhóm bị loại theo URL + ít nhất một cụm strong của bộ lọc từ khoá."""
    gambling_host, doorway, adult_host = jr.url_signals(url)
    out: set[str] = set()
    for name, signal in (("gambling", gambling_host or doorway), ("adult", adult_host)):
        if not signal or name not in hits:
            continue
        m = lex.measure(hits[name], words, ctx.get(name, 0))
        if m["strong"] < jr.url["min_strong_hits"]:
            continue
        news = m["context"] > jr.url["context_max"] and not (name == "gambling" and doorway)
        if not news or m["score"] >= jr.url["context_override_score"]:
            out.add(f"{name}_url")
    return out


def scan(rows: list[dict], jr: JunkRules, lex) -> list[dict]:
    """
    Chấm mọi bản ghi `kept` của SOURCES: trả các dòng file phụ (doc_id, parent_doc_id, source_key, flags, scores) cho đoạn bị loại.

    Args:
        rows: Bản ghi sau dedup.
        jr:   Luật lọc rác.
        lex:  content.Lexicon (cụm cờ bạc / người lớn) cho luật theo URL.
    """
    mine = [r for r in rows if r["status"] == "kept" and r["source_key"] in SOURCES]
    docs: dict[str, dict] = {}
    chunk_flags: dict[str, set[str]] = {}
    details: dict[str, dict] = {}
    for r in mine:
        text = r["text"] or ""
        words = r.get("word_count") or len(text.split())
        key = r.get("parent_doc_id") or r["doc_id"]
        d = docs.setdefault(key, {"words": 0, "spin": Counter(), "glyph": 0, "paren": 0, "hits": {}, "ctx": Counter(), "url": _url_of(r), "template": False,
                                  "stuffed": False, "register": _register_of(r) if r["source_key"] == "hplt3_vi" else "", "source": r["source_key"]})
        spin, glyph, paren = jr.spin_hits(text), obfuscated_words(text), len(_PAREN_SPAM.findall(text))
        hits = lex.hits(text)
        d["words"] += words
        d["spin"].update(spin)
        d["glyph"] += glyph
        d["paren"] += paren
        d["template"] = d["template"] or bool(jr.template_spam.search(text))
        for name, terms in hits.items():
            d["hits"].setdefault(name, Counter()).update(terms)
        d["ctx"].update(lex.context_hits(text, hits))
        d["stuffed"] = d["stuffed"] or (r["source_key"] == "hplt3_vi" and (is_keyword_stuffed(text) or is_injected_spam(text, d["url"]) or is_noise_injected(text) or is_vni_mojibake(text)))
        flags = set()
        if jr.is_spun(spin, words):
            flags.add("spun")
        if jr.is_homoglyph(glyph, words):
            flags.add("homoglyph")
        if flags:
            chunk_flags[r["doc_id"]] = flags
        details[r["doc_id"]] = {"spin": dict(spin.most_common(8)), "homoglyph": glyph, "paren": paren}
    doc_flags: dict[str, set[str]] = {}
    for key, d in docs.items():
        flags = _url_flags(jr, lex, d["url"], d["hits"], d["ctx"], d["words"])
        if jr.is_spun(d["spin"], d["words"]):
            flags.add("spun")
        if jr.is_homoglyph(d["glyph"], d["words"]):
            flags.add("homoglyph")
        if d["paren"] >= jr.paren_min or d["template"] or jr.doorway_spam_path.search(_path_of(d["url"])):
            flags.add("spam")
        if d["source"] in ("hplt2_vi", "hplt3_vi") and is_doorway(d["url"]):  # luật riêng của hai nguồn HPLT (vi_corpus/hplt2/doorway.py)
            flags.add("doorway")
        if d["source"] == "hplt3_vi":  # luật riêng của hplt3_vi (vi_corpus/hplt3/spam.py)
            if d["stuffed"]:
                flags.add("spam")
            if is_brand_host(d["url"]):
                flags.add("gambling_url")
            if is_tag_page(d["url"]):
                flags.add("tag_page")
            if is_machine_translated(d["register"]):
                flags.add("machine_translated")
        doc_flags[key] = flags
    out = []
    for r in mine:
        flags = chunk_flags.get(r["doc_id"], set()) | doc_flags[r.get("parent_doc_id") or r["doc_id"]]
        if flags:
            out.append({"doc_id": r["doc_id"], "parent_doc_id": r.get("parent_doc_id"), "source_key": r["source_key"],
                        "flags": sorted(flags), "scores": json.dumps({"junk": details[r["doc_id"]]}, ensure_ascii=False)})
    return out
