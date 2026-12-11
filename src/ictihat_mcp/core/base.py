"""Kaynak protokolleri. Yeni kaynak = bu protokole uyan bir sınıf +
kayıt defterine bir satır. Ortak HTTP/hata/cache davranışı BaseSourceClient'tan
ve cache katmanından gelir; kaynak sadece iş yükü + ayrıştırma yazar."""

from typing import Protocol

from .models import DecisionDocument, SearchResult


class SearchableSource(Protocol):
    name: str

    async def search(self, query: str, **kwargs) -> SearchResult:
        """Anahtar kelimeyle arama (kwargs kaynağa özgüdür)."""
        ...

    async def get_document(self, doc_id: str) -> DecisionDocument:
        """Belgeyi Markdown tam metin olarak getirir."""
        ...

    async def aclose(self) -> None:
        ...
