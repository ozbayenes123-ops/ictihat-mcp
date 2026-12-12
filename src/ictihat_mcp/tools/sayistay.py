"""Sayıştay tool'ları: Genel Kurul, Temyiz Kurulu, Daire kararları."""

from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.sayistay import SayistaySource
from .common import document_page, rerank_results, tool_error_message


def register(app: FastMCP, source: SayistaySource, chunk_size: int) -> None:
    @app.tool(tags={"sayistay", "ictihat"})
    async def search_sayistay(
        query: str = "",
        decision_type: str = "daire",
        page: int = 1,
        page_size: int = 10,
        date_start: str = "",
        date_end: str = "",
        rerank_limit: int = 0,
    ) -> SearchResult:
        """Sayıştay kararlarında ara (Genel Kurul, Temyiz Kurulu, Daire).

        decision_type: "daire" (varsayılan), "temyiz_kurulu", "genel_kurul".
        query: Karar metninde arama terimi (tipe göre ilgili metin alanında).
        date_start/date_end: DD.MM.YYYY karar tarihi aralığı.
        Not: Sayıştay WAF'ı DataTables POST'larını zaman zaman 418 ile
        bloklayabilir; hata durumunda bir süre sonra tekrar denenmeli.
        rerank_limit: İlk N kaydı belge metnine göre puanlayıp yeniden sırala (0=kapalı, en çok 20).
        """
        try:
            result = await source.search(
                query, decision_type=decision_type, page=page, page_size=page_size,
                date_start=date_start, date_end=date_end,
            )
            if rerank_limit > 0:
                result = await rerank_results(source, result, query, limit=min(rerank_limit, 20))
            return result
        except (IctihatError, ValueError) as exc:
            raise RuntimeError(tool_error_message(exc)) from exc

    @app.tool(tags={"sayistay", "belge"})
    async def get_sayistay_document(doc_id: str, page: int = 1) -> DocumentPage:
        """Sayıştay kararının tam metnini sayfalı Markdown olarak getirir.

        doc_id: search_sayistay sonucundaki "<tip>:<id>" biçimindeki kimlik.
        """
        return await document_page(source, doc_id, page, chunk_size)
