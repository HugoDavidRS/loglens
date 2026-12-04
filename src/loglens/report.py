"""Reportes autocontenidos en HTML, Markdown o JSON.

El HTML no carga nada de internet (ni CSS ni JavaScript): la gráfica es SVG en línea,
así que se puede adjuntar a un correo o a un ticket y se ve igual sin conexión.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape

from . import __version__
from .anomaly import Bucket, Incident, build_buckets, detect
from .models import Record
from .stats import Summary
from .top import Group, top_groups

REPORT_FORMATS = ("html", "md", "json")


@dataclass
class ReportData:
    source: str
    fmt: str
    generated: datetime
    summary: Summary
    buckets: list[Bucket]
    incidents: list[Incident]
    top_paths: list[Group]
    slow_paths: list[Group]
    failing_paths: list[Group]

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "format": self.fmt,
            "generated": self.generated.isoformat(timespec="seconds"),
            "loglens": __version__,
            "summary": self.summary.to_dict(),
            "incidents": [i.to_dict() for i in self.incidents],
            "top_paths": [g.to_dict() for g in self.top_paths],
            "slow_paths": [g.to_dict() for g in self.slow_paths],
            "failing_paths": [g.to_dict() for g in self.failing_paths],
        }


def build_report(
    records: Iterable[Record], source: str, fmt: str, bucket: timedelta, top: int = 10
) -> ReportData:
    """Una sola lectura del archivo alimenta resumen, gráfica, incidentes y tops."""
    items = list(records)
    summary = Summary()
    for record in items:
        summary.add(record)
    buckets = build_buckets(items, bucket)
    has_latency = bool(summary.latencies)
    return ReportData(
        source=source,
        fmt=fmt,
        generated=datetime.now(),
        summary=summary,
        buckets=buckets,
        incidents=detect(buckets, "errors"),
        top_paths=top_groups(items, "path", "count", top),
        slow_paths=top_groups(items, "path", "p95", top, min_count=20) if has_latency else [],
        failing_paths=[g for g in top_groups(items, "path", "errors", top) if g.errors],
    )


def _fmt_ms(value: float | None) -> str:
    return "-" if value is None else f"{value:,.0f} ms"


# --------------------------------------------------------------------------- Markdown


def _md(text: str) -> str:
    """Escapa lo que rompería una celda de tabla Markdown."""
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def render_markdown(data: ReportData) -> str:
    s = data.summary
    lat = s.latency_percentiles()
    lines = [
        f"# Reporte de logs: `{_md(data.source)}`",
        "",
        f"Generado el {data.generated:%Y-%m-%d %H:%M} con loglens {__version__} "
        f"(formato `{data.fmt}`).",
        "",
        "## Resumen",
        "",
        "| Indicador | Valor |",
        "| --- | --- |",
        f"| Registros | {s.total:,} |",
    ]
    if s.first and s.last:
        lines.append(f"| Periodo | {s.first:%Y-%m-%d %H:%M:%S} → {s.last:%Y-%m-%d %H:%M:%S} |")
    lines.append(f"| Errores | {s.errors:,} ({s.error_rate * 100:.2f} %) |")
    if s.per_minute:
        lines.append(f"| Promedio por minuto | {s.avg_per_minute:,.1f} |")
    if lat["p50"] is not None:
        lines.append(
            f"| Latencia p50 / p90 / p99 | {_fmt_ms(lat['p50'])} / {_fmt_ms(lat['p90'])} / "
            f"{_fmt_ms(lat['p99'])} |"
        )
    lines += ["", "## Incidentes", ""]
    if data.incidents:
        lines += [
            "| Inicio | Fin | Pico de errores/min | Errores | Causa probable |",
            "| --- | --- | ---: | ---: | --- |",
        ]
        for inc in data.incidents:
            cause = ", ".join(f"`{_md(p)}` ({c})" for p, c in inc.top_paths[:2]) or ", ".join(
                f"{_md(m)} ({c})" for m, c in inc.top_messages[:1]
            )
            lines.append(
                f"| {inc.start:%Y-%m-%d %H:%M} | {inc.end:%H:%M} | {inc.peak:,.0f} | "
                f"{inc.errors:,} | {cause or '-'} |"
            )
    else:
        lines.append("Sin incidentes: la tasa de errores se mantuvo estable.")

    def group_table(title: str, groups: list[Group]) -> None:
        if not groups:
            return
        lines.extend(
            [
                "",
                f"## {title}",
                "",
                "| Ruta | Peticiones | Errores | % error | p95 |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for g in groups:
            lines.append(
                f"| `{_md(g.key)}` | {g.count:,} | {g.errors:,} | {g.error_rate * 100:.1f} | "
                f"{_fmt_ms(g.latency(95))} |"
            )

    group_table("Rutas más visitadas", data.top_paths)
    group_table("Rutas más lentas (p95)", data.slow_paths)
    group_table("Rutas con más errores", data.failing_paths)
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------------------- HTML


def svg_chart(
    buckets: list[Bucket], incidents: list[Incident], width: int = 960, height: int = 220
) -> str:
    """Área de peticiones + línea de errores por intervalo, con incidentes sombreados."""
    if len(buckets) < 2:
        return ""
    pad_l, pad_r, pad_t, pad_b = 44, 12, 12, 28
    w, h = width - pad_l - pad_r, height - pad_t - pad_b
    top = max(max(b.requests for b in buckets), 1)
    n = len(buckets)

    def x(i: float) -> float:
        return pad_l + i / (n - 1) * w

    def y(v: float) -> float:
        return pad_t + h - v / top * h

    req = " ".join(f"{x(i):.1f},{y(b.requests):.1f}" for i, b in enumerate(buckets))
    err = " ".join(f"{x(i):.1f},{y(b.errors):.1f}" for i, b in enumerate(buckets))
    area = f"{x(0):.1f},{y(0):.1f} {req} {x(n - 1):.1f},{y(0):.1f}"
    start = buckets[0].start
    step = (buckets[1].start - start).total_seconds()
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        'aria-label="Peticiones y errores por intervalo">'
    ]
    for inc in incidents:
        i0 = (inc.start - start).total_seconds() / step
        i1 = min((inc.end - start).total_seconds() / step, n - 1)
        parts.append(
            f'<rect class="inc" x="{x(i0):.1f}" y="{pad_t}" width="{max(x(i1) - x(i0), 2):.1f}" '
            f'height="{h}"><title>Incidente {inc.start:%H:%M} a {inc.end:%H:%M}</title></rect>'
        )
    for frac in (0, 0.5, 1):
        gy = y(top * frac)
        parts.append(
            f'<line class="grid" x1="{pad_l}" x2="{width - pad_r}" y1="{gy:.1f}" y2="{gy:.1f}"/>'
        )
        parts.append(
            f'<text class="axis" x="{pad_l - 6}" y="{gy + 4:.1f}" '
            f'text-anchor="end">{top * frac:,.0f}</text>'
        )
    for i in range(0, n, max(n // 6, 1)):
        anchor = "start" if i == 0 else "end" if i >= n - 3 else "middle"
        parts.append(
            f'<text class="axis" x="{x(i):.1f}" y="{height - 8}" '
            f'text-anchor="{anchor}">{buckets[i].start:%H:%M}</text>'
        )
    parts += [
        f'<polygon class="req" points="{area}"/>',
        f'<polyline class="err" points="{err}"/>',
        "</svg>",
    ]
    return "".join(parts)


CSS = """
:root{--bg:#f7f8fa;--card:#fff;--fg:#1d2430;--muted:#667085;--line:#e4e7ec;--accent:#2563eb;
--bad:#dc2626;--bad-bg:rgba(220,38,38,.12)}
@media (prefers-color-scheme:dark){:root{--bg:#0f1419;--card:#171d24;--fg:#e6e9ee;
--muted:#98a2b3;--line:#2a323c;--accent:#60a5fa;--bad:#f87171;--bad-bg:rgba(248,113,113,.15)}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:1040px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 12px}
.muted{color:var(--muted)}code{font:13px ui-monospace,Consolas,monospace}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin-top:20px}
.kpi,.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi b{display:block;font-size:22px;font-variant-numeric:tabular-nums}
.kpi span{color:var(--muted);font-size:13px}
.kpi.bad b{color:var(--bad)}
svg{width:100%;height:auto;display:block}.grid{stroke:var(--line)}
.axis{fill:var(--muted);font-size:11px}.req{fill:var(--accent);fill-opacity:.18;stroke:var(--accent);stroke-width:1.2}
.err{fill:none;stroke:var(--bad);stroke-width:1.6}.inc{fill:var(--bad-bg)}
.legend{display:flex;gap:16px;font-size:13px;color:var(--muted);margin-top:6px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;
vertical-align:-1px}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
td.n,th.n{text-align:right}.wrap{overflow-x:auto}
.ok{color:#16a34a}footer{margin-top:40px;font-size:13px;color:var(--muted)}
"""


def render_html(data: ReportData) -> str:
    s = data.summary
    lat = s.latency_percentiles()
    rate = s.error_rate * 100
    kpis = [
        (f"{s.total:,}", "registros", False),
        (f"{rate:.2f} %", f"errores ({s.errors:,})", rate >= 1),
        (f"{s.avg_per_minute:,.1f}", "por minuto (promedio)", False),
        (str(len(data.incidents)), "incidentes", bool(data.incidents)),
    ]
    if lat["p50"] is not None:
        kpis.append((_fmt_ms(lat["p50"]), "latencia p50", False))
        kpis.append((_fmt_ms(lat["p99"]), "latencia p99", (lat["p99"] or 0) > 1000))
    period = f"{s.first:%Y-%m-%d %H:%M} → {s.last:%Y-%m-%d %H:%M}" if s.first and s.last else ""

    def group_rows(groups: list[Group]) -> str:
        return "".join(
            f"<tr><td><code>{escape(g.key)}</code></td><td class=n>{g.count:,}</td>"
            f"<td class=n>{g.errors:,}</td><td class=n>{g.error_rate * 100:.1f}</td>"
            f"<td class=n>{_fmt_ms(g.latency(95))}</td></tr>"
            for g in groups
        )

    def group_section(title: str, groups: list[Group]) -> str:
        if not groups:
            return ""
        return (
            f"<h2>{title}</h2><div class='card wrap'><table><thead><tr><th>Ruta</th>"
            "<th class=n>Peticiones</th><th class=n>Errores</th><th class=n>% error</th>"
            f"<th class=n>p95</th></tr></thead><tbody>{group_rows(groups)}</tbody></table></div>"
        )

    if data.incidents:
        inc_rows = "".join(
            f"<tr><td>{inc.start:%Y-%m-%d %H:%M} → {inc.end:%H:%M}</td>"
            f"<td class=n>{inc.peak:,.0f}</td><td class=n>{inc.baseline:,.0f}</td>"
            f"<td class=n>{inc.errors:,}</td><td>"
            + escape(
                ", ".join(f"{p} ({c})" for p, c in inc.top_paths[:2])
                or ", ".join(f"{m} ({c})" for m, c in inc.top_messages[:1])
                or "-"
            )
            + "</td></tr>"
            for inc in data.incidents
        )
        incidents = (
            "<div class='card wrap'><table><thead><tr><th>Periodo</th><th class=n>Pico/min</th>"
            "<th class=n>Normal</th><th class=n>Errores</th><th>Causa probable</th></tr></thead>"
            f"<tbody>{inc_rows}</tbody></table></div>"
        )
    else:
        incidents = "<p class='card ok'>Sin incidentes: la tasa de errores se mantuvo estable.</p>"

    chart = svg_chart(data.buckets, data.incidents)
    chart_html = (
        f"<h2>Actividad</h2><div class=card>{chart}<div class=legend>"
        "<span><i style='background:var(--accent)'></i>Peticiones</span>"
        "<span><i style='background:var(--bad)'></i>Errores</span>"
        "<span><i style='background:var(--bad-bg)'></i>Incidente</span></div></div>"
        if chart
        else ""
    )
    kpi_html = "".join(
        f"<div class='kpi{' bad' if bad else ''}'><b>{escape(v)}</b><span>{escape(label)}</span>"
        "</div>"
        for v, label, bad in kpis
    )
    return f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reporte loglens · {escape(data.source)}</title><style>{CSS}</style></head>
<body><main>
<h1>Reporte de logs</h1>
<div class=muted><code>{escape(data.source)}</code> · formato {escape(data.fmt)} · {period}</div>
<div class=kpis>{kpi_html}</div>
{chart_html}
<h2>Incidentes</h2>{incidents}
{group_section("Rutas más visitadas", data.top_paths)}
{group_section("Rutas más lentas (p95, mínimo 20 peticiones)", data.slow_paths)}
{group_section("Rutas con más errores", data.failing_paths)}
<footer>Generado el {data.generated:%Y-%m-%d %H:%M} con loglens {__version__}.</footer>
</main></body></html>
"""


def render_report(data: ReportData, kind: str) -> str:
    if kind == "html":
        return render_html(data)
    if kind == "md":
        return render_markdown(data)
    if kind == "json":
        return json.dumps(data.to_dict(), ensure_ascii=False, indent=2) + "\n"
    raise ValueError(f"Formato de reporte desconocido {kind!r}. Opciones: html, md, json.")
