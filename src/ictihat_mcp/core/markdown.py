"""HTML/PDF -> Markdown dönüştürme ve düz metin çıkarma.

Upstream MarkItDown kullanıyordu (PDF için ONNX zinciri çeker, açılışı
yavaştır). Buradaki dönüştürücü hafif: HTML için markdownify, PDF için
pypdf. Dönüştürme senkron ve CPU işi olduğu için `asyncio.to_thread` ile
event loop dışına alınır.
"""

import asyncio
import html as html_module
import io
import re

from bs4 import BeautifulSoup
from markdownify import markdownify


def strip_html(value: str | None) -> str:
    """HTML içerebilen bir alanı düz metne indirer (konu özetleri için)."""
    if not value:
        return ""
    soup = BeautifulSoup(html_module.unescape(value), "html.parser")
    return re.sub(r"\s+", " ", soup.get_text(" ", strip=True)).strip()


def _clean_html(raw: str) -> str:
    """Kaynakların verdiği kaçısanmış HTML'i düzeltir (Emsal/UYAP deseni)."""
    text = html_module.unescape(raw)
    text = text.replace('\\"', '"')
    text = text.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    soup = BeautifulSoup(text, "html.parser")
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    body = soup.find("body")
    fragment = str(body) if body else str(soup)
    if not fragment.strip().lower().startswith(("<html", "<!doctype")):
        fragment = f"<html><head><meta charset='UTF-8'></head><body>{fragment}</body></html>"
    return fragment


def _html_to_markdown(raw_html: str) -> str:
    cleaned = _clean_html(raw_html)
    md = markdownify(cleaned, heading_style="ATX", strip=["script", "style"])
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def _pdf_to_markdown(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages:
        text = page.extract_text() or ""
        if text.strip():
            pages.append(text.strip())
    return "\n\n".join(pages)


async def html_to_markdown(raw_html: str) -> str:
    return await asyncio.to_thread(_html_to_markdown, raw_html)


async def pdf_to_markdown(data: bytes) -> str:
    return await asyncio.to_thread(_pdf_to_markdown, data)


async def bytes_to_markdown(data: bytes, mime_type: str) -> str:
    """mime'a göre dönüştürür; bilinmeyen tipte düz metin dener."""
    if mime_type == "application/pdf":
        return await pdf_to_markdown(data)
    if "html" in mime_type:
        return await html_to_markdown(data.decode("utf-8", errors="replace"))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return await pdf_to_markdown(data)
