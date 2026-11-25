"""
Sitemap của vbpl.vn (V-01, V-11): tải 36 file, lưu nguyên bản, đọc ra danh sách ID.

URL văn bản có dạng `https://vbpl.vn/van-ban/chi-tiet/<slug>--<id>` hoặc chỉ `<id>` (không có slug).
ID có 5 dạng: số (`23658`), UUID (văn bản mới 2026), `vbpqta_<số>` (bản dịch tiếng Anh), `hhtquyetdinh_<số>`,
`vbpqdinhchinh_<số>`. Bài học khảo sát: regex chỉ nhận ID số làm mất 11% corpus, nên parser chỉ tách theo `--`.

Bản chụp lưu ở `raw/vbpl/sitemap/<YYYY-MM-DD>/<i>.xml.gz` (nguyên bản, chỉ nén gzip).
"""

from __future__ import annotations

import gzip
import logging
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from .storage import write_bytes_atomic

logger = logging.getLogger("vi_corpus")

SITEMAP_URL = "https://vbpl.vn/sitemap/{i}.xml"
NUM_SITEMAPS = 36  # 1..36 là văn bản (0 là trang tĩnh); 1..12 trung ương, 13..36 địa phương
LAST_CENTRAL = 12
SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_URL_RE = re.compile(
    r"<url>\s*<loc>(https://vbpl\.vn/van-ban/chi-tiet/([^<]+))</loc>(?:\s*<lastmod>([^<]*)</lastmod>)?"
)


def id_kind(doc_id: str) -> str:
    """Phân loại dạng ID: `numeric`, `uuid`, `<tiền tố>_*` (vd `vbpqta_*`) hoặc `other`."""
    if doc_id.isdigit():
        return "numeric"
    if _UUID.fullmatch(doc_id):
        return "uuid"
    return doc_id.split("_", 1)[0] + "_*" if "_" in doc_id else "other"


def parse_sitemap(xml: str, idx: int) -> list[dict]:
    """
    Rút (id, slug, url, lastmod, sitemap, scope) từ nội dung một file sitemap văn bản.

    Đoạn cuối URL là `<slug>--<id>` hoặc chỉ `<id>`; tách bằng `rpartition("--")` nên đúng với cả 5 dạng ID
    (slug có thể chứa `--`, ID thì không).
    """
    scope = "trung_uong" if idx <= LAST_CENTRAL else "dia_phuong"
    out = []
    for m in _URL_RE.finditer(xml):
        slug, _, doc_id = m.group(2).rpartition("--")
        out.append({"id": doc_id, "slug": slug, "url": m.group(1), "lastmod": m.group(3) or "",
                    "sitemap": idx, "scope": scope})
    return out


def snapshot_dirs(raw: Path) -> list[Path]:
    """Các thư mục bản chụp sitemap đã hoàn tất (`sitemap/<ngày>`, không kể `.tmp`), cũ nhất trước."""
    base = raw / "sitemap"
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if p.is_dir() and not p.name.endswith(".tmp"))


def latest_snapshot(raw: Path) -> Path | None:
    """Bản chụp sitemap mới nhất, hoặc None nếu chưa có."""
    dirs = snapshot_dirs(raw)
    return dirs[-1] if dirs else None


def load_entries(snapshot: Path) -> list[dict]:
    """
    Đọc cả 36 file của một bản chụp, bỏ ID trùng (giữ lần xuất hiện đầu) và ID có ký tự lạ.

    Thứ tự giữ nguyên thứ tự sitemap. Số ID trùng / không an toàn được ghi vào log.
    """
    seen: set[str] = set()
    out: list[dict] = []
    dup = bad = 0
    for i in range(1, NUM_SITEMAPS + 1):
        f = snapshot / f"{i}.xml.gz"
        if not f.exists():
            raise FileNotFoundError(f"Bản chụp sitemap thiếu {f}")
        for e in parse_sitemap(gzip.decompress(f.read_bytes()).decode("utf-8", "replace"), i):
            if not SAFE_ID.match(e["id"]):
                bad += 1
            elif e["id"] in seen:
                dup += 1
            else:
                seen.add(e["id"])
                out.append(e)
    if dup or bad:
        logger.warning("Sitemap %s: bỏ %d ID trùng, %d ID có ký tự lạ.", snapshot.name, dup, bad)
    return out


def download_snapshot(raw: Path, get: Callable[[str], tuple[int, bytes]], today: date | None = None) -> Path:
    """
    Tải 36 file sitemap vào `sitemap/<ngày>.tmp/` rồi đổi tên thành `sitemap/<ngày>/` khi đủ.

    Args:
        raw:   `raw/vbpl`.
        get:   hàm `url -> (mã HTTP, thân)`; `GatewayClient.get` được bọc lại ở `crawler`.
        today: ngày đặt tên (mặc định hôm nay).

    Raises:
        FileExistsError: nếu đã có bản chụp cùng ngày.
        RuntimeError:    nếu một file không tải được (bản chụp dở không được giữ).
    """
    day = (today or date.today()).isoformat()
    final, tmp = raw / "sitemap" / day, raw / "sitemap" / f"{day}.tmp"
    if final.exists():
        raise FileExistsError(f"Đã có bản chụp sitemap ngày {day}: {final}")
    tmp.mkdir(parents=True, exist_ok=True)
    for i in range(1, NUM_SITEMAPS + 1):
        status, body = get(SITEMAP_URL.format(i=i))
        if status != 200 or b"<urlset" not in body[:2000]:
            raise RuntimeError(f"Không tải được sitemap {i} (HTTP {status}, {len(body)} byte)")
        write_bytes_atomic(tmp / f"{i}.xml.gz", gzip.compress(body, mtime=0))
        logger.info("Sitemap %d/%d: %d byte", i, NUM_SITEMAPS, len(body))
    tmp.rename(final)
    return final
