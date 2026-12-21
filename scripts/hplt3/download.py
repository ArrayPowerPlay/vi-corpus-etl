"""
Tải raw HPLT 3.0 vie_Latn (12 file, 234,5 GB) từ data.hplt-project.org về raw/hplt3_vi/, kiểm md5 của nhà phát hành.

Tải tiếp được (HTTP Range vào file `.part`); file đã đủ cỡ và đã kiểm md5 (có file `.md5ok`) thì bỏ qua. Danh sách file lấy từ `vie_Latn.map`.

Ví dụ: uv run --no-sync python scripts/hplt3/download.py --data-root data --jobs 4 [--only 10_1,9_2] [--status]
"""

import argparse
import hashlib
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://data.hplt-project.org/three/sorted/"
LANG = "vie_Latn"
AGENT = {"User-Agent": "python-urllib"}


def _open(url: str, headers: dict | None = None):
    """Mở một URL với UA chung."""
    return urllib.request.urlopen(urllib.request.Request(url, headers={**AGENT, **(headers or {})}), timeout=120)


def file_list() -> list[str]:
    """Tên file (vd "10_1.jsonl.zst") theo vie_Latn.map."""
    with _open(f"{BASE}{LANG}.map") as r:
        return [x.rsplit("/", 1)[1] for x in r.read().decode().split()]


def remote_info(name: str) -> tuple[int, str]:
    """(cỡ byte, md5 nhà phát hành) của một file."""
    req = urllib.request.Request(f"{BASE}{LANG}/{name}", headers=AGENT, method="HEAD")
    with urllib.request.urlopen(req, timeout=120) as r:
        size = int(r.headers["content-length"])
    with _open(f"{BASE}{LANG}/.{name.removesuffix('.zst')}.md5") as r:  # file md5 đặt tên theo .jsonl, băm của file .zst
        return size, r.read().decode().split()[0]


def md5_of(path: Path) -> str:
    """md5 của file, đọc từng khối."""
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def download(name: str, out_dir: Path, retries: int = 20) -> str:
    """Tải tiếp và kiểm một file; trả một dòng báo cáo."""
    dst, ok = out_dir / name, out_dir / (name + ".md5ok")
    for attempt in range(retries):
        try:
            size, md5 = remote_info(name)
            break
        except (OSError, urllib.error.URLError) as exc:
            if attempt + 1 == retries:
                return f"{name}: không hỏi được máy chủ ({exc}), chạy lại sau"
            time.sleep(min(60, 5 * (attempt + 1)))
    if dst.exists() and ok.exists() and dst.stat().st_size == size:
        return f"{name}: đã có"
    part = out_dir / (name + ".part")
    if dst.exists():
        dst.replace(part)
    for attempt in range(retries):
        have = part.stat().st_size if part.exists() else 0
        if have >= size:
            break
        try:
            with _open(f"{BASE}{LANG}/{name}", {"Range": f"bytes={have}-"}) as r, part.open("ab") as f:
                if have and r.status != 206:
                    raise OSError(f"máy chủ không nhận Range (HTTP {r.status})")
                for block in iter(lambda: r.read(1 << 22), b""):
                    f.write(block)
        except (OSError, urllib.error.URLError) as exc:
            print(f"{name}: lỗi lần {attempt + 1}: {exc}", flush=True)
            time.sleep(min(60, 5 * (attempt + 1)))
    if not part.exists() or part.stat().st_size != size:
        return f"{name}: THIẾU ({part.stat().st_size if part.exists() else 0} / {size} byte), chạy lại để tải tiếp"
    if md5_of(part) != md5:
        part.unlink()
        return f"{name}: SAI md5, đã xoá, chạy lại để tải từ đầu"
    part.replace(dst)
    ok.write_text(md5 + "\n")
    return f"{name}: xong {size} byte"


def main(argv: list[str] | None = None) -> int:
    """Tải các file; trả 1 nếu có file chưa xong."""
    p = argparse.ArgumentParser(description="Tải HPLT 3.0 vie_Latn.")
    p.add_argument("--data-root", default="data")
    p.add_argument("--jobs", type=int, default=4)
    p.add_argument("--only", help="vd 10_1,9_2")
    p.add_argument("--status", action="store_true", help="chỉ in file đã có / còn thiếu")
    args = p.parse_args(argv)
    out_dir = Path(args.data_root) / "raw" / "hplt3_vi"
    out_dir.mkdir(parents=True, exist_ok=True)
    names = file_list()
    if args.only:
        wanted = set(args.only.split(","))
        names = [n for n in names if n.split(".")[0] in wanted]
    if args.status:
        for n in names:
            have = next((f for f in (out_dir / n, out_dir / (n + ".part")) if f.exists()), None)
            print(f"{n}: {have.stat().st_size if have else 0} / {remote_info(n)[0]} byte{' (md5 ok)' if (out_dir / (n + '.md5ok')).exists() else ''}")
        return 0
    with ThreadPoolExecutor(args.jobs) as pool:
        lines = list(pool.map(lambda n: download(n, out_dir), names))
    print("\n".join(lines))
    return 1 if any("THIẾU" in x or "SAI" in x for x in lines) else 0


if __name__ == "__main__":
    sys.exit(main())
