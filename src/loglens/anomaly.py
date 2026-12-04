"""Detección de picos (incidentes) con una línea base robusta.

Para cada intervalo de tiempo se compara el valor con los ``baseline`` intervalos
anteriores usando la mediana y la desviación absoluta mediana (MAD) en lugar de la
media y la desviación estándar. Así un incidente no "infla" su propia línea base y
unos cuantos valores raros no esconden el siguiente pico.

    z robusto = 0.6745 · (x - mediana) / MAD

Los intervalos consecutivos marcados se agrupan en un solo incidente.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .models import Record
from .stats import pairs, percentile

SIGNALS = ("errors", "requests", "latency")
_UNITS = {"s": 1, "m": 60, "h": 3600}
MIN_LATENCY_SAMPLES = 5


def parse_bucket(text: str) -> timedelta:
    """``30s``, ``1m``, ``5m``, ``1h``..."""
    value = text.strip().lower()
    if len(value) < 2 or value[-1] not in _UNITS or not value[:-1].isdigit():
        raise ValueError(f"Intervalo no válido {text!r}. Ejemplos: 30s, 1m, 5m, 1h.")
    seconds = int(value[:-1]) * _UNITS[value[-1]]
    if seconds <= 0:
        raise ValueError("El intervalo debe ser mayor que cero.")
    return timedelta(seconds=seconds)


def floor_time(ts: datetime, bucket: timedelta) -> datetime:
    epoch = datetime(1970, 1, 1)
    step = int(bucket.total_seconds())
    return epoch + timedelta(seconds=int((ts - epoch).total_seconds()) // step * step)


@dataclass
class Bucket:
    start: datetime
    requests: int = 0
    errors: int = 0
    latencies: list[float] = field(default_factory=list)
    paths: Counter[str] = field(default_factory=Counter)
    messages: Counter[str] = field(default_factory=Counter)

    def value(self, signal: str) -> float | None:
        """Valor de la señal; ``None`` si hay muy pocas latencias para un p95 fiable."""
        if signal == "errors":
            return self.errors
        if signal == "requests":
            return self.requests
        if len(self.latencies) < MIN_LATENCY_SAMPLES:
            return None
        return percentile(sorted(self.latencies), 95)


@dataclass
class Incident:
    start: datetime
    end: datetime
    signal: str
    peak: float
    peak_at: datetime
    baseline: float
    score: float
    requests: int
    errors: int
    top_paths: list[tuple[str, int]]
    top_messages: list[tuple[str, int]]

    @property
    def duration(self) -> timedelta:
        return self.end - self.start

    def to_dict(self) -> dict[str, object]:
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "duration_seconds": self.duration.total_seconds(),
            "signal": self.signal,
            "peak": round(self.peak, 3),
            "peak_at": self.peak_at.isoformat(),
            "baseline": round(self.baseline, 3),
            "score": round(self.score, 2),
            "requests": self.requests,
            "errors": self.errors,
            "top_paths": pairs(self.top_paths),
            "top_messages": pairs(self.top_messages),
        }


def build_buckets(records: Iterable[Record], bucket: timedelta) -> list[Bucket]:
    """Agrupa por intervalo y rellena con ceros los intervalos sin actividad."""
    by_start: dict[datetime, Bucket] = {}
    for record in records:
        if record.timestamp is None:
            continue
        start = floor_time(record.timestamp, bucket)
        b = by_start.get(start)
        if b is None:
            b = by_start[start] = Bucket(start)
        b.requests += 1
        if record.latency_ms is not None:
            b.latencies.append(record.latency_ms)
        if record.is_error:
            b.errors += 1
            if record.path:
                b.paths[record.path] += 1
            if record.message:
                b.messages[record.message[:120]] += 1
    if not by_start:
        return []
    first, last = min(by_start), max(by_start)
    series: list[Bucket] = []
    current = first
    while current <= last:
        series.append(by_start.get(current) or Bucket(current))
        current += bucket
    return series


def robust_score(value: float, history: list[float], signal: str) -> tuple[float, float]:
    """Devuelve (z robusto, mediana) de ``value`` frente a ``history``.

    La escala nunca baja de un mínimo razonable para no disparar alertas cuando la
    historia es casi constante (MAD = 0):

    - conteos: raíz de la mediana (ruido esperado de un proceso de Poisson) o 1;
    - latencia: 25 % de la mediana o 10 ms.
    """
    median = statistics.median(history)
    mad = statistics.median(abs(x - median) for x in history)
    floor = max(0.25 * median, 10.0) if signal == "latency" else max(median**0.5, 1.0)
    scale = max(mad / 0.6745, floor)
    return (value - median) / scale, median


def detect(
    buckets: list[Bucket],
    signal: str = "errors",
    threshold: float = 4.0,
    baseline: int = 30,
    min_history: int = 5,
    min_value: float = 3,
    merge_gap: int = 2,
) -> list[Incident]:
    """Marca los intervalos anómalos y los agrupa en incidentes.

    Dos intervalos marcados separados por ``merge_gap`` intervalos normales o menos
    se consideran el mismo incidente (un minuto "tranquilo" a mitad de una caída no
    la parte en dos).
    """
    if signal not in SIGNALS:
        raise ValueError(f"Señal desconocida {signal!r}. Opciones: {', '.join(SIGNALS)}")
    values = [b.value(signal) for b in buckets]
    flagged: list[tuple[int, float, float]] = []  # (índice, z, mediana)
    normal: list[float] = []  # historial sin los intervalos ya marcados
    for i, value in enumerate(values):
        if value is None:
            continue
        history = normal[-baseline:]
        if len(history) >= min_history:
            z, median = robust_score(value, history, signal)
            if z >= threshold and value >= min_value:
                flagged.append((i, z, median))
                continue
        normal.append(value)

    incidents: list[Incident] = []
    group: list[tuple[int, float, float]] = []
    sentinel = (len(values) + merge_gap + 2, 0.0, 0.0)  # cierra el último grupo
    for item in [*flagged, sentinel]:
        if group and item[0] - group[-1][0] > merge_gap + 1:
            incidents.append(_make_incident(buckets, values, group, signal))
            group = []
        group.append(item)
    return incidents


def _make_incident(
    buckets: list[Bucket],
    values: list[float | None],
    group: list[tuple[int, float, float]],
    signal: str,
) -> Incident:
    first, last = group[0][0], group[-1][0]
    span = buckets[first : last + 1]
    step = buckets[1].start - buckets[0].start if len(buckets) > 1 else timedelta(minutes=1)
    peak_index = max(group, key=lambda g: values[g[0]] or 0.0)[0]
    paths: Counter[str] = Counter()
    messages: Counter[str] = Counter()
    for b in span:
        paths.update(b.paths)
        messages.update(b.messages)
    return Incident(
        start=span[0].start,
        end=span[-1].start + step,
        signal=signal,
        peak=values[peak_index] or 0.0,
        peak_at=buckets[peak_index].start,
        baseline=group[0][2],
        score=max(z for _, z, _ in group),
        requests=sum(b.requests for b in span),
        errors=sum(b.errors for b in span),
        top_paths=paths.most_common(3),
        top_messages=messages.most_common(3),
    )
