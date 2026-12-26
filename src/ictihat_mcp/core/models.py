"""Kaynaktan bağımsız ortak şemalar.

Upstream kodda her modül kendi search/document modellerini tanımlıyordu
(aynı kavram 23 kez). Burada tek bir şema var; kaynaklar buna eşler.
"""


from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """Tek bir karar kaydı (arama sonucu satırı)."""

    source: str = Field(description="Kaynak adı (bedesten, aym, emsal)")
    doc_id: str = Field(description="Belgeyi getirmek için gereken kimlik")
    court: str | None = Field(default=None, description="Mahkeme/kurul adı")
    chamber: str | None = Field(default=None, description="Daire/birim adı")
    case_no: str | None = Field(default=None, description="Esas numarası")
    decision_no: str | None = Field(default=None, description="Karar numarası")
    date: str | None = Field(default=None, description="Karar tarihi (kaynağın verdiği biçimde)")
    subject: str | None = Field(default=None, description="Konu/aranan kelime bağlamı")
    url: str | None = Field(default=None, description="Kaynakta karar sayfası adresi")
    score: float | None = Field(default=None, description="Rerank puanı (yalnızca rerank_limit > 0 ise dolu)")


class SearchResult(BaseModel):
    source: str
    total: int = 0
    page: int = 1
    page_size: int = 10
    hits: list[SearchHit] = Field(default_factory=list)


class DecisionDocument(BaseModel):
    """Tam metni Markdown'a çevrilmiş karar (cache'lenebilir)."""

    source: str
    doc_id: str
    url: str | None = None
    mime_type: str | None = None
    markdown: str = ""
    total_chars: int = 0
    total_pages: int = 0


class DocumentPage(BaseModel):
    """Belgenin sayfalanmış bir parçası (varsayılan 5000 karakter)."""

    source: str
    doc_id: str
    page: int
    total_pages: int
    total_chars: int
    text: str
    url: str | None = None


def paginate_text(text: str, page: int, chunk_size: int) -> tuple[str, int]:
    """(sayfa metni, toplam sayfa) döndürür. Sayfa 1-tabanlıdır."""
    if chunk_size <= 0:
        raise ValueError("chunk_size pozitif olmalı")
    total_pages = max(1, -(-len(text) // chunk_size)) if text else 0
    if page < 1:
        raise ValueError("page 1'den küçük olamaz")
    if total_pages and page > total_pages:
        raise ValueError(f"sayfa {page} aralık dışında (toplam {total_pages})")
    start = (page - 1) * chunk_size
    return text[start : start + chunk_size], total_pages
