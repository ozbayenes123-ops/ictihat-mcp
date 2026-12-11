"""ictihat-mcp: Türk içtihat kaynakları için modüler MCP sunucusu."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ictihat-mcp")
except PackageNotFoundError:  # kaynak ağacından çalışırken
    __version__ = "0.1.0"
