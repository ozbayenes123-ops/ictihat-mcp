"""Ortak hata taksonomisi. Kaynak katmanları bunları fırlatır; tools katmanı
MCP araç hatasına çevirir. Böylece her istemci kendi *RateLimited sınıfını
tanımlamak zorunda kalmaz (upstream yargi-mcp'nin kopya deseni buydu)."""


class IctihatError(Exception):
    """Tüm ictihat-mcp hatalarının kökü."""

    code = "ictihat_error"

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class RateLimited(IctihatError):
    """Yerel token bucket aşıldı ya da kaynak 429 döndü."""

    code = "rate_limited"

    def __init__(self, message: str, *, retry_after_s: float | None = None, source: str = ""):
        super().__init__(message)
        self.retry_after_s = retry_after_s
        self.source = source


class UpstreamError(IctihatError):
    """Kaynak API beklenmedik yanıt verdi (5xx, bozuk JSON vb.)."""

    code = "upstream_error"

    def __init__(self, message: str, *, status: int | None = None, source: str = ""):
        super().__init__(message)
        self.status = status
        self.source = source


class NotFound(IctihatError):
    """İstenen belge bulunamadı."""

    code = "not_found"
