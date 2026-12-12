"""Embedding backend'i (opsiyonel): fastembed/ONNX ile yerel vektörler.

Varsayılan kapalı (`ICTIHAT_EMBEDDING=fastembed` ile açılır); açılamazsa
lexical TF-IDF yedeğine düşülür. Vektörler model bazlı `.npz` dosyasında
saklanır; anahtar = parçanın (kaynak, doc_id, chunk_idx, metin özeti) hash'i,
böylece yalnızca yeni/değişen parçalar yeniden gömülür.
"""

import hashlib
import logging
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


def chunk_key(source: str, doc_id: str, chunk_idx: int, text: str) -> str:
    raw = f"{source}\x00{doc_id}\x00{chunk_idx}\x00{text[:400]}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:24]


class FastEmbedder:
    """fastembed TextEmbedding sarmalayıcısı (ilk kullanımda model iner)."""

    def __init__(self, model_name: str = DEFAULT_MODEL):
        self.model_name = model_name
        self._model = None

    def _ensure(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(model_name=self.model_name)
        return self._model

    def embed(self, texts: list[str]) -> Any:
        import numpy as np

        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        vectors = list(self._ensure().embed(texts))
        return np.asarray(vectors, dtype=np.float32)


class VectorStore:
    """Kalıcı vektör deposu: <dir>/<model-slug>.npz (keys + matrix)."""

    def __init__(self, directory: Path, model_name: str):
        self.dir = directory
        slug = model_name.split("/")[-1]
        self.path = directory / f"{slug}.npz"
        self.dir.mkdir(parents=True, exist_ok=True)

    def load(self) -> tuple[list[str], Any]:
        import numpy as np

        if not self.path.exists():
            return [], np.empty((0, 0), dtype=np.float32)
        try:
            with np.load(self.path, allow_pickle=False) as data:
                keys = [str(k) for k in data["keys"]]
                return keys, np.asarray(data["vectors"], dtype=np.float32)
        except Exception:  # noqa: BLE001 - bozuk cache yeniden kurulur
            logger.warning("vektör cache okunamadı, yeniden kurulacak: %s", self.path)
            return [], np.empty((0, 0), dtype=np.float32)

    def save(self, keys: list[str], vectors: Any) -> None:
        import numpy as np

        tmp = self.path.with_suffix(".tmp.npz")
        np.savez(tmp, keys=np.asarray(keys), vectors=vectors)
        tmp.replace(self.path)


def cosine_topk(query_vec: Any, matrix: Any, top_k: int) -> list[tuple[int, float]]:
    """(satır, skor) çiftlerini azalan sırada döndürür."""
    import numpy as np

    if matrix.size == 0 or query_vec.size == 0:
        return []
    q = query_vec / (np.linalg.norm(query_vec) + 1e-12)
    norms = np.linalg.norm(matrix, axis=1) + 1e-12
    scores = (matrix @ q) / norms
    order = np.argsort(-scores)[:top_k]
    return [(int(i), float(scores[i])) for i in order]
