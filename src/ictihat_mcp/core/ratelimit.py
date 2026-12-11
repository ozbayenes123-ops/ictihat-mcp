"""Genelleştirilmiş token bucket.

Bedesten/Emsal için upstream'de ayrı ayrı yazılmış aynı sınıfın tek hâli.
IP bazlı hız sınırlarına karşı istekleri aralıklar; 429 gelirse bucket'ı
`Retry-After` süresince dondurur; bekleme üst sınırı aşılırsa sessizce
uyumak yerine yapılandırılmış RateLimited fırlatır.
"""

import asyncio
import time

from .errors import RateLimited


class TokenBucket:
    def __init__(
        self,
        source: str,
        *,
        capacity: float = 1.0,
        refill_per_s: float = 1 / 3.5,
        max_wait_s: float = 8.0,
    ):
        if capacity < 1 or refill_per_s <= 0:
            raise ValueError("capacity >= 1 ve refill_per_s > 0 olmalı")
        self.source = source
        self.capacity = float(capacity)
        self.refill_per_s = float(refill_per_s)
        self.max_wait_s = float(max_wait_s)
        self._tokens = float(capacity)
        self._last = time.monotonic()
        self._not_before = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        deadline = time.monotonic() + self.max_wait_s
        while True:
            async with self._lock:
                now = time.monotonic()
                if now < self._not_before:
                    wait_s = self._not_before - now
                else:
                    self._tokens = min(
                        self.capacity,
                        self._tokens + (now - self._last) * self.refill_per_s,
                    )
                    self._last = now
                    if self._tokens >= 1.0:
                        self._tokens -= 1.0
                        return
                    wait_s = (1.0 - self._tokens) / self.refill_per_s
            if time.monotonic() + wait_s > deadline:
                raise RateLimited(
                    f"{self.source}: yerel hız sınırı, ~{wait_s:.1f} sn beklemek gerekir",
                    retry_after_s=round(wait_s, 2),
                    source=self.source,
                )
            await asyncio.sleep(wait_s)

    def penalize(self, retry_after_s: float) -> None:
        """429 sonrası bucket'ı verilen süre boyunca dondur."""
        capped = max(1.0, min(float(retry_after_s), 60.0))
        self._not_before = max(self._not_before, time.monotonic() + capped + 0.5)
        self._tokens = 0.0
        self._last = time.monotonic()

    def penalize_from_response(self, retry_after_header: str | None) -> float:
        try:
            wait = float(retry_after_header) if retry_after_header else 30.0
        except (TypeError, ValueError):
            wait = 30.0
        self.penalize(wait)
        return wait
