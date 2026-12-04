# Changelog

Todas las versiones siguen [Semantic Versioning](https://semver.org/lang/es/).

## [0.2.0] - 2026-12-04

### Agregado
- Comando `loglens top`: agrupa por ruta, IP, estado, método, nivel, minuto, hora,
  logger o cualquier columna extra, y ordena por conteo, errores, tasa de error,
  p50/p95/p99 de latencia o bytes.
- Comando `loglens filter`: devuelve los registros que cumplen los filtros en su
  forma original, en JSON Lines o en CSV; `--count` y `--limit`.
- Filtros comunes a todos los comandos: `--since`/`--until` (absolutos o relativos
  como `15m`), `--status` (`5xx`, `404`, `400-499`), `--level` (nivel mínimo),
  `--path` (texto o comodín), `--ip`, `--method`, `--grep` con `-i` y `--errors`.

## [0.1.0] - 2026-12-04

### Agregado
- Lectores para logs de acceso Nginx/Apache (Common y Combined, con `$request_time`),
  logs de aplicación (`fecha NIVEL [logger] mensaje`, con trazas multilínea),
  JSON Lines y CSV (separador detectado automáticamente).
- Detección automática del formato y soporte para `.gz` y entrada estándar (`-`).
- Comando `loglens summary`: volumen, periodo, tasa de errores, ritmo por minuto,
  percentiles de latencia (p50/p90/p99), códigos HTTP, niveles, rutas e IP más frecuentes.
- Salida `--json` y mapeo de columnas propias con `--map campo=columna`.
- Logs de ejemplo deterministas en `examples/` (`scripts/generate_sample.py`).
