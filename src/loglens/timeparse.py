"""Lectura tolerante de fechas en los formatos que aparecen en logs reales."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_ACCESS_FMT = "%d/%b/%Y:%H:%M:%S %z"
_COMMA_MILLIS = re.compile(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}),(\d{1,6})")
_RELATIVE = re.compile(r"^(\d+)\s*([smhd])$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def _wall_clock(value: datetime) -> datetime:
    """Quita la zona horaria conservando la hora tal como aparece en el log.

    Así ``13:00 -0600`` se muestra como 13:00 (lo que ve quien lee el archivo) y todas
    las fechas se pueden comparar entre sí. El tiempo Unix se interpreta en UTC.
    """
    return value.replace(tzinfo=None)


def parse_timestamp(text: str | None) -> datetime | None:
    """Devuelve un ``datetime`` o ``None`` si el texto no parece una fecha.

    Acepta ISO 8601 (con ``Z`` o desfase), el formato de Apache/Nginx
    (``10/Oct/2026:13:55:36 -0600``), milisegundos con coma (Python ``logging``)
    y tiempo Unix en segundos o milisegundos.
    """
    if text is None:
        return None
    value = text.strip().strip("[]")
    if not value:
        return None

    if value.replace(".", "", 1).isdigit():
        number = float(value)
        if number > 1e11:  # milisegundos
            number /= 1000
        try:
            return datetime.fromtimestamp(number, tz=timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None

    match = _COMMA_MILLIS.match(value)
    if match:
        value = f"{match.group(1)}.{match.group(2)}{value[match.end() :]}"

    if value.endswith("Z"):
        value = value[:-1] + "+00:00"

    try:
        return _wall_clock(datetime.fromisoformat(value))
    except ValueError:
        pass

    try:
        return _wall_clock(datetime.strptime(value, _ACCESS_FMT))
    except ValueError:
        return None


def parse_moment(text: str, now: datetime | None = None) -> datetime:
    """Interpreta ``--since``/``--until``: fecha absoluta o relativa (``15m``, ``2h``, ``1d``).

    Las relativas se cuentan hacia atrás desde ``now`` (por defecto, la hora local actual).
    """
    relative = _RELATIVE.match(text.strip().lower())
    if relative:
        amount, unit = int(relative.group(1)), relative.group(2)
        reference = now or datetime.now()
        return reference - timedelta(**{_UNITS[unit]: amount})
    parsed = parse_timestamp(text)
    if parsed is None:
        raise ValueError(f"No entiendo la fecha {text!r}. Usa ISO 8601 o algo como 15m, 2h, 1d.")
    return parsed
