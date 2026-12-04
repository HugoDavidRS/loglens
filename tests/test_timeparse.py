from __future__ import annotations

from datetime import datetime

import pytest

from loglens.timeparse import parse_moment, parse_timestamp


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-11-30T13:05:00", datetime(2026, 11, 30, 13, 5)),
        ("2026-11-30 13:05:00,250", datetime(2026, 11, 30, 13, 5, 0, 250000)),
        ("2026-11-30T13:05:00Z", datetime(2026, 11, 30, 13, 5)),
        ("2026-11-30T13:05:00.123-06:00", datetime(2026, 11, 30, 13, 5, 0, 123000)),
        ("30/Nov/2026:13:05:00 -0600", datetime(2026, 11, 30, 13, 5)),
        ("[30/Nov/2026:13:05:00 +0000]", datetime(2026, 11, 30, 13, 5)),
        ("1796130300", datetime(2026, 12, 1, 13, 5)),
        ("1796130300000", datetime(2026, 12, 1, 13, 5)),
    ],
)
def test_formatos_soportados(text: str, expected: datetime) -> None:
    assert parse_timestamp(text) == expected


@pytest.mark.parametrize("text", ["", "   ", None, "ayer", "13:05", "2026-13-45"])
def test_texto_invalido_devuelve_none(text: str | None) -> None:
    assert parse_timestamp(text) is None


def test_moment_relativo() -> None:
    now = datetime(2026, 12, 1, 12, 0)
    assert parse_moment("15m", now) == datetime(2026, 12, 1, 11, 45)
    assert parse_moment("2h", now) == datetime(2026, 12, 1, 10, 0)
    assert parse_moment("1d", now) == datetime(2026, 11, 30, 12, 0)


def test_moment_absoluto_y_error() -> None:
    assert parse_moment("2026-12-01 08:00") == datetime(2026, 12, 1, 8, 0)
    with pytest.raises(ValueError, match="No entiendo"):
        parse_moment("la semana pasada")
