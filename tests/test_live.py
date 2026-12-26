import asyncio
import os
from pathlib import Path

import pytest

from ictihat_mcp.config import Settings
from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.sources.aym import AymSource
from ictihat_mcp.sources.bedesten import BedestenSource
from ictihat_mcp.sources.emsal import EmsalSource
from ictihat_mcp.tools.common import rerank_results

pytestmark = pytest.mark.skipif(
    os.getenv("ICTIHAT_LIVE") != "1",
    reason="canlı API testleri: ICTIHAT_LIVE=1 ile çalışır",
)


def _setup(tmp_path: Path):
    settings = Settings(cache_dir=tmp_path / "docs")
    cache = DocumentCache(settings.cache_dir, enabled=True)
    return settings, cache


def test_live_bedesten_search_rerank_document(tmp_path):
    settings, cache = _setup(tmp_path)
    src = BedestenSource(settings, cache)

    async def run():
        try:
            result = await src.search("kira", page_size=5)
            assert result.total > 0
            assert result.hits
            result = await rerank_results(src, result, "kira", limit=2)
            assert any(hit.score is not None for hit in result.hits[:2])
            doc = await src.get_document(result.hits[0].doc_id)
            assert doc.total_chars > 0 and doc.markdown.strip()
        finally:
            await src.aclose()

    asyncio.run(run())


def test_live_aym_search_document(tmp_path):
    settings, cache = _setup(tmp_path)
    src = AymSource(settings, cache)

    async def run():
        try:
            result = await src.search("mülkiyet", karar_tipi="NormDenetimi", page_size=2)
            assert result.total > 0 and result.hits
            doc = await src.get_document(result.hits[0].doc_id, karar_tipi="NormDenetimi")
            assert doc.total_chars > 0 and doc.markdown.strip()
        finally:
            await src.aclose()

    asyncio.run(run())


def test_live_emsal_search_document(tmp_path):
    settings, cache = _setup(tmp_path)
    src = EmsalSource(settings, cache)

    async def run():
        try:
            result = await src.search("kira", page_size=2)
            assert result.total > 0 and result.hits
            doc = await src.get_document(result.hits[0].doc_id)
            assert doc.total_chars > 0 and doc.markdown.strip()
        finally:
            await src.aclose()

    asyncio.run(run())
