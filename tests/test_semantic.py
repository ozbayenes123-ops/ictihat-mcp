from ictihat_mcp.core.cache import DocumentCache
from ictihat_mcp.core.models import DecisionDocument
from ictihat_mcp.core.semantic import build_index, search_index, tokenize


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
