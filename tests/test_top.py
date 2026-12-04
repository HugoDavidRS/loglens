from __future__ import annotations

from datetime import datetime

import pytest

from loglens.models import Record
from loglens.top import group_key, top_groups


def r(path: str, status: int = 200, latency: float = 10, minute: int = 0) -> Record:
    return Record(
        raw="",
        path=path,
        status=status,
        latency_ms=latency,
        size=10,
        timestamp=datetime(2026, 1, 1, 9, minute),
        extra={"region": "mx"},
    )


RECORDS = [r("/a"), r("/a"), r("/a", 500, 900), r("/b", latency=50), r("/c", 502, 2000, 1)]


def test_top_por_conteo() -> None:
    groups = top_groups(RECORDS, "path")
    assert [(g.key, g.count) for g in groups] == [("/a", 3), ("/b", 1), ("/c", 1)]
    assert groups[0].errors == 1 and groups[0].bytes == 30


def test_top_por_latencia_y_tasa_de_error() -> None:
    assert [g.key for g in top_groups(RECORDS, "path", "p95")][:2] == ["/c", "/a"]
    assert top_groups(RECORDS, "path", "error_rate")[0].key == "/c"


def test_top_con_minimo_y_limite() -> None:
    assert [g.key for g in top_groups(RECORDS, "path", min_count=2)] == ["/a"]
    assert len(top_groups(RECORDS, "path", limit=1)) == 1


@pytest.mark.parametrize(
    ("by", "expected"),
    [
        ("minute", "2026-01-01 09:00"),
        ("hour", "2026-01-01 09:00"),
        ("status", "200"),
        ("region", "mx"),
        ("ip", None),
    ],
)
def test_group_key(by: str, expected: str | None) -> None:
    assert group_key(RECORDS[0], by) == expected


def test_metrica_invalida() -> None:
    with pytest.raises(ValueError, match="Métrica"):
        top_groups(RECORDS, "path", "rapidez")


def test_to_dict() -> None:
    data = top_groups(RECORDS, "path")[0].to_dict()
    assert data["key"] == "/a" and data["p50_ms"] == 10
