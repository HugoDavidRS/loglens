from __future__ import annotations

import json
from datetime import timedelta

import pytest

from loglens.models import Record
from loglens.parsers import read_records
from loglens.report import _md, build_report, render_report, svg_chart


@pytest.fixture
def data(examples):  # type: ignore[no-untyped-def]
    fmt, records, _ = read_records(str(examples / "access.log"))
    return build_report(records, "access.log", fmt, timedelta(minutes=1))


def test_reporte_detecta_incidente_y_tops(data) -> None:  # type: ignore[no-untyped-def]
    assert data.summary.total == 4910
    assert len(data.incidents) == 1
    assert data.slow_paths[0].key == "/api/checkout"
    assert data.failing_paths[0].key == "/api/checkout"
    assert all(g.count >= 20 for g in data.slow_paths)


def test_html_autocontenido(data) -> None:  # type: ignore[no-untyped-def]
    html = render_report(data, "html")
    assert html.startswith("<!doctype html>")
    assert "<svg" in html and 'class="inc"' in html
    assert "http://" not in html and "https://" not in html  # nada externo
    assert "prefers-color-scheme:dark" in html


def test_html_escapa_rutas() -> None:
    records = [Record(raw="", path="/<script>alert(1)</script>", status=500)] * 3
    html = render_report(build_report(records, "x<y>.log", "app", timedelta(minutes=1)), "html")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_markdown_y_json(data) -> None:  # type: ignore[no-untyped-def]
    md = render_report(data, "md")
    assert md.startswith("# Reporte de logs") and "## Incidentes" in md
    parsed = json.loads(render_report(data, "json"))
    assert parsed["summary"]["total"] == 4910 and len(parsed["incidents"]) == 1


def test_markdown_sin_incidentes() -> None:
    records = [Record(raw="", status=200)]
    md = render_report(build_report(records, "a.log", "access", timedelta(minutes=1)), "md")
    assert "Sin incidentes" in md


def test_formato_desconocido(data) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError):
        render_report(data, "pdf")


def test_escape_markdown_y_grafica_vacia() -> None:
    assert _md("a|b\nc") == "a\\|b c"
    assert svg_chart([], []) == ""
