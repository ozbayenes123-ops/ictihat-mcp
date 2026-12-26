"""Semantik/yerel arama aracı: cache'teki belgeler üstünde hibrit lexical indeks.

Korpus yalnızca daha önce `get_*_document` ile çekilmiş belgelerden oluşur;
kapsamını genişletmek için önce ilgili belgeleri çekmek gerekir.
"""

import logging

from fastmcp import FastMCP

from ..config import Settings
from ..core.semantic import SemanticHit, get_index, search_index, search_index_embedded

logger = logging.getLogger(__name__)


def register(app: FastMCP, settings: Settings) -> None:
    @app.tool(tags={"semantik", "yerel"})
    async def search_semantic(
        query: str,
        top_k: int = 10,
        source: str | None = None,
    ) -> list[SemanticHit]:
        """Önceki aramalarda çekilmiş belgeler içinde anlam-temelli arama yapar.

        Doğal dilde soru yaz (örn. "evli kadının yalnızca bekârlık soyadını
        kullanması"): indeks, kelime yoğunluğu + tam-ifade bonusuyla sıralar.
        source ile kaynak filtrelenebilir (bedesten/aym/emsal).
        AYM hit'lerinde `karar_tipi` alanı doldurulur; get_aym_document'a aynen verilebilir.
        Korpus boşsa önce ilgili belgeleri get_*_document ile çekmek gerekir.
        """
        chunks = get_index(settings.cache_dir)
        if not chunks:
            raise RuntimeError(
                "[empty_corpus] Yerel indeks boş: önce search_* + get_*_document ile "
                "belgeler çekilmeli, indeks cache'ten kurulur."
            )
        capped = min(max(top_k, 1), 50)
        if settings.embedding_backend == "fastembed":
            try:
                from ..core.embedding import FastEmbedder, VectorStore

                embedder = FastEmbedder(settings.embedding_model)
                store = VectorStore(
                    settings.cache_dir.parent / "semantic", settings.embedding_model
                )
                import asyncio

                return await asyncio.to_thread(
                    search_index_embedded, chunks, query, embedder, store,
                    top_k=capped, source=source,
                )
            except Exception as exc:  # noqa: BLE001 - embedding yoksa lexical yedek
                logger.warning("embedding kullanılamadı, lexical yedeğe düşülüyor: %s", exc)
        return search_index(chunks, query, top_k=capped, source=source)
