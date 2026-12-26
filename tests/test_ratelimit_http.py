import asyncio
import json
import time

import pytest

from ictihat_mcp.config import Settings, SourceRate
from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.core.errors import RateLimited
from ictihat_mcp.core.http import BaseSourceClient
from ictihat_mcp.core.ratelimit import TokenBucket
from ictihat_mcp.sources.emsal import EmsalSource


def test_shared_bucket_across_instances(tmp_path):
    state = tmp_path / "bedesten.json"
    a = TokenBucket("bedesten", capacity=1, refill_per_s=0.05, max_wait_s=0.05, state_path=state)
    b = TokenBucket("bedesten", capacity=1, refill_per_s=0.05, max_wait_s=0.05, state_path=state)

    async def run():
        await a.acquire()
        with pytest.raises(RateLimited):
            await b.acquire()  # ikinci süreç a'nın tükettiğini görür

    asyncio.run(run())


def test_shared_penalize_across_instances(tmp_path):
    state = tmp_path / "emsal.json"
    a = TokenBucket("emsal", capacity=5, refill_per_s=100.0, max_wait_s=0.05, state_path=state)
    b = TokenBucket("emsal", capacity=5, refill_per_s=100.0, max_wait_s=0.05, state_path=state)
    a.penalize(30)

    async def run():
        with pytest.raises(RateLimited):
            await b.acquire()

    asyncio.run(run())


def test_shared_bucket_recovers_from_stale_state_after_reboot(tmp_path):
    state = tmp_path / "bedesten.json"
    stale = time.monotonic() + 10_000
    state.write_text(
        json.dumps({"tokens": 0.0, "last": stale, "not_before": stale}),
        encoding="utf-8",
    )
    bucket = TokenBucket("bedesten", capacity=1, refill_per_s=0.05, max_wait_s=0.05, state_path=state)

    async def run():
        await bucket.acquire()
        with pytest.raises(RateLimited):
            await bucket.acquire()

    asyncio.run(run())


def test_shared_bucket_ignores_negative_token_debt(tmp_path):
    state = tmp_path / "aym.json"
    state.write_text(
        json.dumps({"tokens": -3000.0, "last": time.monotonic(), "not_before": 0.0}),
        encoding="utf-8",
    )
    bucket = TokenBucket("aym", capacity=1, refill_per_s=100.0, max_wait_s=1.0, state_path=state)

    async def run():
        await bucket.acquire()

    asyncio.run(run())


def test_source_rate_defaults(tmp_path):
    settings = Settings(cache_dir=tmp_path)
    bed = settings.rate_for("bedesten")
    assert bed.capacity == 3.0
    assert bed.max_wait_s == 20.0
    aym = settings.rate_for("aym")
    assert aym.capacity == 5.0


class _FakeResponse:
    def __init__(self, status, payload=None, headers=None):
        self.status_code = status
        self._payload = payload or {}
        self.headers = headers or {}

    def json(self):
        return self._payload


class _FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def request(self, method, url, **kwargs):
        self.calls += 1
        return self.responses.pop(0)


class _Dummy(BaseSourceClient):
    name = "dummy"
    base_url = "https://example.invalid"

    def __init__(self, settings, fake):
        super().__init__(settings)
        self._fake = fake

    async def _client(self):
        return self._fake


def _dummy_settings(tmp_path):
    return Settings(
        cache_dir=tmp_path / "docs",
        rate_retry_max_s=5.0,
        search_cache_ttl_s=300.0,
        rates={"dummy": SourceRate(capacity=10, refill_per_s=1000.0, max_wait_s=5.0)},
    )


def test_429_retries_once_then_succeeds(tmp_path):
    fake = _FakeHttp([
        _FakeResponse(429, headers={"Retry-After": "0.1"}),
        _FakeResponse(200, {"ok": True}),
    ])
    client = _Dummy(_dummy_settings(tmp_path), fake)

    async def run():
        return await client.post_json("/emsal-karar/searchDocuments", {"data": {}})

    result = asyncio.run(run())
    assert result == {"ok": True}
    assert fake.calls == 2


def test_search_cache_avoids_second_request(tmp_path):
    fake = _FakeHttp([
        _FakeResponse(200, {"n": 1}),
        _FakeResponse(200, {"n": 2}),
        _FakeResponse(200, {"n": 3}),
    ])
    client = _Dummy(_dummy_settings(tmp_path), fake)

    async def run():
        first = await client.post_json("/x/searchDocuments", {"q": "kira"})
        second = await client.post_json("/x/searchDocuments", {"q": "kira"})
        third = await client.post_json("/x/searchDocuments", {"q": "tahliye"})
        return first, second, third

    first, second, third = asyncio.run(run())
    assert first == second == {"n": 1}
    assert third == {"n": 2}
    assert fake.calls == 2


def test_emsal_search_response_cached(tmp_path):
    fake = _FakeHttp([
        _FakeResponse(200, {"data": {"total": 1}}),
        _FakeResponse(200, {"data": {"total": 2}}),
    ])
    settings = _dummy_settings(tmp_path)
    src = EmsalSource(settings, DocumentCache(settings.cache_dir, enabled=False))
    src._http = fake

    async def run():
        return await src.post_json("/emsal-karar/getEmsalKarar", {"data": {"andKelimeler": ["kira"]}})

    first = asyncio.run(run())
    second = asyncio.run(run())
    assert first == second == {"data": {"total": 1}}
    assert fake.calls == 1


def test_search_cache_prunes_to_max_entries(tmp_path):
    fake = _FakeHttp([_FakeResponse(200, {"n": i}) for i in range(260)])
    client = _Dummy(_dummy_settings(tmp_path), fake)

    async def run():
        for i in range(260):
            await client.post_json("/x/search", {"q": i})

    asyncio.run(run())
    assert len(client._search_cache) <= 256
    assert fake.calls == 260
