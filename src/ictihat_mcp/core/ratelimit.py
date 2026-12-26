"""Genelleştirilmiş token bucket (süreçler arası paylaşılabilir).

Bedesten/Emsal için upstream'de ayrı ayrı yazılmış aynı sınıfın tek hâli.
IP bazlı hız sınırlarına karşı istekleri aralıklar; 429 gelirse bucket'ı
`Retry-After` süresince dondurur; bekleme üst sınırı aşılırsa sessizce
uyumak yerine yapılandırılmış RateLimited fırlatır.

v2: `state_path` verilirse durum bir JSON dosyasına yazılır ve dosya kilidi
altında güncellenir — böylece aynı makinedeki birden çok MCP süreci aynı
limiti paylaşır (eskiden her süreç kendi bucket'ıyla limitin katlarını
aşıyordu). Zaman kaynağı CLOCK_MONOTONIC olduğu için süreçler arası
karşılaştırılabilir. Kilit `filelock` ile alınır: Linux/macOS'ta flock,
Windows'ta msvcrt; böylece paket üç platformda da çalışır.
"""

import asyncio
import json
import time
from pathlib import Path

from filelock import FileLock

from .errors import RateLimited

# penalize en fazla 60,5 sn ileri kilitler; bunun ötesi önceki önyüklemeden kalma bayat durumdur
_STALE_LOCK_AHEAD_S = 65.0


class TokenBucket:
    def __init__(
        self,
        source: str,
        *,
        capacity: float = 1.0,
        refill_per_s: float = 1 / 3.5,
        max_wait_s: float = 8.0,
        state_path: Path | None = None,
    ):
        if capacity < 1 or refill_per_s <= 0:
            raise ValueError("capacity >= 1 ve refill_per_s > 0 olmalı")
        self.source = source
        self.capacity = float(capacity)
        self.refill_per_s = float(refill_per_s)
        self.max_wait_s = float(max_wait_s)
        self.state_path = Path(state_path) if state_path else None
        if self.state_path:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self._tokens = float(capacity)
        self._last = time.monotonic()
        self._not_before = 0.0
        self._lock = asyncio.Lock()

    # --- paylaşılan durum yardımcıları -------------------------------------
    def _lock_path(self) -> Path:
        assert self.state_path is not None
        return self.state_path.with_name(self.state_path.name + ".lock")

    def _read_state(self) -> tuple[float, float, float]:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))  # type: ignore[union-attr]
            return float(data["tokens"]), float(data["last"]), float(data["not_before"])
        except (OSError, ValueError, KeyError, TypeError):
            return self.capacity, time.monotonic(), 0.0

    def _write_state(self, tokens: float, last: float, not_before: float) -> None:
        assert self.state_path is not None
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"tokens": tokens, "last": last, "not_before": not_before}),
            encoding="utf-8",
        )
        tmp.replace(self.state_path)

    def _refill(self, tokens: float, last: float, now: float) -> tuple[float, float]:
        # CLOCK_MONOTONIC süreçler arası karşılaştırılabilir ama yeniden başlatmada
        # sıfırlanır; now < last durumunda negatif tüketim üretmemek için taban sıfır.
        tokens = max(0.0, tokens)
        tokens = min(self.capacity, tokens + max(0.0, now - last) * self.refill_per_s)
        return tokens, now

    # --- ana akış -----------------------------------------------------------
    async def acquire(self) -> None:
        deadline = time.monotonic() + self.max_wait_s
        while True:
            wait_s = self._try_consume()
            if wait_s is None:
                return
            if time.monotonic() + wait_s > deadline:
                raise RateLimited(
                    f"{self.source}: yerel hız sınırı, ~{wait_s:.1f} sn beklemek gerekir",
                    retry_after_s=round(wait_s, 2),
                    source=self.source,
                )
            await asyncio.sleep(wait_s)

    def _try_consume(self) -> float | None:
        """Token varsa tüketip None döner; yoksa beklenmesi gereken süreyi döner."""
        if self.state_path is None:
            now = time.monotonic()
            if now < self._not_before:
                return self._not_before - now
            self._tokens, self._last = self._refill(self._tokens, self._last, now)
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return None
            return (1.0 - self._tokens) / self.refill_per_s

        with FileLock(str(self._lock_path())):
            tokens, last, not_before = self._read_state()
            now = time.monotonic()
            if last > now or not_before > now + _STALE_LOCK_AHEAD_S:
                tokens, last, not_before = self.capacity, now, 0.0
            if now < not_before:
                return not_before - now
            tokens, last = self._refill(tokens, last, now)
            if tokens >= 1.0:
                tokens -= 1.0
                self._write_state(tokens, last, not_before)
                return None
            self._write_state(tokens, last, not_before)
            return (1.0 - tokens) / self.refill_per_s

    def penalize(self, retry_after_s: float) -> None:
        """429 sonrası bucket'ı verilen süre boyunca dondur (tüm süreçlerle paylaşılır)."""
        capped = max(1.0, min(float(retry_after_s), 60.0))
        until = time.monotonic() + capped + 0.5
        if self.state_path is None:
            self._not_before = max(self._not_before, until)
            self._tokens = 0.0
            self._last = time.monotonic()
            return
        with FileLock(str(self._lock_path())):
            _tokens, last, not_before = self._read_state()
            now = time.monotonic()
            if last > now or not_before > now + _STALE_LOCK_AHEAD_S:
                not_before = 0.0
            self._write_state(0.0, now, max(not_before, until))

    def penalize_from_response(self, retry_after_header: str | None) -> float:
        try:
            wait = float(retry_after_header) if retry_after_header else 30.0
        except (TypeError, ValueError):
            wait = 30.0
        self.penalize(wait)
        return wait
