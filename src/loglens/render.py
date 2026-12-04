"""Salida en terminal con Rich."""

from __future__ import annotations

from datetime import timedelta

from rich import box
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .anomaly import Bucket, Incident
from .parsers import ParseStats
from .stats import Summary
from .top import Group as TopGroup

BLOCKS = " ▁▂▃▄▅▆▇█"
LABELS = {
    "path": "Ruta",
    "ip": "IP",
    "status": "Estado",
    "method": "Método",
    "level": "Nivel",
    "minute": "Minuto",
    "hour": "Hora",
    "logger": "Logger",
}


def human_bytes(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def human_duration(seconds: float) -> str:
    seconds = int(seconds)
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{days}d"] if days else []
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    if not days:
        parts.append(f"{secs}s")
    return " ".join(parts)


def sparkline(values: list[int], width: int = 60) -> str:
    """Mini gráfica de barras con bloques Unicode, reescalada a ``width`` columnas."""
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        values = [
            max(values[int(i * step) : max(int((i + 1) * step), int(i * step) + 1)])
            for i in range(width)
        ]
    top = max(values) or 1
    return "".join(BLOCKS[round(v / top * (len(BLOCKS) - 1))] for v in values)


def _counter_table(
    title: str, column: str, rows: list[tuple[str, int]] | list[tuple[int, int]], total: int
) -> Table:
    table = Table(
        title=title, box=box.SIMPLE_HEAVY, title_justify="left", expand=True, title_style="bold"
    )
    table.add_column(column, overflow="fold")
    table.add_column("Total", justify="right")
    table.add_column("%", justify="right", style="dim")
    for key, count in rows:
        table.add_row(str(key), f"{count:,}", f"{count / total * 100:.1f}" if total else "-")
    return table


def render_summary(
    console: Console, summary: Summary, fmt: str, source: str, parse: ParseStats, top: int = 5
) -> None:
    if summary.total == 0:
        console.print("[yellow]No se encontró ningún registro válido.[/]")
        return

    rate = summary.error_rate * 100
    rate_style = "red" if rate >= 5 else "yellow" if rate >= 1 else "green"
    head = Table.grid(padding=(0, 3))
    head.add_column(style="bold cyan")
    head.add_column()
    head.add_row("Archivo", f"{source}  [dim]({fmt})[/]")
    head.add_row(
        "Registros",
        f"{summary.total:,}"
        + (f"  [dim]{parse.skipped:,} líneas ignoradas[/]" if parse.skipped else ""),
    )
    if summary.first and summary.last:
        head.add_row(
            "Periodo",
            f"{summary.first:%Y-%m-%d %H:%M:%S} → {summary.last:%Y-%m-%d %H:%M:%S}"
            f"  [dim]({human_duration(summary.duration_seconds)})[/]",
        )
    head.add_row("Errores", f"[{rate_style}]{summary.errors:,} ({rate:.2f} %)[/]")
    if summary.per_minute:
        peak = summary.peak_minute
        assert peak is not None
        head.add_row(
            "Ritmo",
            f"{summary.avg_per_minute:,.1f}/min promedio · pico {peak[1]:,}/min "
            f"a las {peak[0]:%H:%M}",
        )
    lat = summary.latency_percentiles()
    if lat["p50"] is not None:
        head.add_row(
            "Latencia",
            f"p50 {lat['p50']:,.0f} ms · p90 {lat['p90']:,.0f} ms · p99 {lat['p99']:,.0f} ms",
        )
    if summary.bytes_sent:
        head.add_row("Enviado", human_bytes(summary.bytes_sent))

    parts: list[Table | Text] = [head]
    if len(summary.per_minute) > 1:
        assert summary.first is not None and summary.last is not None
        start = summary.first.replace(second=0, microsecond=0)
        minutes = int((summary.last - start).total_seconds() // 60) + 1
        series = [summary.per_minute.get(start + timedelta(minutes=i), 0) for i in range(minutes)]
        parts.append(
            Text.assemble(("\nActividad por minuto\n", "bold"), (sparkline(series), "cyan"))
        )
    console.print(Panel(Group(*parts), title="[bold]loglens · resumen[/]", border_style="cyan"))

    tables: list[Table] = []
    if summary.status_classes:
        tables.append(
            _counter_table(
                "Códigos HTTP", "Clase", sorted(summary.status_classes.items()), summary.total
            )
        )
    if summary.levels:
        tables.append(
            _counter_table("Niveles", "Nivel", summary.levels.most_common(), summary.total)
        )
    if summary.paths:
        tables.append(
            _counter_table(
                f"Top {top} rutas", "Ruta", summary.paths.most_common(top), summary.total
            )
        )
    if summary.error_paths:
        tables.append(
            _counter_table(
                f"Top {top} rutas con error",
                "Ruta",
                summary.error_paths.most_common(top),
                summary.errors,
            )
        )
    if summary.ips:
        tables.append(
            _counter_table(f"Top {top} IP", "IP", summary.ips.most_common(top), summary.total)
        )
    grid = Table.grid(expand=True, padding=(0, 2))
    grid.add_column(ratio=1)
    grid.add_column(ratio=1)
    for i in range(0, len(tables), 2):
        grid.add_row(*tables[i : i + 2])
    console.print(grid)


def _ms(value: float | None) -> str:
    return "-" if value is None else f"{value:,.0f}"


def render_top(console: Console, groups: list[TopGroup], by: str, metric: str) -> None:
    if not groups:
        console.print("[yellow]Ningún registro coincide.[/]")
        return
    table = Table(
        title=f"Top {len(groups)} por {LABELS.get(by, by).lower()} · orden: {metric}",
        box=box.ROUNDED,
        title_justify="left",
        title_style="bold",
        header_style="bold cyan",
    )
    table.add_column("#", justify="right", style="dim")
    table.add_column(LABELS.get(by, by), overflow="fold")
    table.add_column("Total", justify="right")
    table.add_column("Errores", justify="right")
    table.add_column("% error", justify="right")
    has_latency = any(g.latencies for g in groups)
    if has_latency:
        for name in ("p50", "p95", "p99"):
            table.add_column(f"{name} ms", justify="right")
    for i, g in enumerate(groups, start=1):
        rate = g.error_rate * 100
        style = "red" if rate >= 5 else "yellow" if rate >= 1 else ""
        row = [
            str(i),
            g.key,
            f"{g.count:,}",
            f"{g.errors:,}",
            f"[{style}]{rate:.1f}[/]" if style else f"{rate:.1f}",
        ]
        if has_latency:
            row += [_ms(g.latency(50)), _ms(g.latency(95)), _ms(g.latency(99))]
        table.add_row(*row)
    console.print(table)


def _signal_value(value: float, signal: str) -> str:
    return f"{value:,.0f} ms" if signal == "latency" else f"{value:,.0f}"


def render_spikes(
    console: Console, buckets: list[Bucket], incidents: list[Incident], signal: str, bucket: str
) -> None:
    names = {"errors": "errores", "requests": "peticiones", "latency": "latencia p95"}
    if not buckets:
        console.print("[yellow]No hay registros con fecha para analizar.[/]")
        return
    values = [b.value(signal) or 0.0 for b in buckets]
    hot = {i for i, b in enumerate(buckets) for inc in incidents if inc.start <= b.start < inc.end}
    width = min(len(values), 100)
    step = len(values) / width
    line = Text()
    top_value = max(values) or 1
    for col in range(width):
        idx = range(int(col * step), max(int((col + 1) * step), int(col * step) + 1))
        v = max(values[i] for i in idx)
        char = BLOCKS[round(v / top_value * (len(BLOCKS) - 1))]
        line.append(char, style="bold red" if any(i in hot for i in idx) else "cyan")
    console.print(
        Panel(
            Group(
                Text.assemble(
                    (f"{names[signal].capitalize()} por intervalo de {bucket} ", "bold"),
                    (f"{buckets[0].start:%H:%M} → {buckets[-1].start:%H:%M}", "dim"),
                ),
                line,
            ),
            title="[bold]loglens · picos[/]",
            border_style="red" if incidents else "green",
        )
    )
    if not incidents:
        console.print("[green]Sin picos: todo dentro de lo normal.[/]")
        return
    table = Table(
        box=box.ROUNDED,
        header_style="bold red",
        title_justify="left",
        title=f"{len(incidents)} incidente(s) detectado(s)",
        title_style="bold",
    )
    table.add_column("#", justify="right", style="dim")
    table.add_column("Inicio → fin")
    table.add_column("Duración", justify="right")
    table.add_column("Pico", justify="right")
    table.add_column("Normal", justify="right", style="dim")
    table.add_column("z", justify="right")
    table.add_column("Errores", justify="right")
    table.add_column("Causa probable", overflow="fold")
    for n, inc in enumerate(incidents, start=1):
        cause = ", ".join(f"{p} ({c})" for p, c in inc.top_paths[:2]) or ", ".join(
            f"{m} ({c})" for m, c in inc.top_messages[:1]
        )
        table.add_row(
            str(n),
            f"{inc.start:%Y-%m-%d %H:%M} → {inc.end:%H:%M}",
            human_duration(inc.duration.total_seconds()),
            f"[bold]{_signal_value(inc.peak, signal)}[/]",
            _signal_value(inc.baseline, signal),
            f"{inc.score:.1f}",
            f"{inc.errors:,}",
            cause or "-",
        )
    console.print(table)
