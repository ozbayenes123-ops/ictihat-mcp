"""Tool kaydı: manifest'teki her açık kaynak kendi modülünden kaydedilir.
Kapalı kaynakların tool'u yüklenmez (bağlam şişmesi yok)."""

from fastmcp import FastMCP

from ..config import Settings
from . import aym, bedesten, emsal, kik, sayistay, semantic

_REGISTRARS = {
    "bedesten": bedesten.register,
    "aym": aym.register,
    "emsal": emsal.register,
    "kik": kik.register,
    "sayistay": sayistay.register,
}


def register_all(app: FastMCP, sources: dict, settings: Settings) -> list[str]:
    registered: list[str] = []
    for name, source in sources.items():
        registrar = _REGISTRARS.get(name)
        if registrar is None:
            continue
        registrar(app, source, settings.chunk_size)
        registered.append(name)
    if settings.cache_enabled:
        semantic.register(app, settings)
        registered.append("semantik(yerel)")
    return registered
