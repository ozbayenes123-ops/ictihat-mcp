"""Kamu İhale Kurulu (KİK) kararları adaptörü — EKAP v2 API.

Sözleşme, upstream yargi-mcp'nin KİK v2 istemcisinden (MIT) alınmıştır:
- Arama: POST /b_ihalearaclari/api/KurulKararlari/GetKurulKararlari{,Dk,Mk}
  gövde `{sorgulaKurulKararlari{,Dk,Mk}: {keyValuePairs: {keyValueOfstringanyType: [{key, value}]}}}`
- İmza: Angular interceptor'ındaki gibi her istekte GUID + zaman damgası
  AES-192-CBC ile şifrelenip X-Custom-Request-* başlıklarıyla gider;
  bayat imza HTTP 401 "İstek zaman aşımına uğradı" verir.
- Belge: arama yanıtındaki `karar` metni cache'lenir; cache yoksa
  GetSorgulamaUrl + AES-256 ile şifreli KararId URL'sinden HTML çekilir.
"""

import base64
import os
import ssl
import uuid
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urljoin

import httpx

from ..config import Settings
from ..core.cache import DocumentCache
from ..core.errors import NotFound, UpstreamError
from ..core.http import BaseSourceClient
from ..core.markdown import html_to_markdown
from ..core.models import DecisionDocument, SearchHit, SearchResult

DECISION_TYPES = ("uyusmazlik", "duzenleyici", "mahkeme")

_ENDPOINTS = {
    "uyusmazlik": "/b_ihalearaclari/api/KurulKararlari/GetKurulKararlari",
    "duzenleyici": "/b_ihalearaclari/api/KurulKararlari/GetKurulKararlariDk",
    "mahkeme": "/b_ihalearaclari/api/KurulKararlari/GetKurulKararlariMk",
}
_WRAPPERS = {
    "uyusmazlik": ("sorgulaKurulKararlari", "SorgulaKurulKararlariResponse", "SorgulaKurulKararlariResult"),
    "duzenleyici": ("sorgulaKurulKararlariDk", "SorgulaKurulKararlariDkResponse", "SorgulaKurulKararlariDkResult"),
    "mahkeme": ("sorgulaKurulKararlariMk", "SorgulaKurulKararlariMkResponse", "SorgulaKurulKararlariMkResult"),
}
_CRITERIA_KEYS = ("KararMetni", "KararNo", "BasvuranAdi", "IdareAdi", "BaslangicTarihi", "BitisTarihi")

_SIGNING_KEY = b"Qm2LtXR0aByP69vZNKef4wMJ"  # AES-192, upstream Angular interceptor sabiti
_DOCUMENT_ID_KEY = bytes(
    [
        236, 193, 164, 43, 12, 135, 121, 170, 4, 244, 123, 219, 82, 158, 124, 174,
        174, 228, 219, 174, 208, 104, 174, 120, 32, 76, 250, 4, 143, 159, 211, 176,
    ]
)


def _aes256_encrypt_hex(numeric_id: str) -> str:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    iv = os.urandom(16)
    cipher = Cipher(algorithms.AES(_DOCUMENT_ID_KEY), modes.CBC(iv))
    encryptor = cipher.encryptor()
    data = numeric_id.encode("utf-8")
    pad = 16 - (len(data) % 16)
    ciphertext = encryptor.update(data + bytes([pad] * pad)) + encryptor.finalize()
    return iv.hex() + ciphertext.hex()


def sign_value(plaintext: str, iv: bytes) -> str:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    cipher = Cipher(algorithms.AES(_SIGNING_KEY), modes.CBC(iv))
    encryptor = cipher.encryptor()
    data = plaintext.encode("utf-8")
    pad = 16 - (len(data) % 16)
    ciphertext = encryptor.update(data + bytes([pad] * pad)) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("ascii")


def _document_url(doc_id: str) -> str:
    karar_id = _aes256_encrypt_hex(doc_id) if doc_id.isdigit() else doc_id
    return f"https://ekap.kik.gov.tr/EKAP/Vatandas/KurulKararGoster.aspx?KararId={karar_id}"


class KikSource(BaseSourceClient):
    name = "kik"
    base_url = "https://ekapv2.kik.gov.tr"
    headers = {
        "Accept": "application/json",
        "Accept-Language": "tr",
        "Content-Type": "application/json",
        "Origin": base_url,
        "Referer": f"{base_url}/sorgulamalar/kurul-kararlari",
        "api-version": "v1",
    }

    def __init__(self, settings: Settings, cache: DocumentCache):
        super().__init__(settings)
        self.cache = cache

    def _ssl_context(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        if hasattr(ssl, "OP_LEGACY_SERVER_CONNECT"):
            ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
        try:
            ctx.set_ciphers("ALL:!aNULL:!eNULL:!EXPORT:!DES:!RC4:!MD5:!PSK:!SRP:!CAMELLIA")
        except ssl.SSLError:
            pass
        return ctx

    def _extra_headers(self) -> dict[str, str]:
        guid = str(uuid.uuid4())
        iv = os.urandom(16)
        timestamp_ms = str(int(datetime.now().timestamp() * 1000))
        return {
            "X-Custom-Request-Guid": guid,
            "X-Custom-Request-R8id": sign_value(guid, iv),
            "X-Custom-Request-Siv": base64.b64encode(iv).decode("ascii"),
            "X-Custom-Request-Ts": sign_value(timestamp_ms, iv),
        }

    @staticmethod
    def _build_payload(decision_type: str, criteria: dict[str, str]) -> dict[str, Any]:
        wrapper_key, _, _ = _WRAPPERS[decision_type]
        pairs = [
            {"key": key, "value": criteria[key]}
            for key in _CRITERIA_KEYS
            if criteria.get(key)
        ]
        if not pairs:
            pairs = [{"key": "KararMetni", "value": ""}]
        return {
            wrapper_key: {
                "keyValuePairs": {"keyValueOfstringanyType": pairs},
            }
        }

    @staticmethod
    def _details(raw: Any, decision_type: str) -> tuple[list[dict], str, str]:
        _, response_key, result_key = _WRAPPERS[decision_type]
        result = ((raw or {}).get(response_key) or {}).get(result_key) or {}
        error_code = str(result.get("hataKodu") or "")
        error_message = str(result.get("hataMesaji") or "")
        details: list[dict] = []
        for group in result.get("KurulKararTutanakDetayListesi") or []:
            details.extend(group.get("kurulKararTutanakDetayi") or [])
        return details, error_code, error_message

    @staticmethod
    def _parse_search(raw: Any, decision_type: str, *, page: int, page_size: int) -> tuple[SearchResult, list[dict]]:
        details, error_code, error_message = KikSource._details(raw, decision_type)
        if error_code and error_code != "0":
            raise UpstreamError(
                f"kik: API hatası {error_code}: {error_message}", source="kik"
            )
        hits: list[SearchHit] = []
        for item in details:
            doc_id = str(item.get("gundemMaddesiId") or "")
            if not doc_id:
                continue
            hits.append(
                SearchHit(
                    source="kik",
                    doc_id=doc_id,
                    court="Kamu İhale Kurulu",
                    chamber=item.get("kararTurAciklama") or decision_type,
                    case_no=item.get("kararNo") or None,
                    decision_no=item.get("kararNo") or None,
                    date=(item.get("kararTarihi") or "")[:10] or None,
                    subject=item.get("basvuruKonusu") or item.get("idareAdi") or None,
                    url=_document_url(doc_id),
                )
            )
        total = len(hits)
        start = (max(1, page) - 1) * page_size
        return (
            SearchResult(source="kik", total=total, page=page, page_size=page_size, hits=hits[start : start + page_size]),
            details,
        )

    def _cache_details(self, details: list[dict]) -> None:
        for item in details:
            doc_id = str(item.get("gundemMaddesiId") or "")
            text = item.get("karar") or ""
            if doc_id and text.strip():
                self.cache.put(
                    DecisionDocument(
                        source=self.name,
                        doc_id=doc_id,
                        url=_document_url(doc_id),
                        mime_type="text/html",
                        markdown=text,
                        total_chars=len(text),
                    )
                )

    async def search(
        self,
        query: str = "",
        *,
        decision_type: str = "uyusmazlik",
        karar_no: str = "",
        basvuran: str = "",
        idare_adi: str = "",
        baslangic_tarihi: str = "",
        bitis_tarihi: str = "",
        page: int = 1,
        page_size: int = 10,
    ) -> SearchResult:
        if decision_type not in DECISION_TYPES:
            raise ValueError(f"decision_type {DECISION_TYPES} içinde olmalı: {decision_type!r}")
        criteria = {
            "KararMetni": query,
            "KararNo": karar_no,
            "BasvuranAdi": basvuran,
            "IdareAdi": idare_adi,
            "BaslangicTarihi": baslangic_tarihi,
            "BitisTarihi": bitis_tarihi,
        }
        payload = self._build_payload(decision_type, criteria)
        raw = await self.post_json(_ENDPOINTS[decision_type], payload)
        result, details = self._parse_search(raw, decision_type, page=page, page_size=page_size)
        self._cache_details(details)
        return result

    async def get_document(self, doc_id: str) -> DecisionDocument:
        cached = self.cache.get(self.name, doc_id)
        if cached is not None:
            return cached
        # Cache'de yoksa: sorgulama adresini alıp şifreli KararId ile belgeyi çek.
        try:
            url_data = await self.post_json(
                "/b_ihalearaclari/api/KurulKararlari/GetSorgulamaUrl",
                {"sorguSayfaTipi": 2},
            )
            base_url = (url_data or {}).get("sorgulamaUrl") or ""
        except Exception:
            base_url = ""
        if base_url:
            document_url = f"{urljoin(self.base_url + '/', base_url)}?KararId={_document_url(doc_id).rsplit('KararId=', 1)[-1]}"
        else:
            document_url = _document_url(doc_id)
        try:
            content = await self.get_bytes(document_url)
        except Exception as exc:
            raise UpstreamError(f"kik: belge çekilemedi: {exc}", source=self.name) from exc
        markdown = await html_to_markdown(content.decode("utf-8", errors="replace"))
        doc = DecisionDocument(
            source=self.name,
            doc_id=doc_id,
            url=document_url,
            mime_type="text/html",
            markdown=markdown,
            total_chars=len(markdown),
        )
        if not markdown.strip():
            raise NotFound(f"kik: belge bulunamadı: {doc_id}")
        self.cache.put(doc)
        return doc
