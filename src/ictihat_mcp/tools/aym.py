"""AYM (Kararlar Bilgi Bankası) tool'ları: norm denetimi + bireysel başvuru."""

from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.aym import KARAR_TIPI_NORM, AymSource
from .common import document_page, tool_error_message


def register(app: FastMCP, source: AymSource, chunk_size: int) -> None:
    @app.tool(tags={"aym", "ictihat"})
    async def search_aym(
        query: str,
        karar_tipi: str = KARAR_TIPI_NORM,
        page: int = 1,
        page_size: int = 10,
    ) -> SearchResult:
        """Anayasa Mahkemesi kararlarında ara.

        karar_tipi: "NormDenetimi" (varsayılan) veya "BireyselBasvuru".
        query boş bırakılırsa ilk sayfa listelenir.
        """
        try:
            return await source.search(query, karar_tipi=karar_tipi, page=page, page_size=page_size)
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
