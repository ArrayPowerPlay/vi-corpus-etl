"""
HTTP client cho `tulieuvankien.dangcongsan.vn` (TL-01, NS-50): GET và POST (redraw) qua token bucket + WAF guard của vbpl.

Dùng lại `GatewayClient` (token bucket, backoff 429 / 5xx, `WafGuard` 403 > 2/100) nên luật vận hành giống V-06: UA tự khai,
không cookie, không xoay IP, 8 req/s, tối đa 8 luồng. Khác `GatewayClient`: theo redirect cùng host và có `post`.
"""

from __future__ import annotations

import requests

from vi_corpus.vbpl.client import UA_DEFAULT, GatewayClient, Resp, WafBlocked  # noqa: F401 — xuất lại WafBlocked

UA_TLVK = UA_DEFAULT


class SiteClient(GatewayClient):
    """`GatewayClient` có thêm `post(url, data)`; GET theo redirect (host này chỉ chuyển trong cùng miền)."""

    def _once(self, url: str) -> tuple[int, bytes, str]:
        """Một request (GET, hoặc POST nếu luồng đang có `payload`), không thử lại: (mã, thân, lỗi). Mã 0 = lỗi mạng."""
        payload = getattr(self._local, "payload", None)
        try:
            if self._http_get is not None:
                status, body = self._http_get(url)
            elif payload is not None:
                r = self._session().post(url, data=payload, timeout=self.timeout, allow_redirects=True)
                status, body = r.status_code, r.content
            else:
                r = self._session().get(url, timeout=self.timeout, allow_redirects=True)
                status, body = r.status_code, r.content
            return status, body, ""
        except (requests.RequestException, OSError) as e:
            return 0, b"", f"{type(e).__name__}: {e}"[:200]

    def post(self, url: str, data: dict) -> Resp:
        """POST form `data` tới `url` với cùng luật điều tốc / thử lại như `get`."""
        self._local.payload = data
        try:
            return self.get(url)
        finally:
            self._local.payload = None
