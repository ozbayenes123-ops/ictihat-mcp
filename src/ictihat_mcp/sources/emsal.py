"""Emsal (UYAP) adaptörü — yeni emsal-karar servisi.

Eski emsal.uyap.gov.tr/aramadetaylist endpoint'i sitenin SPA geçişiyle 405
dönmeye başladı (2026-12-12'de doğrulandı). Yeni sözleşme, SPA bundle
analiziyle çıkarıldı: servis Bedesten hostunda yaşıyor
(`https://bedesten.adalet.gov.tr/emsal-karar/*`), token zorunlu değil,
gövde `{data: {...}}` zarfında. Arama yanıtı Bedesten ile aynı şemayı
kullanır (`emsalKararList`); belge `getDocContent` ile base64 gelir.

Hız sınırı: aynı host/IP limiti paylaşıldığı için bucket Bedesten'le AYNI
durum dosyasını kullanır (bkz. __init__).
"""

from base64 import b64decode
from typing import Any, ClassVar

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound, UpstreamError
from ..core.http import BaseSourceClient
from ..core.markdown import bytes_to_markdown
from ..core.models import DecisionDocument, SearchHit, SearchResult
from ..core.query import clean_date_str, parse_query
from ..core.ratelimit import TokenBucket
from .bedesten import _iso_range

ITEM_TYPES = (
    "YARGITAYKARARI",
    "YERELHUKUK",
    "DANISTAYKARAR",
    "ISTINAFHUKUK",
    "UYUSMAZLIK",
    "ANAYASA",
    "AIHM",
    "KYB",
)


def _keyword_elements(query: str) -> list[str]:
    """Emsal `andKelimeler` listesi: çift tırnak tam ifade, +zorunlu, -hariç destekler."""
    text = query.strip()
    if not text:
        return []
    spec = parse_query(text)
    if spec.has_operators:
        return [text]
    parts: list[str] = [f'"{p}"' for p in spec.phrases if p]
    parts.extend(spec.terms)
    parts.extend(spec.required)
    parts.extend(f"-{t}" for t in spec.excluded)
    return parts or [text]


class EmsalSource(BaseSourceClient):
    name = "emsal"
    base_url = "https://bedesten.adalet.gov.tr"
    search_url_markers = ("search", "getemsalkarar")
    headers: ClassVar[dict[str, str]] = {
        "Content-Type": "application/json",
        "Origin": "https://emsal.uyap.gov.tr",
        "Referer": "https://emsal.uyap.gov.tr/",
    }

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache
        options = settings.source_options.get("emsal", {})
        self.verify = bool(options.get("verify", True))
        # Aynı host + IP limiti: Bedesten bucket durumunu paylaş.
        bed_rate = settings.rate_for("bedesten")
        self.bucket = TokenBucket(
            "bedesten",
            capacity=bed_rate.capacity,
            refill_per_s=bed_rate.refill_per_s,
            max_wait_s=bed_rate.max_wait_s,
            state_path=settings.cache_dir.parent / "ratelimit" / "bedesten.json",
        )

    @staticmethod
    def _build_payload(
        keyword: str,
        *,
        page: int,
        page_size: int,
        start_date: str | None = None,
        end_date: str | None = None,
        item_types: list[str] | None = None,
    ) -> dict[str, Any]:
        iso_start, iso_end = _iso_range(start_date, end_date)
        data: dict[str, Any] = {
            "andKelimeler": _keyword_elements(keyword),
            "birimAdiList": [],
            "esasNoSiraEnd": None,
            "esasNoSiraStart": None,
            "esasNoYil": None,
            "kararNoSiraEnd": None,
            "kararNoSiraStart": None,
            "kararNoYil": None,
            "kararTarihiEnd": iso_end,
            "kararTarihiStart": iso_start,
            "pageSize": max(1, min(int(page_size), 100)),
            "pageNumber": max(1, int(page)),
            # UI şemasıyla birebir: sortFieldKod 0 = karar tarihine göre; alan adları farklı olursa API itemTypeList'i de yok sayabiliyor (canlıda ölçüldü).
            "sortFieldKod": 0,
            "sortDirection": "DESC",
        }
        chosen = [t for t in (item_types or []) if t in ITEM_TYPES]
        if chosen:
            data["itemTypeList"] = chosen
        return {"data": data}

    @staticmethod
    def _parse_search(payload: Any, *, page: int, page_size: int) -> SearchResult:
        data = (payload or {}).get("data") or {}
        hits: list[SearchHit] = []
        for item in data.get("emsalKararList") or []:
            doc_id = str(item.get("documentId") or "")
            if not doc_id:
                continue
            item_type = item.get("itemType") or {}
            case_no = item.get("esasNo") or (
                f"{item['esasNoYil']}/{item['esasNoSira']}"
                if item.get("esasNoYil") and item.get("esasNoSira")
                else None
            )
            decision_no = item.get("kararNo") or (
                f"{item['kararNoYil']}/{item['kararNoSira']}"
                if item.get("kararNoYil") and item.get("kararNoSira")
                else None
            )
            hits.append(
                SearchHit(
                    source="emsal",
                    doc_id=doc_id,
                    court=item_type.get("description") or item_type.get("name"),
                    chamber=item.get("birimAdi"),
                    case_no=str(case_no) if case_no else None,
                    decision_no=str(decision_no) if decision_no else None,
                    date=clean_date_str(item.get("kararTarihiStr") or item.get("kararTarihi")),
                    url=f"https://emsal.uyap.gov.tr/karar/{doc_id}",
                )
            )
        return SearchResult(
            source="emsal",
            total=int(data.get("total") or 0),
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
        start_date: str | None = None,
        end_date: str | None = None,
        item_types: list[str] | None = None,
    ) -> SearchResult:
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        payload = self._build_payload(
            query,
            page=page,
            page_size=page_size,
            start_date=start_date,
            end_date=end_date,
            item_types=item_types,
        )
        raw = await self.post_json("/emsal-karar/getEmsalKarar", payload)
        return self._parse_search(raw, page=page, page_size=page_size)

    async def get_document(self, doc_id: str) -> DecisionDocument:
        cached = self.cache.get(self.name, doc_id)
        if cached is not None:
            return cached
        raw = await self.post_json(
            "/emsal-karar/getDocContent", {"data": {"documentId": doc_id}}
        )
        data = (raw or {}).get("data") or {}
        content_b64 = data.get("content")
        if not content_b64:
            raise NotFound(f"emsal: belge bulunamadı: {doc_id}")
        try:
            content = b64decode(content_b64)
        except Exception as exc:
            raise UpstreamError(f"emsal: base64 çözülemedi: {exc}", source=self.name) from exc
        mime = data.get("mimeType") or ("application/pdf" if content[:4] == b"%PDF" else "text/html")
        markdown = await bytes_to_markdown(content, mime)
        doc = DecisionDocument(
            source=self.name,
            doc_id=doc_id,
            url=f"https://emsal.uyap.gov.tr/karar/{doc_id}",
            mime_type=mime,
            markdown=markdown,
            total_chars=len(markdown),
        )
        self.cache.put(doc)
        return doc
