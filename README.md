# Predicción de precios de carburantes en España

Trabajo de la asignatura **Desarrollo de Soluciones de IA (DSIA) 2026-2027** (Proyectos I, II y III,
el Trabajo Final).

Cada día el pipeline descarga el precio de los carburantes de todas las gasolineras de España,
el precio del petróleo Brent y el cambio euro/dólar. Con ese histórico, un modelo de
**scikit-learn** predice cuánto variará mañana el precio de cada carburante en cada estación, y un
modelo de **Hugging Face** redacta la previsión en lenguaje natural. Una **API (FastAPI)** y una
**página web** permiten buscar gasolineras, ver su histórico y la previsión de mañana, y vigilar el
estado del servicio y del modelo.

```text
Ministerio + FRED + BCE ─► ingesta ─► contrato de datos ─► historico/
                                                              │
                              ┌───────────────────────────────┘
                              ▼
                          features ─► entrenar (sklearn) ─► models/modelo.joblib
                              │                                   │
                              └────────────► predecir ◄───────────┘
                                                │
                                                ▼
                        data/predicciones.csv ─► explicación (Hugging Face o mock)
                                │
                                ▼
                        API (FastAPI) ─► página web (buscar · estación · modelo y estado)
```

| Documento | Contenido |
| --- | --- |
| [`docs/DEFENSA.md`](docs/DEFENSA.md) | Explicación detallada de cada decisión (modelo, hiperparámetros, validación) |
| [`models/INFORME_MODELO.md`](models/INFORME_MODELO.md) | Métricas del último entrenamiento (se genera al entrenar) |
| [`AI_USAGE.md`](AI_USAGE.md) | Uso de IA: en el pipeline y como ayuda al desarrollo |

## Dominio, datos y motivación

**Problema.** El precio de los carburantes cambia cada día y de forma distinta en cada estación.
Saber si mañana subirá o bajará en una estación concreta ayuda a decidir cuándo repostar.

**Por qué este dominio.** Los datos son públicos, oficiales, se actualizan a diario y cubren todas
las estaciones del país, lo que permite montar un pipeline real de ingesta, entrenamiento y
predicción diaria.

| Fuente | Qué aporta | Origen | Condiciones de uso |
| --- | --- | --- | --- |
| [Precio de carburantes en las gasolineras españolas](https://datos.gob.es/es/catalogo/e05068001-precio-de-carburantes-en-las-gasolineras-espanolas) | Precio de cada carburante en cada estación | Ministerio, servicio REST ([ayuda](https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/PreciosCarburantes/help)); en 2026 pasó de `sedeaplicaciones.minetur.gob.es`, que ahora responde 503, a `energia.serviciosmin.gob.es` | Datos abiertos del sector público; ver las condiciones de reutilización en la ficha del catálogo |
| [Brent, serie DCOILBRENTEU](https://fred.stlouisfed.org/series/DCOILBRENTEU) | Precio del barril en dólares | U.S. Energy Information Administration, vía FRED | Citar la fuente (EIA / FRED) |
| [EUR/USD, serie EXR.D.USD.EUR.SP00.A](https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A) | Dólares por euro | Banco Central Europeo | Reutilización libre citando la fuente (BCE) |

Los datos se descargan con el propio pipeline. El histórico (`historico/`) sí se guarda en el
repositorio, porque el servicio del Ministerio solo devuelve los precios del día.

## Instalación

```bash
git clone https://github.com/justoabellas03-hub/proyecto_dsia_26_27.git
cd proyecto_dsia_26_27
uv sync
```

## Uso

Todo el flujo se lanza con un solo comando:

```bash
uv run python -m pipeline_dsia                 # ingesta → entrenar (los lunes) → predecir → métricas
uv run python -m pipeline_dsia todo --reentrenar   # lo mismo, reentrenando aunque no sea lunes
```

Si un paso falla, sigue con el siguiente (sin ingesta predice con el último histórico) y al final
muestra un resumen de cada paso. También se puede lanzar cada paso por separado, en este orden:

```bash
uv run python -m pipeline_dsia ingesta --desde 2026-08-01   # 1. (solo la primera vez) rellenar el histórico
uv run python -m pipeline_dsia ingesta                      # 1. datos de hoy
uv run python -m pipeline_dsia entrenar                     # 2. entrenar el modelo sklearn
uv run python -m pipeline_dsia predecir                     # 3. predecir mañana + explicación
uv run python -m pipeline_dsia consultar --provincia sevilla --carburante gasoleo_a   # 4. consultar
```

| Comando | Qué hace | Genera |
| --- | --- | --- |
| `todo` (o sin comando) | Ingesta, entrenar (los lunes o con `--reentrenar`), predecir y métricas | Todo lo de abajo |
| `ingesta` | Descarga precios, Brent y EUR/USD y los valida | `historico/` |
| `entrenar` | Busca hiperparámetros, evalúa y guarda el modelo | `models/modelo.joblib`, `models/metricas.json`, `models/INFORME_MODELO.md` |
| `predecir` | Aplica el modelo al último día y explica el resultado | `data/predicciones.csv`, `data/informe_prediccion.md` |
| `consultar` | Muestra el precio previsto por estación, municipio, provincia, marca o carburante | (por pantalla) |
| `metricas` | Métricas descriptivas del día (Proyecto I) | `data/gasolineras_metricas.csv` |
| `web` | Arranca la API y la página web en http://127.0.0.1:8000 | `logs/api.log` |

Todos son subcomandos de `python -m pipeline_dsia` y aceptan `--help`. Los logs se escriben por pantalla y en `logs/`.

### Consultar la predicción

```bash
uv run python -m pipeline_dsia consultar --provincia madrid                           # todos los carburantes
uv run python -m pipeline_dsia consultar --municipio getafe --carburante gasolina_95  # + las 5 más baratas
uv run python -m pipeline_dsia consultar --estacion 4354                              # una estación (columna id)
uv run python -m pipeline_dsia consultar --rotulo repsol --provincia valencia --top 10
```

Los filtros se combinan y no distinguen tildes ni mayúsculas. Lee `data/predicciones.csv`, así
que antes hay que ejecutar `predecir`. Códigos de salida: `0` correcto · `1` ninguna estación
coincide · `2` no hay predicciones.

## API y página web (Proyecto III)

```bash
uv run python -m pipeline_dsia predecir     # solo si aún no existe data/predicciones.csv
uv run python -m pipeline_dsia web          # http://127.0.0.1:8000 · documentación en /docs
```

La API (`src/pipeline_dsia/api.py`) no calcula nada nuevo: lee lo que deja el pipeline
(`data/predicciones.csv`, `historico/` y `models/`) y reutiliza las funciones de `predecir.py`,
`historico.py` e `ia.py`. Si el pipeline diario actualiza los ficheros, la API los vuelve a leer
sin reiniciarse.

| Ruta | Qué devuelve |
| --- | --- |
| `GET /` | Página web: **Buscar** (filtros), **Estación** (histórico y previsión) y **Modelo y estado** |
| `GET /health` | `ok` o `degraded`, con los checks: predicciones, modelo, histórico y datos recientes (≤ 3 días) |
| `GET /api/opciones` | Provincias, municipios de una provincia, carburantes y marcas (para los desplegables) |
| `GET /api/predicciones` | Previsión de mañana con los filtros de `consultar`: `provincia`, `municipio`, `rotulo`, `carburante`, `top`, `exacto` |
| `GET /api/estaciones/{id}` | Datos de una estación, su previsión por carburante y los precios de los últimos `dias` (máx. 21) |
| `GET /api/modelo` | Métricas de test, hiperparámetros, variables y fechas del último entrenamiento |
| `POST /api/explicar` | Explicación en lenguaje natural de las estaciones filtradas; `proveedor` dice si es `hf` o `mock` |
| `GET /docs` | Documentación interactiva (Swagger), generada por FastAPI |

```bash
curl http://127.0.0.1:8000/health
curl "http://127.0.0.1:8000/api/predicciones?provincia=madrid&municipio=madrid&exacto=true&carburante=gasolina_95&top=5"
curl http://127.0.0.1:8000/api/estaciones/12145
curl -X POST http://127.0.0.1:8000/api/explicar -H "Content-Type: application/json" -d '{"provincia": "madrid", "carburante": "gasoleo_a"}'
```

En PowerShell usa `curl.exe` en lugar de `curl`; el `POST` es más cómodo de probar desde `/docs`
(botón *Try it out*).

La página web pide todo a estas rutas con `fetch` (`src/pipeline_dsia/web/app.js`): lo que se ve
en el navegador es la respuesta real de la API.

**Errores.** Todos tienen la misma forma, `{"error", "detalle", "request_id"}`, y nunca incluyen
trazas internas:

| Código | `error` | Cuándo |
| --- | --- | --- |
| 404 | `no_encontrado` | La estación no existe, o ninguna estación coincide con los filtros de `/api/explicar` |
| 422 | `peticion_no_valida` | Parámetro no válido (p. ej. `carburante=diesel` o `top=0`) |
| 503 | `sin_datos` / `sin_modelo` | Falta `data/predicciones.csv` o el modelo: el detalle dice qué comando ejecutar |
| 500 | `error_interno` | Error inesperado: la traza queda en `logs/api.log` con el mismo `request_id` |

**Logs.** Cada petición deja una línea en `logs/api.log` (y por pantalla) con el método, la ruta,
el código, lo que ha tardado y su `request_id`, que también se devuelve en la cabecera `X-Request-ID`.

**Fallo controlado (demo).** Renombra `data/predicciones.csv`: `/health` pasa a `degraded`,
`/api/predicciones` responde `503` con el comando que lo arregla y el log registra el aviso. Al
volver a ejecutar `predecir`, todo vuelve a `ok` sin reiniciar la API.

### Configuración

Copia `.env.example` como `.env` (no se sube a Git):

| Variable | Por defecto | Descripción |
| --- | --- | --- |
| `AI_PROVIDER` | `mock` | `mock` (sin red) o `hf` (Hugging Face) |
| `HF_TOKEN` | — | Token de Hugging Face, solo si `AI_PROVIDER=hf` |
| `HF_MODEL` | `meta-llama/Llama-3.1-8B-Instruct` | Modelo del Hub para `chat_completion` |

### Métricas descriptivas (Proyecto I)

```bash
uv run python -m pipeline_dsia metricas                        # ejecución con valores por defecto
uv run python -m pipeline_dsia metricas --top 5 --min-estaciones 30   # cambiar los rankings
uv run python -m pipeline_dsia metricas --salida otra_ruta.csv        # guardar el CSV en otra ruta
```

| Opción | Por defecto | Descripción |
| --- | --- | --- |
| `--top N` | 10 | Número de gasolineras en el ranking de más baratas |
| `--min-estaciones N` | 20 | Mínimo de gasolineras para que una marca aparezca en el ranking de marcas |
| `--salida RUTA_CSV` | `data/gasolineras_metricas.csv` | CSV donde se guardan las gasolineras válidas con sus métricas |

**Códigos de salida:** `0` correcto · `1` ninguna estación supera la validación · `2` error al descargar los datos.

## Ingesta diaria e histórico

Para entrenar un modelo que prediga el precio del día siguiente hace falta un histórico. El
endpoint del Ministerio solo devuelve los precios **actuales**, así que cada día se guarda una foto
de todas las estaciones válidas, junto con dos series de mercado que influyen en el precio:

| Fuente | Qué es | URL | Clave |
| --- | --- | --- | --- |
| Ministerio (actual) | Precios de hoy de todas las estaciones | `.../EstacionesTerrestres/` | No |
| Ministerio (histórico) | Precios de un día pasado (`dd-mm-aaaa`) | `.../EstacionesTerrestresHist/{fecha}` | No |
| [FRED – DCOILBRENTEU](https://fred.stlouisfed.org/series/DCOILBRENTEU) | Brent, USD/barril, días hábiles. CSV con toda la serie | `fredgraph.csv?id=DCOILBRENTEU` | No |
| [BCE – EXR](https://data.ecb.europa.eu/data/datasets/EXR/EXR.D.USD.EUR.SP00.A) | EUR/USD de referencia, diario | `data-api.ecb.europa.eu/.../D.USD.EUR.SP00.A` | No |

```bash
uv run python -m pipeline_dsia ingesta                       # precios de hoy + mercados
uv run python -m pipeline_dsia ingesta --desde 2026-06-01    # backfill de los días que falten
uv run python -m pipeline_dsia ingesta --sin-mercados        # solo precios
```

```text
historico/
├── precios/AAAA-MM-DD.csv.gz   # estaciones válidas de cada día (mismo contrato que el pipeline)
└── mercados.csv                # fecha, brent_usd, eurusd, brent_eur (todos los días del calendario)
```

- **Automatización.** `.github/workflows/pipeline_diario.yml` la ejecuta cada día y hace commit de
  `historico/`. Desde la pestaña *Actions → Pipeline diario → Run workflow* se puede lanzar a mano,
  también con una fecha para el backfill.
- **Idempotente.** Un fichero por día: repetir un día lo sobrescribe y el backfill se salta los
  días que ya existen. Si un día del backfill falla, se registra y se sigue con el resto.
- **Recupera los huecos sola.** La ingesta diaria, después de guardar el día, intenta descargar
  los días que falten de las dos últimas semanas (el Ministerio no respondió o el ordenador estaba
  apagado). Si el servicio sigue caído, lo deja para el día siguiente sin que falle la ingesta.
- **Robustez.** Cada descarga se reintenta 3 veces con espera creciente. Los logs van por pantalla y
  a `logs/ingesta.log`.
- **Mercados sin información del futuro.** Brent y EUR/USD no publican en fin de semana ni
  festivos: se rellenan **hacia delante** con el último valor conocido, nunca hacia atrás.
  `brent_eur = brent_usd / eurusd` es el coste del barril para un operador español.

## Modelo scikit-learn

Resumen; el detalle y la justificación de cada decisión están en [`docs/DEFENSA.md`](docs/DEFENSA.md).

- **Qué predice.** La variación del precio al día siguiente (`precio de mañana − precio de hoy`,
  en €/l) de cada estación y carburante. Se predice la variación y no el precio para poder
  compararse con la predicción trivial "mañana igual que hoy" (persistencia).
- **Variables.** Historia del propio precio (cambio en 1, 3 y 7 días), posición respecto a la
  media de su provincia, variación del Brent en euros (3, 7 y 14 días), día de la semana,
  coordenadas, carburante, provincia y tipo de venta.
- **Modelo.** `HistGradientBoostingRegressor` dentro de un `Pipeline` con `ColumnTransformer`.
- **Hiperparámetros.** `GridSearchCV` sobre `learning_rate`, `max_iter` y `max_leaf_nodes`
  (8 combinaciones) con validación cruzada temporal por días.
- **Evaluación.** Los últimos días son el test (nunca partición aleatoria). Se comparan
  persistencia, Ridge y gradient boosting con MAE, RMSE y acierto de dirección.
- **Sin fuga de información.** El Brent se usa con 10 días de retraso (FRED lo publica tarde),
  los mercados se rellenan solo hacia delante y los huecos de días no se cruzan.
- **Persistencia.** `models/modelo.joblib` (joblib) + `models/metricas.json`.
- **Métricas.** En [`models/INFORME_MODELO.md`](models/INFORME_MODELO.md), que se regenera en
  cada entrenamiento.
- **Reentrenar.** `uv run python -m pipeline_dsia entrenar` (con `--sin-busqueda` reutiliza los
  hiperparámetros anteriores). En GitHub Actions se reentrena cada lunes.

## Hugging Face (borde de IA)

| | |
| --- | --- |
| **Tarea Inference** | `chat_completion` |
| **Modelo del Hub** | `meta-llama/Llama-3.1-8B-Instruct` (variable `HF_MODEL`) |
| **Para qué** | Redactar en lenguaje natural la previsión calculada por scikit-learn (post-proceso) |
| **Cliente** | `src/pipeline_dsia/ia.py`: contratos pydantic, `ClienteMock` y `ClienteHF` con la misma interfaz |
| **En tests y CI** | Siempre **mock** (sin red ni token). `pytest -m hf_real` prueba el proveedor real |

El modelo de lenguaje no calcula nada: recibe un resumen con las cifras y lo redacta. Si la API
falla, el pipeline sigue con el mock.

## Automatización

**Ejecución diaria (local).** En GitHub Actions el paso de ingesta terminaba con código 2: los
precios del Ministerio se guardaban, pero fallaba la descarga de los datos de mercado (Brent y
EUR/USD), y con ella todo el workflow. Por eso el pipeline diario se ejecuta en local con el
Programador de tareas de Windows: `scripts/pipeline_local.ps1` lanza `python -m pipeline_dsia todo`
(ingesta → entrenar los lunes → predecir → métricas), guarda `historico/` y `models/` con un commit
y hace push. El registro queda en `logs/pipeline_local.log`.

El script está preparado para cómo se usa un portátil:

- **Espera a tener red** (hasta 10 minutos): al encender o despertar el ordenador, la conexión tarda
  en llegar y antes fallaban la descarga y el `git pull` con *Could not resolve host*.
- **Git nunca abre un editor** (`--no-edit`): en una tarea programada nadie lo cierra y el merge se
  quedaba a medias, bloqueando las sincronizaciones siguientes. Si `git pull` tiene conflictos, deshace
  el merge, sigue con el pipeline y no hace push hasta que se resuelva a mano.
- **Termina con el código del pipeline**, así la columna *Último resultado* del Programador de tareas
  muestra si algún paso ha fallado.

Para registrar la tarea (PowerShell, una sola vez):

```powershell
$script = "$PWD\scripts\pipeline_local.ps1"
$accion = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$cuando = New-ScheduledTaskTrigger -Daily -At 9:00
$ajustes = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName "Pipeline DSIA" -Action $accion -Trigger $cuando -Settings $ajustes
```

- `-StartWhenAvailable`: si el ordenador estaba apagado a esa hora, la tarea se lanza al encenderlo.
- `-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries`: por defecto Windows no lanza la tarea con
  el portátil a batería, y la corta si se desenchufa a mitad.
- `-ExecutionTimeLimit 1 h`: si algo se queda colgado, se corta y no bloquea la del día siguiente.

Para comprobar cuándo se ejecutó por última vez y con qué resultado (0 = todo bien):

```powershell
Get-ScheduledTaskInfo -TaskName "Pipeline DSIA" | Format-List LastRunTime, LastTaskResult, NextRunTime, NumberOfMissedRuns
```

**GitHub Actions.** `.github/workflows/pipeline_diario.yml` hace lo mismo, pero solo se lanza a
mano (botón *Run workflow*); si la ingesta falla, continúa con el último histórico y deja un aviso.
`.github/workflows/ci.yml` ejecuta los tests de las partes A y B en cada push y pull request.

## Despliegue (Render)

### Cómo acceder

| Qué | Dirección |
| --- | --- |
| Página web (buscar, estación, modelo y estado) | https://proyecto-carburantes-dsia.onrender.com |
| Documentación interactiva de la API (Swagger) | https://proyecto-carburantes-dsia.onrender.com/docs |
| Estado del servicio en JSON | https://proyecto-carburantes-dsia.onrender.com/health |

Si nadie la ha visitado en los últimos 15 minutos, la primera carga tarda alrededor de un minuto
(Render despierta el servicio y mientras tanto enseña una página de espera); después va al momento.
El indicador de la cabecera dice **Servicio OK** o **Servicio degradado**: degradado significa que
la web funciona con los últimos datos, pero que el último día descargado tiene más de 3 días.

### Configuración del servicio

La API y la web se despliegan como un único *web service* gratuito de Render, configurado en
[`render.yaml`](render.yaml). Render detecta `uv.lock` y usa uv, y toma la versión de Python de
`.python-version` (3.12).

| Paso | Comando | Qué hace |
| --- | --- | --- |
| Build | `uv sync --locked --no-dev && uv run --no-sync python -m pipeline_dsia predecir` | Instala las dependencias exactas de `uv.lock` (sin las de desarrollo) y genera `data/predicciones.csv` con el modelo y el histórico del repositorio, sin internet ni secretos |
| Arranque | `uv run --no-sync python -m pipeline_dsia web --host 0.0.0.0` | Arranca uvicorn en el puerto que da Render (variable `PORT`) |
| Health check | `/health` | Render solo pasa el tráfico a la versión nueva si responde 200 |

Variables de entorno: solo `AI_PROVIDER=mock`. Para usar Hugging Face, `AI_PROVIDER=hf` y
`HF_TOKEN` como secreto en el panel de Render (nunca en el repositorio).

**Datos actualizados.** El despliegue automático está activado: cada push a `main`, también el del
pipeline diario del portátil, vuelve a desplegar y el build recalcula las predicciones.

**Comprobar un despliegue** (también sirve en local con `http://127.0.0.1:8000`):

```bash
uv run python scripts/smoke_test.py https://proyecto-carburantes-dsia.onrender.com
```

Prueba `/health`, la página, una búsqueda, la ficha de una estación, la explicación con IA y los
errores controlados (422 y 404). Termina con código 0 si todo está bien.

**Volver a una versión anterior.** En el panel de Render, *Events*, botón *Rollback* del despliegue
bueno; o en Git, `git revert <commit>` y push. Las versiones entregadas llevan etiqueta (`v1.0.0`).

**Limitaciones del plan gratuito.** El servicio se duerme tras 15 minutos sin visitas y la primera
petición tarda alrededor de un minuto en despertarlo; tiene 512 MB de RAM y un disco efímero, que
aquí no importa porque los datos vienen del repositorio en cada despliegue. Cada espacio de
trabajo tiene 750 horas gratuitas al mes; un servicio despierto todo el mes gasta unas 744.

**Mantenerlo despierto (opcional).** Basta con que algo visite `/health` cada menos de 15 minutos,
por ejemplo un monitor gratuito de UptimeRobot cada 5 minutos, que además avisa por correo si la web
se cae. Con un único servicio gratuito en la cuenta, caben las 744 horas del mes.

## Incidencias

### La API del Ministerio cambió de dirección (diciembre de 2026)

- **Síntoma.** Del 3 al 9 de diciembre la ingesta diaria falló todos los días: el servicio de precios
  respondía `503 Service Unavailable` (y a veces cortaba la conexión segura), también para los días
  pasados. El pipeline siguió funcionando con el último histórico, así que la web enseñaba la
  previsión del 3 de diciembre y `/health` marcaba `degraded` (`datos_recientes: false`).
- **Causa.** El Ministerio trasladó el servicio REST de `sedeaplicaciones.minetur.gob.es`, que ahora
  responde 503 de forma permanente, a `energia.serviciosmin.gob.es`, con las mismas rutas y el mismo
  formato. No hubo aviso en el catálogo de datos.gob.es; lo confirmamos porque otros proyectos que
  usan la misma API documentaban el cambio.
- **Diagnóstico.** `logs/ingesta.log` y `logs/pipeline_local.log` (503 en cada intento y con cada
  método de conexión), el aviso de `/health` en la web y el resumen del comando `todo`
  (`ingesta falló (código 2)`).
- **Solución.** La dirección está en un solo sitio, `HOST_API` en `config.py`, así que el arreglo fue
  cambiar una línea. En la primera ingesta con la dirección nueva, `recuperar_huecos` descargó sola
  los 7 días que faltaban (1 y 3–8 de diciembre) desde el histórico del Ministerio.
- **Aprendido.** Un `503` que dura días no es una caída puntual: hay que revisar si la fuente ha
  cambiado. El pipeline no se rompió (siguió prediciendo con los últimos datos y lo avisó), y al
  volver la fuente se recuperó sin trabajo a mano.

Esa misma semana salieron otros fallos de la tarea programada, que ya están corregidos (ver
[Automatización](#automatización)): arrancaba sin red al encender el portátil, un `git pull` se quedó
esperando un editor y dejó un merge a medias, y con los ajustes por defecto Windows no la lanzaba
con el portátil a batería.

## Próximos pasos

- **Monitorización del error real**: comparar cada día la predicción de ayer con el precio real.
- Reentrenamiento cuando el error supere un umbral.
- Nuevas variables: marca (clasificada), régimen fiscal y festivos.

## Estructura

```text
.github/workflows/
├── ci.yml              # CI común: tests de la parte A y de la parte B
└── pipeline_diario.yml # ingesta → entrenar → predecir, cada día
parte_a/ejercicio_ventas/ # parte A: pipeline de ventas (ver su README)
src/pipeline_dsia/
├── __main__.py     # línea de comandos: un subcomando por paso (metricas, ingesta, entrenar, predecir, consultar, web)
├── config.py       # constantes (URL, columnas, rangos), excepciones, variables de entorno (.env) y logs
├── loader.py       # descargas con reintentos: API del Ministerio, Brent (FRED) y EUR/USD (BCE)
├── validator.py    # contrato de datos (pydantic) de una estación y validación
├── metrics.py      # métricas descriptivas del día
├── historico.py    # almacén histórico (un fichero por día), ingesta diaria y backfill
├── modelo.py       # features, modelo sklearn (validación temporal, búsqueda, métricas, joblib) y entrenamiento
├── predecir.py     # inferencia + explicación, y consulta de las predicciones
├── ia.py           # cliente de IA: contratos, mock y Hugging Face
├── api.py          # API (FastAPI): rutas, errores, logs con request_id y caché de los ficheros
└── web/            # página web que consume la API: index.html, app.js y estilos.css
test/
├── conftest.py            # estaciones, respuesta de la API e histórico sintético inventados
├── test_cli.py            # subcomandos y opciones de la línea de comandos
├── test_loader.py         # reintentos, métodos de conexión y CSV de mercados
├── test_validator.py      # normalización y reglas del contrato
├── test_metrics.py
├── test_historico.py      # histórico, ingesta y backfill
├── test_modelo.py         # features y modelo: incluye guardar → cargar → predecir
├── test_predecir.py       # consulta de las predicciones
├── test_ia.py             # mock y cliente HF simulado
├── test_api.py            # rutas de la API, errores, /health, página web y comando web
└── test_integration.py    # integración: métricas de principio a fin e histórico → entrenar → predecir
models/                     # modelo entrenado, métricas e informe
historico/                  # datos diarios (los genera la ingesta)
docs/DEFENSA.md             # explicación detallada de las decisiones
docs/DiagramaPipeline.drawio # diagrama del pipeline (draw.io)
scripts/pipeline_local.ps1  # pipeline diario en el portátil (Programador de tareas)
scripts/smoke_test.py       # prueba rápida de la API y la web desplegadas
render.yaml                 # despliegue en Render
LICENSE                     # licencia MIT
```

## Validación de los datos

Cada estación pasa por el contrato `Estacion` (pydantic). Una estación se descarta si:

| Regla | Detalle |
| --- | --- |
| Identificadores | `IDEESS`, municipio, provincia y comunidad deben ser códigos numéricos con el formato esperado |
| Tipo de venta | Solo `P` (venta al público) o `R` (venta restringida a socios) |
| Código postal | 5 dígitos, si existe |
| Coordenadas | Dentro de España, incluidas Canarias (latitud 27–44,5; longitud −18,5–4,5) |
| Precios | Entre 0,5 y 3,5 €/l, si existen. Un precio vacío significa que la estación no vende ese carburante y **no** es un error |
| Al menos un carburante | La estación debe vender al menos uno de los 4 carburantes analizados |
| Duplicados | Si un `IDEESS` aparece dos veces, se queda la primera estación |

Carburantes analizados: **gasolina 95 E5, gasolina 98 E5, gasóleo A y gasóleo premium**. Quedan
fuera el AdBlue (es un aditivo, no un carburante), el gasóleo B (es agrícola y tiene otra
fiscalidad) y los gases, que se venden por kilo y no se pueden comparar con los demás.

## Métricas

| Métrica | Función | Qué responde |
| --- | --- | --- |
| Precio medio por provincia | `precio_medio_por_provincia` | Precio medio de cada carburante en cada provincia y la media de todos ellos |
| Comparación con la provincia | `comparar_con_provincia` | Añade a cada estación el precio medio de su provincia (`media_prov_<carburante>`) y cuánto más cara o más barata es, por carburante (`dif_<carburante>`) y en conjunto (`dif_media`) |
| Gasolineras más baratas | `mas_baratas` | Las N gasolineras más baratas de España teniendo en cuenta todos sus carburantes |
| Precio por marca | `precio_medio_por_marca` | Qué marcas son más baratas o más caras que la media de su zona |
| Gasolina frente a gasóleo | `diferencia_gasolina_gasoleo` y `media_diferencia_gasolina_gasoleo` | Diferencia entre gasolina 95 y gasóleo A en cada estación y su media en España |

Todas las métricas se apoyan en dos funciones base: `media_carburante` (media de un carburante,
en toda España o por grupo) y `media_gasolinera` (media de varias columnas en cada estación).

## Resultados (métricas descriptivas)

Cada ejecución guarda un CSV (por defecto `data/gasolineras_metricas.csv`, se sobrescribe en
cada ejecución) con una fila por gasolinera válida y estas columnas:

| Columnas | Contenido |
| --- | --- |
| `id`, `rotulo`, `tipo_venta`, `direccion`, `codigo_postal`, `municipio`, `provincia`, `id_municipio`, `id_provincia`, `id_ccaa`, `latitud`, `longitud` | Datos de la estación |
| `gasolina_95`, `gasolina_98`, `gasoleo_a`, `gasoleo_premium` | Precios (€/l). Vacío si no vende ese carburante |
| `media_prov_<carburante>` | Precio medio de ese carburante en la provincia de la estación |
| `dif_<carburante>` | Precio de la estación menos la media de su provincia (negativo = más barata) |
| `dif_media` | Media de las diferencias anteriores: si la estación es, en conjunto, más cara o más barata que su provincia |
| `dif_gasolina_gasoleo` | Gasolina 95 menos gasóleo A en esa estación |

El fichero se guarda en UTF-8 con BOM, para que Excel muestre bien las tildes.

## Decisiones de diseño

- **Comparaciones justas entre estaciones y marcas.** No se compara la media de los precios de cada
  estación, porque saldría barata una estación que solo vende gasóleo A (el carburante más barato)
  y cara la que vende gasolina 98. En su lugar, cada precio se compara con la media **del mismo
  carburante** y después se promedian esas diferencias (`dif_media`, `dif_nacional`).
- **Las marcas se comparan con la media de su provincia.** Así una marca con muchas estaciones en
  provincias baratas no sale barata solo por dónde está.
- **Venta restringida.** Las estaciones de venta restringida solo venden a socios, así que se
  excluyen del ranking de más baratas: no le sirven a un conductor cualquiera.
- **Mínimo de estaciones por marca.** Evita que una marca con una o dos gasolineras salga primera
  por casualidad.
- **Agrupación por códigos.** Se agrupa por `id_provincia` y no por el nombre, que puede venir
  escrito de formas distintas. Los rótulos de las marcas se pasan a mayúsculas y sin espacios.
- **Limpieza de formato fuera del contrato.** La API usa coma decimal (`"1,379"`).
  `normalizar_numeros` la cambia por punto antes del contrato, y el contrato se ocupa del tipo y
  de los rangos. El contrato convierte las cadenas vacías en `None`.
- **Alias en el contrato.** Los nombres de la API (`"C.P."`, `"Longitud (WGS84)"`) no son nombres
  válidos en Python. Los alias permiten usar nombres limpios (`codigo_postal`, `longitud`) en todo
  el código.

## Limitaciones

- **Canarias, Ceuta y Melilla** tienen otra fiscalidad sobre los carburantes y precios más bajos,
  así que dominan las comparaciones con la media nacional (`mas_baratas`).
- **Las medias por provincia** de carburantes poco vendidos (gasolina 98, gasóleo premium) se basan
  en pocas estaciones en algunas provincias y son menos fiables.
- **Se usa la media**, sensible a precios extremos. Cambiarla por la mediana solo requiere modificar
  `media_carburante`.

## Tests

```bash
uv run pytest                                          # todos los tests (sin conexión a internet)
uv run pytest --cov=pipeline_dsia --cov-report=term-missing
uv run pytest -m integration                           # solo integración (pipeline de métricas y del modelo)
uv run pytest -m hf_real                               # llamada real a Hugging Face (necesita HF_TOKEN)
```

Ningún test necesita conexión a internet (salvo `hf_real`, que se salta si no hay token):

- Las métricas se prueban con 5 estaciones inventadas, con resultados calculados a mano.
- Las descargas se simulan (`monkeypatch`).
- El validador se prueba regla a regla del contrato (id, código postal, tipo de venta,
  coordenadas, rangos de precio, duplicados) en `test_validator.py`.
- `test_integration.py` ejecuta el pipeline del Proyecto I de principio a fin con una
  respuesta de la API simulada (válidas, inválidas y repetidas) y comprueba el CSV final.
- El modelo se prueba con un histórico sintético (`crear_historico_sintetico` en `conftest.py`),
  incluida la carga del modelo guardado y la inferencia.
- El cliente de IA se prueba con el mock y con un cliente de Hugging Face simulado.
- La API se prueba con el `TestClient` de FastAPI sobre ficheros temporales: contrato de cada
  ruta, filtros, `422`/`404`/`503`/`500`, `request_id`, `/health` degradado y la página web.

Los tests de las dos partes se ejecutan en GitHub Actions en cada push y pull request
(`.github/workflows/ci.yml`).

## Licencia

MIT. Ver [`LICENSE`](LICENSE).
