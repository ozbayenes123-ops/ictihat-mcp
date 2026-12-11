"""Sunucu girişi: uygulama kurulumu + stdio çalıştırma.

Modüler yapı: settings -> sources (manifest) -> tools kaydı -> FastMCP.
Tek dosyalık dev tool kaydı yok; her kaynak kendi tools/ modülünden kaydolur.
"""

import logging

from fastmcp import FastMCP

from . import __version__
from .config import Settings, load_settings
from .core.cache import DocumentCache
from .sources import build_sources
from .tools import register_all

logger = logging.getLogger(__name__)


def build(settings: Settings | None = None) -> tuple[FastMCP, dict, Settings]:
    settings = settings or load_settings()
    cache = DocumentCache(settings.cache_dir, enabled=settings.cache_enabled)
    sources = build_sources(settings, cache)
    app = FastMCP(name="ictihat-mcp", version=__version__)
    registered = register_all(app, sources, settings)
    logger.info("ictihat-mcp kaynakları: %s", ", ".join(registered) or "(hiçbiri)")
    # Erişim noktası: testler ve smoke betikleri kaynaklara buradan ulaşır.
    app._ictihat_sources = sources  # type: ignore[attr-defined]
    app._ictihat_settings = settings  # type: ignore[attr-defined]
    return app, sources, settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app, _sources, _settings = build()
    app.run()


if __name__ == "__main__":
    main()
