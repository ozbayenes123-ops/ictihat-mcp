"""Emsal (UYAP emsal karar) adaptörü: emsal.uyap.gov.tr."""

from typing import Any, Optional

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound
from ..core.http import BaseSourceClient
from ..core.markdown import html_to_markdown
from ..core.models import DecisionDocument, SearchHit, SearchResult


class EmsalSource(BaseSourceClient):
    name = "emsal"
    base_url = "https://emsal.uyap.gov.tr"
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    }

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache
        # Upstream verify=False kullanıyordu; varsayılan güvenli: True.
        options = settings.source_options.get("emsal", {})
        self.verify = bool(options.get("verify", True))

    @staticmethod
    def _build_payload(
        keyword: str,
        *,
        page: int,
        page_size: int,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "arananKelime": keyword or "",
            "Bam Hukuk Mahkemeleri": "",
            "Hukuk Mahkemeleri": "",
            "siralama": "1",
            "siralamaDirection": "desc",
            "pageSize": max(1, min(int(page_size), 10)),
            "pageNumber": max(1, int(page)),
        }
        if start_date:
            data["baslangicTarihi"] = start_date
        if end_date:
            data["bitisTarihi"] = end_date
        # Boşları at: upstream da aynı temizliği yapıyor, API boş alanlara duyarlı.
        cleaned = {k: v for k, v in data.items() if v != ""}
        return {"data": cleaned}

    @staticmethod
    def _parse_search(payload: Any, *, page: int, page_size: int) -> SearchResult:
        inner = ((payload or {}).get("data") or {})
        hits: list[SearchHit] = []
        for item in inner.get("data") or []:
            doc_id = str(item.get("id") or "")
            if not doc_id:
                continue
            hits.append(
                SearchHit(
                    source="emsal",
                    doc_id=doc_id,
                    court="Emsal/UYAP",
                    chamber=item.get("daire"),
                    case_no=item.get("esasNo"),
                    decision_no=item.get("kararNo"),
                    date=item.get("kararTarihi"),
                    subject=item.get("arananKelime") or None,
                    url=f"https://emsal.uyap.gov.tr/getDokuman?id={doc_id}",
                )
            )
        return SearchResult(
            source="emsal",
            total=int(inner.get("recordsTotal") or inner.get("recordsFiltered") or 0),
            page=page,
            page_size=page_size,
            hits=hits,
        )

    async def search(
        self,
        query: str,
        *,
        page: int = 1,
        page_size: int = 10,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> SearchResult:
        payload = self._build_payload(
            query, page=page, page_size=page_size, start_date=start_date, end_date=end_date
        )
        raw = await self.post_json("/aramadetaylist", payload)
        return self._parse_search(raw, page=page, page_size=page_size)

    async def get_document(self, doc_id: str) -> DecisionDocument:
        cached = self.cache.get(self.name, doc_id)
        if cached is not None:
            return cached
        raw = await self.get_json(f"/getDokuman?id={doc_id}")
        html_content = (raw or {}).get("data")
        if not isinstance(html_content, str) or not html_content.strip():
            raise NotFound(f"emsal: belge bulunamadı: {doc_id}")
        markdown = await html_to_markdown(html_content)
        doc = DecisionDocument(
            source=self.name,
            doc_id=doc_id,
            url=f"https://emsal.uyap.gov.tr/getDokuman?id={doc_id}",
            mime_type="text/html",
            markdown=markdown,
            total_chars=len(markdown),
        )
        self.cache.put(doc)
        return doc
