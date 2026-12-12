"""Ortam değişkenlerinden ayar. Tek yapılandırma noktası; kaynaklar
kendi env ön ekleriyle hız sınırlarını buradan okur."""

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class SourceRate:
    capacity: float = 1.0
    refill_per_s: float = 1 / 3.5  # ~3,5 sn'de bir istek
    max_wait_s: float = 8.0


# Kaynak varsayılanları: burst kapasitesi + ortalama hız + bekleme toleransı.
# Bedesten/Emsal'de ölçülen sınır IP başına ~10 istek/30 sn; burst 3, ortalama
# 1/3,5 sn ile onu aşmadan paralel çağrıların kuyruğa girmesi sağlanır.
_SOURCE_DEFAULTS: dict[str, tuple[float, float, float]] = {
    "bedesten": (3.0, 3.5, 20.0),
    "emsal": (3.0, 3.5, 20.0),
    "aym": (5.0, 1.0, 10.0),
    "kik": (2.0, 2.0, 15.0),
    "sayistay": (2.0, 2.0, 15.0),
}


@dataclass(frozen=True)
class Settings:
    sources: tuple[str, ...] = ("bedesten", "aym", "emsal", "kik")
    request_timeout_s: float = 60.0
    chunk_size: int = 5000
    cache_enabled: bool = True
    cache_dir: Path = field(
        default_factory=lambda: Path(os.getenv("ICTIHAT_CACHE_DIR", Path.home() / ".cache" / "ictihat-mcp" / "documents"))
    )
    rates: dict[str, SourceRate] = field(default_factory=dict)
    source_options: dict[str, dict] = field(default_factory=dict)
    rate_retry_max_s: float = 20.0
    search_cache_ttl_s: float = 300.0
    embedding_backend: str = "lexical"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

    def rate_for(self, source: str) -> SourceRate:
        if source in self.rates:
            return self.rates[source]
        prefix = source.upper()
        d_capacity, d_refill_s, d_max_wait = _SOURCE_DEFAULTS.get(source, (2.0, 2.0, 15.0))
        return SourceRate(
            capacity=_env_float(f"{prefix}_RATE_CAPACITY", d_capacity),
            refill_per_s=1.0 / _env_float(f"{prefix}_RATE_REFILL_S", d_refill_s),
            max_wait_s=_env_float(f"{prefix}_RATE_MAX_WAIT_S", d_max_wait),
        )


def load_settings() -> Settings:
    # Sayıştay adaptörü duruyor ama varsayılan değil: istenirse ICTIHAT_SOURCES'a eklenir.
    raw_sources = os.getenv("ICTIHAT_SOURCES", "bedesten,aym,emsal,kik")
    sources = tuple(s.strip().lower() for s in raw_sources.split(",") if s.strip())
    if not sources:
        sources = ("bedesten", "aym", "emsal", "kik")
    return Settings(
        sources=sources,
        request_timeout_s=_env_float("ICTIHAT_TIMEOUT_S", 60.0),
        chunk_size=_env_int("ICTIHAT_CHUNK_SIZE", 5000),
        cache_enabled=_env_bool("ICTIHAT_CACHE", True),
        rate_retry_max_s=_env_float("ICTIHAT_RATE_WAIT_MAX_S", 20.0),
        search_cache_ttl_s=_env_float("ICTIHAT_SEARCH_CACHE_TTL_S", 300.0),
        embedding_backend=os.getenv("ICTIHAT_EMBEDDING", "lexical").strip().lower() or "lexical",
        embedding_model=os.getenv(
            "ICTIHAT_EMBED_MODEL",
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        ),
        source_options={
            "emsal": {"verify": _env_bool("EMSAL_VERIFY", True)},
        },
    )
