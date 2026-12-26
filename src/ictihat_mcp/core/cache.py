"""Karar metinleri için disk cache'i.

Karar metinleri değişmez; her get_document çağrısında kaynağa gitmek yerine
bir kez çekilip saklanır. Semantik indeksin upstream'de yaptığı desenin tüm
belgelere genelleştirilmiş hâli. Anahtar: sha256(source + doc_id).
"""

import hashlib
import json
import os
import uuid
from pathlib import Path

from .models import DecisionDocument


class DocumentCache:
    def __init__(self, cache_dir: Path, *, enabled: bool = True):
        self.dir = cache_dir
        self.enabled = enabled
        if enabled:
            self.dir.mkdir(parents=True, exist_ok=True)

    def _key(self, source: str, doc_id: str) -> str:
        return hashlib.sha256(f"{source}:{doc_id}".encode()).hexdigest()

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
            if meta.get("source") not in (None, source) or meta.get("doc_id") not in (None, doc_id):
                return None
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
        self._atomic_write(md_path, doc.markdown)
        self._atomic_write(
            meta_path,
            json.dumps(
                {
                    "url": doc.url,
                    "mime_type": doc.mime_type,
                    "source": doc.source,
                    "doc_id": doc.doc_id,
                },
                ensure_ascii=False,
            ),
        )

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
