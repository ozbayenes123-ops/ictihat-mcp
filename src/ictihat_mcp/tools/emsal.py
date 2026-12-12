"""Emsal (UYAP) tool'ları."""

from typing import Optional

from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.emsal import EmsalSource
from .common import document_page, rerank_results, tool_error_message


def register(app: FastMCP, source: EmsalSource, chunk_size: int) -> None:
    @app.tool(tags={"emsal", "ictihat"})
    async def search_emsal(
        query: str,
        page: int = 1,
        page_size: int = 10,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        rerank_limit: int = 0,
    ) -> SearchResult:
        """Emsal/UYAP kararlarında anahtar kelimeyle ara.

        start_date/end_date: DD.MM.YYYY biçiminde karar tarihi aralığı.
        rerank_limit: İlk N kaydı belge metnine göre puanlayıp yeniden sırala (0=kapalı, en çok 20).
        """
        try:
            result = await source.search(
                query, page=page, page_size=page_size, start_date=start_date, end_date=end_date
            )
            if rerank_limit > 0:
                result = await rerank_results(source, result, query, limit=min(rerank_limit, 20))
            return result
        except IctihatError as exc:
            raise RuntimeError(tool_error_message(exc)) from exc

    @app.tool(tags={"emsal", "belge"})
    async def get_emsal_document(doc_id: str, page: int = 1) -> DocumentPage:
        """Emsal kararının tam metnini sayfalı Markdown olarak getirir.

        doc_id: search_emsal sonucundaki id.
        """
        return await document_page(source, doc_id, page, chunk_size)
