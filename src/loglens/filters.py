"""Filtros combinables que se aplican a cualquier comando."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from fnmatch import fnmatchcase

from .models import Record

LEVEL_ORDER = ["DEBUG", "INFO", "NOTICE", "WARNING", "ERROR", "CRITICAL", "ALERT", "EMERG", "FATAL"]

Predicate = Callable[[Record], bool]


def _status_class(digit: int) -> Predicate:
    return lambda r: r.status is not None and r.status // 100 == digit


def _status_range(low: int, high: int) -> Predicate:
    return lambda r: r.status is not None and low <= r.status <= high


def parse_status_spec(spec: str) -> Predicate:
    """Convierte ``"5xx"``, ``"404"``, ``"400-499"`` o ``"4xx,5xx"`` en un predicado."""
    checks: list[Predicate] = []
    for raw_part in spec.split(","):
        part = raw_part.strip().lower()
        if re.fullmatch(r"[1-5]xx", part):
            checks.append(_status_class(int(part[0])))
        elif re.fullmatch(r"\d{3}-\d{3}", part):
            low, high = (int(x) for x in part.split("-"))
            if low > high:
                raise ValueError(f"Rango de estado invertido: {raw_part!r}")
            checks.append(_status_range(low, high))
        elif re.fullmatch(r"\d{3}", part):
            checks.append(_status_range(int(part), int(part)))
        else:
            raise ValueError(f"Estado HTTP no válido: {raw_part!r} (usa 5xx, 404 o 400-499)")
    return lambda r: any(check(r) for check in checks)


def level_at_least(minimum: str) -> Predicate:
    """Nivel mínimo: ``warning`` deja pasar WARNING, ERROR, CRITICAL..."""
    wanted = minimum.strip().upper()
    wanted = {"WARN": "WARNING", "ERR": "ERROR"}.get(wanted, wanted)
    if wanted not in LEVEL_ORDER:
        raise ValueError(f"Nivel desconocido {minimum!r}. Opciones: {', '.join(LEVEL_ORDER)}")
    threshold = LEVEL_ORDER.index(wanted)
    return lambda r: r.level in LEVEL_ORDER and LEVEL_ORDER.index(r.level) >= threshold


def _path_matcher(pattern: str) -> Predicate:
    """Comodines de shell (``/api/*``) o texto contenido en la ruta."""
    if any(ch in pattern for ch in "*?["):
        return lambda r: r.path is not None and fnmatchcase(r.path, pattern)
    return lambda r: r.path is not None and pattern in r.path


@dataclass
class Filters:
    since: datetime | None = None
    until: datetime | None = None
    status: str | None = None
    level: str | None = None
    path: str | None = None
    ip: str | None = None
    method: str | None = None
    grep: str | None = None
    ignore_case: bool = False
    errors_only: bool = False
    _predicates: list[Predicate] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        preds = self._predicates
        if self.since is not None:
            since = self.since
            preds.append(lambda r: r.timestamp is not None and r.timestamp >= since)
        if self.until is not None:
            until = self.until
            preds.append(lambda r: r.timestamp is not None and r.timestamp < until)
        if self.status:
            preds.append(parse_status_spec(self.status))
        if self.level:
            preds.append(level_at_least(self.level))
        if self.path:
            preds.append(_path_matcher(self.path))
        if self.ip:
            ip = self.ip
            preds.append(lambda r: r.ip is not None and r.ip.startswith(ip))
        if self.method:
            method = self.method.upper()
            preds.append(lambda r: r.method == method)
        if self.grep:
            try:
                regex = re.compile(self.grep, re.IGNORECASE if self.ignore_case else 0)
            except re.error as exc:
                raise ValueError(f"Expresión regular no válida {self.grep!r}: {exc}") from None
            preds.append(lambda r: regex.search(r.raw) is not None)
        if self.errors_only:
            preds.append(lambda r: r.is_error)

    @property
    def active(self) -> bool:
        return bool(self._predicates)

    def __call__(self, record: Record) -> bool:
        return all(pred(record) for pred in self._predicates)

    def apply(self, records: Iterable[Record]) -> Iterator[Record]:
        if not self._predicates:
            yield from records
            return
        for record in records:
            if self(record):
                yield record
