"""Anayasa Mahkemesi Kararlar Bilgi Bankası (KBB) adaptörü.

İki tür tek backend'i paylaşır: POST /api/core/public/search.
NormDenetimi ve BireyselBasvuru yalnızca `kararTipi` alanıyla ayrılır.
"""

import base64
from typing import Any, ClassVar
from urllib.parse import quote

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound
from ..core.http import BaseSourceClient
from ..core.markdown import html_to_markdown, strip_html
from ..core.models import DecisionDocument, SearchHit, SearchResult
from ..core.query import clean_date_str, parse_query

KARAR_TIPI_NORM = "NormDenetimi"
KARAR_TIPI_BIREYSEL = "BireyselBasvuru"
KARAR_TIPLERI = (KARAR_TIPI_NORM, KARAR_TIPI_BIREYSEL)

_HOSTS = {
    KARAR_TIPI_NORM: "https://normkararlarbilgibankasi.anayasa.gov.tr",
    KARAR_TIPI_BIREYSEL: "https://kararlarbilgibankasi.anayasa.gov.tr",
}
_SEARCH_PATH = "/api/core/public/search"


def encode_document_token(uuid: str) -> str:
    """SPA'nın kullandığı base64url('kbb:' + uuid) belirteci."""
    return base64.urlsafe_b64encode(f"kbb:{uuid}".encode()).decode().rstrip("=")


def build_document_url(karar_tipi: str, uuid: str) -> str:
    host = _HOSTS.get(karar_tipi, _HOSTS[KARAR_TIPI_BIREYSEL])
    token = encode_document_token(uuid)
    return f"{host}/kbb/pages/search/{karar_tipi}?id={quote(token)}&type={karar_tipi}"


def _first(item: dict, *keys: str) -> str | None:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return str(value)
    return None


class AymSource(BaseSourceClient):
    name = "aym"
    headers: ClassVar[dict[str, str]] = {"Content-Type": "application/json"}

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache

    def _url(self, karar_tipi: str) -> str:
        host = _HOSTS.get(karar_tipi, _HOSTS[KARAR_TIPI_BIREYSEL])
        return f"{host}{_SEARCH_PATH}"

    @staticmethod
    def _parse_search(payload: Any, karar_tipi: str, *, page: int, page_size: int) -> SearchResult:
        payload = payload or {}
        hits: list[SearchHit] = []
        for item in payload.get("data") or []:
            doc_id = _first(item, "id", "uuid", "kararId", "karar_id", "guid")
            if not doc_id:
                continue
            hits.append(
                SearchHit(
                    source="aym",
                    doc_id=doc_id,
                    court="Anayasa Mahkemesi",
                    chamber=_first(item, "heyet", "baskanlik", "davaTuru"),
                    case_no=_first(item, "esasNo", "esas_no"),
                    decision_no=_first(item, "kararNo", "karar_no"),
                    date=clean_date_str(_first(item, "kararTarihi", "tarih")),
                    subject=strip_html(_first(item, "kararKonusu", "konu", "baslik")) or None,
                    url=build_document_url(karar_tipi, doc_id),
                )
            )
        return SearchResult(
            source="aym",
            total=int(payload.get("total") or 0),
            page=page,
            page_size=page_size,
            hits=hits,
        )

    async def search(
        self,
        query: str,
        *,
        karar_tipi: str = KARAR_TIPI_NORM,
        page: int = 1,
        page_size: int = 10,
    ) -> SearchResult:
        if karar_tipi not in KARAR_TIPLERI:
            raise ValueError(f"karar_tipi {KARAR_TIPLERI} içinde olmalı: {karar_tipi!r}")
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 50))
        body: dict[str, Any] = {"kararTipi": karar_tipi, "page": page, "size": page_size}
        if query:
            # Tek tırnaklı ifade tüm sorguysa KBB'de alt dizgi araması olarak gönder.
            spec = parse_query(query)
            effective = spec.phrases[0] if len(spec.phrases) == 1 and not spec.all_positive_terms else query
            body["query"] = effective
        raw = await self.post_json(self._url(karar_tipi), body)
        return self._parse_search(raw, karar_tipi, page=page, page_size=page_size)

    async def get_document(self, doc_id: str, *, karar_tipi: str = KARAR_TIPI_NORM) -> DecisionDocument:
        if karar_tipi not in KARAR_TIPLERI:
            raise ValueError(f"karar_tipi {KARAR_TIPLERI} içinde olmalı: {karar_tipi!r}")
        cache_key = f"{karar_tipi}:{doc_id}"
        cached = self.cache.get(self.name, cache_key)
        if cached is not None:
            cached.doc_id = doc_id
            return cached
        raw = await self.post_json(
            self._url(karar_tipi),
            {"kararTipi": karar_tipi, "id": doc_id, "page": 1, "size": 1},
        )
        records = (raw or {}).get("data") or []
        if not records:
            raise NotFound(f"aym: belge bulunamadı: {doc_id}")
        icerik = records[0].get("icerik") or ""
        markdown = await html_to_markdown(icerik) if icerik else ""
        doc = DecisionDocument(
            source=self.name,
            doc_id=cache_key,
            url=build_document_url(karar_tipi, doc_id),
            mime_type="text/html",
            markdown=markdown,
            total_chars=len(markdown),
        )
        self.cache.put(doc)
        doc.doc_id = doc_id
        return doc
