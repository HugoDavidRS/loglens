from __future__ import annotations

from datetime import datetime

import pytest

from loglens.parsers import (
    ParseStats,
    detect_format,
    parse_access,
    parse_app,
    parse_csv,
    parse_jsonl,
    read_records,
)

COMBINED = (
    '203.0.113.7 - - [30/Nov/2026:14:21:03 -0600] "POST /api/checkout?id=9 HTTP/1.1" 503 157 '
    '"-" "Mozilla/5.0" 4.812'
)
COMMON = '198.51.100.2 - frank [30/Nov/2026:14:21:04 -0600] "GET / HTTP/1.0" 200 -'


def test_access_combined_con_tiempo_de_respuesta() -> None:
    stats = ParseStats()
    [rec] = list(parse_access([COMBINED], stats))
    assert rec.ip == "203.0.113.7"
    assert rec.method == "POST"
    assert rec.path == "/api/checkout"  # sin query string
    assert rec.status == 503
    assert rec.size == 157
    assert rec.latency_ms == pytest.approx(4812)
    assert rec.timestamp == datetime(2026, 11, 30, 14, 21, 3)
    assert rec.is_error and rec.status_class == "5xx"


def test_access_common_sin_tamano() -> None:
    [rec] = list(parse_access([COMMON], ParseStats()))
    assert rec.size is None and rec.latency_ms is None and not rec.is_error


def test_access_cuenta_lineas_invalidas() -> None:
    stats = ParseStats()
    records = list(parse_access([COMBINED, "basura", "", COMMON], stats))
    assert len(records) == 2
    assert stats.lines == 4 and stats.skipped == 1 and stats.samples == ["basura"]


def test_app_agrupa_traceback_con_su_registro() -> None:
    lines = [
        "2026-11-30 14:21:00,120 ERROR [pagos.cliente] Tiempo de espera agotado",
        "Traceback (most recent call last):",
        '  File "pagos.py", line 88, in cobrar',
        "2026-11-30 14:21:01,000 warn otro mensaje",
    ]
    records = list(parse_app(lines, ParseStats()))
    assert [r.level for r in records] == ["ERROR", "WARNING"]
    assert records[0].extra == {"logger": "pagos.cliente"}
    assert records[0].raw.count("\n") == 2
    assert records[0].is_error and not records[1].is_error


def test_jsonl_con_alias_y_campos_extra() -> None:
    line = (
        '{"@timestamp": "2026-11-30T20:21:00Z", "severity": "Error", "status_code": 502, '
        '"url": "/api/checkout", "duration_ms": 3100.5, "remote_addr": "10.0.0.1", '
        '"trace_id": "abc"}'
    )
    stats = ParseStats()
    [rec] = list(parse_jsonl([line, "no es json", "[1, 2]"], stats))
    assert rec.level == "ERROR" and rec.status == 502 and rec.path == "/api/checkout"
    assert rec.latency_ms == 3100.5 and rec.ip == "10.0.0.1"
    assert rec.extra == {"trace_id": "abc"}
    assert stats.skipped == 2


def test_csv_detecta_separador_y_usa_mapeo() -> None:
    lines = [
        "cuando;nivel;mensaje\n",
        "2026-11-30 10:00:00;INFO;arranque\n",
        "2026-11-30 10:00:05;ERROR;falló la base de datos\n",
    ]
    records = list(parse_csv(lines, ParseStats(), {"timestamp": "cuando"}))
    assert [r.level for r in records] == ["INFO", "ERROR"]
    assert records[1].timestamp == datetime(2026, 11, 30, 10, 0, 5)
    assert records[1].message == "falló la base de datos"


@pytest.mark.parametrize(
    ("sample", "name", "expected"),
    [
        ([COMBINED], "server.log", "access"),
        (['{"a": 1}'], "x.log", "jsonl"),
        (["2026-11-30 10:00:00 INFO hola"], "x.txt", "app"),
        (["a,b,c", "1,2,3"], "datos.txt", "csv"),
        ([], "eventos.csv.gz", "csv"),
        ([], "eventos.ndjson", "jsonl"),
    ],
)
def test_detect_format(sample: list[str], name: str, expected: str) -> None:
    assert detect_format(sample, name) == expected


@pytest.mark.parametrize(
    ("name", "fmt", "count"),
    [
        ("access.log", "access", 4910),
        ("app.log", "app", 1177),
        ("api.jsonl", "jsonl", 1521),
        ("pedidos.csv", "csv", 445),
    ],
)
def test_ejemplos_completos(examples, name: str, fmt: str, count: int) -> None:  # type: ignore[no-untyped-def]
    detected, records, stats = read_records(str(examples / name))
    assert detected == fmt
    assert sum(1 for _ in records) == count
    assert stats.skipped == 0


def test_gzip(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import gzip

    path = tmp_path / "access.log.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write(COMBINED + "\n" + COMMON + "\n")
    fmt, records, _ = read_records(str(path))
    assert fmt == "access" and len(list(records)) == 2


def test_formato_desconocido(write) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="Formato desconocido"):
        read_records(write("a.log", "x\n"), fmt="xml")
