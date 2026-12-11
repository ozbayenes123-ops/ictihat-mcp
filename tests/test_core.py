import asyncio

import pytest

from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.core.errors import RateLimited
from ictihat_mcp.core.models import DecisionDocument, paginate_text
from ictihat_mcp.core.ratelimit import TokenBucket


def test_paginate_text():
    text, total = paginate_text("x" * 12000, page=2, chunk_size=5000)
    assert total == 3
    assert len(text) == 5000
    with pytest.raises(ValueError):
        paginate_text("abc", page=5, chunk_size=2)


def test_token_bucket_rate_limit():
    bucket = TokenBucket("test", capacity=1, refill_per_s=0.1, max_wait_s=0.05)

    async def run():
        await bucket.acquire()  # ilk token hazır
        with pytest.raises(RateLimited) as exc:
            await bucket.acquire()
        assert exc.value.retry_after_s is not None

    asyncio.run(run())


def test_token_bucket_penalize():
    bucket = TokenBucket("test", capacity=1, refill_per_s=100.0, max_wait_s=0.1)
    bucket.penalize(30)

    async def run():
        with pytest.raises(RateLimited):
            await bucket.acquire()

    asyncio.run(run())


def test_document_cache_roundtrip(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    doc = DecisionDocument(source="bedesten", doc_id="123", markdown="# Karar", total_chars=7)
    cache.put(doc)
    got = cache.get("bedesten", "123")
    assert got is not None
    assert got.markdown == "# Karar"
    assert cache.get("bedesten", "yok") is None


def test_document_cache_disabled(tmp_path):
    cache = DocumentCache(tmp_path, enabled=False)
    cache.put(DecisionDocument(source="s", doc_id="1", markdown="x"))
    assert cache.get("s", "1") is None
