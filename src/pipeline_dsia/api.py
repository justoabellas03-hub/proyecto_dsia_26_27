"""API y página web del proyecto (Proyecto III).

Uso:
    python -m pipeline_dsia web                       # http://127.0.0.1:8000
    python -m pipeline_dsia web --host 0.0.0.0 --puerto 8000
    uvicorn pipeline_dsia.api:app --reload            # lo mismo, recargando al cambiar el código

Rutas:
    GET  /                          página web: buscador, estación, modelo y estado
    GET  /health                    estado del servicio: ok | degraded, con los checks
    GET  /api/opciones              provincias, municipios de una provincia, carburantes y marcas
    GET  /api/predicciones          previsión de mañana con filtros (los mismos que 'consultar')
    GET  /api/estaciones/{id}       histórico reciente y previsión de una estación
    GET  /api/modelo                métricas e hiperparámetros del último entrenamiento
    POST /api/explicar              explicación en lenguaje natural (mock o Hugging Face)
    GET  /docs                      documentación interactiva (la genera FastAPI)

La API no calcula nada nuevo: lee lo que deja el pipeline (data/predicciones.csv,
historico/ y models/) y reutiliza las funciones de predecir.py, historico.py e ia.py.
Así la web enseña exactamente lo mismo que el comando 'consultar'.

Secciones:
    1. Datos: lectura de los ficheros del pipeline con caché en memoria.
    2. Aplicación: rutas, errores y registro de cada petición.
"""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Annotated, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from pipeline_dsia.config import DataLoadError, ModelError, configurar_logs, leer_configuracion
from pipeline_dsia.historico import CARPETA_HISTORICO, cargar_historico
from pipeline_dsia.ia import NOMBRES, ClienteIA, crear_cliente, explicar_con_respaldo
from pipeline_dsia.modelo import CARPETA_MODELOS
from pipeline_dsia.predecir import (
    PREDICCIONES_POR_DEFECTO, cargar_predicciones, filtrar, mas_baratas_previstas, normalizar, resumen_por_carburante,
    resumir,
)
from pipeline_dsia.validator import CAMPOS_PRECIO

log = logging.getLogger(__name__)

WEB = Path(__file__).parent / "web"        # index.html, app.js y estilos.css

# Carburantes que acepta la API (los mismos que CAMPOS_PRECIO; un test lo comprueba)
Carburante = Literal["gasolina_95", "gasolina_98", "gasoleo_a", "gasoleo_premium"]

DIAS_HISTORIAL = 21        # días del histórico que se guardan en memoria para la vista de estación
DIAS_MAX_SIN_DATOS = 3     # si el último día del histórico es más antiguo, /health avisa (degraded)

try:
    VERSION = metadata.version("pipeline-dsia")
except metadata.PackageNotFoundError:
    VERSION = "dev"


# ======================================================================================
# 1. Datos
# ======================================================================================

class Almacen:
    """Lee los ficheros que deja el pipeline y los guarda en memoria hasta que cambian.

    El pipeline diario reescribe data/predicciones.csv y añade un día al histórico:
    la API lo detecta (por la fecha de modificación o por el último fichero) y
    vuelve a leer, sin tener que reiniciar el servidor.
    """

    def __init__(self, predicciones: Path, historico: Path, modelos: Path):
        self.ruta_predicciones = Path(predicciones)
        self.carpeta_historico = Path(historico)
        self.carpeta_modelos = Path(modelos)
        self._predicciones: tuple[float | None, pd.DataFrame | None] = (None, None)
        self._historico: tuple[tuple | None, pd.DataFrame | None] = (None, None)

    def predicciones(self) -> pd.DataFrame:
        """data/predicciones.csv. DataLoadError si todavía no existe."""
        if not self.ruta_predicciones.exists():
            raise DataLoadError(f"No existe {self.ruta_predicciones}: ejecuta antes 'python -m pipeline_dsia predecir'")
        modificado = self.ruta_predicciones.stat().st_mtime
        if self._predicciones[0] != modificado:
            self._predicciones = (modificado, cargar_predicciones(self.ruta_predicciones))
        return self._predicciones[1]

    def ficheros_historico(self) -> list[Path]:
        return sorted((self.carpeta_historico / "precios").glob("*.csv.gz"))

    def ultimo_dia_historico(self) -> date | None:
        ficheros = self.ficheros_historico()
        return date.fromisoformat(ficheros[-1].name.removesuffix(".csv.gz")) if ficheros else None

    def historico_reciente(self) -> pd.DataFrame:
        """Los últimos DIAS_HISTORIAL días del histórico (formato ancho). DataLoadError si no hay."""
        ficheros = self.ficheros_historico()
        clave = (ficheros[-1].name, len(ficheros)) if ficheros else None
        if clave is None or self._historico[0] != clave:
            self._historico = (clave, cargar_historico(self.carpeta_historico, ultimos_dias=DIAS_HISTORIAL))
        return self._historico[1]

    def metricas_modelo(self) -> dict:
        """models/metricas.json del último entrenamiento. ModelError si no existe."""
        ruta = self.carpeta_modelos / "metricas.json"
        if not ruta.exists():
            raise ModelError(f"No existe {ruta}: ejecuta antes 'python -m pipeline_dsia entrenar'")
        return json.loads(ruta.read_text(encoding="utf-8"))

    def hay_modelo(self) -> bool:
        return (self.carpeta_modelos / "modelo.joblib").exists()


def registros(df: pd.DataFrame) -> list[dict]:
    """DataFrame → lista de diccionarios con tipos de Python (NaN → None) para el JSON."""
    return json.loads(df.to_json(orient="records", force_ascii=False))


def texto(valor) -> str | None:
    """Un valor de texto de una fila (None si falta, sin espacios sobrantes)."""
    return None if pd.isna(valor) else str(valor).strip()


def numero(valor) -> float | None:
    return None if valor is None or pd.isna(valor) else float(valor)


def filas_estacion(filas: pd.DataFrame) -> list[dict]:
    """Columnas de una estación en la respuesta, con la variación también en céntimos."""
    salida = filas[["id", "rotulo", "municipio", "provincia", "carburante",
                    "precio_hoy", "variacion_prevista", "precio_previsto"]].copy()
    salida["variacion_cts"] = (salida["variacion_prevista"] * 100).round(2)
    salida["rotulo"] = salida["rotulo"].str.strip()
    return registros(salida)


def filtrar_api(filas: pd.DataFrame, provincia: str | None = None, municipio: str | None = None,
               rotulo: str | None = None, carburante: str | None = None, exacto: bool = False) -> pd.DataFrame:
    """Los filtros de 'consultar' (texto contenido, sin tildes) y, con exacto=True, provincia y
    municipio deben coincidir enteros: así el municipio «Madrid» no incluye «Humanes de Madrid».
    """
    filas = filtrar(filas, provincia, municipio, rotulo, None, carburante)
    if exacto:
        for columna, valor in (("provincia", provincia), ("municipio", municipio)):
            if valor:
                filas = filas[filas[columna].fillna("").map(normalizar) == normalizar(valor)]
    return filas


def ordenar_carburantes(df: pd.DataFrame) -> pd.DataFrame:
    """Mismo orden de carburantes en toda la API: el de CAMPOS_PRECIO."""
    orden = {c: i for i, c in enumerate(CAMPOS_PRECIO)}
    return df.sort_values("carburante", key=lambda s: s.map(orden)).reset_index(drop=True)


class PeticionExplicacion(BaseModel):
    """Filtros de /api/explicar (los mismos que /api/predicciones)."""
    provincia: str | None = None
    municipio: str | None = None
    rotulo: str | None = None
    carburante: Carburante | None = None
    exacto: bool = False


# ======================================================================================
# 2. Aplicación
# ======================================================================================

def error_json(request: Request, codigo: int, error: str, detalle) -> JSONResponse:
    """Todos los errores tienen la misma forma: {error, detalle, request_id}."""
    return JSONResponse(status_code=codigo, content={
        "error": error, "detalle": detalle, "request_id": getattr(request.state, "request_id", None),
    })


def crear_app(predicciones: Path = PREDICCIONES_POR_DEFECTO, historico: Path = CARPETA_HISTORICO,
              modelos: Path = CARPETA_MODELOS, cliente: ClienteIA | None = None) -> FastAPI:
    """Crea la aplicación. Los tests la crean con carpetas temporales y el cliente mock."""
    config = leer_configuracion()
    almacen = Almacen(predicciones, historico, modelos)
    cliente_ia = cliente or crear_cliente(config)

    @asynccontextmanager
    async def ciclo_de_vida(_app: FastAPI):
        configurar_logs("api")
        log.info("API arrancada (versión %s) · predicciones=%s · proveedor de IA=%s",
                 VERSION, almacen.ruta_predicciones, config.ai_provider)
        yield

    app = FastAPI(
        title="Precios de carburantes · DSIA",
        description="Previsión del precio de mañana en las gasolineras de España (modelo scikit-learn) "
                    "y explicación en lenguaje natural (Hugging Face o mock).",
        version=VERSION,
        lifespan=ciclo_de_vida,
    )
    app.state.almacen = almacen

    # --- Registro de cada petición ----------------------------------------------------

    @app.middleware("http")
    async def registrar_peticion(request: Request, call_next):
        """Una línea de log por petición, con su request_id y lo que ha tardado."""
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
        request.state.request_id = request_id
        inicio = time.perf_counter()
        try:
            respuesta = await call_next(request)
        except Exception:
            log.exception("%s %s 500 %.0f ms rid=%s", request.method, request.url.path,
                          (time.perf_counter() - inicio) * 1000, request_id)
            raise
        respuesta.headers["X-Request-ID"] = request_id
        log.info("%s %s %d %.0f ms rid=%s", request.method, request.url.path, respuesta.status_code,
                 (time.perf_counter() - inicio) * 1000, request_id)
        return respuesta

    # --- Errores: cada tipo con su código HTTP y sin trazas al cliente ----------------

    @app.exception_handler(DataLoadError)
    async def sin_datos(request: Request, exc: DataLoadError):
        log.warning("Sin datos: %s", exc)
        return error_json(request, 503, "sin_datos", str(exc))

    @app.exception_handler(ModelError)
    async def sin_modelo(request: Request, exc: ModelError):
        log.warning("Sin modelo: %s", exc)
        return error_json(request, 503, "sin_modelo", str(exc))

    @app.exception_handler(StarletteHTTPException)
    async def error_http(request: Request, exc: StarletteHTTPException):
        error = {404: "no_encontrado", 405: "metodo_no_permitido"}.get(exc.status_code, "error_http")
        return error_json(request, exc.status_code, error, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def peticion_no_valida(request: Request, exc: RequestValidationError):
        return error_json(request, 422, "peticion_no_valida", jsonable_encoder(exc.errors()))

    @app.exception_handler(Exception)
    async def error_interno(request: Request, exc: Exception):
        # La traza ya está en el log (registrar_peticion); al cliente solo le llega el request_id
        return error_json(request, 500, "error_interno",
                          "Error inesperado: busca este request_id en logs/api.log")

    # --- Página web ---------------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def inicio():
        return FileResponse(WEB / "index.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")

    # --- Estado del servicio ------------------------------------------------------------

    @app.get("/health", tags=["estado"])
    def health():
        """ok si están las predicciones, el modelo y datos recientes; si falta algo, degraded.

        Siempre responde 200: el servicio sigue funcionando con lo último que tiene.
        No llama a la IA ni a internet, para que sea rápido y fiable.
        """
        try:
            filas = almacen.predicciones()
            fecha_prediccion, n_predicciones = str(filas["fecha_prediccion"].iloc[0]), len(filas)
        except DataLoadError:
            fecha_prediccion, n_predicciones = None, 0
        ultimo_dia = almacen.ultimo_dia_historico()
        checks = {
            "predicciones": n_predicciones > 0,
            "modelo": almacen.hay_modelo(),
            "historico": ultimo_dia is not None,
            "datos_recientes": ultimo_dia is not None and (date.today() - ultimo_dia).days <= DIAS_MAX_SIN_DATOS,
        }
        return {
            "status": "ok" if all(checks.values()) else "degraded",
            "checks": checks,
            "fecha_prediccion": fecha_prediccion,
            "predicciones": n_predicciones,
            "ultimo_dia_historico": ultimo_dia.isoformat() if ultimo_dia else None,
            "proveedor_ia": config.ai_provider,
            "version": VERSION,
            "hora": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    # --- Datos para la web ----------------------------------------------------------------

    @app.get("/api/opciones", tags=["predicciones"])
    def opciones(provincia: str | None = None):
        """Valores para los desplegables: provincias, municipios de una provincia, carburantes y marcas."""
        filas = almacen.predicciones()
        municipios = filtrar_api(filas, provincia=provincia, exacto=True)["municipio"] if provincia else pd.Series(dtype=str)
        marcas = filas.drop_duplicates("id")["rotulo"].dropna().str.strip().str.upper().value_counts()
        return {
            "provincias": sorted(filas["provincia"].dropna().unique().tolist()),
            "municipios": sorted(municipios.dropna().unique().tolist()),
            "carburantes": [{"id": c, "nombre": NOMBRES[c]} for c in CAMPOS_PRECIO],
            "marcas": sorted(marcas.head(40).index.tolist()),
        }

    @app.get("/api/predicciones", tags=["predicciones"])
    def predicciones(
        provincia: str | None = None,
        municipio: str | None = None,
        rotulo: str | None = None,
        carburante: Carburante | None = None,
        top: Annotated[int, Query(ge=1, le=200)] = 20,
        exacto: bool = False,
    ):
        """Previsión de mañana de las estaciones que cumplen los filtros.

        Provincia, municipio y marca se buscan sin tildes ni mayúsculas y basta con una parte
        del nombre; con exacto=true, provincia y municipio deben coincidir enteros (la web lo usa
        con sus desplegables). La lista de estaciones (las más baratas mañana) solo sale si se
        elige un carburante.
        """
        todas = almacen.predicciones()
        filas = filtrar_api(todas, provincia, municipio, rotulo, carburante, exacto)
        resumen = ordenar_carburantes(resumen_por_carburante(filas)) if not filas.empty else pd.DataFrame()
        estaciones = mas_baratas_previstas(filas, top) if carburante and not filas.empty else pd.DataFrame()
        return {
            "fecha_prediccion": str(todas["fecha_prediccion"].iloc[0]),
            "filtros": {"provincia": provincia, "municipio": municipio, "rotulo": rotulo,
                        "carburante": carburante, "top": top, "exacto": exacto},
            "total_estaciones": int(filas["id"].nunique()),
            "resumen": [{**r, "nombre": NOMBRES[r["carburante"]]} for r in registros(resumen)],
            "estaciones": filas_estacion(estaciones) if not estaciones.empty else [],
        }

    @app.get("/api/estaciones/{id_estacion}", tags=["predicciones"])
    def estacion(id_estacion: str, dias: Annotated[int, Query(ge=1, le=DIAS_HISTORIAL)] = 14):
        """Datos de una estación: su previsión para mañana y los precios de los últimos días."""
        id_estacion = id_estacion.strip()
        prevision = ordenar_carburantes(filtrar(almacen.predicciones(), estacion=id_estacion))
        historico = almacen.historico_reciente()
        propios = historico[historico["id"] == id_estacion].sort_values("fecha").tail(dias)
        if prevision.empty and propios.empty:
            raise HTTPException(status_code=404, detail=f"No hay ninguna estación con id {id_estacion}")

        base = propios.iloc[-1] if not propios.empty else prevision.iloc[0]
        historial = propios[["fecha", *CAMPOS_PRECIO]].copy()
        historial["fecha"] = historial["fecha"].dt.strftime("%Y-%m-%d")
        return {
            "id": id_estacion,
            "rotulo": texto(base["rotulo"]),
            "municipio": texto(base["municipio"]),
            "provincia": texto(base["provincia"]),
            "latitud": numero(base.get("latitud")),
            "longitud": numero(base.get("longitud")),
            "fecha_prediccion": str(prevision["fecha_prediccion"].iloc[0]) if not prevision.empty else None,
            "prevision": [{**f, "nombre": NOMBRES[f["carburante"]]} for f in filas_estacion(prevision)]
                         if not prevision.empty else [],
            "historial": registros(historial),
        }

    @app.get("/api/modelo", tags=["modelo"])
    def modelo():
        """Métricas de test, hiperparámetros, variables y fechas del último entrenamiento."""
        return almacen.metricas_modelo()

    @app.post("/api/explicar", tags=["ia"])
    def explicar(peticion: PeticionExplicacion):
        """Explicación en lenguaje natural de la previsión de las estaciones filtradas.

        Usa Hugging Face si AI_PROVIDER=hf y hay token; si no, o si falla, el mock.
        El campo 'proveedor' de la respuesta dice cuál se ha usado.
        """
        filas = filtrar_api(almacen.predicciones(), peticion.provincia, peticion.municipio,
                            peticion.rotulo, peticion.carburante, peticion.exacto)
        if filas.empty:
            raise HTTPException(status_code=404, detail="Ninguna estación coincide con esos filtros")
        # resumir() espera la fecha como fecha y la variación del Brent, que no está en el CSV
        resumen = resumir(filas.assign(fecha_prediccion=pd.to_datetime(filas["fecha_prediccion"]),
                                       var_brent_7=float("nan")))
        explicacion = explicar_con_respaldo(cliente_ia, resumen)
        log.info("Explicación con '%s' para %d estaciones", explicacion.proveedor, filas["id"].nunique())
        return {
            "texto": explicacion.texto,
            "proveedor": explicacion.proveedor,
            "modelo": explicacion.modelo,
            "estaciones": int(filas["id"].nunique()),
            "resumen": resumen.model_dump(mode="json"),
        }

    return app


app = crear_app()
