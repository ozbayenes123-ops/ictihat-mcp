"""Bedesten tool'ları: tek API ile Yargıtay/Danıştay/yerel/istinaf/KYB."""


from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.bedesten import BedestenSource
from .common import document_page, rerank_results, tool_error_message


def register(app: FastMCP, source: BedestenSource, chunk_size: int) -> None:
    @app.tool(tags={"bedesten", "ictihat"})
    async def search_bedesten(
        query: str,
        court_types: list[str] | None = None,
        chamber: str = "ALL",
        page: int = 1,
        page_size: int = 10,
        date_start: str | None = None,
        date_end: str | None = None,
        exact_phrase: bool = False,
        rerank_limit: int = 0,
    ) -> SearchResult:
        """Bedesten'de karar ara (Yargıtay, Danıştay, yerel hukuk, istinaf, KYB).

        query: Arama ifadesi. Çift tırnak tam ifade, +zorunlu, -hariç sözdizimi desteklenir.
        court_types: Alt küme seçilebilir; örn. ["YARGITAYKARARI"] (varsayılan).
        chamber: Daire kodu (ALL, H1-H23, C1-C23, D1-D17, HGK, CGK, DBGK...).
            Kod listesi için: bkz. sources/bedesten.py CHAMBERS.
        date_start/date_end: ISO 8601 tarih aralığı (örn. 2024-01-01).
        page_size: 1-10 arası (Bedesten API üst sınırı; üstü 10'a kırpılır).
        exact_phrase: Sorguyu tek tam-ifade olarak ara (sonuç kümesini dramatik daraltır).
        rerank_limit: İlk N kaydı belge metnine göre puanlayıp yeniden sırala (0=kapalı, en çok 20).
        """
        effective = query
        if exact_phrase:
            # Gömülü tırnak/işaretler ifadeyi bozmasın: tüm sorguyu tek tam ifade say.
            normalized = " ".join(
                query.replace('"', " ").replace("“", " ").replace("”", " ").split()
            )
            if normalized:
                effective = f'"{normalized}"'
        try:
            result = await source.search(
                effective,
                court_types=court_types,
                chamber=chamber,
                page=page,
                page_size=page_size,
                date_start=date_start,
                date_end=date_end,
            )
            if rerank_limit > 0:
                result = await rerank_results(
                    source, result, effective, limit=min(rerank_limit, 20)
                )
            return result
        except (IctihatError, ValueError) as exc:
            raise RuntimeError(tool_error_message(exc)) from exc

    @app.tool(tags={"bedesten", "belge"})
    async def get_bedesten_document(doc_id: str, page: int = 1) -> DocumentPage:
        """Bedesten kararının tam metnini sayfalı Markdown olarak getirir.

        doc_id: search_bedesten sonucundaki documentId.
        page: 1-tabanlı sayfa (varsayılan 5000 karakterlik parçalar).
        """
        return await document_page(source, doc_id, page, chunk_size)
