"""Punto de entrada de la línea de comandos (``loglens``)."""

from __future__ import annotations

import csv
import json
import sys
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from . import __version__
from .anomaly import SIGNALS, build_buckets, detect, parse_bucket
from .filters import Filters
from .models import Record
from .parsers import FORMATS, ParseStats, read_records
from .render import render_spikes, render_summary, render_top
from .report import REPORT_FORMATS, build_report, render_report
from .stats import summarize
from .timeparse import parse_moment
from .top import GROUP_KEYS, METRICS, top_groups

app = typer.Typer(
    name="loglens",
    help="Analiza logs de acceso, logs de aplicación, JSON Lines y CSV desde la terminal.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=False,
    pretty_exceptions_show_locals=False,
)
console = Console(highlight=False)
err_console = Console(stderr=True)

FILTERS = "Filtros"

FileArg = Annotated[str, typer.Argument(help="Archivo de log (.gz incluido) o '-' para stdin.")]
FormatOpt = Annotated[
    str, typer.Option("--format", "-f", help=f"Formato: auto, {', '.join(FORMATS)}.")
]
MapOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--map",
        "-m",
        help="Columna propia para un campo, p. ej. --map timestamp=fecha_hora (CSV/JSONL).",
    ),
]
SinceOpt = Annotated[
    str | None,
    typer.Option(
        help="Desde (incluida): fecha ISO o relativa: 15m, 2h, 1d.", rich_help_panel=FILTERS
    ),
]
UntilOpt = Annotated[
    str | None,
    typer.Option(help="Hasta (excluida): fecha ISO o relativa.", rich_help_panel=FILTERS),
]
StatusOpt = Annotated[
    str | None,
    typer.Option(
        "--status", "-s", help="Código HTTP: 5xx, 404, 400-499 o 4xx,5xx.", rich_help_panel=FILTERS
    ),
]
LevelOpt = Annotated[
    str | None,
    typer.Option(
        "--level",
        "-l",
        help="Nivel mínimo: debug, info, warning, error...",
        rich_help_panel=FILTERS,
    ),
]
PathOpt = Annotated[
    str | None,
    typer.Option(
        "--path", "-p", help="Ruta: texto contenido o comodín (/api/*).", rich_help_panel=FILTERS
    ),
]
IpOpt = Annotated[str | None, typer.Option(help="IP o prefijo (10.0.).", rich_help_panel=FILTERS)]
MethodOpt = Annotated[
    str | None, typer.Option(help="Método HTTP (GET, POST...).", rich_help_panel=FILTERS)
]
GrepOpt = Annotated[
    str | None,
    typer.Option(
        "--grep", "-g", help="Expresión regular sobre la línea completa.", rich_help_panel=FILTERS
    ),
]
IgnoreCaseOpt = Annotated[
    bool,
    typer.Option(
        "--ignore-case", "-i", help="--grep sin distinguir mayúsculas.", rich_help_panel=FILTERS
    ),
]
ErrorsOpt = Annotated[
    bool,
    typer.Option(
        "--errors", "-e", help="Solo errores (5xx o nivel ERROR+).", rich_help_panel=FILTERS
    ),
]


def parse_mapping(items: list[str] | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for item in items or []:
        if "=" not in item:
            raise typer.BadParameter(f"{item!r} debe tener la forma campo=columna.")
        key, value = item.split("=", 1)
        mapping[key.strip()] = value.strip()
    return mapping


def fail(message: str) -> typer.Exit:
    err_console.print(f"[red]{message}[/]")
    return typer.Exit(2)


def build_filters(
    since: str | None = None,
    until: str | None = None,
    status: str | None = None,
    level: str | None = None,
    path: str | None = None,
    ip: str | None = None,
    method: str | None = None,
    grep: str | None = None,
    ignore_case: bool = False,
    errors_only: bool = False,
) -> Filters:
    try:
        return Filters(
            since=parse_moment(since) if since else None,
            until=parse_moment(until) if until else None,
            status=status,
            level=level,
            path=path,
            ip=ip,
            method=method,
            grep=grep,
            ignore_case=ignore_case,
            errors_only=errors_only,
        )
    except ValueError as exc:
        raise fail(str(exc)) from None


def load(
    path: str, fmt: str, mapping: list[str] | None, filters: Filters
) -> tuple[str, Iterator[Record], ParseStats]:
    try:
        detected, records, stats = read_records(path, fmt, parse_mapping(mapping))
    except FileNotFoundError:
        raise fail(f"No existe el archivo: {path}") from None
    except ValueError as exc:
        raise fail(str(exc)) from None
    return detected, filters.apply(records), stats


def _version(value: bool) -> None:
    if value:
        console.print(f"loglens {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", "-V", callback=_version, is_eager=True, help="Muestra la versión."
        ),
    ] = False,
) -> None:
    """loglens: entiende tus logs en segundos."""


@app.command()
def summary(
    file: FileArg,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    top: Annotated[int, typer.Option("--top", "-n", min=1, help="Filas por tabla.")] = 5,
    as_json: Annotated[bool, typer.Option("--json", help="Salida en JSON.")] = False,
    since: SinceOpt = None,
    until: UntilOpt = None,
    status: StatusOpt = None,
    level: LevelOpt = None,
    path: PathOpt = None,
    ip: IpOpt = None,
    method: MethodOpt = None,
    grep: GrepOpt = None,
    ignore_case: IgnoreCaseOpt = False,
    errors: ErrorsOpt = False,
) -> None:
    """Resumen general: volumen, errores, latencias y lo más frecuente."""
    filters = build_filters(
        since, until, status, level, path, ip, method, grep, ignore_case, errors
    )
    detected, records, parse = load(file, fmt, mapping, filters)
    result = summarize(records)
    if as_json:
        data = result.to_dict(top)
        data["format"] = detected
        data["skipped_lines"] = parse.skipped
        typer.echo(json.dumps(data, ensure_ascii=False, indent=2))
        return
    render_summary(console, result, detected, file, parse, top)


@app.command()
def top(
    file: FileArg,
    by: Annotated[
        str,
        typer.Option(
            "--by",
            "-b",
            help=f"Agrupar por: {', '.join(GROUP_KEYS)} o cualquier columna extra del CSV/JSONL.",
        ),
    ] = "path",
    metric: Annotated[
        str, typer.Option("--sort", help=f"Ordenar por: {', '.join(METRICS)}.")
    ] = "count",
    limit: Annotated[int, typer.Option("--limit", "-n", min=1, help="Cuántas filas.")] = 10,
    min_count: Annotated[
        int, typer.Option("--min-count", min=1, help="Ignora grupos con menos registros.")
    ] = 1,
    as_json: Annotated[bool, typer.Option("--json", help="Salida en JSON.")] = False,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    since: SinceOpt = None,
    until: UntilOpt = None,
    status: StatusOpt = None,
    level: LevelOpt = None,
    path: PathOpt = None,
    ip: IpOpt = None,
    method: MethodOpt = None,
    grep: GrepOpt = None,
    ignore_case: IgnoreCaseOpt = False,
    errors: ErrorsOpt = False,
) -> None:
    """Lo más frecuente, lo más lento o lo que más falla, agrupado por un campo."""
    filters = build_filters(
        since, until, status, level, path, ip, method, grep, ignore_case, errors
    )
    _, records, _ = load(file, fmt, mapping, filters)
    try:
        groups = top_groups(records, by, metric, limit, min_count)
    except ValueError as exc:
        raise fail(str(exc)) from None
    if as_json:
        typer.echo(json.dumps([g.to_dict() for g in groups], ensure_ascii=False, indent=2))
        return
    render_top(console, groups, by, metric)


@app.command("filter")
def filter_(
    file: FileArg,
    output: Annotated[
        str, typer.Option("--output", "-o", help="raw (línea original), json o csv.")
    ] = "raw",
    limit: Annotated[
        int | None, typer.Option("--limit", "-n", min=1, help="Máximo de registros.")
    ] = None,
    count: Annotated[bool, typer.Option("--count", "-c", help="Solo cuenta.")] = False,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    since: SinceOpt = None,
    until: UntilOpt = None,
    status: StatusOpt = None,
    level: LevelOpt = None,
    path: PathOpt = None,
    ip: IpOpt = None,
    method: MethodOpt = None,
    grep: GrepOpt = None,
    ignore_case: IgnoreCaseOpt = False,
    errors: ErrorsOpt = False,
) -> None:
    """Muestra solo los registros que cumplen los filtros (como grep, pero entiende el log)."""
    if output not in ("raw", "json", "csv"):
        raise fail(f"Salida desconocida {output!r}. Opciones: raw, json, csv.")
    filters = build_filters(
        since, until, status, level, path, ip, method, grep, ignore_case, errors
    )
    _, records, _ = load(file, fmt, mapping, filters)
    if count:
        typer.echo(sum(1 for _ in records))
        return
    fields = [
        "timestamp",
        "level",
        "status",
        "method",
        "path",
        "ip",
        "latency_ms",
        "size",
        "message",
    ]
    writer = (
        csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        if output == "csv"
        else None
    )
    if writer:
        writer.writeheader()
    for shown, record in enumerate(records, start=1):
        if output == "raw":
            typer.echo(record.raw)
        else:
            data = asdict(record)
            data["timestamp"] = record.timestamp.isoformat() if record.timestamp else None
            if writer:
                writer.writerow(data)
            else:
                data.pop("raw")
                typer.echo(json.dumps(data, ensure_ascii=False))
        if limit is not None and shown >= limit:
            break


@app.command()
def spikes(
    file: FileArg,
    signal: Annotated[
        str, typer.Option("--signal", help=f"Qué vigilar: {', '.join(SIGNALS)} (p95).")
    ] = "errors",
    bucket: Annotated[
        str, typer.Option("--bucket", "-b", help="Intervalo: 30s, 1m, 5m, 1h.")
    ] = "1m",
    threshold: Annotated[
        float, typer.Option("--threshold", "-t", min=0.5, help="Sensibilidad (z robusto).")
    ] = 4.0,
    baseline: Annotated[
        int, typer.Option(min=3, help="Intervalos anteriores que forman la línea base.")
    ] = 30,
    min_value: Annotated[
        float, typer.Option(min=0, help="Valor mínimo para considerar un pico.")
    ] = 3,
    fail_on_spike: Annotated[
        bool, typer.Option("--fail", help="Termina con código 1 si hay incidentes (cron/CI).")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Salida en JSON.")] = False,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    since: SinceOpt = None,
    until: UntilOpt = None,
    status: StatusOpt = None,
    level: LevelOpt = None,
    path: PathOpt = None,
    ip: IpOpt = None,
    method: MethodOpt = None,
    grep: GrepOpt = None,
    ignore_case: IgnoreCaseOpt = False,
) -> None:
    """Detecta picos de errores, tráfico o latencia y los agrupa en incidentes."""
    try:
        step = parse_bucket(bucket)
    except ValueError as exc:
        raise fail(str(exc)) from None
    filters = build_filters(since, until, status, level, path, ip, method, grep, ignore_case)
    _, records, _ = load(file, fmt, mapping, filters)
    series = build_buckets(records, step)
    try:
        incidents = detect(series, signal, threshold, baseline, min_value=min_value)
    except ValueError as exc:
        raise fail(str(exc)) from None
    if as_json:
        typer.echo(json.dumps([i.to_dict() for i in incidents], ensure_ascii=False, indent=2))
    else:
        render_spikes(console, series, incidents, signal, bucket)
    if fail_on_spike and incidents:
        raise typer.Exit(1)


@app.command()
def report(
    file: FileArg,
    output: Annotated[
        Path,
        typer.Option(
            "--output", "-o", help="Archivo de salida: .html, .md o .json (según la extensión)."
        ),
    ] = Path("reporte.html"),
    bucket: Annotated[str, typer.Option("--bucket", "-b", help="Intervalo de la gráfica.")] = "1m",
    top: Annotated[int, typer.Option("--top", "-n", min=1, help="Filas por tabla.")] = 10,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    since: SinceOpt = None,
    until: UntilOpt = None,
    status: StatusOpt = None,
    level: LevelOpt = None,
    path: PathOpt = None,
    ip: IpOpt = None,
    method: MethodOpt = None,
    grep: GrepOpt = None,
    ignore_case: IgnoreCaseOpt = False,
) -> None:
    """Genera un reporte autocontenido (HTML, Markdown o JSON) para compartir."""
    kind = output.suffix.lower().lstrip(".")
    kind = {"htm": "html", "markdown": "md"}.get(kind, kind)
    if kind not in REPORT_FORMATS:
        raise fail(f"Extensión no soportada {output.suffix!r}. Usa .html, .md o .json.")
    try:
        step = parse_bucket(bucket)
    except ValueError as exc:
        raise fail(str(exc)) from None
    filters = build_filters(since, until, status, level, path, ip, method, grep, ignore_case)
    detected, records, _ = load(file, fmt, mapping, filters)
    data = build_report(records, Path(file).name if file != "-" else "stdin", detected, step, top)
    output.write_text(render_report(data, kind), encoding="utf-8")
    console.print(
        f"[green]✓[/] Reporte guardado en [bold]{output}[/] "
        f"({data.summary.total:,} registros, {len(data.incidents)} incidente(s))."
    )
