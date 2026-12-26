"""Yerel hibrit arama: belge cache'i üstünde lexical (TF-IDF) indeks.

Embedding modeli kurulu değilken bile çalışan katman budur: cache'teki
belgeler parçalanır, Türkçe-duyarlı tokenizasyon + TF-IDF puanlamasıyla
sorgulanır. İleride yerel embedding (Ollama/bge-m3 vb.) bağlandığında bu
modülün arkasına embedder arayüzü eklenecek; araç yüzeyi (`search_semantic`)
değişmeyecek.

Korpus yalnızca şimdiye kadar çekilmiş belgelerdir (canlı toplu hasat yok —
kamu API'leri hız sınırlı); indeks, cache dizininin imzası değişmedikçe
bellekte tutulur (bkz. get_index).
"""

import base64
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .query import ascii_fold, tr_lower

_STOPWORDS = {
    "bir", "bu", "da", "de", "ve", "ne", "icin", "gibi", "cok", "daha",
    "sonra", "once", "olarak", "ilgili", "sekilde", "tarafindan", "oldugu",
    "oldugunu", "edilmesi", "edilen", "karar", "karari", "mahkeme",
    "mahkemesi", "dava", "davaci", "davali", "geregi", "nedeniyle",
}
_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


def tokenize(text: str) -> list[str]:
    folded = ascii_fold(text)
    return [t for t in _TOKEN_RE.findall(folded) if t not in _STOPWORDS]


@dataclass
class Chunk:
    source: str
    doc_id: str
    url: str | None
    chunk_idx: int
    text: str
    terms: Counter = field(default_factory=Counter)
    karar_tipi: str | None = None


@dataclass
class SemanticHit:
    source: str
    doc_id: str
    url: str | None
    chunk_idx: int
    score: float
    snippet: str
    karar_tipi: str | None = None


def chunk_text(text: str, *, size: int = 1200, overlap: int = 200) -> list[str]:
    if len(text) <= size:
        return [text] if text.strip() else []
    chunks: list[str] = []
    step = max(1, size - overlap)
    for start in range(0, len(text), step):
        piece = text[start : start + size]
        if piece.strip():
            chunks.append(piece)
        if start + size >= len(text):
            break
    return chunks


def _doc_id_from_url(url: str | None, source_hint: str) -> tuple[str, str] | None:
    """Eski cache kayıtlarında doc_id meta'da yok; URL'den geri çıkar.

    Bedesten: mevzuat.../ictihat/<sayi> · Emsal: getDokuman?id= · AYM: kbb tokeni.
    """
    if not url:
        return None
    m = re.search(r"/ictihat/(\d+)", url)
    if m:
        return "bedesten", m.group(1)
    if "getDokuman" in url:
        qs = parse_qs(urlparse(url).query)
        if qs.get("id"):
            return "emsal", qs["id"][0]
    if "anayasa.gov.tr" in url:
        qs = parse_qs(urlparse(url).query)
        token = (qs.get("id") or [""])[0]
        try:
            padded = token + "=" * (-len(token) % 4)
            decoded = base64.urlsafe_b64decode(padded.encode()).decode("utf-8")
            if decoded.startswith("kbb:"):
                return "aym", decoded[4:]
        except Exception:  # noqa: BLE001 - eski/bozuk kayıt atlanır
            return None
    return None


def build_index(cache_dir: Path) -> list[Chunk]:
    """Cache dizinindeki tüm belgelerden parçalı indeks kurar."""
    chunks: list[Chunk] = []
    if not cache_dir.exists():
        return chunks
    for meta_path in sorted(cache_dir.glob("*.json")):
        md_path = meta_path.with_suffix(".md")
        if not md_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            text = md_path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        source = meta.get("source") or ""
        doc_id = meta.get("doc_id") or ""
        karar_tipi: str | None = None
        if source == "aym" and ":" in doc_id:
            # AYM cache anahtarı "<karar_tipi>:<uuid>"; arama sonucunda uuid döner.
            karar_tipi = doc_id.split(":", 1)[0] or None
            doc_id = doc_id.split(":", 1)[1]
        if not source or not doc_id:
            recovered = _doc_id_from_url(meta.get("url"), source)
            if recovered is None:
                continue
            source, doc_id = recovered
        url = meta.get("url")
        if source == "aym" and not karar_tipi and url:
            karar_tipi = (parse_qs(urlparse(url).query).get("type") or [None])[0]
        for idx, piece in enumerate(chunk_text(text)):
            chunks.append(
                Chunk(
                    source=source,
                    doc_id=doc_id,
                    url=url,
                    chunk_idx=idx,
                    text=piece,
                    terms=Counter(tokenize(piece)),
                    karar_tipi=karar_tipi,
                )
            )
    return chunks


_INDEX_CACHE: dict[str, tuple[tuple, list[Chunk]]] = {}


def _cache_signature(cache_dir: Path) -> tuple:
    entries: list[tuple[str, int, int, int, int]] = []
    if not cache_dir.exists():
        return ()
    for meta_path in cache_dir.glob("*.json"):
        md_path = meta_path.with_suffix(".md")
        try:
            meta_stat = meta_path.stat()
            md_stat = md_path.stat()
        except OSError:
            continue
        entries.append((
            meta_path.name, meta_stat.st_mtime_ns, meta_stat.st_size,
            md_stat.st_mtime_ns, md_stat.st_size,
        ))
    entries.sort()
    return tuple(entries)


def get_index(cache_dir: Path) -> list[Chunk]:
    """build_index sonucunu dizin değişmedikçe bellekte tutar."""
    key = str(cache_dir)
    signature = _cache_signature(cache_dir)
    hit = _INDEX_CACHE.get(key)
    if hit is not None and hit[0] == signature:
        return hit[1]
    chunks = build_index(cache_dir)
    _INDEX_CACHE[key] = (signature, chunks)
    return chunks


def clear_index_cache() -> None:
    _INDEX_CACHE.clear()


def search_index(
    chunks: list[Chunk],
    query: str,
    *,
    top_k: int = 10,
    source: str | None = None,
) -> list[SemanticHit]:
    """TF-IDF + tam-ifade bonusuyla hibrit sıralama."""
    if not chunks:
        return []
    query_terms = tokenize(query)
    if not query_terms:
        return []
    doc_freq: Counter = Counter()
    for chunk in chunks:
        for term in chunk.terms:
            doc_freq[term] += 1
    total_docs = len(chunks)

    def idf(term: str) -> float:
        df = doc_freq.get(term, 0)
        return math.log(1.0 + total_docs / (1 + df)) if df else 0.0

    folded_query = ascii_fold(query)
    hits: list[SemanticHit] = []
    for chunk in chunks:
        if source and chunk.source != source:
            continue
        score = 0.0
        for term in query_terms:
            tf = chunk.terms.get(term, 0)
            if tf:
                score += (1.0 + math.log(tf)) * idf(term)
        folded_text = ascii_fold(chunk.text)
        if folded_query and len(folded_query) >= 8 and folded_query in folded_text:
            score += 5.0  # tam sorgu ifadesi aynen geçiyorsa bonus
        if score <= 0:
            continue
        snippet_at = folded_text.find(query_terms[0])
        if snippet_at < 0:
            snippet = chunk.text[:240]
        else:
            start = max(0, snippet_at - 100)
            snippet = chunk.text[start : start + 340]
        hits.append(
            SemanticHit(
                source=chunk.source,
                doc_id=chunk.doc_id,
                url=chunk.url,
                chunk_idx=chunk.chunk_idx,
                score=round(score, 3),
                snippet=" ".join(snippet.split()),
                karar_tipi=chunk.karar_tipi,
            )
        )
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits[: max(1, top_k)]


def tr_query_terms(query: str) -> list[str]:
    """Sorgu terimlerini bilgi amaçlı (test/dump) döndürür."""
    return tokenize(tr_lower(query))


def search_index_embedded(
    chunks: list[Chunk],
    query: str,
    embedder,
    store,
    *,
    top_k: int = 10,
    source: str | None = None,
) -> list[SemanticHit]:
    """Embedding ile arama: eksik parçalar gömülüp store'a yazılır, kosinüs sıralanır."""
    import numpy as np

    from .embedding import chunk_key, cosine_topk

    candidates = [c for c in chunks if not source or c.source == source]
    if not candidates:
        return []
    keys = [chunk_key(c.source, c.doc_id, c.chunk_idx, c.text) for c in candidates]
    stored_keys, stored_vectors = store.load()
    position = {k: i for i, k in enumerate(stored_keys)}
    missing = [i for i, k in enumerate(keys) if k not in position]
    if missing:
        vectors = embedder.embed([candidates[i].text for i in missing])
        for row, i in enumerate(missing):
            position[keys[i]] = len(stored_keys)
            stored_keys.append(keys[i])
            stored_vectors = (
                np.vstack([stored_vectors, vectors[row : row + 1]])
                if stored_vectors.size
                else vectors[row : row + 1]
            )
        store.save(stored_keys, stored_vectors)
    matrix = stored_vectors[[position[k] for k in keys]]
    query_vec = embedder.embed([query])[0]
    hits: list[SemanticHit] = []
    folded_query_terms = tokenize(query)
    for row, score in cosine_topk(query_vec, matrix, top_k=max(top_k * 3, top_k)):
        chunk = candidates[row]
        folded_text = ascii_fold(chunk.text)
        snippet_at = next((folded_text.find(t) for t in folded_query_terms if folded_text.find(t) >= 0), -1)
        snippet = (
            chunk.text[:340]
            if snippet_at < 0
            else chunk.text[max(0, snippet_at - 100) : snippet_at + 240]
        )
        hits.append(
            SemanticHit(
                source=chunk.source,
                doc_id=chunk.doc_id,
                url=chunk.url,
                chunk_idx=chunk.chunk_idx,
                score=round(float(score), 4),
                snippet=" ".join(snippet.split()),
                karar_tipi=chunk.karar_tipi,
            )
        )
        if len(hits) >= top_k:
            break
    return hits
