"""
HTTP client cho vbpl.vn và gateway (V-01, V-06): User-Agent tự khai, token bucket, backoff, chốt chặn 403.

Quy tắc (NS-23, NS-24, báo cáo mục 8): không giả UA / `Origin` / `Referer`, không giữ cookie, không xoay IP.
- Token bucket mặc định 8 req/s, tối đa 6 luồng.
- 429: ngủ 2 → 4 → 8 … tối đa 60 giây (có jitter), đồng thời giảm nửa tốc độ trong 5 phút.
- 5xx hoặc lỗi mạng: thử lại sau 2 / 10 / 60 giây rồi trả kết quả lỗi cho người gọi (ghi `persistent_error`).
- 403 (WAF) không thử lại; quá 2 trong 100 request liền nhau (hoặc 10 liên tiếp) thì ném `WafBlocked` để dừng cả lượt.
Đồng hồ, hàm ngủ và nguồn ngẫu nhiên đều tiêm được để test không cần mạng và không chờ thật.
"""

from __future__ import annotations

import random
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import requests
from requests.cookies import cookielib

UA_DEFAULT = "vi-corpus-etl-research-crawler/0.1"
GATEWAY = "https://vbpl-bientap-gateway.moj.gov.vn/api"
DOC_URL = GATEWAY + "/qtdc/public/doc/{id}"
PDF_URL = GATEWAY + "/qtdc/public/doc/minio/buckets/vbpl/{id}/{file}/download"
SSR_URL = "https://vbpl.vn/van-ban/chi-tiet/{slug_id}"

RETRY_5XX = (2.0, 10.0, 60.0)  # giây ngủ trước mỗi lần thử lại 5xx / lỗi mạng
MAX_429 = 8  # số lần ngủ lại tối đa khi 429 liên tục
BACKOFF_429_MAX = 60.0
SLOW_SECS = 300.0  # giảm nửa tốc độ trong 5 phút sau mỗi 429


class WafBlocked(RuntimeError):
    """WAF trả 403 quá ngưỡng: dừng cả lượt, không tìm cách né."""


@dataclass
class Resp:
    """Kết quả một request sau khi đã thử lại: mã HTTP (0 = lỗi mạng), thân, lỗi, số lần thử."""

    status: int
    body: bytes = b""
    error: str = ""
    attempts: int = 1


class TokenBucket:
    """
    Điều tốc theo khe thời gian: mỗi `acquire()` nhận một khe cách khe trước `1/rate` giây, an toàn giữa các luồng.

    `slow_down()` giảm nửa tốc độ cho tới `now + SLOW_SECS`.
    """

    def __init__(self, rate: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        """Tạo bucket `rate` request/giây."""
        if rate <= 0:
            raise ValueError("rate phải > 0")
        self.rate = rate
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._next = 0.0
        self._slow_until = 0.0

    def slow_down(self, secs: float = SLOW_SECS) -> None:
        """Giảm nửa tốc độ trong `secs` giây tính từ bây giờ."""
        with self._lock:
            self._slow_until = max(self._slow_until, self._clock() + secs)

    def current_rate(self) -> float:
        """Tốc độ đang áp dụng (req/s)."""
        return self.rate * (0.5 if self._clock() < self._slow_until else 1.0)

    def acquire(self) -> None:
        """Chờ tới khe của mình."""
        with self._lock:
            now = self._clock()
            rate = self.rate * (0.5 if now < self._slow_until else 1.0)
            start = max(now, self._next)
            self._next = start + 1.0 / rate
            wait = start - now
        if wait > 0:
            self._sleep(wait)


class WafGuard:
    """Đếm 403 trong cửa sổ trượt; vượt ngưỡng thì ném `WafBlocked` ở mọi lần ghi nhận sau đó."""

    def __init__(self, window: int = 100, max_hits: int = 2, max_consecutive: int = 10):
        """Cửa sổ `window` request; quá `max_hits` lần 403 trong cửa sổ đầy, hoặc `max_consecutive` lần liên tiếp, thì dừng."""
        self.window, self.max_hits, self.max_consecutive = window, max_hits, max_consecutive
        self._recent: deque[bool] = deque(maxlen=window)
        self._consecutive = 0
        self._lock = threading.Lock()
        self.tripped = ""

    def record(self, status: int) -> None:
        """Ghi nhận mã HTTP của một request; ném `WafBlocked` nếu đã quá ngưỡng."""
        with self._lock:
            hit = status == 403
            self._recent.append(hit)
            self._consecutive = self._consecutive + 1 if hit else 0
            hits = sum(self._recent)
            if not self.tripped:
                if self._consecutive >= self.max_consecutive:
                    self.tripped = f"{self._consecutive} lần 403 liên tiếp"
                elif len(self._recent) == self.window and hits > self.max_hits:
                    self.tripped = f"{hits}/{self.window} request gần nhất bị 403"
            if self.tripped:
                raise WafBlocked(f"WAF chặn: {self.tripped}. Dừng cả lượt, không né.")


class _NoCookies(cookielib.CookiePolicy):
    """Chính sách cookie từ chối mọi cookie (gateway có gửi `Set-Cookie` nhưng không cần)."""

    netscape = True
    rfc2965 = hide_cookie2 = False

    def set_ok(self, cookie, request):  # noqa: D102
        """Không nhận cookie."""
        return False

    def return_ok(self, cookie, request):  # noqa: D102
        """Không gửi cookie."""
        return False

    def domain_return_ok(self, domain, request):  # noqa: D102
        """Không gửi cookie cho miền nào."""
        return False

    def path_return_ok(self, path, request):  # noqa: D102
        """Không gửi cookie cho đường dẫn nào."""
        return False


class GatewayClient:
    """GET có điều tốc + thử lại, mỗi luồng một `requests.Session` (không cookie, UA tự khai)."""

    def __init__(self, rps: float = 8.0, user_agent: str = UA_DEFAULT, timeout: tuple[float, float] = (10.0, 60.0),
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 rng: random.Random | None = None,
                 http_get: Callable[[str], tuple[int, bytes]] | None = None, guard: WafGuard | None = None):
        """
        Args:
            rps:        số request mỗi giây tối đa.
            user_agent: UA tự khai (không giả trình duyệt).
            http_get:   thay cho request thật (test): `url -> (mã, thân)`; ném ngoại lệ để mô phỏng lỗi mạng.
        """
        self.user_agent, self.timeout = user_agent, timeout
        self.bucket = TokenBucket(rps, clock, sleep)
        self.guard = guard or WafGuard()
        self._sleep, self._rng = sleep, rng or random.Random()
        self._http_get = http_get
        self._local = threading.local()
        self.n_requests = 0
        self.n_429 = 0

    def _session(self) -> requests.Session:
        """Session của luồng hiện tại, tạo khi cần."""
        s = getattr(self._local, "s", None)
        if s is None:
            s = requests.Session()
            s.headers["User-Agent"] = self.user_agent
            s.cookies.set_policy(_NoCookies())
            self._local.s = s
        return s

    def _once(self, url: str) -> tuple[int, bytes, str]:
        """Một request, không thử lại: (mã, thân, lỗi). Mã 0 = lỗi mạng."""
        try:
            if self._http_get is not None:
                status, body = self._http_get(url)
            else:
                r = self._session().get(url, timeout=self.timeout, allow_redirects=False)
                status, body = r.status_code, r.content
            return status, body, ""
        except Exception as e:  # noqa: BLE001 — mọi lỗi mạng đều xử lý như 5xx
            return 0, b"", f"{type(e).__name__}: {e}"[:200]

    def get(self, url: str) -> Resp:
        """
        GET `url` qua bucket, thử lại theo quy tắc ở docstring module.

        Returns:
            Resp cuối cùng (có thể là lỗi sau khi hết lần thử).

        Raises:
            WafBlocked: khi 403 vượt ngưỡng.
        """
        attempts = n429 = n5xx = 0
        while True:
            self.bucket.acquire()
            attempts += 1
            self.n_requests += 1
            status, body, err = self._once(url)
            self.guard.record(status)
            if status == 429:
                self.n_429 += 1
                self.bucket.slow_down()
                if n429 >= MAX_429:
                    return Resp(429, body, "429 liên tục", attempts)
                delay = min(BACKOFF_429_MAX, 2.0 * 2**n429)
                self._sleep(delay * (1 + 0.25 * self._rng.random()))
                n429 += 1
            elif status == 0 or status >= 500:
                if n5xx >= len(RETRY_5XX):
                    return Resp(status, body, err or f"HTTP {status}", attempts)
                self._sleep(RETRY_5XX[n5xx] * (1 + 0.2 * self._rng.random()))
                n5xx += 1
            else:
                return Resp(status, body, "", attempts)
