"""HTTP requests with rate limiting and backoff."""

import threading
import time
from collections.abc import Callable

import httpx

# 529 is Anthropic's "overloaded".
RETRY_STATUS = {429, 500, 502, 503, 504, 529}


class RateLimiter:
    """Spaces request starts at least 1/per_second apart, across threads."""

    def __init__(
        self,
        per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.interval = 1 / per_second
        self._clock = clock
        self._sleep = sleep
        self._next = float("-inf")
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            start = max(now, self._next)
            self._next = start + self.interval
        if start > now:
            self._sleep(start - now)


def request(
    client: httpx.Client,
    method: str,
    url: str,
    limiter: RateLimiter | None = None,
    attempts: int = 6,
    sleep: Callable[[float], None] = time.sleep,
    **kwargs,
) -> httpx.Response:
    """Send a request, retrying transport errors, 429 and 5xx with exponential backoff."""
    for attempt in range(attempts):
        if limiter:
            limiter.wait()
        try:
            response = client.request(method, url, **kwargs)
        except httpx.TransportError:
            if attempt == attempts - 1:
                raise
            sleep(2**attempt)
            continue
        if response.status_code not in RETRY_STATUS or attempt == attempts - 1:
            return response
        retry_after = response.headers.get("retry-after", "")
        sleep(float(retry_after) if retry_after.isdigit() else 2**attempt)
    raise ValueError("attempts must be at least 1")
