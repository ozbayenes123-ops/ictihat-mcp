import asyncio
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from ictihat_mcp.config import Settings
from ictihat_mcp.server import build


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("search_bedesten", {"query": "kira", "date_start": "bozuk"}),
        ("search_emsal", {"query": "kira", "start_date": "bozuk"}),
    ],
)
def test_invalid_date_returns_structured_error(tmp_path: Path, tool, arguments):
    settings = Settings(sources=("bedesten", "emsal"), cache_dir=tmp_path / "docs")
    app, _sources, _ = build(settings)

    async def run():
        await app.call_tool(tool, arguments)

    with pytest.raises(ToolError, match="anlaşılamayan tarih biçimi"):
        asyncio.run(run())
