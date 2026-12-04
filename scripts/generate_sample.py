"""Genera los logs de ejemplo de ``examples/`` (deterministas, con semilla fija).

Simulan 3 horas de tráfico de una tienda en línea con un incidente real:
de 14:20 a 14:27 el servicio de pagos falla y /api/checkout devuelve 502/503
con latencias altas. Sirven para probar y mostrar loglens.

    python scripts/generate_sample.py
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "examples"
TZ = timezone(timedelta(hours=-6))  # Ciudad de México
START = datetime(2026, 11, 30, 13, 0, tzinfo=TZ)
INCIDENT = (START + timedelta(minutes=80), START + timedelta(minutes=88))

PATHS = [
    ("/", 18),
    ("/productos", 14),
    ("/productos/{id}", 22),
    ("/api/carrito", 10),
    ("/api/checkout", 5),
    ("/api/buscar", 12),
    ("/login", 4),
    ("/static/app.js", 9),
    ("/static/styles.css", 6),
]
AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile",
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
]


def ips(rng: random.Random, n: int) -> list[str]:
    return [
        f"{rng.choice([187, 189, 201, 177])}.{rng.randint(0, 255)}.{rng.randint(0, 255)}."
        f"{rng.randint(1, 254)}"
        for _ in range(n)
    ]


def in_incident(ts: datetime) -> bool:
    return INCIDENT[0] <= ts < INCIDENT[1]


def access_log(rng: random.Random) -> list[dict[str, object]]:
    clients = ips(rng, 120)
    scraper = "45.155.205.17"
    events: list[dict[str, object]] = []
    ts = START
    end = START + timedelta(hours=3)
    while ts < end:
        minute = (ts - START).total_seconds() / 60
        base = 22 + 10 * (1 if 60 < minute < 140 else 0)  # más tráfico a media tarde
        ts += timedelta(seconds=rng.expovariate(base / 60))
        template = rng.choices([p for p, _ in PATHS], weights=[w for _, w in PATHS])[0]
        path = template.replace("{id}", str(rng.randint(100, 180)))
        method = "POST" if path in ("/api/checkout", "/login") else "GET"
        ip = scraper if rng.random() < 0.06 else rng.choice(clients)
        latency = rng.lognormvariate(3.6, 0.5)  # ~40 ms de mediana
        status = 200
        if path.startswith("/static"):
            latency /= 6
            status = 304 if rng.random() < 0.3 else 200
        elif rng.random() < 0.03:
            status = rng.choice([404, 404, 401, 400])
        elif rng.random() < 0.004:
            status = 500
        if path == "/api/checkout" and in_incident(ts):
            status = rng.choice([502, 503, 503, 504])
            latency = rng.uniform(2500, 9000)
        elif in_incident(ts) and path.startswith("/api"):
            latency *= 3
        events.append(
            {
                "ts": ts,
                "ip": ip,
                "method": method,
                "path": path,
                "status": status,
                "latency_ms": round(latency, 1),
                "size": rng.randint(300, 48000),
                "agent": rng.choice(AGENTS),
            }
        )
    # Durante el incidente los clientes reintentan el pago una y otra vez.
    retry_ts = INCIDENT[0]
    while retry_ts < INCIDENT[1]:
        retry_ts += timedelta(seconds=rng.expovariate(25 / 60))
        events.append(
            {
                "ts": retry_ts,
                "ip": rng.choice(clients),
                "method": "POST",
                "path": "/api/checkout",
                "status": rng.choice([502, 503, 504]),
                "latency_ms": round(rng.uniform(3000, 9500), 1),
                "size": 157,
                "agent": rng.choice(AGENTS),
            }
        )
    events.sort(key=lambda e: e["ts"])  # type: ignore[arg-type,return-value]
    return events


def write_access(events: list[dict[str, object]]) -> None:
    with (OUT / "access.log").open("w", encoding="utf-8", newline="\n") as fh:
        for e in events:
            ts: datetime = e["ts"]  # type: ignore[assignment]
            fh.write(
                f'{e["ip"]} - - [{ts:%d/%b/%Y:%H:%M:%S %z}] "{e["method"]} {e["path"]} HTTP/1.1" '
                f'{e["status"]} {e["size"]} "-" "{e["agent"]}" '
                f"{float(e['latency_ms']) / 1000:.3f}\n"  # type: ignore[arg-type]
            )


def write_jsonl(events: list[dict[str, object]]) -> None:
    with (OUT / "api.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for e in events:
            if not str(e["path"]).startswith("/api"):
                continue
            ts: datetime = e["ts"]  # type: ignore[assignment]
            status = int(e["status"])  # type: ignore[call-overload]
            fh.write(
                json.dumps(
                    {
                        "time": ts.isoformat(timespec="milliseconds"),
                        "level": "error" if status >= 500 else "warn" if status >= 400 else "info",
                        "method": e["method"],
                        "path": e["path"],
                        "status": status,
                        "duration_ms": e["latency_ms"],
                        "client_ip": e["ip"],
                        "msg": "request completed",
                    }
                )
                + "\n"
            )


def write_app(rng: random.Random) -> None:
    lines: list[str] = []
    ts = START
    end = START + timedelta(hours=3)
    while ts < end:
        ts += timedelta(seconds=rng.expovariate(1 / 9))
        stamp = f"{ts:%Y-%m-%d %H:%M:%S},{ts.microsecond // 1000:03d}"
        if in_incident(ts) and rng.random() < 0.7:
            lines.append(
                f"{stamp} ERROR [pagos.cliente] Tiempo de espera agotado con el "
                "proveedor de pagos (timeout=5s)"
            )
            if rng.random() < 0.4:
                lines += [
                    "Traceback (most recent call last):",
                    '  File "tienda/pagos/cliente.py", line 88, in cobrar',
                    "    respuesta = self.http.post(url, json=payload, timeout=5)",
                    "requests.exceptions.ReadTimeout: HTTPSConnectionPool(host='pagos.example', "
                    "port=443): Read timed out. (read timeout=5)",
                ]
            continue
        level, logger, msg = rng.choices(
            [
                ("INFO", "tienda.pedidos", f"Pedido {rng.randint(10000, 99999)} creado"),
                ("INFO", "tienda.auth", "Inicio de sesión correcto"),
                ("DEBUG", "tienda.cache", "Caché de productos renovada"),
                ("WARNING", "tienda.auth", "Contraseña incorrecta"),
                ("WARNING", "tienda.inventario", "Existencias bajas para el producto 142"),
                ("ERROR", "tienda.correo", "No se pudo enviar el correo de confirmación"),
            ],
            weights=[40, 20, 15, 8, 4, 1],
        )[0]
        lines.append(f"{stamp} {level} [{logger}] {msg}")
    (OUT / "app.log").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_csv(events: list[dict[str, object]]) -> None:
    with (OUT / "pedidos.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["fecha", "pedido", "ruta", "estado", "latencia_ms", "monto_mxn"])
        n = 50000
        for e in events:
            if e["path"] != "/api/checkout":
                continue
            n += 1
            ts: datetime = e["ts"]  # type: ignore[assignment]
            writer.writerow(
                [
                    ts.isoformat(timespec="seconds"),
                    n,
                    e["path"],
                    e["status"],
                    e["latency_ms"],
                    f"{random.Random(n).uniform(99, 4500):.2f}",
                ]
            )


def main() -> None:
    rng = random.Random(1704)
    OUT.mkdir(exist_ok=True)
    events = access_log(rng)
    write_access(events)
    write_jsonl(events)
    write_csv(events)
    write_app(rng)
    print(f"Listo: {len(events):,} peticiones en {OUT}")


if __name__ == "__main__":
    main()
