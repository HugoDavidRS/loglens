"""Resumen de un conjunto de registros calculado en una sola pasada."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from .models import Record


def percentile(sorted_values: list[float], q: float) -> float | None:
    """Percentil con interpolación lineal (mismo criterio que ``numpy.percentile``)."""
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * q / 100
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return sorted_values[low]
    fraction = position - low
    return sorted_values[low] + (sorted_values[high] - sorted_values[low]) * fraction


def pairs(items: list[tuple[str, int]]) -> list[dict[str, object]]:
    """``[("/a", 3)]`` -> ``[{"key": "/a", "count": 3}]`` (más claro en JSON)."""
    return [{"key": key, "count": count} for key, count in items]


@dataclass
class Summary:
    total: int = 0
    errors: int = 0
    first: datetime | None = None
    last: datetime | None = None
    levels: Counter[str] = field(default_factory=Counter)
    status_classes: Counter[str] = field(default_factory=Counter)
    statuses: Counter[int] = field(default_factory=Counter)
    paths: Counter[str] = field(default_factory=Counter)
    ips: Counter[str] = field(default_factory=Counter)
    methods: Counter[str] = field(default_factory=Counter)
    error_paths: Counter[str] = field(default_factory=Counter)
    per_minute: Counter[datetime] = field(default_factory=Counter)
    latencies: list[float] = field(default_factory=list)
    bytes_sent: int = 0

    def add(self, record: Record) -> None:
        self.total += 1
        if record.is_error:
            self.errors += 1
            if record.path:
                self.error_paths[record.path] += 1
        if record.timestamp is not None:
            ts = record.timestamp
            if self.first is None or ts < self.first:
                self.first = ts
            if self.last is None or ts > self.last:
                self.last = ts
            self.per_minute[ts.replace(second=0, microsecond=0)] += 1
        if record.level:
            self.levels[record.level] += 1
        if record.status is not None:
            self.statuses[record.status] += 1
            self.status_classes[f"{record.status // 100}xx"] += 1
        if record.path:
            self.paths[record.path] += 1
        if record.ip:
            self.ips[record.ip] += 1
        if record.method:
            self.methods[record.method] += 1
        if record.latency_ms is not None:
            self.latencies.append(record.latency_ms)
        if record.size:
            self.bytes_sent += record.size

    @property
    def error_rate(self) -> float:
        return self.errors / self.total if self.total else 0.0

    @property
    def duration_seconds(self) -> float:
        if self.first is None or self.last is None:
            return 0.0
        return (self.last - self.first).total_seconds()

    @property
    def peak_minute(self) -> tuple[datetime, int] | None:
        if not self.per_minute:
            return None
        return max(self.per_minute.items(), key=lambda item: (item[1], item[0]))

    @property
    def avg_per_minute(self) -> float:
        if not self.per_minute:
            return 0.0
        minutes = max(self.duration_seconds / 60, 1.0)
        return sum(self.per_minute.values()) / minutes

    def latency_percentiles(self) -> dict[str, float | None]:
        values = sorted(self.latencies)
        return {name: percentile(values, q) for name, q in (("p50", 50), ("p90", 90), ("p99", 99))}

    def to_dict(self, top: int = 10) -> dict[str, object]:
        """Versión serializable a JSON (para ``--json`` y los reportes)."""
        peak = self.peak_minute
        return {
            "total": self.total,
            "errors": self.errors,
            "error_rate": round(self.error_rate, 6),
            "first": self.first.isoformat() if self.first else None,
            "last": self.last.isoformat() if self.last else None,
            "duration_seconds": self.duration_seconds,
            "avg_per_minute": round(self.avg_per_minute, 3),
            "peak_minute": {"minute": peak[0].isoformat(), "count": peak[1]} if peak else None,
            "levels": dict(self.levels.most_common()),
            "status_classes": dict(sorted(self.status_classes.items())),
            "methods": dict(self.methods.most_common()),
            "latency_ms": {
                k: None if v is None else round(v, 3) for k, v in self.latency_percentiles().items()
            },
            "bytes_sent": self.bytes_sent,
            "top_paths": pairs(self.paths.most_common(top)),
            "top_ips": pairs(self.ips.most_common(top)),
            "top_error_paths": pairs(self.error_paths.most_common(top)),
        }


def summarize(records: Iterable[Record]) -> Summary:
    summary = Summary()
    for record in records:
        summary.add(record)
    return summary
