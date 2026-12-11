"""Tool katmanı ortakları: sayfalı belge dönüşü ve hata çevirisi."""

from ..core.errors import IctihatError, RateLimited
from ..core.models import DocumentPage, paginate_text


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
