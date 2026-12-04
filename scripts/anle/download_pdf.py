"""
Tải PDF gốc của bản án / án lệ từ anle.toaan.gov.vn (NS-49, hướng B).

Lý do: văn bản `markdown` của ViLA là chữ `pypdf` thô, mọi văn bản đều có từ bị tách dấu ("t ỉnh", "x ử"). Trích lại từ
PDF gốc bằng PyMuPDF cho ~0 lỗi tách dấu (mẫu 20 file). Danh sách URL lấy từ cột `pdf_url` của `raw/anle/documents-*.parquet`
(đã tải bằng `download.py`), chỉ chấp nhận URL trên host `anle.toaan.gov.vn`.

Cách tải (lịch sự, cổng của cơ quan nhà nước): một luồng, 1 yêu cầu/giây, User-Agent tự khai báo, không cookie, không đăng nhập
(cổng không có robots.txt, trả 404). Lỗi 5xx / mạng thử lại sau 2 / 10 / 60 giây; 429 lùi 60 giây; quá 8 lỗi liên tiếp thì dừng.
Máy chủ không gửi kèm chứng chỉ trung gian (GlobalSign RSA OV SSL CA 2018), nên script lấy chứng chỉ này theo trường AIA của
chứng chỉ máy chủ rồi dựng bộ CA riêng `state/anle/ca_bundle.pem` (vẫn kiểm tra chuỗi tới CA gốc hệ thống, KHÔNG tắt verify).

Đầu ra: `raw/anle/pdf/<doc_name>.pdf` (ghi nguyên tử qua `.part`), nhật ký mỗi lần thử ở `raw/anle/pdf_manifest.jsonl`
(dòng cuối của mỗi `doc_name` thắng). Chạy lại thì bỏ qua file đã đủ; `--retry-errors` thử lại file lỗi.

Ví dụ:
    uv run python scripts/anle/download_pdf.py --data-root data [--limit-docs N] [--retry-errors] [--status]
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # để import được vi_corpus

import certifi  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402
import requests  # noqa: E402

from vi_corpus.common.state import acquire_run_lock, logger, setup_logging  # noqa: E402

KEY = "anle"
HOST = "anle.toaan.gov.vn"
USER_AGENT = "vi-corpus-etl research crawler (polite, 1 req/s)"
MIN_INTERVAL = 1.0  # giây giữa hai yêu cầu
RETRY_WAITS = (2, 10, 60)
MAX_CONSECUTIVE_FAILS = 8
INTERMEDIATE_URL = "http://secure.globalsign.com/cacert/gsrsaovsslca2018.crt"  # AIA của chứng chỉ máy chủ


def build_ca_bundle(path: Path) -> Path:
    """
    Dựng bộ CA = CA gốc của certifi + chứng chỉ trung gian GlobalSign (lấy theo AIA), ghi vào `path`.

    Trả về `path`. Không tắt kiểm tra chứng chỉ: chuỗi vẫn phải ký đúng tới CA gốc có trong certifi.
    Nếu `path` đã có thì dùng lại.
    """
    if path.exists() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    der = requests.get(INTERMEDIATE_URL, timeout=30).content
    pem = subprocess.run(["openssl", "x509", "-inform", "DER"], input=der, capture_output=True, check=True).stdout
    path.write_bytes(Path(certifi.where()).read_bytes() + b"\n" + pem)
    return path


def read_manifest(path: Path) -> dict[str, dict]:
    """Đọc nhật ký, trả `{doc_name: dòng cuối}`; dòng cuối bị ghi dở thì bỏ qua."""
    last: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            last[rec["doc_name"]] = rec
    return last


def valid_pdf(data: bytes) -> bool:
    """PDF hợp lệ sơ bộ: mở đầu `%PDF-` và có `%%EOF` ở 1 KB cuối (loại file bị cắt hoặc trang lỗi HTML)."""
    return data[:5] == b"%PDF-" and b"%%EOF" in data[-1024:]


def fetch(session: requests.Session, url: str, verify: str) -> tuple[bytes | None, str]:
    """
    Tải một URL, thử lại theo `RETRY_WAITS`. Trả `(bytes, "ok")` hoặc `(None, lý do lỗi)`.

    HTTP 404/403/401 không thử lại (lỗi cố định).
    """
    reason = "error"
    for attempt in range(len(RETRY_WAITS) + 1):
        try:
            r = session.get(url, timeout=90, verify=verify)
            if r.status_code == 200:
                return (r.content, "ok") if valid_pdf(r.content) else (None, "not_pdf_or_truncated")
            reason = f"http_{r.status_code}"
            if r.status_code in (401, 403, 404):
                return None, reason
            wait = 60 if r.status_code == 429 else RETRY_WAITS[min(attempt, len(RETRY_WAITS) - 1)]
        except requests.RequestException as e:
            reason, wait = f"net_{type(e).__name__}", RETRY_WAITS[min(attempt, len(RETRY_WAITS) - 1)]
        if attempt < len(RETRY_WAITS):
            time.sleep(wait)
    return None, reason


def main() -> int:
    """
    Tải PDF của mọi văn bản trong `raw/anle/documents-*.parquet`. Trả 0 nếu mọi file đủ, 1 nếu còn lỗi, 3 nếu dừng vì lỗi liên tiếp.

    Với `--status` chỉ in số liệu từ nhật ký, không gọi mạng.
    """
    p = argparse.ArgumentParser(description="Tải PDF gốc của bản án từ anle.toaan.gov.vn (1 req/s).")
    p.add_argument("--data-root", type=Path, default=Path(os.getenv("SEA_DATA_ROOT", "data")), help="Thư mục gốc dữ liệu.")
    p.add_argument("--limit-docs", type=int, default=0, help="Chỉ xử lý N văn bản đầu (0 = tất cả).")
    p.add_argument("--retry-errors", action="store_true", help="Thử lại cả các văn bản đã ghi lỗi.")
    p.add_argument("--status", action="store_true", help="Chỉ in tiến độ từ nhật ký.")
    args = p.parse_args()

    raw = args.data_root / "raw" / KEY
    pdf_dir, manifest_path = raw / "pdf", raw / "pdf_manifest.jsonl"
    table = pq.read_table(next(raw.glob("documents-*.parquet")), columns=["doc_name", "pdf_url"]).to_pylist()
    if args.limit_docs:
        table = table[: args.limit_docs]
    done = read_manifest(manifest_path)
    if args.status:
        ok = sum(1 for r in done.values() if r["status"] == "ok")
        print(f"{ok}/{len(table)} đủ, {len(done) - ok} lỗi, {len(table) - len(done)} chưa thử")
        return 0

    setup_logging(args.data_root / "logs", KEY)
    lock = acquire_run_lock(args.data_root / "state" / KEY)  # noqa: F841 (giữ khoá đến hết lượt)
    verify = str(build_ca_bundle(args.data_root / "state" / KEY / "ca_bundle.pem"))
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    pdf_dir.mkdir(parents=True, exist_ok=True)

    n_ok = n_err = streak = 0
    with open(manifest_path, "a", encoding="utf-8") as mf:
        for i, row in enumerate(table, 1):
            name, url = row["doc_name"], row["pdf_url"]
            dest = pdf_dir / f"{name}.pdf"
            prev = done.get(name)
            if prev and prev["status"] == "ok" and dest.exists() and dest.stat().st_size == prev["size"]:
                continue
            if prev and prev["status"] != "ok" and not args.retry_errors:
                continue
            if urlparse(url).hostname != HOST:  # chỉ tải từ đúng cổng
                rec = {"doc_name": name, "url": url, "status": "bad_host"}
            else:
                time.sleep(MIN_INTERVAL)
                data, status = fetch(session, url, verify)
                if data is None:
                    rec = {"doc_name": name, "url": url, "status": status}
                else:
                    tmp = dest.with_suffix(".part")
                    tmp.write_bytes(data)
                    os.replace(tmp, dest)
                    rec = {"doc_name": name, "url": url, "status": "ok", "size": len(data),
                           "sha256": hashlib.sha256(data).hexdigest(), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            mf.flush()
            if rec["status"] == "ok":
                n_ok, streak = n_ok + 1, 0
            else:
                n_err, streak = n_err + 1, streak + 1
                logger.warning("%s: %s", name, rec["status"])
                if streak >= MAX_CONSECUTIVE_FAILS:
                    logger.error("Dừng: %d lỗi liên tiếp", streak)
                    return 3
            if i % 100 == 0:
                logger.info("%d/%d (đủ %d, lỗi %d)", i, len(table), n_ok, n_err)
    logger.info("Xong lượt: đủ %d, lỗi %d", n_ok, n_err)
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
