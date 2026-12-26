import asyncio
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from ictihat_mcp.config import Settings
from ictihat_mcp.server import build


@pytest.mark.parametrize(
    ("tool", "arguments", "match"),
    [
        ("search_bedesten", {"query": "kira", "date_start": "bozuk"}, "anlaşılamayan tarih biçimi"),
        ("search_bedesten", {"query": "kira", "court_types": ["BOGUS"]}, "court_types geçersiz"),
        ("search_emsal", {"query": "kira", "start_date": "bozuk"}, "anlaşılamayan tarih biçimi"),
    ],
)
def test_invalid_inputs_return_structured_error(tmp_path: Path, tool, arguments, match):
    settings = Settings(sources=("bedesten", "emsal"), cache_dir=tmp_path / "docs")
    app, _sources, _ = build(settings)

    async def run():
        await app.call_tool(tool, arguments)

    with pytest.raises(ToolError, match=match):
        asyncio.run(run())


def test_bedesten_exact_phrase_normalizes_embedded_quotes(tmp_path: Path):
    settings = Settings(sources=("bedesten",), cache_dir=tmp_path / "docs")
    app, sources, _ = build(settings)
    source = sources["bedesten"]
    seen: dict[str, str] = {}

    async def fake_post(url, payload):
        seen["phrase"] = payload["data"]["phrase"]
        return {"data": {"total": 1, "emsalKararList": []}}

    source.post_json = fake_post

    async def run():
        await app.call_tool(
            "search_bedesten", {"query": '"kira" tahliye', "exact_phrase": True}
        )

    asyncio.run(run())
    assert seen["phrase"] == '"kira tahliye"'
