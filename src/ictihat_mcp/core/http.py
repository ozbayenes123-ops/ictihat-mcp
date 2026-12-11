"""Kaynak istemcilerinin ortak HTTP tabanı.

Her kaynak ayrı httpx.AsyncClient + ayrı bucket + ayrı retry yazmak zorunda
kalmaz. İstemci ilk istekte kurulur (soğuk başlangıç ucuz), 429'da bucket
cezalandırılıp yapılandırılmış RateLimited döner, geçici hatalarda sınırlı
geri çekilmeli yeniden deneme yapılır.
"""

import asyncio
import logging
from typing import Any

import httpx

from ..config import Settings, SourceRate
from .errors import RateLimited, UpstreamError
from .ratelimit import TokenBucket

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/137.0.0.0 Safari/537.36"
    ),
}


class BaseSourceClient:
    """Tüm kaynak istemcilerinin tabanı."""

    name = "base"
    base_url = ""
    headers: dict[str, str] = {}
    verify: bool = True
    max_retries: int = 2

    def __init__(self, settings: Settings):
        self.settings = settings
        rate: SourceRate = settings.rate_for(self.name)
        self.bucket = TokenBucket(
            self.name,
            capacity=rate.capacity,
            refill_per_s=rate.refill_per_s,
            max_wait_s=rate.max_wait_s,
        )
        self._http: httpx.AsyncClient | None = None
        self._http_lock = asyncio.Lock()

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            async with self._http_lock:
                if self._http is None:
                    merged = {**DEFAULT_HEADERS, **self.headers}
                    kwargs: dict[str, Any] = {
                        "headers": merged,
                        "timeout": self.settings.request_timeout_s,
                        "verify": self.verify,
                        "follow_redirects": True,
                    }
                    if self.base_url:
                        kwargs["base_url"] = self.base_url
                    self._http = httpx.AsyncClient(**kwargs)
        return self._http

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        client = await self._client()
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                await self.bucket.acquire()
                response = await client.request(method, url, **kwargs)
            except RateLimited:
                raise
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
                    continue
                raise UpstreamError(f"{self.name}: bağlantı hatası: {exc}", source=self.name) from exc

            if response.status_code == 429:
                wait = self.bucket.penalize_from_response(response.headers.get("Retry-After"))
                raise RateLimited(
                    f"{self.name}: kaynak 429 döndü, ~{wait:.0f} sn sonra tekrar denenmeli",
                    retry_after_s=wait,
                    source=self.name,
                )
            if response.status_code >= 500 and attempt < self.max_retries:
                await asyncio.sleep(0.5 * (attempt + 1))
                continue
            if response.status_code >= 400:
                raise UpstreamError(
                    f"{self.name}: HTTP {response.status_code} ({url})",
                    status=response.status_code,
                    source=self.name,
                )
            return response
        raise UpstreamError(f"{self.name}: istek başarısız: {last_exc}", source=self.name)

    async def post_json(self, url: str, payload: Any) -> Any:
        response = await self._request("POST", url, json=payload)
        try:
            return response.json()
        except ValueError as exc:
            raise UpstreamError(f"{self.name}: geçersiz JSON yanıtı", source=self.name) from exc

    async def get_json(self, url: str) -> Any:
        response = await self._request("GET", url)
        try:
            return response.json()
        except ValueError as exc:
            raise UpstreamError(f"{self.name}: geçersiz JSON yanıtı", source=self.name) from exc

    async def get_bytes(self, url: str) -> bytes:
        response = await self._request("GET", url)
        return response.content

    async def aclose(self) -> None:
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
            self._http = None
