"""KİK tool'ları: uyuşmazlık / düzenleyici / mahkeme kararları (EKAP v2)."""

from typing import Optional

from fastmcp import FastMCP

from ..core.errors import IctihatError
from ..core.models import DocumentPage, SearchResult
from ..sources.kik import KikSource
from .common import document_page, rerank_results, tool_error_message


def register(app: FastMCP, source: KikSource, chunk_size: int) -> None:
    @app.tool(tags={"kik", "ictihat"})
    async def search_kik(
        query: str = "",
        decision_type: str = "uyusmazlik",
        karar_no: str = "",
        basvuran: str = "",
        idare_adi: str = "",
        baslangic_tarihi: str = "",
        bitis_tarihi: str = "",
        page: int = 1,
        page_size: int = 10,
        rerank_limit: int = 0,
    ) -> SearchResult:
        """Kamu İhale Kurulu kararlarında ara (EKAP v2).

        query: Karar metninde arama. Kriterlerden en az biri dolu olmalı;
        boş sorgu tüm listeyi dönebilir (pahalı) — daraltmak için karar_no,
        başvuran, idare adı veya tarih aralığı verin.
        decision_type: "uyusmazlik" (varsayılan), "duzenleyici", "mahkeme".
        baslangic_tarihi/bitis_tarihi: YYYY-MM-DD.
        rerank_limit: İlk N kaydı belge metnine göre puanlayıp yeniden sırala (0=kapalı, en çok 20).
        """
        try:
            result = await source.search(
                query,
                decision_type=decision_type,
                karar_no=karar_no,
                basvuran=basvuran,
                idare_adi=idare_adi,
                baslangic_tarihi=baslangic_tarihi,
                bitis_tarihi=bitis_tarihi,
                page=page,
                page_size=page_size,
            )
            if rerank_limit > 0:
                result = await rerank_results(
                    source, result, query, limit=min(rerank_limit, 20)
                )
            return result
        except (IctihatError, ValueError) as exc:
            raise RuntimeError(tool_error_message(exc)) from exc

    @app.tool(tags={"kik", "belge"})
    async def get_kik_document(doc_id: str, page: int = 1) -> DocumentPage:
        """KİK kararının tam metnini sayfalı Markdown olarak getirir.

        doc_id: search_kik sonucundaki gundemMaddesiId.
        """
        return await document_page(source, doc_id, page, chunk_size)
