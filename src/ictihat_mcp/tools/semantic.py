"""Semantik/yerel arama aracı: cache'teki belgeler üstünde hibrit lexical indeks.

Korpus yalnızca daha önce `get_*_document` ile çekilmiş belgelerden oluşur;
kapsamını genişletmek için önce ilgili belgeleri çekmek gerekir.
"""

from fastmcp import FastMCP

from ..config import Settings
from ..core.semantic import SemanticHit, build_index, search_index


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
        Korpus boşsa önce ilgili belgeleri get_*_document ile çekmek gerekir.
        """
        chunks = build_index(settings.cache_dir)
        if not chunks:
            raise RuntimeError(
                "[empty_corpus] Yerel indeks boş: önce search_* + get_*_document ile "
                "belgeler çekilmeli, indeks cache'ten kurulur."
            )
        return search_index(chunks, query, top_k=min(max(top_k, 1), 50), source=source)
