from __future__ import annotations

from datetime import datetime

import pytest

from loglens.filters import Filters, level_at_least, parse_status_spec
from loglens.models import Record


def rec(**kw: object) -> Record:
    return Record(raw=str(kw.pop("raw", "linea")), **kw)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("spec", "status", "expected"),
    [
        ("5xx", 503, True),
        ("5xx", 404, False),
        ("404", 404, True),
        ("404", 401, False),
        ("400-499", 418, True),
        ("400-499", 500, False),
        ("4xx,5xx", 502, True),
        ("4xx,5xx", 200, False),
        ("5xx", None, False),
    ],
)
def test_status_spec(spec: str, status: int | None, expected: bool) -> None:
    assert parse_status_spec(spec)(rec(status=status)) is expected


@pytest.mark.parametrize("spec", ["6xx", "abc", "499-400", "20"])
def test_status_spec_invalido(spec: str) -> None:
    with pytest.raises(ValueError):
        parse_status_spec(spec)


def test_nivel_minimo() -> None:
    warn = level_at_least("warn")
    assert warn(rec(level="ERROR")) and warn(rec(level="WARNING"))
    assert not warn(rec(level="INFO")) and not warn(rec(level=None))
    with pytest.raises(ValueError, match="Nivel desconocido"):
        level_at_least("ruidoso")


def test_filtros_combinados() -> None:
    f = Filters(
        since=datetime(2026, 1, 1, 10, 0),
        until=datetime(2026, 1, 1, 11, 0),
        path="/api/*",
        method="post",
        ip="10.0.",
        grep="TIMEOUT",
        ignore_case=True,
        errors_only=True,
    )
    good = rec(
        raw="pago timeout",
        timestamp=datetime(2026, 1, 1, 10, 30),
        path="/api/pago",
        method="POST",
        ip="10.0.3.4",
        status=504,
    )
    assert f(good)
    assert not f(
        rec(
            raw="pago timeout",
            timestamp=datetime(2026, 1, 1, 11, 0),
            path="/api/pago",
            method="POST",
            ip="10.0.3.4",
            status=504,
        )
    )
    assert not f(
        rec(
            raw="pago timeout",
            timestamp=datetime(2026, 1, 1, 10, 30),
            path="/web/pago",
            method="POST",
            ip="10.0.3.4",
            status=504,
        )
    )
    assert list(f.apply([good, rec()])) == [good]


def test_ruta_por_texto_y_sin_filtros() -> None:
    assert Filters(path="checkout")(rec(path="/api/checkout"))
    empty = Filters()
    assert not empty.active and empty(rec())


def test_regex_invalida() -> None:
    with pytest.raises(ValueError, match="Expresión regular"):
        Filters(grep="(")
