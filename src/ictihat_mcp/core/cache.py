"""Karar metinleri için disk cache'i.

Karar metinleri değişmez; her get_document çağrısında kaynağa gitmek yerine
bir kez çekilip saklanır. Semantik indeksin upstream'de yaptığı desenin tüm
belgelere genelleştirilmiş hâli. Anahtar: sha256(source + doc_id).
"""

import hashlib
import json
from pathlib import Path

from .models import DecisionDocument


class DocumentCache:
    def __init__(self, cache_dir: Path, *, enabled: bool = True):
        self.dir = cache_dir
        self.enabled = enabled
        if enabled:
            self.dir.mkdir(parents=True, exist_ok=True)

    def _key(self, source: str, doc_id: str) -> str:
        return hashlib.sha256(f"{source}:{doc_id}".encode("utf-8")).hexdigest()

    def _paths(self, source: str, doc_id: str) -> tuple[Path, Path]:
        key = self._key(source, doc_id)
        return self.dir / f"{key}.md", self.dir / f"{key}.json"

    def get(self, source: str, doc_id: str) -> DecisionDocument | None:
        if not self.enabled:
            return None
        md_path, meta_path = self._paths(source, doc_id)
        if not (md_path.exists() and meta_path.exists()):
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            mode = meta.pop("mode", None)
            text = md_path.read_text(encoding="utf-8")
            doc = DecisionDocument(
                source=source,
                doc_id=doc_id,
                url=meta.get("url"),
                mime_type=meta.get("mime_type"),
                markdown=text,
            )
            doc.total_chars = len(text)
            return doc
        except (OSError, ValueError):
            return None

    def put(self, doc: DecisionDocument) -> None:
        if not self.enabled:
            return
        md_path, meta_path = self._paths(doc.source, doc.doc_id)
        md_path.write_text(doc.markdown, encoding="utf-8")
        meta_path.write_text(
            json.dumps(
                {
                    "url": doc.url,
                    "mime_type": doc.mime_type,
                    "source": doc.source,
                    "doc_id": doc.doc_id,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
