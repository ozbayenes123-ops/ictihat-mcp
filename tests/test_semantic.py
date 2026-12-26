from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.core.models import DecisionDocument
from ictihat_mcp.core.semantic import (
    build_index,
    clear_index_cache,
    get_index,
    search_index,
    tokenize,
)
from ictihat_mcp.sources.aym import build_document_url


def _seed(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    docs = [
        DecisionDocument(
            source="aym", doc_id="u1",
            markdown="Evli kadının evlilik öncesi soyadını tek başına kullanması ve isim hakkı. " * 6,
        ),
        DecisionDocument(
            source="bedesten", doc_id="42",
            markdown="Kira sözleşmesinin feshi ve tahliye taahhüdü imza incelemesi. " * 6,
        ),
        DecisionDocument(
            source="bedesten", doc_id="43",
            markdown="Hava durumu raporu ve tarımsal üretim değerleri üzerine genel bilgi.",
        ),
    ]
    for doc in docs:
        cache.put(doc)
    return cache


def test_index_recovers_doc_ids(tmp_path):
    cache = _seed(tmp_path)
    chunks = build_index(cache.dir)
    ids = {(c.source, c.doc_id) for c in chunks}
    assert ("aym", "u1") in ids
    assert ("bedesten", "42") in ids


def test_search_ranks_relevant_first(tmp_path):
    cache = _seed(tmp_path)
    chunks = build_index(cache.dir)
    hits = search_index(chunks, "bekarlik soyadini tek basina kullanma evli kadin", top_k=3)
    assert hits, "sonuç dönmeli"
    assert hits[0].doc_id == "u1"


def test_search_source_filter(tmp_path):
    cache = _seed(tmp_path)
    chunks = build_index(cache.dir)
    hits = search_index(chunks, "kira sozlesmesi tahliye", top_k=5, source="bedesten")
    assert hits and all(h.source == "bedesten" for h in hits)
    assert hits[0].doc_id == "42"


def test_tokenize_turkish_stopwords():
    tokens = tokenize("Evli Kadının Soyadını Kullanması İçin")
    assert "soyadini" in tokens  # ı -> i katlamasıyla tek biçime iner
    assert "icin" not in tokens  # stopword elenir


def test_index_preserves_aym_karar_tipi(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    uuid = "u2"
    cache.put(
        DecisionDocument(
            source="aym",
            doc_id=f"BireyselBasvuru:{uuid}",
            url=build_document_url("BireyselBasvuru", uuid),
            markdown="Ifade ozgurlugu bireysel basvuru karari. " * 6,
        )
    )
    chunks = build_index(cache.dir)
    hits = search_index(chunks, "ifade ozgurlugu", top_k=1)
    assert hits and hits[0].doc_id == uuid
    assert hits[0].karar_tipi == "BireyselBasvuru"


def test_index_cache_reuses_and_invalidates(tmp_path):
    cache = _seed(tmp_path)
    clear_index_cache()
    first = get_index(cache.dir)
    second = get_index(cache.dir)
    assert second is first
    cache.put(
        DecisionDocument(
            source="bedesten",
            doc_id="44",
            markdown="Yeni karar metni tahliye ve kira. " * 6,
        )
    )
    third = get_index(cache.dir)
    assert third is not first
    assert ("bedesten", "44") in {(c.source, c.doc_id) for c in third}


def test_index_karar_tipi_from_url_when_doc_id_is_plain(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    uuid = "u3"
    cache.put(
        DecisionDocument(
            source="aym",
            doc_id=uuid,
            url=build_document_url("BireyselBasvuru", uuid),
            markdown="Ifade ozgurlugu karari. " * 6,
        )
    )
    chunks = build_index(cache.dir)
    assert chunks and all(c.karar_tipi == "BireyselBasvuru" for c in chunks)


def test_index_preserves_colon_doc_id_for_non_aym(tmp_path):
    cache = DocumentCache(tmp_path, enabled=True)
    cache.put(
        DecisionDocument(
            source="custom",
            doc_id="tip:123",
            markdown="Kira sözleşmesi ve tahliye kararı. " * 6,
        )
    )
    chunks = build_index(cache.dir)
    assert [(c.source, c.doc_id) for c in chunks] == [("custom", "tip:123")]
