"""Agrupaciones para ``loglens top``: conteo, errores y latencia por clave."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .models import Record
from .stats import percentile

GROUP_KEYS = ("path", "ip", "status", "method", "level", "minute", "hour", "logger")
METRICS = ("count", "errors", "error_rate", "p50", "p95", "p99", "bytes")


def group_key(record: Record, by: str) -> str | None:
    if by == "minute":
        return f"{record.timestamp:%Y-%m-%d %H:%M}" if record.timestamp else None
    if by == "hour":
        return f"{record.timestamp:%Y-%m-%d %H:00}" if record.timestamp else None
    if by in ("path", "ip", "method", "level"):
        value = getattr(record, by)
        return None if value is None else str(value)
    if by == "status":
        return None if record.status is None else str(record.status)
    return record.extra.get(by)  # columnas extra de CSV/JSONL, o "logger"


@dataclass
class Group:
    key: str
    count: int = 0
    errors: int = 0
    bytes: int = 0
    latencies: list[float] = field(default_factory=list)

    @property
    def error_rate(self) -> float:
        return self.errors / self.count if self.count else 0.0

    def latency(self, q: float) -> float | None:
        return percentile(sorted(self.latencies), q)

    def metric(self, name: str) -> float:
        if name == "count":
            return self.count
        if name == "errors":
            return self.errors
        if name == "error_rate":
            return self.error_rate
        if name == "bytes":
            return self.bytes
        value = self.latency(float(name[1:]))
        return -1.0 if value is None else value

    def to_dict(self) -> dict[str, object]:
        return {
            "key": self.key,
            "count": self.count,
            "errors": self.errors,
            "error_rate": round(self.error_rate, 6),
            "p50_ms": self.latency(50),
            "p95_ms": self.latency(95),
            "p99_ms": self.latency(99),
            "bytes": self.bytes,
        }


def top_groups(
    records: Iterable[Record], by: str, metric: str = "count", limit: int = 10, min_count: int = 1
) -> list[Group]:
    """Agrupa por ``by`` y ordena de mayor a menor según ``metric``."""
    if metric not in METRICS:
        raise ValueError(f"Métrica desconocida {metric!r}. Opciones: {', '.join(METRICS)}")
    groups: dict[str, Group] = {}
    for record in records:
        key = group_key(record, by)
        if key is None:
            continue
        group = groups.get(key)
        if group is None:
            group = groups[key] = Group(key)
        group.count += 1
        group.errors += record.is_error
        group.bytes += record.size or 0
        if record.latency_ms is not None:
            group.latencies.append(record.latency_ms)
    ranked = [g for g in groups.values() if g.count >= min_count]
    ranked.sort(key=lambda g: (-g.metric(metric), -g.count, g.key))
    return ranked[:limit]
