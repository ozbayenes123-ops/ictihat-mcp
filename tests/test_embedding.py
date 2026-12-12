import pytest

np = pytest.importorskip("numpy", reason="embedding yolu numpy ister; lexical yol bağımsızdır")

from ictihat_mcp.core.embedding import VectorStore, chunk_key, cosine_topk
from ictihat_mcp.core.semantic import Chunk, search_index_embedded


class _FakeEmbedder:
    def embed(self, texts):
        vectors = []
        for text in texts:
            lowered = text.lower()
            soyad = 1.0 if "soyad" in lowered else 0.0
            kira = 1.0 if "kira" in lowered else 0.0
            vectors.append([soyad, kira, 0.1])
        return np.asarray(vectors, dtype=np.float32)


def _chunks():
    return [
        Chunk(source="aym", doc_id="u1", url=None, chunk_idx=0, text="evli kadının soyadı hakkı", terms={}),
        Chunk(source="bedesten", doc_id="42", url=None, chunk_idx=0, text="kira sözleşmesi tahliye", terms={}),
        Chunk(source="bedesten", doc_id="43", url=None, chunk_idx=0, text="hava durumu raporu", terms={}),
    ]


def test_embedded_search_ranks_by_meaning(tmp_path):
    store = VectorStore(tmp_path, "fake/model-x")
    hits = search_index_embedded(_chunks(), "soyadı hakkı evli kadın", _FakeEmbedder(), store, top_k=2)
    assert hits[0].doc_id == "u1"
    assert hits[0].score > hits[1].score


def test_vector_store_roundtrip_and_reuse(tmp_path):
    store = VectorStore(tmp_path, "fake/model-x")
    chunks = _chunks()
    embedder = _FakeEmbedder()
    first = search_index_embedded(chunks, "kira tahliye", embedder, store, top_k=1)
    keys, vectors = store.load()
    assert len(keys) == 3 and vectors.shape[0] == 3
    second = search_index_embedded(chunks, "kira tahliye", embedder, store, top_k=1)
    assert second[0].doc_id == first[0].doc_id == "42"
    # anahtar metinden türetilir: aynı parça aynı anahtar
    assert chunk_key("aym", "u1", 0, chunks[0].text) in keys


def test_cosine_topk_basic():
    matrix = np.asarray([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    result = cosine_topk(np.asarray([1.0, 0.0], dtype=np.float32), matrix, 1)
    assert result[0][0] == 0
    assert abs(result[0][1] - 1.0) < 1e-6
