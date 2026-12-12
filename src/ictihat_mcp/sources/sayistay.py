"""Sayıştay kararları adaptörü (Genel Kurul / Temyiz Kurulu / Daire).

Sözleşme, upstream yargi-mcp'nin Sayıştay istemcisinden (MIT) alınmıştır:
ASP.NET DataTables uçları (`/Kararlar* /DataTablesList`), sayfa GET'iyle
CSRF oturumu, belge GET `/Kararlar*/Detay/{id}/`.

Bilinen sınır: upstream, DataTablesList POST'larının WAF tarafından
HTTP 418 ile bloklandığını doğrulamış (2026-05-03, gerçek Chrome ile de).
418 gelirse bunu gizlemeden yapılandırılmış hataya çeviririz.
"""

from typing import Any, Optional
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound, UpstreamError
from ..core.http import BaseSourceClient
from ..core.markdown import html_to_markdown
from ..core.models import DecisionDocument, SearchHit, SearchResult

DECISION_TYPES = ("genel_kurul", "temyiz_kurulu", "daire")

_PAGES = {
    "genel_kurul": "/KararlarGenelKurul",
    "temyiz_kurulu": "/KararlarTemyiz",
    "daire": "/KararlarDaire",
}
_ENDPOINTS = {
    "genel_kurul": "/KararlarGenelKurul/DataTablesList",
    "temyiz_kurulu": "/KararlarTemyiz/DataTablesList",
    "daire": "/KararlarDaire/DataTablesList",
}
# (kolon adı, sıralanabilir mi) — DataTables sözleşmesi upstream ile aynı.
_COLUMNS: dict[str, list[tuple[str, bool]]] = {
    "genel_kurul": [("KARARNO", False), ("KARARNO", True), ("KARARTARIH", True), ("KARAROZETI", False), ("", False)],
    "temyiz_kurulu": [("TEMYIZTUTANAKTARIHI", False), ("TEMYIZTUTANAKTARIHI", True), ("ILAMDAIRESI", True), ("TEMYIZKARAR", True), ("", False)],
    "daire": [("YARGILAMADAIRESI", False), ("KARARTRH", True), ("KARARNO", True), ("YARGILAMADAIRESI", False), ("WEBKARARMETNI", False), ("", False)],
}
_ORDER_COLUMN = {"genel_kurul": 2, "temyiz_kurulu": 1, "daire": 2}
_TEXT_FIELD = {
    "genel_kurul": "KararlarGenelKurulAra.KARARTAMAMI",
    "temyiz_kurulu": "KararlarTemyizAra.TEMYIZKARAR",
    "daire": "KararlarDaireAra.WEBKARARMETNI",
}


class SayistaySource(BaseSourceClient):
    name = "sayistay"
    base_url = "https://www.sayistay.gov.tr"
    headers = {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
    }

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache
        self._csrf: dict[str, str] = {}

    async def _ensure_csrf(self, decision_type: str) -> str:
        if decision_type in self._csrf:
            return self._csrf[decision_type]
        content = await self.get_bytes(_PAGES[decision_type])
        soup = BeautifulSoup(content.decode("utf-8", errors="replace"), "html.parser")
        token_input = soup.find("input", {"name": "__RequestVerificationToken"})
        token = token_input.get("value") if token_input else None
        if not token:
            raise UpstreamError(
                f"sayistay: {_PAGES[decision_type]} sayfasında CSRF token bulunamadı",
                source=self.name,
            )
        self._csrf[decision_type] = str(token)
        return self._csrf[decision_type]

    @staticmethod
    def _build_form(
        decision_type: str,
        *,
        query: str,
        start: int,
        length: int,
        token: str,
        date_start: str = "",
        date_end: str = "",
    ) -> list[tuple[str, str]]:
        form: list[tuple[str, str]] = [
            ("draw", "1"),
            ("start", str(start)),
            ("length", str(length)),
            ("search[value]", ""),
            ("search[regex]", "false"),
        ]
        for i, (column, orderable) in enumerate(_COLUMNS[decision_type]):
            form.extend([
                (f"columns[{i}][data]", column),
                (f"columns[{i}][name]", ""),
                (f"columns[{i}][searchable]", "true"),
                (f"columns[{i}][orderable]", "true" if orderable else "false"),
                (f"columns[{i}][search][value]", ""),
                (f"columns[{i}][search][regex]", "false"),
            ])
        form.extend([
            (f"order[0][column]", str(_ORDER_COLUMN[decision_type])),
            ("order[0][dir]", "desc"),
        ])
        if decision_type == "genel_kurul":
            form.extend([
                ("KararlarGenelKurulAra.KARARNO", ""),
                ("__Invariant[]", "KararlarGenelKurulAra.KARARNO"),
                ("__Invariant[]", "KararlarGenelKurulAra.KARAREK"),
                ("KararlarGenelKurulAra.KARAREK", ""),
                ("KararlarGenelKurulAra.KARARTARIHBaslangic", date_start or "Başlangıç Tarihi"),
                ("KararlarGenelKurulAra.KARARTARIHBitis", date_end or "Bitiş Tarihi"),
            ])
        elif decision_type == "temyiz_kurulu":
            form.extend([
                ("KararlarTemyizAra.ILAMDAIRESI", "Tüm Daireler"),
                ("KararlarTemyizAra.YILI", ""),
                ("KararlarTemyizAra.KARARTRHBaslangic", date_start),
                ("KararlarTemyizAra.KARARTRHBitis", date_end),
                ("KararlarTemyizAra.KAMUIDARESITURU", ""),
                ("KararlarTemyizAra.ILAMNO", ""),
                ("KararlarTemyizAra.DOSYANO", ""),
                ("KararlarTemyizAra.TEMYIZTUTANAKNO", ""),
                ("__Invariant", "KararlarTemyizAra.TEMYIZTUTANAKNO"),
            ])
        else:  # daire
            form.extend([
                ("KararlarDaireAra.YARGILAMADAIRESI", "Tüm Daireler"),
                ("KararlarDaireAra.KARARTRHBaslangic", date_start),
                ("KararlarDaireAra.KARARTRHBitis", date_end),
                ("KararlarDaireAra.ILAMNO", ""),
                ("KararlarDaireAra.KAMUIDARESITURU", ""),
                ("KararlarDaireAra.HESAPYILI", ""),
                ("KararlarDaireAra.WEBKARARKONUSU", ""),
            ])
        form.append((_TEXT_FIELD[decision_type], query))
        form.append(("__RequestVerificationToken", token))
        return form

    @staticmethod
    def _parse_search(payload: Any, decision_type: str, *, page: int, page_size: int) -> SearchResult:
        data = (payload or {}).get("data") or []
        hits: list[SearchHit] = []
        for item in data:
            raw_id = item.get("Id")
            if raw_id is None:
                continue
            doc_id = f"{decision_type}:{raw_id}"
            if decision_type == "genel_kurul":
                hits.append(SearchHit(
                    source="sayistay", doc_id=doc_id, court="Sayıştay Genel Kurul",
                    case_no=item.get("KARARNO"), date=item.get("KARARTARIH"),
                    subject=item.get("KARAROZETI"),
                    url=f"{SayistaySource.base_url}/KararlarGenelKurul/Detay/{raw_id}/",
                ))
            elif decision_type == "temyiz_kurulu":
                hits.append(SearchHit(
                    source="sayistay", doc_id=doc_id, court="Sayıştay Temyiz Kurulu",
                    chamber=str(item.get("ILAMDAIRESI") or "") or None,
                    date=item.get("TEMYIZTUTANAKTARIHI"),
                    subject=item.get("TEMYIZKARAR"),
                    url=f"{SayistaySource.base_url}/KararlarTemyiz/Detay/{raw_id}/",
                ))
            else:
                hits.append(SearchHit(
                    source="sayistay", doc_id=doc_id, court="Sayıştay Daire",
                    chamber=str(item.get("YARGILAMADAIRESI") or "") or None,
                    case_no=item.get("KARARNO"), decision_no=item.get("ILAMNO") or None,
                    date=item.get("KARARTRH"),
                    subject=item.get("WEBKARARKONUSU") or item.get("WEBKARARMETNI"),
                    url=f"{SayistaySource.base_url}/KararlarDaire/Detay/{raw_id}/",
                ))
        return SearchResult(
            source="sayistay",
            total=int((payload or {}).get("recordsTotal") or 0),
            page=page,
            page_size=page_size,
            hits=hits,
        )

    async def search(
        self,
        query: str = "",
        *,
        decision_type: str = "daire",
        page: int = 1,
        page_size: int = 10,
        date_start: str = "",
        date_end: str = "",
    ) -> SearchResult:
        if decision_type not in DECISION_TYPES:
            raise ValueError(f"decision_type {DECISION_TYPES} içinde olmalı: {decision_type!r}")
        token = await self._ensure_csrf(decision_type)
        start = (max(1, page) - 1) * page_size
        form = self._build_form(
            decision_type, query=query, start=start, length=page_size,
            token=token, date_start=date_start, date_end=date_end,
        )
        try:
            response = await self._request(
                "POST", _ENDPOINTS[decision_type], data=urlencode(form, encoding="utf-8")
            )
        except UpstreamError as exc:
            if exc.status == 418:
                raise UpstreamError(
                    "sayistay: WAF DataTablesList POST'larını blokluyor (HTTP 418) — "
                    "sunucu tarafı kısıtı, istemciyle aşılamaz; daha sonra tekrar denenmeli",
                    status=418, source=self.name,
                ) from exc
            raise
        try:
            payload = response.json()
        except ValueError as exc:
            raise UpstreamError("sayistay: geçersiz JSON yanıtı", source=self.name) from exc
        return self._parse_search(payload, decision_type, page=page, page_size=page_size)

    async def get_document(self, doc_id: str) -> DecisionDocument:
        cached = self.cache.get(self.name, doc_id)
        if cached is not None:
            return cached
        decision_type, _, raw_id = doc_id.partition(":")
        if decision_type not in DECISION_TYPES or not raw_id:
            raise ValueError(f"doc_id '<tip>:<id>' biçiminde olmalı: {doc_id!r}")
        url = f"{self.base_url}/{_PAGES[decision_type].lstrip('/')}/Detay/{raw_id}/"
        content = await self.get_bytes(url)
        markdown = await html_to_markdown(content.decode("utf-8", errors="replace"))
        if not markdown.strip():
            raise NotFound(f"sayistay: belge bulunamadı: {doc_id}")
        doc = DecisionDocument(
            source=self.name, doc_id=doc_id, url=url, mime_type="text/html",
            markdown=markdown, total_chars=len(markdown),
        )
        self.cache.put(doc)
        return doc
