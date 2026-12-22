"""
Lọc bỏ file ít chữ kiểu slide khỏi raw/giao_trinh (GT-19), làm theo từng ngành.

Ba bước:
1. `features`: tính đặc trưng từng file của một ngành từ checkpoint interim/giao_trinh_text/ (ký tự/trang, tỉ lệ trang
   ngắn, độ dài dòng, tỉ lệ gạch đầu dòng, tỉ lệ trang khổ ngang đọc từ PDF, tỉ lệ từ tiếng Việt) -> TSV cho người / sub-agent duyệt.
2. `sample_pages`: in vài trang mẫu của một file (theo tiền tố sha256) để xếp keep / drop / review.
3. `apply_moves`: chuyển file bị bỏ sang <root>/removed/giao_trinh/<ngành>/..., ghi state/giao_trinh/moves.csv
   (cùng định dạng với giao_trinh_bo_sung_v1) và gỡ checkpoint tương ứng để bước xuất bản ghi không còn thấy file đó:
   checkpoint mà mọi đường dẫn đều bị chuyển thì dời sang removed/giao_trinh_text/; còn đường dẫn khác thì chỉ bỏ
   đường dẫn đã chuyển khỏi danh sách `paths`. Chạy lại an toàn (file đã chuyển thì bỏ qua), có thể hoàn tác bằng moves.csv.
"""

from __future__ import annotations

import csv
import json
import logging
import re
import shutil
import statistics
from pathlib import Path

from vi_corpus.common.state import read_json, write_json_atomic

logger = logging.getLogger(__name__)

TEXT_DIR = Path("interim/giao_trinh_text")
RAW_PREFIX = "raw/giao_trinh/"
REMOVED_DIR = Path("removed")
MOVES_CSV = Path("state/giao_trinh/moves.csv")
SHORT_PAGE = 400
LANDSCAPE_PAGES = 20
BULLET = re.compile(r"^([-•*▪◦○●►➢✓]|\d+[.)]\s)")
SLIDE_FORMATS = {"pptx", "ppt"}
WORD = re.compile(r"[^\W\d_]+")
VI_CHARS = set("ăâđêôơưàảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ")


def vi_ratio(texts: list[str]) -> float:
    """Tỉ lệ từ chữ cái có ký tự riêng của tiếng Việt (dấu, ă â đ ê ô ơ ư); tiếng Việt thường > 0.3, tiếng Anh gần 0."""
    words = [w for t in texts for w in WORD.findall(t.lower())]
    return round(sum(1 for w in words if VI_CHARS & set(w)) / max(1, len(words)), 2)


def _landscape_ratio(pdf: Path) -> float | None:
    """Tỉ lệ trang khổ ngang trong LANDSCAPE_PAGES trang đầu của một PDF; None nếu không mở được."""
    try:
        import pymupdf
        with pymupdf.open(pdf) as doc:
            k = min(len(doc), LANDSCAPE_PAGES)
            return round(sum(1 for i in range(k) if doc[i].rect.width > doc[i].rect.height) / max(1, k), 2)
    except Exception:  # noqa: BLE001 — file hỏng chỉ làm mất một đặc trưng
        return None


def file_features(done: dict, data_root: Path, rel_path: str) -> dict:
    """
    Đặc trưng "giống slide" của một checkpoint.

    Args:
        done:      Checkpoint đã đọc (có sha256, format, pages, paths).
        data_root: Thư mục gốc dữ liệu (để mở PDF đo khổ trang).
        rel_path:  Đường dẫn file trong ngành đang xét (một phần tử của done["paths"]).
    """
    texts = [p.get("text") or "" for p in done.get("pages") or []]
    chars = [len(t) for t in texts]
    n, tot = len(texts), sum(chars)
    lines = [ln.strip() for t in texts for ln in t.splitlines() if ln.strip()]
    if done["format"] in SLIDE_FORMATS:
        land = 1.0
    elif done["format"] == "pdf":
        land = _landscape_ratio(data_root / rel_path)
    else:
        land = None
    return {
        "sha": done["sha256"][:12], "path": rel_path[len(RAW_PREFIX):], "fmt": done["format"], "pages": n, "chars": tot,
        "cpp": round(tot / max(1, n)), "med_cpp": int(statistics.median(chars)) if chars else 0,
        "short_frac": round(sum(1 for c in chars if c < SHORT_PAGE) / max(1, n), 2),
        "avg_line": round(statistics.mean(len(ln) for ln in lines), 1) if lines else 0,
        "bullet": round(sum(1 for ln in lines if BULLET.match(ln)) / max(1, len(lines)), 2),
        "landscape": land, "npaths": len(done["paths"]), "vi_ratio": vi_ratio(texts),
    }


def features(data_root: Path, nganh: str) -> list[dict]:
    """Đặc trưng mọi file (checkpoint không lỗi) có đường dẫn nằm trong raw/giao_trinh/<nganh>/, sắp theo đường dẫn."""
    prefix = f"{RAW_PREFIX}{nganh}/"
    out = []
    for path in sorted((data_root / TEXT_DIR).glob("*.json")):
        done = read_json(path)
        if not done or done.get("error") or done.get("skipped"):
            continue
        mine = [p for p in done["paths"] if p.startswith(prefix)]
        if mine:
            out.append(file_features(done, data_root, mine[0]))
    out.sort(key=lambda r: r["path"])
    logger.info("Ngành %s: %d file có checkpoint", nganh, len(out))
    return out


def write_tsv(rows: list[dict], out: Path) -> None:
    """Ghi danh sách dict ra TSV (cột theo khoá của dòng đầu)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _find_checkpoint(data_root: Path, sha_prefix: str) -> Path:
    """Tìm đúng một checkpoint theo tiền tố sha256; lỗi nếu không thấy hoặc thấy nhiều."""
    hits = list((data_root / TEXT_DIR).glob(f"{sha_prefix}*.json"))
    if len(hits) != 1:
        raise FileNotFoundError(f"tiền tố sha {sha_prefix}: thấy {len(hits)} checkpoint")
    return hits[0]


def sample_pages(data_root: Path, sha_prefix: str, k: int = 4, max_chars: int = 900) -> str:
    """Văn bản k+1 trang mẫu rải đều của một file (mỗi trang tối đa max_chars ký tự), để xem file có phải slide thưa chữ không."""
    done = read_json(_find_checkpoint(data_root, sha_prefix))
    pages = done.get("pages") or []
    n = len(pages)
    idx = sorted({min(n - 1, int(n * i / k)) for i in range(k)} | {n // 2}) if n else []
    parts = [f"{done['paths'][0]} | {n} trang"]
    for i in idx:
        t = pages[i].get("text") or ""
        parts.append(f"--- trang {i + 1} ({len(t)} ký tự) ---\n{t[:max_chars]}")
    return "\n".join(parts)


def read_verdicts(path: Path, drop: set[str]) -> list[dict]:
    """Đọc TSV kết quả duyệt (cột sha, verdict, reason, ...) và trả các dòng có verdict thuộc `drop`."""
    with path.open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r["verdict"] in drop]


def apply_moves(data_root: Path, nganh: str, rows: list[dict], decision: str = "GT-19", dry_run: bool = False) -> dict:
    """
    Chuyển file bị bỏ của một ngành ra khỏi raw/ và gỡ checkpoint của chúng.

    Args:
        data_root: Thư mục gốc dữ liệu.
        nganh:     Tên thư mục ngành; chỉ đường dẫn trong raw/giao_trinh/<nganh>/ bị chuyển.
        rows:      Dòng kết quả duyệt (cần sha, verdict, reason).
        decision:  Mã quyết định ghi vào cột action của moves.csv.
        dry_run:   Chỉ đếm, không chuyển gì.

    Returns:
        Số file đã chuyển / đã chuyển từ trước / không thấy, số checkpoint dời đi / sửa paths.
    """
    prefix = f"{RAW_PREFIX}{nganh}/"
    stats = {"moved": 0, "already": 0, "missing": 0, "ckpt_removed": 0, "ckpt_trimmed": 0}
    log_rows = []
    for r in rows:
        ck = _find_checkpoint(data_root, r["sha"])
        done = read_json(ck)
        mine = [p for p in done["paths"] if p.startswith(prefix)]
        for rel in mine:
            src = data_root / rel
            new_rel = (REMOVED_DIR / rel[len("raw/"):]).as_posix()
            dst = data_root / new_rel
            if not src.exists():
                stats["already" if dst.exists() else "missing"] += 1
                continue
            stats["moved"] += 1
            log_rows.append([rel[len(RAW_PREFIX):], new_rel,
                             f"bỏ ({decision}, {r['verdict']}): {r.get('reason', '').strip()}"])
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
        rest = [p for p in done["paths"] if p not in mine]
        if not mine:
            continue
        if rest:
            stats["ckpt_trimmed"] += 1
            if not dry_run:
                done["paths"] = rest
                write_json_atomic(ck, done)
        else:
            stats["ckpt_removed"] += 1
            if not dry_run:
                dst = data_root / REMOVED_DIR / "giao_trinh_text" / ck.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(ck), str(dst))
    if log_rows and not dry_run:
        moves = data_root / MOVES_CSV
        moves.parent.mkdir(parents=True, exist_ok=True)
        new = not moves.exists()
        with moves.open("a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["old_path", "new_path", "action"])
            w.writerows(log_rows)
    logger.info("Ngành %s%s: %s", nganh, " (chạy thử)" if dry_run else "", json.dumps(stats, ensure_ascii=False))
    return stats
