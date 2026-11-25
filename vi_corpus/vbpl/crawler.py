"""
Các bước tải của `vbpl` (V-03, V-04, V-05, V-08): JSON gateway, PDF, SSR dự phòng, đối chiếu SSR.

Mỗi bước nhận danh sách việc, chạy bằng một nhóm luồng (tối đa 6) qua chung một `GatewayClient` (một token bucket cho
tất cả luồng), ghi file raw nguyên tử rồi mới ghi dòng manifest, nên `kill -9` chỉ làm mất việc đang bay.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import logging
import threading
import time
import urllib.parse
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait

from .client import DOC_URL, PDF_URL, SSR_URL, GatewayClient, Resp, WafBlocked
from .manifest import TERMINAL, Manifest, now_iso
from .sitemap import id_kind
from .ssr import parse_ssr
from .storage import VbplPaths, write_bytes_atomic

logger = logging.getLogger("vi_corpus")

REQUIRED_FIELDS = ("docType", "docGroup", "docNum", "title", "issueDate", "lang", "documentContent", "hasContent",
                   "hasOriginalPdf", "documentContentFileName")
PDF_HTML_MAX = 120  # khung HTML ngắn hơn số này (ký tự) = văn bản không có toàn văn, cần PDF (V-05)
CONTRACT_FALLBACK_ID = "23658"


class ContractError(RuntimeError):
    """Gateway trả dữ liệu khác hợp đồng đã khảo sát (đổi tên trường / đường dẫn): dừng cả lượt."""


def check_contract(data: object) -> list[str]:
    """Danh sách trường thiếu so với `REQUIRED_FIELDS` (và `documentContent.content`); rỗng = đạt hợp đồng."""
    if not isinstance(data, dict):
        return ["data (không phải object)"]
    missing = [k for k in REQUIRED_FIELDS if k not in data]
    dc = data.get("documentContent")
    if not isinstance(dc, dict) or "content" not in dc:
        missing.append("documentContent.content")
    return missing


def verify_contract(client: GatewayClient, probe_id: str) -> None:
    """
    Kiểm hợp đồng gateway ở đầu mỗi lượt bằng một văn bản mẫu (V-08).

    Raises:
        ContractError: nếu request lỗi hoặc thiếu trường.
    """
    r = client.get(DOC_URL.format(id=urllib.parse.quote(probe_id)))
    if r.status != 200:
        raise ContractError(f"Văn bản mẫu {probe_id}: HTTP {r.status} {r.error}")
    try:
        j = json.loads(r.body)
    except ValueError as e:
        raise ContractError(f"Văn bản mẫu {probe_id}: không phải JSON ({e})") from e
    if j.get("success") is not True:
        raise ContractError(f"Văn bản mẫu {probe_id}: success={j.get('success')!r} ({j.get('messageCode')})")
    missing = check_contract(j.get("data"))
    if missing:
        raise ContractError(f"Văn bản mẫu {probe_id} thiếu trường: {', '.join(missing)}")


def summarize_doc(data: dict) -> dict:
    """Các trường tóm tắt đưa vào manifest (để đếm, lọc việc PDF, không cần mở lại file raw)."""
    html = (data.get("documentContent") or {}).get("content") or ""
    return {"lang": data.get("lang"), "doc_group": data.get("docGroup"),
            "doc_type": (data.get("docType") or {}).get("code"), "year": (data.get("issueDate") or "")[:4],
            "has_content": data.get("hasContent"), "has_pdf": data.get("hasOriginalPdf"),
            "html_chars": len(html), "pdf_name": data.get("documentContentFileName")}


def _base(kind: str, doc_id: str, source: str, r: Resp) -> dict:
    """Phần chung của một dòng manifest."""
    return {"kind": kind, "id": doc_id, "id_kind": id_kind(doc_id), "source": source, "http": r.status,
            "attempts": r.attempts, "at": now_iso()}


def _error_status(r: Resp) -> str:
    """Trạng thái cho một request không thành công (sau khi đã thử lại)."""
    if r.status == 429:
        return "rate_limited"
    if r.status == 0:
        return "net_error"
    if r.status >= 500:
        return "persistent_error"
    return f"http_{r.status}"


def crawl_doc(client: GatewayClient, paths: VbplPaths, doc_id: str) -> dict:
    """
    Tải JSON gateway của một văn bản, ghi nguyên byte vào `doc/<xx>/<id>.json.gz` rồi trả dòng manifest.

    400 `invalid.document.entity.not...` = văn bản đã gỡ (`gone`, không thử lại). Không có file nào được ghi trừ khi `ok`.
    """
    r = client.get(DOC_URL.format(id=urllib.parse.quote(doc_id)))
    rec = _base("doc", doc_id, "api", r)
    if r.status == 200:
        try:
            j = json.loads(r.body)
        except ValueError:
            return {**rec, "status": "bad_json", "bytes": len(r.body)}
        data = j.get("data") if j.get("success") is True else None
        if not isinstance(data, dict):
            return {**rec, "status": "empty_data", "message_code": j.get("messageCode"), "bytes": len(r.body)}
        gz = gzip.compress(r.body, mtime=0)
        write_bytes_atomic(paths.doc_file(doc_id), gz)
        return {**rec, "status": "ok", "sha256": hashlib.sha256(r.body).hexdigest(), "bytes": len(r.body),
                "gz_bytes": len(gz), **summarize_doc(data)}
    if r.status == 400:
        try:
            code = str(json.loads(r.body).get("messageCode", ""))
        except ValueError:
            code = ""
        if code.startswith("invalid.document.entity.not"):
            return {**rec, "status": "gone", "message_code": code}
        return {**rec, "status": "http_400", "message_code": code}
    return {**rec, "status": _error_status(r), "error": r.error}


def crawl_pdf(client: GatewayClient, paths: VbplPaths, doc_id: str, pdf_name: str) -> dict:
    """
    Tải PDF gốc của một văn bản (V-05); HTTP 400 = file thiếu (`file_missing`); thân phải bắt đầu bằng `%PDF-`.
    """
    url = PDF_URL.format(id=urllib.parse.quote(doc_id), file=urllib.parse.quote(pdf_name))
    r = client.get(url)
    rec = {**_base("pdf", doc_id, "api", r), "pdf_name": pdf_name}
    if r.status == 200:
        if r.body[:5] != b"%PDF-":
            return {**rec, "status": "not_pdf", "bytes": len(r.body)}
        write_bytes_atomic(paths.pdf_file(doc_id, pdf_name), r.body)
        return {**rec, "status": "ok", "sha256": hashlib.sha256(r.body).hexdigest(), "bytes": len(r.body)}
    if r.status == 400:
        return {**rec, "status": "file_missing"}
    return {**rec, "status": _error_status(r), "error": r.error}


def crawl_ssr(client: GatewayClient, paths: VbplPaths, doc_id: str, slug: str) -> dict:
    """
    Tải trang SSR `vbpl.vn/van-ban/chi-tiet/<slug>--<id>` (đường dự phòng, V-04), lưu HTML nguyên bản nếu có `initialDoc`.

    404 = `ssr_404` (11.879 ID kiểu cũ không có trang SSR); trang 200 nhưng không có văn bản = `no_initial_doc`.
    """
    slug_id = f"{slug}--{doc_id}" if slug else doc_id
    r = client.get(SSR_URL.format(slug_id=urllib.parse.quote(slug_id)))
    rec = _base("ssr", doc_id, "ssr", r)
    if r.status == 404:
        return {**rec, "status": "ssr_404"}
    if r.status != 200:
        return {**rec, "status": _error_status(r), "error": r.error}
    html = r.body.decode("utf-8", "replace")
    doc = parse_ssr(html)
    if doc is None:
        return {**rec, "status": "no_initial_doc", "bytes": len(r.body)}
    gz = gzip.compress(r.body, mtime=0)
    write_bytes_atomic(paths.ssr_file(doc_id), gz)
    return {**rec, "status": "ok", "sha256": hashlib.sha256(r.body).hexdigest(), "bytes": len(r.body),
            "gz_bytes": len(gz), **summarize_doc(doc)}


def check_ssr(client: GatewayClient, doc_id: str, slug: str, api_html: str) -> dict:
    """
    Đối chiếu một văn bản: toàn văn HTML của SSR so với của gateway (đã gộp khoảng trắng); không lưu HTML SSR.

    Trạng thái: match, mismatch, ssr_404, no_initial_doc hoặc lỗi request.
    """
    slug_id = f"{slug}--{doc_id}" if slug else doc_id
    r = client.get(SSR_URL.format(slug_id=urllib.parse.quote(slug_id)))
    rec = _base("ssr_check", doc_id, "ssr", r)
    if r.status == 404:
        return {**rec, "status": "ssr_404"}
    if r.status != 200:
        return {**rec, "status": _error_status(r), "error": r.error}
    doc = parse_ssr(r.body.decode("utf-8", "replace"))
    if doc is None:
        return {**rec, "status": "no_initial_doc"}
    ssr_html = (doc.get("documentContent") or {}).get("content") or ""
    same = " ".join(ssr_html.split()) == " ".join(api_html.split())
    return {**rec, "status": "match" if same else "mismatch", "api_chars": len(api_html), "ssr_chars": len(ssr_html)}


def is_pending(latest: dict, paths: VbplPaths, kind: str, doc_id: str, retry_errors: bool = False) -> bool:
    """
    Văn bản `doc_id` còn phải làm ở bước `kind` không.

    Xong khi dòng cuối có trạng thái cuối (`TERMINAL`) và, với `ok`, file raw còn đúng kích thước đã ghi.
    `retry_errors=True` làm lại cả `persistent_error` và mọi trạng thái lỗi khác (trừ `gone`, `ok`).
    """
    rec = latest.get((kind, doc_id))
    if rec is None:
        return True
    status = rec.get("status")
    if status == "ok":
        f = paths.doc_file(doc_id) if kind == "doc" else paths.ssr_file(doc_id) if kind == "ssr" else None
        if kind == "pdf":
            f = paths.pdf_file(doc_id, rec.get("pdf_name") or "")
        if f is not None:
            try:
                want = rec.get("gz_bytes") if kind != "pdf" else rec.get("bytes")
                return f.stat().st_size != want
            except OSError:
                return True
        return False
    if retry_errors:
        return status not in ("gone", "file_missing", "ssr_404", "no_initial_doc", "match", "mismatch")
    return status not in TERMINAL


def run_pool(items: Iterable, fn: Callable, workers: int, manifest: Manifest, label: str,
             stop: threading.Event | None = None, log_every: int = 1000) -> Counter:
    """
    Chạy `fn(item) -> dòng manifest` bằng `workers` luồng, ghi manifest ngay khi mỗi việc xong, và đếm theo `status`.

    Chỉ giữ tối đa `workers * 4` việc đang bay nên danh sách hàng trăm nghìn mục không tốn bộ nhớ. `WafBlocked` dừng cả
    lượt (các việc đang bay được chờ xong rồi ném lại); Ctrl+C dừng nhận việc mới và thoát sau khi các việc đang bay xong.

    Returns:
        Counter số dòng theo `status`.
    """
    stop = stop or threading.Event()
    counts: Counter = Counter()
    it: Iterator = iter(items)
    pending: set[Future] = set()
    blocked: WafBlocked | None = None
    done_n, t0 = 0, time.monotonic()

    def submit_more(ex: ThreadPoolExecutor) -> None:
        """Nạp thêm việc cho tới khi đủ `workers * 4` việc đang bay."""
        while not stop.is_set() and len(pending) < workers * 4:
            try:
                item = next(it)
            except StopIteration:
                return
            pending.add(ex.submit(fn, item))

    try:
        with ThreadPoolExecutor(workers, thread_name_prefix="vbpl") as ex:
            submit_more(ex)
            while pending:
                finished, _ = wait(pending, return_when=FIRST_COMPLETED)
                for fut in finished:
                    pending.discard(fut)
                    try:
                        rec = fut.result()
                    except WafBlocked as e:
                        blocked = e
                        stop.set()
                        continue
                    manifest.append(rec)
                    counts[rec["status"]] += 1
                    done_n += 1
                    if done_n % log_every == 0:
                        logger.info("[%s] %d xong | %.1f việc/s | %s", label, done_n,
                                    done_n / max(time.monotonic() - t0, 1e-9), dict(counts))
                submit_more(ex)
    except KeyboardInterrupt:
        stop.set()
        logger.warning("Ctrl+C: dừng nhận việc mới, đợi các việc đang bay xong.")
        raise
    if blocked is not None:
        raise blocked
    logger.info("[%s] kết thúc: %d việc | %s", label, done_n, dict(counts))
    return counts
