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
    assert data["top_error_paths"][0][0] == "/api/checkout"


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
