"""Tool katmanı ortakları: sayfalı belge dönüşü ve hata çevirisi."""

from ..core.errors import IctihatError, RateLimited
from ..core.models import DocumentPage, SearchResult, paginate_text
from ..core.query import parse_query, score_text


def tool_error_message(exc: Exception) -> str:
    if isinstance(exc, RateLimited):
        hint = f" (~{exc.retry_after_s:.0f} sn sonra tekrar dene)" if exc.retry_after_s else ""
        return f"[{exc.code}] {exc.message}{hint}"
    if isinstance(exc, IctihatError):
        return f"[{exc.code}] {exc.message}"
    return str(exc)


async def document_page(source, doc_id: str, page: int, chunk_size: int, **doc_kwargs) -> DocumentPage:
    """Belgeyi getirir (cache varsa oradan) ve istenen sayfayı döndürür.

    Tam metni tek yanıtta vermek yerine sayfalı dönüş: uzun kararlar
    istemci bağlamını şişirmez, çağıran sayfa sayfa ilerler.
    """
    try:
        doc = await source.get_document(doc_id, **doc_kwargs)
        text, total_pages = paginate_text(doc.markdown, page, chunk_size)
    except (IctihatError, ValueError) as exc:
        raise RuntimeError(tool_error_message(exc)) from exc
    return DocumentPage(
        source=doc.source,
        doc_id=doc.doc_id,
        page=page,
        total_pages=total_pages,
        total_chars=doc.total_chars,
        text=text,
        url=doc.url,
    )


async def rerank_results(
    source,
    result: SearchResult,
    query: str,
    *,
    limit: int,
    doc_kwargs: dict | None = None,
) -> SearchResult:
    """İlk `limit` kaydı belge metnine göre puanlayıp yeniden sıralar.

    Kaynak sıralaması (genelde tarih) konuyla alakasız kayıtları başa taşıyabiliyor.
    Rerank, aday belgeleri çekip (çoğu cache'ten gelir) sorgu puanını hesaplar;
    çekilemeyen kayıt skor almadan listenin arkasına düşer. Limit bilinçli küçük
    tutulur: her belge bir kaynak isteğidir ve Bedesten/Emsal hız sınırlıdır.
    """
    if limit <= 0 or not result.hits:
        return result
    spec = parse_query(query)
    kwargs = doc_kwargs or {}
    candidates = result.hits[:limit]
    scored = []
    unscored = []
    for hit in candidates:
        try:
            doc = await source.get_document(hit.doc_id, **kwargs)
            hit.score = score_text(doc.markdown, spec)
            scored.append(hit)
        except Exception:  # noqa: BLE001 - tek kayıt hatası tüm aramayı düşürmemeli
            hit.score = None
            unscored.append(hit)
    scored.sort(key=lambda h: h.score or 0.0, reverse=True)
    result.hits = scored + unscored + result.hits[limit:]
    return result
