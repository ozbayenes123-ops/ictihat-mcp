import asyncio
from pathlib import Path

from ictihat_mcp.config import Settings
from ictihat_mcp.server import build


def _tool_names(app) -> list[str]:
    tools = asyncio.run(app.list_tools())
    return sorted(t.name for t in tools)


def test_manifest_only_enabled_sources_registered(tmp_path: Path):
    settings = Settings(sources=("bedesten",), cache_dir=tmp_path)
    app, sources, _ = build(settings)
    assert set(sources) == {"bedesten"}
    names = _tool_names(app)
    assert names == ["get_bedesten_document", "search_bedesten", "search_semantic"]


def test_manifest_all_sources(tmp_path: Path):
    settings = Settings(sources=("bedesten", "aym", "emsal"), cache_dir=tmp_path)
    app, _sources, _ = build(settings)
    names = _tool_names(app)
    assert len(names) == 7  # 6 kaynak aracı + search_semantic
    assert "search_aym" in names and "search_emsal" in names and "search_semantic" in names
