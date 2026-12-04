from __future__ import annotations

import json

from typer.testing import CliRunner

from loglens import __version__
from loglens.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0 and __version__ in result.output


def test_summary_tabla(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["summary", str(examples / "access.log")])
    assert result.exit_code == 0, result.output
    assert "4,910" in result.output and "/api/checkout" in result.output


def test_summary_json(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["summary", str(examples / "api.jsonl"), "--json"])
    data = json.loads(result.output)
    assert data["format"] == "jsonl" and data["total"] == 1521
    assert data["top_error_paths"][0]["key"] == "/api/checkout"


def test_summary_mapeo_de_columnas(write) -> None:  # type: ignore[no-untyped-def]
    path = write("x.csv", "cuando,sev\n2026-01-01 10:00:00,error\n2026-01-01 10:01:00,info\n")
    result = runner.invoke(
        app, ["summary", path, "--json", "-m", "timestamp=cuando", "-m", "level=sev"]
    )
    data = json.loads(result.output)
    assert data["errors"] == 1 and data["first"] == "2026-01-01T10:00:00"


def test_archivo_inexistente() -> None:
    result = runner.invoke(app, ["summary", "no-existe.log"])
    assert result.exit_code == 2


def test_mapeo_mal_escrito(write) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["summary", write("a.csv", "a\n1\n"), "-m", "timestamp"])
    assert result.exit_code != 0


def test_summary_con_filtros(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(
        app, ["summary", str(examples / "access.log"), "--json", "-s", "5xx", "-p", "/api/*"]
    )
    data = json.loads(result.output)
    assert data["total"] == data["errors"] == 214


def test_top_json(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(
        app, ["top", str(examples / "access.log"), "--sort", "p95", "--min-count", "50", "--json"]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["key"] == "/api/checkout"


def test_top_tabla_y_sin_resultados(examples) -> None:  # type: ignore[no-untyped-def]
    ok = runner.invoke(app, ["top", str(examples / "app.log"), "-b", "logger"])
    assert "tienda.pedidos" in ok.output
    empty = runner.invoke(app, ["top", str(examples / "app.log"), "-s", "5xx"])
    assert "Ningún registro" in empty.output


def test_top_metrica_invalida(examples) -> None:  # type: ignore[no-untyped-def]
    assert runner.invoke(app, ["top", str(examples / "app.log"), "--sort", "x"]).exit_code == 2


def test_filter_raw_count_json_csv(examples) -> None:  # type: ignore[no-untyped-def]
    log = str(examples / "app.log")
    raw = runner.invoke(app, ["filter", log, "-l", "error", "-n", "2"])
    assert raw.output.count("ERROR") == 2
    count = runner.invoke(app, ["filter", log, "-g", "timeout", "-i", "-c"])
    assert int(count.output) > 0
    as_json = runner.invoke(app, ["filter", log, "-l", "warning", "-o", "json", "-n", "1"])
    assert json.loads(as_json.output)["level"] in ("WARNING", "ERROR")
    as_csv = runner.invoke(app, ["filter", log, "-l", "error", "-o", "csv", "-n", "1"])
    assert as_csv.output.splitlines()[0].startswith("timestamp,level")


def test_filter_errores_de_uso(examples) -> None:  # type: ignore[no-untyped-def]
    log = str(examples / "app.log")
    assert runner.invoke(app, ["filter", log, "-o", "xml"]).exit_code == 2
    assert runner.invoke(app, ["filter", log, "--since", "ayer"]).exit_code == 2
    assert runner.invoke(app, ["filter", log, "-s", "9xx"]).exit_code == 2


def test_spikes_encuentra_el_incidente(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["spikes", str(examples / "access.log"), "--json"])
    [incident] = json.loads(result.output)
    assert incident["start"] == "2026-11-30T14:20:00"
    assert incident["end"] == "2026-11-30T14:28:00"
    assert incident["top_paths"][0]["key"] == "/api/checkout"


def test_spikes_tabla_y_fail(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(app, ["spikes", str(examples / "app.log"), "--fail"])
    assert result.exit_code == 1
    assert "1 incidente(s)" in result.output


def test_spikes_sin_incidentes(examples) -> None:  # type: ignore[no-untyped-def]
    result = runner.invoke(
        app, ["spikes", str(examples / "access.log"), "--until", "2026-11-30 14:00", "--fail"]
    )
    assert result.exit_code == 0 and "Sin picos" in result.output


def test_spikes_errores_de_uso(examples) -> None:  # type: ignore[no-untyped-def]
    log = str(examples / "access.log")
    assert runner.invoke(app, ["spikes", log, "-b", "1x"]).exit_code == 2
    assert runner.invoke(app, ["spikes", log, "--signal", "cpu"]).exit_code == 2


def test_report_por_extension(examples, tmp_path) -> None:  # type: ignore[no-untyped-def]
    for ext in ("html", "md", "json"):
        out = tmp_path / f"r.{ext}"
        result = runner.invoke(app, ["report", str(examples / "access.log"), "-o", str(out)])
        assert result.exit_code == 0, result.output
        assert out.stat().st_size > 500


def test_report_errores_de_uso(examples, tmp_path) -> None:  # type: ignore[no-untyped-def]
    log = str(examples / "access.log")
    assert runner.invoke(app, ["report", log, "-o", str(tmp_path / "r.pdf")]).exit_code == 2
    assert runner.invoke(app, ["report", log, "-b", "x"]).exit_code == 2
