"""Modelo común al que se normaliza cualquier línea de log."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

ERROR_LEVELS = frozenset({"ERROR", "CRITICAL", "FATAL", "ALERT", "EMERG"})
WARNING_LEVELS = frozenset({"WARN", "WARNING"})

_LEVEL_ALIASES = {
    "WARN": "WARNING",
    "ERR": "ERROR",
    "CRIT": "CRITICAL",
    "EMERGENCY": "EMERG",
    "INFORMATION": "INFO",
    "TRACE": "DEBUG",
}


def normalize_level(value: str | None) -> str | None:
    """Pasa un nivel a mayúsculas y unifica alias (``warn`` -> ``WARNING``)."""
    if not value:
        return None
    level = value.strip().upper()
    return _LEVEL_ALIASES.get(level, level) or None


@dataclass(slots=True)
class Record:
    """Una entrada de log ya normalizada.

    Todos los campos son opcionales salvo ``raw``: un CSV puede no traer IP y un
    log de aplicación no trae código HTTP. Los análisis ignoran lo que falta.
    """

    raw: str
    timestamp: datetime | None = None
    level: str | None = None
    status: int | None = None
    method: str | None = None
    path: str | None = None
    ip: str | None = None
    latency_ms: float | None = None
    size: int | None = None
    message: str | None = None
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def is_error(self) -> bool:
        """Un registro es error si es HTTP 5xx o su nivel es ERROR o superior."""
        if self.status is not None and self.status >= 500:
            return True
        return self.level in ERROR_LEVELS

    @property
    def status_class(self) -> str | None:
        """``"2xx"``, ``"4xx"``... o ``None`` si no hay código HTTP."""
        if self.status is None:
            return None
        return f"{self.status // 100}xx"
