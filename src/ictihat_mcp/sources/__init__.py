"""Kaynak kayıt defteri: manifest. Yeni kaynak eklemek = buraya bir satır
+ sources/ altına adaptör sınıfı. Açık kaynaklar ICTIHAT_SOURCES env'iyle
seçilir; kapalı kaynakların tool'ları hiç kaydedilmez."""

from ..config import Settings
from ..core.cache import DocumentCache
from .aym import AymSource
from .bedesten import BedestenSource
from .emsal import EmsalSource
from .kik import KikSource
from .sayistay import SayistaySource

FACTORIES = {
    "bedesten": BedestenSource,
    "aym": AymSource,
    "emsal": EmsalSource,
    "kik": KikSource,
    "sayistay": SayistaySource,
}


def build_sources(settings: Settings, cache: DocumentCache) -> dict[str, object]:
    sources: dict[str, object] = {}
    for name in settings.sources:
        factory = FACTORIES.get(name)
        if factory is None:
            continue
        sources[name] = factory(settings, cache)
    return sources
