"""Bedesten (bedesten.adalet.gov.tr) adaptörü.

Tek API; Yargıtay, Danıştay, yerel hukuk, istinaf hukuk ve KYB
kararlarını kapsar. Yük desenleri upstream yargi-mcp'den (MIT) doğrulanmış
biçimiyle alındı; HTTP/rate-limit/cache davranışı çekirdekten gelir.
"""

import base64
from datetime import date, datetime
from typing import Any, ClassVar

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound, UpstreamError
from ..core.http import BaseSourceClient
from ..core.markdown import bytes_to_markdown
from ..core.models import DecisionDocument, SearchHit, SearchResult
from ..core.query import build_bedesten_phrase, clean_date_str, parse_query

COURT_TYPES = ("YARGITAYKARARI", "DANISTAYKARAR", "YERELHUKUK", "ISTINAFHUKUK", "KYB")

_COUNCILS = {
    "HGK": "Hukuk Genel Kurulu",
    "CGK": "Ceza Genel Kurulu",
    "BGK": "Büyük Genel Kurulu",
    "HBK": "Hukuk Daireleri Başkanlar Kurulu",
    "CBK": "Ceza Daireleri Başkanlar Kurulu",
    "DBGK": "Büyük Gen.Kur.",
    "IDDK": "İdare Dava Daireleri Kurulu",
    "VDDK": "Vergi Dava Daireleri Kurulu",
    "IBK": "İçtihatları Birleştirme Kurulu",
    "IIK": "İdari İşler Kurulu",
    "DBK": "Başkanlar Kurulu",
    "AYIM": "Askeri Yüksek İdare Mahkemesi",
    "AYIMDK": "Askeri Yüksek İdare Mahkemesi Daireler Kurulu",
    "AYIMB": "Askeri Yüksek İdare Mahkemesi Başsavcılığı",
    "AYIM1": "Askeri Yüksek İdare Mahkemesi 1. Daire",
    "AYIM2": "Askeri Yüksek İdare Mahkemesi 2. Daire",
    "AYIM3": "Askeri Yüksek İdare Mahkemesi 3. Daire",
}

CHAMBERS: dict[str, str] = {
    **{f"H{i}": f"{i}. Hukuk Dairesi" for i in range(1, 24)},
    **{f"C{i}": f"{i}. Ceza Dairesi" for i in range(1, 24)},
    **{f"D{i}": f"{i}. Daire" for i in range(1, 18)},
    **_COUNCILS,
}


def _parse_date(value: str) -> date:
    """2025-01-01 / 01.01.2025 / ISO datetime biçimlerinin hepsini kabul eder."""
    text = value.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"anlaşılamayan tarih biçimi: {value!r} (örn. 2025-01-01 veya 01.01.2025)")


def _iso_range(start: str | None, end: str | None) -> tuple[str | None, str | None]:
    """Bedesten tarih aralığını kurar.

    Canlıda ölçüldü (2026-12-12): düz `YYYY-MM-DD` sonucu boşaltıyor; tek uç
    (`kararTarihiStart` tek başına) API tarafından yok sayılıyor — aralık
    ancak iki uç da varsa uygulanıyor. Bu yüzden eksik ucu otomatik doldururuz.
    """
    if not start and not end:
        return None, None
    s = _parse_date(start) if start else date(1900, 1, 1)
    e = _parse_date(end) if end else date(2099, 12, 31)
    return f"{s.isoformat()}T00:00:00", f"{e.isoformat()}T23:59:59"


class BedestenSource(BaseSourceClient):
    name = "bedesten"
    base_url = "https://bedesten.adalet.gov.tr"
    headers: ClassVar[dict[str, str]] = {
        "Content-Type": "application/json; charset=utf-8",
        "AdaletApplicationName": "UyapMevzuat",
        "Origin": "https://mevzuat.adalet.gov.tr",
        "Referer": "https://mevzuat.adalet.gov.tr/",
    }

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache

    @staticmethod
    def _build_payload(
        phrase: str,
        *,
        court_types: list[str],
        chamber: str,
        page: int,
        page_size: int,
        date_start: str | None,
        date_end: str | None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "pageSize": max(1, min(int(page_size), 10)),
            "pageNumber": max(1, int(page)),
            "itemTypeList": [t for t in court_types if t in COURT_TYPES] or ["YARGITAYKARARI"],
            "phrase": phrase,
            "sortFields": ["KARAR_TARIHI"],
            "sortDirection": "desc",
        }
        full_chamber = CHAMBERS.get((chamber or "ALL").upper())
        if full_chamber:
            data["birimAdi"] = full_chamber
        iso_start, iso_end = _iso_range(date_start, date_end)
        if iso_start and iso_end:
            data["kararTarihiStart"] = iso_start
            data["kararTarihiEnd"] = iso_end
        return {"data": data, "applicationName": "UyapMevzuat", "paging": True}

    @staticmethod
    def _parse_search(payload: Any, *, page: int, page_size: int) -> SearchResult:
        data = (payload or {}).get("data") or {}
        hits: list[SearchHit] = []
        for item in data.get("emsalKararList") or []:
            doc_id = str(item.get("documentId") or "")
            if not doc_id:
                continue
            item_type = item.get("itemType") or {}
            case_no = None
            if item.get("esasNoYil") and item.get("esasNoSira"):
                case_no = f"{item['esasNoYil']}/{item['esasNoSira']}"
            decision_no = item.get("kararNo") or (
                f"{item['kararNoYil']}/{item['kararNoSira']}"
                if item.get("kararNoYil") and item.get("kararNoSira")
                else None
            )
            hits.append(
                SearchHit(
                    source="bedesten",
                    doc_id=doc_id,
                    court=item_type.get("description") or item_type.get("name"),
                    chamber=item.get("birimAdi"),
                    case_no=case_no or item.get("esasNo"),
                    decision_no=str(decision_no) if decision_no else None,
                    date=clean_date_str(item.get("kararTarihiStr") or item.get("kararTarihi")),
                    url=f"https://mevzuat.adalet.gov.tr/ictihat/{doc_id}",
                )
            )
        return SearchResult(
            source="bedesten",
            total=int(data.get("total") or 0),
            page=page,
            page_size=page_size,
            hits=hits,
        )

    async def search(
        self,
        query: str,
        *,
        court_types: list[str] | None = None,
        chamber: str = "ALL",
        page: int = 1,
        page_size: int = 10,
        date_start: str | None = None,
        date_end: str | None = None,
    ) -> SearchResult:
        # Sorgu zekâsı: tırnak/+/- söz dizimi doğru kurulup Bedesten'e öyle gider.
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 10))
        court_types = [str(t).upper() for t in (court_types or ["YARGITAYKARARI"])]
        invalid = [t for t in court_types if t not in COURT_TYPES]
        if invalid:
            raise ValueError(f"court_types geçersiz: {invalid}; geçerli değerler: {COURT_TYPES}")
        spec = parse_query(query)
        phrase = build_bedesten_phrase(spec)
        payload = self._build_payload(
            phrase,
            court_types=court_types,
            chamber=chamber,
            page=page,
            page_size=page_size,
            date_start=date_start,
            date_end=date_end,
        )
        raw = await self.post_json("/emsal-karar/searchDocuments", payload)
        result = self._parse_search(raw, page=page, page_size=page_size)
        if result.total == 0 and spec.phrases:
            # Bedesten tam-ifadesi kırılgan: bulunamazsa kelimelere gevşek düş.
            loose = " ".join(
                p for p in [*spec.phrases, *spec.all_positive_terms]
            )
            payload = self._build_payload(
                loose,
                court_types=court_types,
                chamber=chamber,
                page=page,
                page_size=page_size,
                date_start=date_start,
                date_end=date_end,
            )
            raw = await self.post_json("/emsal-karar/searchDocuments", payload)
            result = self._parse_search(raw, page=page, page_size=page_size)
        return result

    async def get_document(self, doc_id: str) -> DecisionDocument:
        cached = self.cache.get(self.name, doc_id)
        if cached is not None:
            return cached
        raw = await self.post_json(
            "/emsal-karar/getDocumentContent",
            {"data": {"documentId": doc_id}, "applicationName": "UyapMevzuat"},
        )
        data = (raw or {}).get("data") or {}
        content_b64 = data.get("content")
        mime = data.get("mimeType") or ""
        if not content_b64:
            raise NotFound(f"bedesten: belge bulunamadı: {doc_id}")
        try:
            content = base64.b64decode(content_b64)
        except Exception as exc:
            raise UpstreamError(f"bedesten: base64 çözülemedi: {exc}", source=self.name) from exc
        markdown = await bytes_to_markdown(content, mime)
        doc = DecisionDocument(
            source=self.name,
            doc_id=doc_id,
            url=f"https://mevzuat.adalet.gov.tr/ictihat/{doc_id}",
            mime_type=mime,
            markdown=markdown,
            total_chars=len(markdown),
        )
        self.cache.put(doc)
        return doc
