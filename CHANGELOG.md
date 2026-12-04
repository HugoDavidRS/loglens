# Changelog

Todas las versiones siguen [Semantic Versioning](https://semver.org/lang/es/).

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
