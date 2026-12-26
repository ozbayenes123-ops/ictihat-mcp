"""AYM (Kararlar Bilgi Bankası) tool'ları: norm denetimi + bireysel başvuru."""

from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.aym import KARAR_TIPI_NORM, AymSource
from .common import document_page, rerank_results, tool_error_message


def register(app: FastMCP, source: AymSource, chunk_size: int) -> None:
    @app.tool(tags={"aym", "ictihat"})
    async def search_aym(
        query: str,
        karar_tipi: str = KARAR_TIPI_NORM,
        page: int = 1,
        page_size: int = 10,
        rerank_limit: int = 0,
    ) -> SearchResult:
        """Anayasa Mahkemesi kararlarında ara.

        karar_tipi: "NormDenetimi" (varsayılan) veya "BireyselBasvuru".
        query boş bırakılırsa ilk sayfa listelenir.
        page_size: 1-50 arası (üstü 50'ye kırpılır).
        rerank_limit: İlk N kaydı belge metnine göre puanlayıp yeniden sırala (0=kapalı, en çok 20).
        """
        try:
            result = await source.search(query, karar_tipi=karar_tipi, page=page, page_size=page_size)
            if rerank_limit > 0:
                result = await rerank_results(
                    source, result, query, limit=min(rerank_limit, 20),
                    doc_kwargs={"karar_tipi": karar_tipi},
                )
            return result
        except (IctihatError, ValueError) as exc:
            raise RuntimeError(tool_error_message(exc)) from exc

    @app.tool(tags={"aym", "belge"})
    async def get_aym_document(
        doc_id: str,
        karar_tipi: str = KARAR_TIPI_NORM,
        page: int = 1,
    ) -> DocumentPage:
        """AYM kararının tam metnini sayfalı Markdown olarak getirir.

        doc_id: search_aym sonucundaki id (UUID).
        """
        return await document_page(source, doc_id, page, chunk_size, karar_tipi=karar_tipi)
