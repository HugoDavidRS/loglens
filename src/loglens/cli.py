"""Punto de entrada de la línea de comandos (``loglens``)."""

from __future__ import annotations

import json
from typing import Annotated

import typer
from rich.console import Console

from . import __version__
from .parsers import FORMATS, read_records
from .render import render_summary
from .stats import summarize

app = typer.Typer(
    name="loglens",
    help="Analiza logs de acceso, logs de aplicación, JSON Lines y CSV desde la terminal.",
    no_args_is_help=True,
    rich_markup_mode="rich",
    add_completion=False,
)
console = Console()
err_console = Console(stderr=True)

FileArg = Annotated[str, typer.Argument(help="Archivo de log (.gz incluido) o '-' para stdin.")]
FormatOpt = Annotated[
    str,
    typer.Option("--format", "-f", help=f"Formato: auto, {', '.join(FORMATS)}."),
]
MapOpt = Annotated[
    list[str] | None,
    typer.Option(
        "--map",
        "-m",
        help="Columna propia para un campo, p. ej. --map timestamp=fecha_hora (CSV/JSONL).",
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


def _open(path: str, fmt: str, mapping: list[str] | None):  # type: ignore[no-untyped-def]
    try:
        return read_records(path, fmt, parse_mapping(mapping))
    except FileNotFoundError:
        err_console.print(f"[red]No existe el archivo:[/] {path}")
        raise typer.Exit(2) from None
    except ValueError as exc:
        err_console.print(f"[red]{exc}[/]")
        raise typer.Exit(2) from None


@app.command()
def summary(
    file: FileArg,
    fmt: FormatOpt = "auto",
    mapping: MapOpt = None,
    top: Annotated[int, typer.Option("--top", "-n", min=1, help="Filas por tabla.")] = 5,
    as_json: Annotated[bool, typer.Option("--json", help="Salida en JSON.")] = False,
) -> None:
    """Resumen general: volumen, errores, latencias y lo más frecuente."""
    detected, records, parse = _open(file, fmt, mapping)
    result = summarize(records)
    if as_json:
        data = result.to_dict(top)
        data["format"] = detected
        data["skipped_lines"] = parse.skipped
        typer.echo(json.dumps(data, ensure_ascii=False, indent=2))
        return
    render_summary(console, result, detected, file, parse, top)
