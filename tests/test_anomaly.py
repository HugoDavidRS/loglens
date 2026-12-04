from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from loglens.anomaly import (
    Bucket,
    build_buckets,
    detect,
    floor_time,
    parse_bucket,
    robust_score,
)
from loglens.models import Record

T0 = datetime(2026, 1, 1, 12, 0)


def series(values: list[int], errors: bool = True) -> list[Bucket]:
    return [
        Bucket(T0 + timedelta(minutes=i), requests=v, errors=v if errors else 0)
        for i, v in enumerate(values)
    ]


@pytest.mark.parametrize(("text", "seconds"), [("30s", 30), ("1m", 60), ("5m", 300), ("2h", 7200)])
def test_parse_bucket(text: str, seconds: int) -> None:
    assert parse_bucket(text).total_seconds() == seconds


@pytest.mark.parametrize("text", ["", "m", "5", "0m", "1x", "-1m"])
def test_parse_bucket_invalido(text: str) -> None:
    with pytest.raises(ValueError):
        parse_bucket(text)


def test_floor_time() -> None:
    assert floor_time(datetime(2026, 1, 1, 12, 7, 59), timedelta(minutes=5)) == datetime(
        2026, 1, 1, 12, 5
    )


def test_build_buckets_rellena_huecos() -> None:
    records = [
        Record(raw="", timestamp=T0, status=200),
        Record(raw="", timestamp=T0 + timedelta(minutes=3, seconds=5), status=503, path="/x"),
        Record(raw="sin fecha"),
    ]
    buckets = build_buckets(records, timedelta(minutes=1))
    assert [b.requests for b in buckets] == [1, 0, 0, 1]
    assert buckets[3].errors == 1 and buckets[3].paths == {"/x": 1}
    assert build_buckets([], timedelta(minutes=1)) == []


def test_escala_minima_evita_dividir_entre_cero() -> None:
    z, median = robust_score(5, [0, 0, 0, 0, 0], "errors")
    assert median == 0 and z == 5
    z, _ = robust_score(150, [100] * 10, "latency")
    assert z == pytest.approx(2.0)  # escala = 25 % de 100 ms


def test_detecta_y_agrupa_un_incidente() -> None:
    values = [0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 12, 20, 2, 15, 0, 0, 1, 0]
    [incident] = detect(series(values))
    assert incident.start == T0 + timedelta(minutes=10)
    assert incident.end == T0 + timedelta(minutes=14)  # el minuto tranquilo no lo parte
    assert incident.peak == 20 and incident.peak_at == T0 + timedelta(minutes=11)
    assert incident.errors == 12 + 20 + 2 + 15
    assert incident.to_dict()["duration_seconds"] == 240


def test_incidentes_separados_y_umbral() -> None:
    values = [1] * 10 + [30] + [1] * 10 + [30] + [1] * 3
    assert len(detect(series(values))) == 2
    assert detect(series(values), threshold=100) == []


def test_sin_historia_suficiente_no_marca() -> None:
    assert detect(series([0, 50, 0])) == []


def test_ruido_de_poisson_no_es_incidente() -> None:
    values = [20, 24, 18, 22, 27, 19, 21, 25, 17, 23, 26, 20, 22, 29, 18]
    assert detect(series(values, errors=False), "requests") == []


def test_latencia_ignora_intervalos_con_pocas_muestras() -> None:
    buckets = [Bucket(T0 + timedelta(minutes=i), latencies=[50.0] * 10) for i in range(10)]
    buckets.append(Bucket(T0 + timedelta(minutes=10), latencies=[5000.0]))  # 1 sola muestra
    buckets.append(Bucket(T0 + timedelta(minutes=11), latencies=[4000.0] * 10))
    [incident] = detect(buckets, "latency")
    assert incident.start == T0 + timedelta(minutes=11) and incident.peak == 4000


def test_senal_invalida() -> None:
    with pytest.raises(ValueError, match="Señal"):
        detect(series([1, 2, 3]), "cpu")
