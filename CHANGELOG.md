# Changelog

Todas las versiones siguen [Semantic Versioning](https://semver.org/lang/es/).

## [1.0.0] - 2026-12-04

### Cambiado
- `--json`: latencias redondeadas a 3 decimales y tops como objetos `{key, count}`.
- La terminal ya no colorea números y palabras sueltas en los mensajes.

### Agregado
- README completo con capturas, guía de comandos y explicación del detector de picos.
- Flujo de release: construye el paquete, verifica que la etiqueta coincida con la
  versión, lo adjunta al release de GitHub y opcionalmente lo publica en PyPI con
  Trusted Publishing.

## [0.4.0] - 2026-12-04

### Agregado
- Comando `loglens report`: reporte autocontenido en HTML, Markdown o JSON según la
  extensión de `--output`. Incluye indicadores clave, gráfica SVG de peticiones y
  errores con los incidentes sombreados, y tablas de rutas más visitadas, más lentas
  (p95 con mínimo de 20 peticiones) y con más errores.
- El HTML no carga recursos externos, escapa todo el contenido del log y respeta el
  modo oscuro del sistema.

### Cambiado
- Los errores inesperados ya no imprimen variables locales en la traza.

## [0.3.0] - 2026-12-04

### Agregado
- Comando `loglens spikes`: detecta picos de errores, peticiones o latencia p95
  por intervalo (`--bucket 30s|1m|5m|1h`) y los agrupa en incidentes con inicio,
  fin, pico, valor normal, puntuación z y causa probable (rutas o mensajes).
- Línea base robusta (mediana + MAD sobre los 30 intervalos anteriores, sin contar
  los ya marcados) con escala mínima de Poisson para conteos y 25 % para latencia.
- `--fail` termina con código 1 si hay incidentes, para usarlo en cron o CI.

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
