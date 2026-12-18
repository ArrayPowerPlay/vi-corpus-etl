"""
Học và áp "khuôn đầu / cuối bài" theo từng báo cho `ccnews_vi` (CCN-01).

Cột `plain_text` của CC-NEWS là thân bài đã bị dẹt thành một dòng (chỉ ~8% bài còn dấu xuống dòng), nên luật theo dòng của bkai_news không dùng được.
Rác của trang tin lẫn vào bài (nút chia sẻ "Facebook Google+ Twitter Email", biểu mẫu bình luận, dòng hotline / quảng cáo, lời từ chối trách nhiệm,
khối "Tin mới VN-Index ...") lại giống hệt nhau trong mọi bài của cùng một báo và cùng một thời kỳ. Cách làm: với mỗi báo, tìm các CHUỖI TỪ CHUNG
ở đầu bài (và ở cuối bài) lặp lại ở nhiều bài, rồi bỏ chúng khi tạo bản ghi. Danh sách khuôn học bằng `scripts/ccnews/learn_templates.py`, nằm ở
`configs/ccnews/templates.json` và được đọc tay trước khi dùng.

Thuật toán học (theo dãy từ, cây tiền tố): từ đầu tiên nào có >= `min_count` bài thì đi tiếp theo từ kế tiếp chiếm >= `RATIO` số bài còn lại ở nút
đó (và >= `min_count`); dừng khi rẽ nhánh. Đường đi dài >= `MIN_LEN` từ là một khuôn. Bỏ khuôn khỏi các bài khớp rồi học lại (nhiều lượt) để bắt
khuôn xếp chồng. Phần cuối bài học y hệt trên dãy từ đảo ngược. Chỉ bỏ khi khớp từng từ, nên câu của thân bài chỉ nhắc tới cụm đó không bị đụng.
"""

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

TEMPLATES_VERSION = "1"  # đổi cách học / áp (không phải nội dung file khuôn) thì nâng số này
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TEMPLATES = REPO_ROOT / "configs" / "ccnews" / "templates.json"
EDGE_WORDS = 80  # chỉ nhìn ngần này từ ở mỗi đầu bài
MIN_LEN = 4  # khuôn ngắn hơn ngần này từ thì bỏ (ngắn quá dễ trùng câu mở đầu thật)
RATIO = 0.8  # từ kế tiếp phải chiếm ít nhất tỷ lệ này số bài còn lại ở nút
MAX_PASSES = 6
APPLY_ROUNDS = 6  # lúc áp: lặp tối đa ngần này vòng để bóc khuôn xếp chồng


def learn_edge_templates(seqs: list[tuple[str, ...]], min_count: int) -> list[dict]:
    """
    Học các khuôn đầu bài từ dãy từ đầu bài của một báo.

    Args:
        seqs:      Mỗi phần tử là `EDGE_WORDS` từ đầu bài (bài ngắn hơn thì ít hơn). Muốn học khuôn cuối bài, đưa vào dãy từ đã đảo ngược.
        min_count: Số bài tối thiểu mà một khuôn phải khớp.

    Returns:
        Danh sách {"words": [...], "count": n} theo thứ tự tìm thấy (lượt đầu trước), `count` là số bài khớp ở lượt tìm ra nó.
    """
    cur = [list(s) for s in seqs]
    found: list[dict] = []
    for _ in range(MAX_PASSES):
        roots = Counter(s[0] for s in cur if s)
        paths: list[list[str]] = []
        counts: list[int] = []
        for w, c in roots.most_common():
            if c < min_count:
                break
            path, idxs = [w], [i for i, s in enumerate(cur) if s and s[0] == w]
            while len(path) < EDGE_WORDS:
                nxt = Counter(cur[i][len(path)] for i in idxs if len(cur[i]) > len(path))
                if not nxt:
                    break
                top, tc = nxt.most_common(1)[0]
                if tc < min_count or tc < RATIO * len(idxs):
                    break
                path.append(top)
                idxs = [i for i in idxs if len(cur[i]) > len(path) - 1 and cur[i][len(path) - 1] == top]
            if len(path) >= MIN_LEN:
                paths.append(path)
                counts.append(len(idxs))
        if not paths:
            break
        for path, c in zip(paths, counts):
            found.append({"words": path, "count": c})
        for s in cur:
            for path in paths:
                if s[: len(path)] == path:
                    del s[: len(path)]
                    break
    return found


def _regex(words: list[str], tail: bool) -> re.Pattern:
    """Mẫu regex khớp đúng dãy từ ở đầu (hoặc cuối nếu tail) chuỗi, từ cách nhau bởi khoảng trắng bất kỳ."""
    body = r"\s+".join(re.escape(w) for w in words)
    return re.compile(rf"\s*(?<!\S){body}\s*\Z" if tail else rf"\A\s*{body}(?:\s+|\Z)")


@lru_cache(maxsize=4)
def load_templates(path: str | None = None) -> dict:
    """
    Đọc file khuôn và biên dịch: {báo: {"head": [regex...], "tail": [regex...]}}, khuôn dài trước.

    Args:
        path: Đường dẫn file JSON; None = `configs/ccnews/templates.json`. Không có file thì trả về dict rỗng (không bỏ gì).
    """
    p = Path(path) if path else DEFAULT_TEMPLATES
    if not p.exists():
        return {}
    data = json.loads(p.read_text(encoding="utf-8"))
    out = {}
    for pub, d in data.get("publishers", {}).items():
        head = sorted(d.get("head", []), key=lambda t: -len(t["words"]))
        tail = sorted(d.get("tail", []), key=lambda t: -len(t["words"]))
        out[pub] = {"head": [_regex(t["words"], False) for t in head], "tail": [_regex([*reversed(t["words"])], True) for t in tail]}
    return out


def templates_digest(path: str | None = None) -> str:
    """Băm nội dung file khuôn (cho vân tay stage ingest); rỗng nếu không có file."""
    import hashlib
    p = Path(path) if path else DEFAULT_TEMPLATES
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else ""


def strip_templates(text: str, publisher: str | None, path: str | None = None) -> str:
    """
    Bỏ khuôn đầu và cuối bài của báo `publisher`; báo không có khuôn hoặc không khớp thì trả về đúng chuỗi cũ.

    Args:
        text:      Thân bài gốc.
        publisher: Cột `publisher` (tên miền).
    """
    t = load_templates(path).get(publisher or "")
    if not t or not text:
        return text
    for _ in range(APPLY_ROUNDS):
        changed = False
        for rx in t["head"]:
            m = rx.match(text)
            if m:
                text, changed = text[m.end():], True
                break
        for rx in t["tail"]:
            m = rx.search(text)
            if m:
                text, changed = text[: m.start()], True
                break
        if not changed:
            break
    return text.strip()
