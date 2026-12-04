<div align="center">

# loglens

**Entiende tus logs en segundos, desde la terminal.**

CLI en Python que lee logs de acceso de Nginx/Apache, logs de aplicación, JSON Lines y CSV,
y responde lo que importa durante un incidente: *¿cuándo empezó?, ¿qué falló?, ¿qué tan lento fue?*

[![CI](https://github.com/HugoDavidRS/loglens/actions/workflows/ci.yml/badge.svg)](https://github.com/HugoDavidRS/loglens/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776AB?logo=python&logoColor=white)
![Cobertura](https://img.shields.io/badge/cobertura-97%25-brightgreen)
![Licencia](https://img.shields.io/badge/licencia-MIT-blue)

<img src="https://raw.githubusercontent.com/HugoDavidRS/loglens/main/docs/img/summary.png" alt="loglens summary en Windows PowerShell" width="820">

</div>

## ¿Por qué?

Cuando algo se cae, lo primero que haces es abrir el log y buscar a ojo con `grep`, `findstr` o
Excel. loglens hace ese trabajo por ti:

- **Un comando, cualquier formato.** Detecta solo si es un access log, un log de Python/Java,
  JSON Lines o un CSV (con `,` `;` tabulador o `|`), incluso comprimido en `.gz` o por tubería.
- **Encuentra el incidente.** `loglens spikes` marca los minutos anómalos con estadística robusta
  y te dice cuándo empezó, cuándo terminó y qué ruta o mensaje lo causó.
- **Reportes para compartir.** Un HTML de un solo archivo, sin internet, listo para un ticket.
- **Pensado para scripts.** Todo comando tiene `--json`; `spikes --fail` devuelve código 1 para cron o CI.
- **Archivos grandes.** Lee en streaming: ~90 000 líneas/s y memoria constante (~32 MB) en `filter`.

## Instalación

```powershell
# desde GitHub
pip install git+https://github.com/HugoDavidRS/loglens.git

# o desde el código
git clone https://github.com/HugoDavidRS/loglens.git
cd loglens
pip install -e ".[dev]"
```

Requiere Python 3.10 o superior. Funciona igual en Windows, Linux y macOS (la CI prueba los tres).

## Uso rápido

El repositorio trae logs de ejemplo con un incidente real simulado: de 14:20 a 14:27 el proveedor
de pagos falla y `/api/checkout` empieza a devolver 502/503/504 con latencias de varios segundos.

```powershell
loglens summary examples\access.log                   # panorama general
loglens spikes  examples\access.log                   # ¿hubo incidentes?
loglens top     examples\access.log --sort p95        # rutas más lentas
loglens filter  examples\app.log --level error -g timeout
loglens report  examples\access.log -o reporte.html   # reporte para compartir
```

### `spikes`: detección de incidentes

<img src="https://raw.githubusercontent.com/HugoDavidRS/loglens/main/docs/img/spikes.png" alt="loglens spikes" width="820">

### `top` y `filter`: lo más lento, lo que más falla, y solo lo que te importa

<img src="https://raw.githubusercontent.com/HugoDavidRS/loglens/main/docs/img/top.png" alt="loglens top y filter" width="820">

### `report`: reporte HTML autocontenido

<img src="https://raw.githubusercontent.com/HugoDavidRS/loglens/main/docs/img/report.png" alt="loglens report" width="820">

<img src="https://raw.githubusercontent.com/HugoDavidRS/loglens/main/docs/img/reporte-html.png" alt="Reporte HTML generado por loglens" width="820">

El reporte respeta el modo oscuro del sistema, no carga nada externo y escapa todo el contenido
del log (un `<script>` dentro de una URL no se ejecuta al abrirlo).

## Comandos

| Comando | Qué hace |
| --- | --- |
| `summary` | Registros, periodo, tasa de errores, ritmo por minuto, p50/p90/p99, códigos HTTP, niveles, top de rutas e IP. |
| `top` | Agrupa por `path`, `ip`, `status`, `method`, `level`, `minute`, `hour`, `logger` o cualquier columna extra, y ordena por `count`, `errors`, `error_rate`, `p50`, `p95`, `p99` o `bytes`. |
| `filter` | Devuelve los registros que cumplen los filtros, en su forma original, en JSON Lines o en CSV. |
| `spikes` | Detecta picos de `errors`, `requests` o `latency` (p95) por intervalo y los agrupa en incidentes. |
| `report` | Genera un reporte `.html`, `.md` o `.json` según la extensión de `-o`. |

### Filtros (sirven en todos los comandos)

| Opción | Ejemplo | Significado |
| --- | --- | --- |
| `--since` / `--until` | `--since 2h`, `--until "2026-11-30 14:30"` | Rango de tiempo, absoluto o relativo (`15m`, `2h`, `1d`). |
| `-s, --status` | `5xx`, `404`, `400-499`, `4xx,5xx` | Código HTTP. |
| `-l, --level` | `warning` | Nivel **mínimo** (deja pasar ERROR y CRITICAL). |
| `-p, --path` | `/api/*`, `checkout` | Comodín o texto contenido en la ruta. |
| `--ip`, `--method` | `--ip 10.0.`, `--method POST` | IP o prefijo; método HTTP. |
| `-g, --grep` + `-i` | `-g "timeout\|refused" -i` | Expresión regular sobre la línea completa. |
| `-e, --errors` | | Solo errores: HTTP 5xx o nivel ERROR o superior. |

### Formatos soportados

| Formato | Ejemplo de línea |
| --- | --- |
| `access` | `203.0.113.7 - - [30/Nov/2026:14:21:03 -0600] "POST /api/checkout HTTP/1.1" 503 157 "-" "Mozilla/5.0" 4.812` |
| `app` | `2026-11-30 14:21:00,120 ERROR [pagos.cliente] Tiempo de espera agotado` (las trazas multilínea se unen al registro) |
| `jsonl` | `{"time": "2026-11-30T14:21:00Z", "level": "error", "status": 502, "path": "/api/checkout", "duration_ms": 3100}` |
| `csv` | Encabezado con columnas como `fecha`, `timestamp`, `nivel`, `status`, `ruta`, `latencia_ms`... |

Los nombres de campo más comunes (`@timestamp`, `severity`, `status_code`, `url`, `remote_addr`,
`duration_ms`, `msg`...) se reconocen solos, en inglés y en español. Para columnas propias:

```powershell
loglens summary ventas.csv --map timestamp=fecha_hora --map level=gravedad
```

Las fechas se muestran con la hora tal como aparece en el archivo (`13:00 -0600` se lee como 13:00).

## Cómo detecta los picos

Para cada intervalo (`--bucket 1m` por defecto) loglens compara el valor con los 30 intervalos
anteriores usando la **mediana** y la **desviación absoluta mediana (MAD)** en lugar de la media y
la desviación estándar:

```
z robusto = 0.6745 · (x - mediana) / MAD
```

- La media se "contamina" con el propio incidente; la mediana no. Además, los intervalos ya
  marcados no entran a la línea base.
- Si la historia es casi constante (MAD = 0), la escala usa un mínimo razonable: la raíz de la
  mediana para conteos (el ruido esperado de un proceso de Poisson) y el 25 % de la mediana para
  latencia. Así 3 errores cuando lo normal es 0 sí cuentan, pero 27 peticiones cuando lo normal es
  22 no.
- El p95 de latencia se ignora en intervalos con menos de 5 muestras.
- Intervalos marcados separados por hasta 2 intervalos normales se unen en un solo incidente.

Se ajusta con `--threshold` (sensibilidad, 4 por defecto), `--baseline`, `--min-value` y `--bucket`.

## Uso en scripts

```powershell
# alerta en una tarea programada si hubo incidentes en la última hora
loglens spikes C:\logs\nginx\access.log --since 1h --fail
if ($LASTEXITCODE -eq 1) { Write-Host "Hay incidentes" }

# jq / ConvertFrom-Json
loglens top access.log -b ip -n 3 --json | ConvertFrom-Json

# también lee de la entrada estándar
Get-Content app.log | loglens summary -
```

## Arquitectura

```mermaid
flowchart LR
    A[archivo / .gz / stdin] --> B[detect_format]
    B --> C{lector}
    C -->|access| D[Record]
    C -->|app| D
    C -->|jsonl| D
    C -->|csv| D
    D --> E[Filters]
    E --> F[Summary]
    E --> G[top_groups]
    E --> H[build_buckets → detect]
    F & G & H --> I[Rich · JSON · HTML · Markdown]
```

| Módulo | Responsabilidad |
| --- | --- |
| `parsers.py` | Detección de formato y lectores en streaming; cuenta y muestra las líneas que no encajan. |
| `models.py` | `Record`: el modelo común al que se normaliza cualquier línea. |
| `timeparse.py` | Fechas ISO 8601, formato Apache, milisegundos con coma, tiempo Unix y relativas. |
| `filters.py` | Predicados combinables que se arman una vez y se evalúan por registro. |
| `stats.py` / `top.py` | Resumen en una sola pasada y agrupaciones con percentiles. |
| `anomaly.py` | Series por intervalo, z robusto y agrupación en incidentes. |
| `report.py` / `render.py` | Salidas HTML/Markdown/JSON y terminal con Rich. |

## Desarrollo

```powershell
pip install -e ".[dev]"
pytest --cov=loglens          # 109 pruebas, 97 % de cobertura
ruff check . ; ruff format --check . ; mypy
python scripts/generate_sample.py   # regenera examples/ (semilla fija)
```

La CI corre lint y mypy estricto, y las pruebas en Windows, Linux y macOS con Python 3.10 a 3.13.
Cada versión se publicó con su propio pull request; el historial está en
[CHANGELOG.md](CHANGELOG.md) y en [Releases](https://github.com/HugoDavidRS/loglens/releases).

## Licencia

[MIT](LICENSE) © Hugo David Rosas Labra
