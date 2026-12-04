"""Lectores de formatos de log y detección automática del formato.

Cada lector recibe un iterable de líneas y produce :class:`~loglens.models.Record`.
Las líneas que no encajan se cuentan en ``ParseStats`` en lugar de detener el análisis:
en logs reales siempre hay basura (líneas cortadas, trazas multilínea, etc.).
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Protocol

from .models import Record, normalize_level
from .timeparse import parse_timestamp

FORMATS = ("access", "app", "jsonl", "csv")

# Nombres de columna/campo que se aceptan para cada atributo de Record.
FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": ("timestamp", "time", "@timestamp", "ts", "datetime", "date", "fecha"),
    "level": ("level", "severity", "loglevel", "log_level", "lvl", "nivel"),
    "status": ("status", "status_code", "statuscode", "http_status", "code", "estado"),
    "method": ("method", "http_method", "verb", "metodo"),
    "path": ("path", "url", "uri", "endpoint", "request_path", "ruta"),
    "ip": ("ip", "client_ip", "remote_addr", "remote_ip", "clientip", "host"),
    "latency_ms": (
        "latency_ms",
        "duration_ms",
        "response_time_ms",
        "elapsed_ms",
        "latency",
        "duration",
        "response_time",
        "request_time",
        "latencia_ms",
    ),
    "size": ("size", "bytes", "body_bytes_sent", "response_size", "tamano"),
    "message": ("message", "msg", "text", "log", "event", "mensaje"),
}

# Common/Combined Log Format, con tiempo de respuesta opcional al final (nginx $request_time).
ACCESS_RE = re.compile(
    r"^(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: [^"]*)?" '
    r"(?P<status>\d{3}) (?P<size>\d+|-)"
    r'(?: "[^"]*" "[^"]*")?'
    r"(?: (?P<rt>\d+(?:\.\d+)?))?\s*$"
)

# 2026-12-01 10:00:00,123 ERROR [modulo] mensaje   |   2026-12-01T10:00:00Z [WARN] mensaje
APP_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
    r"\s+\[?(?P<level>[A-Za-z]+)\]?\s*(?:\[(?P<logger>[^\]]+)\]\s*)?[-:]?\s*(?P<msg>.*)$"
)


@dataclass(slots=True)
class ParseStats:
    """Cuántas líneas se leyeron y cuántas se descartaron (con ejemplos)."""

    lines: int = 0
    skipped: int = 0
    samples: list[str] = field(default_factory=list)

    def skip(self, line: str) -> None:
        self.skipped += 1
        if len(self.samples) < 3:
            self.samples.append(line[:200])


class Parser(Protocol):
    def __call__(self, lines: Iterable[str], stats: ParseStats) -> Iterator[Record]: ...


def _to_int(value: object) -> int | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        return int(float(str(value)))
    except ValueError:
        return None


def _to_float(value: object) -> float | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        return float(str(value))
    except ValueError:
        return None


def parse_access(lines: Iterable[str], stats: ParseStats) -> Iterator[Record]:
    """Logs de acceso de Nginx/Apache (Common o Combined Log Format)."""
    for line in lines:
        stats.lines += 1
        match = ACCESS_RE.match(line.rstrip("\r\n"))
        if not match:
            if line.strip():
                stats.skip(line)
            continue
        rt = match.group("rt")
        yield Record(
            raw=line.rstrip("\r\n"),
            timestamp=parse_timestamp(match.group("ts")),
            status=int(match.group("status")),
            method=match.group("method"),
            path=match.group("path").split("?", 1)[0],
            ip=match.group("ip"),
            size=_to_int(match.group("size")),
            latency_ms=float(rt) * 1000 if rt is not None else None,
        )


def parse_app(lines: Iterable[str], stats: ParseStats) -> Iterator[Record]:
    """Logs de aplicación ``fecha NIVEL [logger] mensaje``.

    Las líneas sin fecha (por ejemplo, un traceback) se anexan al registro anterior.
    """
    current: Record | None = None
    for line in lines:
        stats.lines += 1
        text = line.rstrip("\r\n")
        match = APP_RE.match(text)
        if match:
            if current is not None:
                yield current
            current = Record(
                raw=text,
                timestamp=parse_timestamp(match.group("ts")),
                level=normalize_level(match.group("level")),
                message=match.group("msg"),
            )
            if match.group("logger"):
                current.extra["logger"] = match.group("logger")
        elif current is not None and text.strip():
            current.raw += "\n" + text
        elif text.strip():
            stats.skip(text)
    if current is not None:
        yield current


def _record_from_mapping(row: dict[str, object], raw: str, mapping: dict[str, str]) -> Record:
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}

    def pick(attr: str) -> object:
        if attr in mapping:
            return lowered.get(mapping[attr].lower())
        for alias in FIELD_ALIASES[attr]:
            if alias in lowered and lowered[alias] not in (None, ""):
                return lowered[alias]
        return None

    used = {mapping.get(a, "").lower() for a in FIELD_ALIASES} | {
        alias for aliases in FIELD_ALIASES.values() for alias in aliases
    }
    latency = _to_float(pick("latency_ms"))
    raw_level = pick("level")
    return Record(
        raw=raw,
        timestamp=parse_timestamp(None if (ts := pick("timestamp")) is None else str(ts)),
        level=normalize_level(None if raw_level is None else str(raw_level)),
        status=_to_int(pick("status")),
        method=(str(m).upper() if (m := pick("method")) else None),
        path=(str(p).split("?", 1)[0] if (p := pick("path")) else None),
        ip=(str(i) if (i := pick("ip")) else None),
        latency_ms=latency,
        size=_to_int(pick("size")),
        message=(str(msg) if (msg := pick("message")) is not None else None),
        extra={k: str(v) for k, v in lowered.items() if k not in used and v not in (None, "")},
    )


def parse_jsonl(
    lines: Iterable[str], stats: ParseStats, mapping: dict[str, str] | None = None
) -> Iterator[Record]:
    """JSON Lines: un objeto JSON por línea (formato típico de logs estructurados)."""
    for line in lines:
        stats.lines += 1
        text = line.strip()
        if not text:
            continue
        try:
            row = json.loads(text)
        except json.JSONDecodeError:
            stats.skip(text)
            continue
        if not isinstance(row, dict):
            stats.skip(text)
            continue
        yield _record_from_mapping(row, text, mapping or {})


def parse_csv(
    lines: Iterable[str], stats: ParseStats, mapping: dict[str, str] | None = None
) -> Iterator[Record]:
    """CSV con encabezado. Detecta el separador (``,`` ``;`` ``\\t`` ``|``)."""
    iterator = iter(lines)
    head: list[str] = []
    for line in iterator:
        head.append(line)
        if len(head) >= 20:
            break
    if not head:
        return
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(
            "".join(head), delimiters=",;\t|"
        )
    except csv.Error:
        dialect = csv.excel

    def all_lines() -> Iterator[str]:
        yield from head
        yield from iterator

    reader = csv.DictReader(all_lines(), dialect=dialect)
    for row in reader:
        stats.lines += 1
        if None in row or not any(row.values()):
            stats.skip(",".join(str(v) for v in row.values()))
            continue
        raw = dialect.delimiter.join("" if v is None else str(v) for v in row.values())
        yield _record_from_mapping(dict(row), raw, mapping or {})
    stats.lines += 1  # encabezado


def detect_format(sample: list[str], filename: str = "") -> str:
    """Adivina el formato con el nombre del archivo y las primeras líneas."""
    name = filename.lower().removesuffix(".gz")
    if name.endswith((".jsonl", ".ndjson")):
        return "jsonl"
    if name.endswith((".csv", ".tsv")):
        return "csv"

    lines = [s.strip() for s in sample if s.strip()][:20]
    if not lines:
        return "app"
    scores = {
        "jsonl": sum(1 for s in lines if s.startswith("{") and s.endswith("}")),
        "access": sum(1 for s in lines if ACCESS_RE.match(s)),
        "app": sum(1 for s in lines if APP_RE.match(s)),
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] > 0:
        return best
    first = lines[0]
    if any(sep in first for sep in ",;\t|") and len(lines) > 1:
        return "csv"
    return "app"


def open_text(path: str) -> IO[str]:
    """Abre un archivo de texto (``.gz`` incluido) o la entrada estándar con ``-``."""
    if path == "-":
        return io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
    if path.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace", newline="")
    return Path(path).open(encoding="utf-8", errors="replace", newline="")


def read_records(
    path: str,
    fmt: str = "auto",
    mapping: dict[str, str] | None = None,
    stats: ParseStats | None = None,
) -> tuple[str, Iterator[Record], ParseStats]:
    """Abre ``path``, detecta el formato si hace falta y devuelve un iterador perezoso.

    El archivo se lee línea por línea, así que funciona con logs de varios GB.
    """
    stats = stats or ParseStats()
    handle = open_text(path)
    sample: list[str] = []
    for line in handle:
        sample.append(line)
        if len(sample) >= 20:
            break
    if fmt == "auto":
        fmt = detect_format(sample, "" if path == "-" else path)
    if fmt not in FORMATS:
        handle.close()
        raise ValueError(f"Formato desconocido {fmt!r}. Opciones: auto, {', '.join(FORMATS)}.")

    def lines() -> Iterator[str]:
        try:
            yield from sample
            yield from handle
        finally:
            handle.close()

    if fmt == "access":
        records = parse_access(lines(), stats)
    elif fmt == "app":
        records = parse_app(lines(), stats)
    elif fmt == "jsonl":
        records = parse_jsonl(lines(), stats, mapping)
    else:
        records = parse_csv(lines(), stats, mapping)
    return fmt, records, stats
