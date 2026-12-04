from __future__ import annotations

from datetime import datetime

import pytest

from loglens.models import Record, normalize_level
from loglens.stats import percentile, summarize


def rec(minute: int, status: int = 200, latency: float | None = None, path: str = "/") -> Record:
    return Record(
        raw="",
        timestamp=datetime(2026, 1, 1, 10, minute),
        status=status,
        latency_ms=latency,
        path=path,
        ip="1.1.1.1",
        size=100,
    )


def test_percentil_interpolado() -> None:
    values = [10.0, 20.0, 30.0, 40.0]
    assert percentile(values, 50) == pytest.approx(25)
    assert percentile(values, 0) == 10 and percentile(values, 100) == 40
    assert percentile([], 50) is None and percentile([7.0], 99) == 7


def test_resumen_basico() -> None:
    s = summarize([rec(0, latency=10), rec(0, 503, 900, "/pago"), rec(2, 404, 20), rec(2)])
    assert s.total == 4 and s.errors == 1 and s.error_rate == 0.25
    assert s.status_classes == {"2xx": 2, "5xx": 1, "4xx": 1}
    assert s.error_paths == {"/pago": 1}
    assert s.peak_minute == (datetime(2026, 1, 1, 10, 2), 2)
    assert s.avg_per_minute == pytest.approx(2.0)
    assert s.bytes_sent == 400
    assert s.latency_percentiles()["p50"] == pytest.approx(20)


def test_resumen_vacio_y_json() -> None:
    s = summarize([])
    assert s.error_rate == 0 and s.peak_minute is None
    data = s.to_dict()
    assert data["total"] == 0 and data["first"] is None


def test_nivel_normalizado() -> None:
    assert normalize_level(" warn ") == "WARNING"
    assert normalize_level("err") == "ERROR"
    assert normalize_level("") is None
    assert Record(raw="", level="CRITICAL").is_error
