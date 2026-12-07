"""Tests de la API y la página web (TestClient de FastAPI, sin red: la IA es siempre el mock)."""

import json
import logging
import os
import sys
import types
import typing
from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import pipeline_dsia.__main__ as cli
from pipeline_dsia import api
from pipeline_dsia.config import IAError
from pipeline_dsia.historico import guardar_dia
from pipeline_dsia.ia import ClienteMock
from pipeline_dsia.validator import CAMPOS_PRECIO

NAN = float("nan")


# --- Datos de prueba -----------------------------------------------------------------------

@pytest.fixture
def predicciones() -> pd.DataFrame:
    """Cinco filas: dos estaciones en Córdoba, una sin rótulo en Madrid y otra en Humanes de Madrid."""
    return pd.DataFrame({
        "fecha_prediccion": "2026-12-03",
        "id": ["1", "1", "2", "3", "4"],
        "rotulo": ["REPSOL ", "REPSOL ", "Plenoil", None, "CEPSA"],
        "municipio": ["Córdoba", "Córdoba", "Lucena", "Madrid", "Humanes de Madrid"],
        "provincia": ["CÓRDOBA", "CÓRDOBA", "CÓRDOBA", "MADRID", "MADRID"],
        "carburante": ["gasoleo_a", "gasolina_95", "gasoleo_a", "gasoleo_a", "gasoleo_a"],
        "precio_hoy": [1.500, 1.600, 1.400, 1.450, 1.480],
        "variacion_prevista": [-0.010, -0.005, 0.000, 0.002, -0.004],
        "precio_previsto": [1.490, 1.595, 1.400, 1.452, 1.476],
    })


def escribir_historico(carpeta, ultimo_dia: date, dias: int = 3) -> None:
    """Histórico de las estaciones 1 y 2 durante `dias` días que terminan en `ultimo_dia`."""
    for i in range(dias):
        guardar_dia(pd.DataFrame({
            "id": ["1", "2"], "rotulo": ["REPSOL ", "Plenoil"], "tipo_venta": "P",
            "municipio": ["Córdoba", "Lucena"], "provincia": ["CÓRDOBA", "CÓRDOBA"],
            "id_municipio": "1", "id_provincia": "14", "id_ccaa": "1",
            "latitud": [37.88, 37.41], "longitud": [-4.78, -4.48],
            "gasolina_95": [1.60 + 0.01 * i, NAN], "gasolina_98": NAN,
            "gasoleo_a": [1.50, 1.40], "gasoleo_premium": NAN,
        }), ultimo_dia - timedelta(days=dias - 1 - i), carpeta)


@pytest.fixture
def carpetas(tmp_path, predicciones):
    """predicciones.csv, un histórico de los últimos 3 días y la carpeta del modelo."""
    ruta = tmp_path / "data" / "predicciones.csv"
    ruta.parent.mkdir()
    predicciones.to_csv(ruta, index=False, encoding="utf-8-sig")
    escribir_historico(tmp_path / "historico", date.today())
    modelos = tmp_path / "models"
    modelos.mkdir()
    (modelos / "modelo.joblib").write_bytes(b"")
    (modelos / "metricas.json").write_text(json.dumps({
        "hiperparametros": {"learning_rate": 0.05, "max_iter": 100, "max_leaf_nodes": 15},
        "metricas_test": {"gradient_boosting": {"mae_cts": 0.87, "rmse_cts": 1.51, "acierto_direccion": 86.0}},
    }), encoding="utf-8")
    return {"predicciones": ruta, "historico": tmp_path / "historico", "modelos": modelos}


def crear_cliente_http(carpetas, cliente_ia=None, **kwargs) -> TestClient:
    app = api.crear_app(carpetas["predicciones"], carpetas["historico"], carpetas["modelos"],
                        cliente=cliente_ia or ClienteMock())
    return TestClient(app, **kwargs)


@pytest.fixture
def cliente(carpetas) -> TestClient:
    return crear_cliente_http(carpetas)


# --- /health --------------------------------------------------------------------------------

def test_health_ok_con_todo_disponible(cliente):
    r = cliente.get("/health")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["status"] == "ok"
    assert all(cuerpo["checks"].values())
    assert cuerpo["fecha_prediccion"] == "2026-12-03"
    assert cuerpo["ultimo_dia_historico"] == date.today().isoformat()


def test_health_degradado_sin_predicciones(carpetas):
    carpetas["predicciones"].unlink()
    r = crear_cliente_http(carpetas).get("/health")
    assert r.status_code == 200                       # el servicio sigue vivo: avisa, no se cae
    assert r.json()["status"] == "degraded"
    assert r.json()["checks"]["predicciones"] is False


def test_health_degradado_si_los_datos_son_antiguos(carpetas, tmp_path):
    escribir_historico(tmp_path / "antiguo", date.today() - timedelta(days=10))
    r = crear_cliente_http({**carpetas, "historico": tmp_path / "antiguo"}).get("/health")
    assert r.json()["status"] == "degraded"
    assert r.json()["checks"]["datos_recientes"] is False


def test_cada_respuesta_lleva_request_id_y_se_registra(cliente, caplog):
    caplog.set_level(logging.INFO, logger="pipeline_dsia")
    r = cliente.get("/health", headers={"X-Request-ID": "prueba42"})
    assert r.headers["X-Request-ID"] == "prueba42"
    assert any("GET /health 200" in m and "rid=prueba42" in m for m in caplog.messages)
    assert len(cliente.get("/health").headers["X-Request-ID"]) == 8     # si no llega, se genera uno


# --- /api/predicciones y /api/opciones ------------------------------------------------------

def test_predicciones_filtra_sin_tildes_y_ordena_por_precio(cliente):
    r = cliente.get("/api/predicciones", params={"provincia": "cordoba", "carburante": "gasoleo_a"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["total_estaciones"] == 2
    assert [e["id"] for e in cuerpo["estaciones"]] == ["2", "1"]          # el más barato mañana primero
    assert cuerpo["estaciones"][1]["rotulo"] == "REPSOL"                  # sin espacios sobrantes
    assert cuerpo["estaciones"][1]["variacion_cts"] == -1.0
    assert [r["carburante"] for r in cuerpo["resumen"]] == ["gasoleo_a"]


def test_predicciones_sin_carburante_solo_da_el_resumen(cliente):
    cuerpo = cliente.get("/api/predicciones").json()
    assert cuerpo["estaciones"] == []
    assert [r["carburante"] for r in cuerpo["resumen"]] == ["gasolina_95", "gasoleo_a"]   # orden de CAMPOS_PRECIO
    assert cuerpo["total_estaciones"] == 4


def test_predicciones_exacto_no_mezcla_municipios(cliente):
    parecido = cliente.get("/api/predicciones", params={"municipio": "madrid", "carburante": "gasoleo_a"}).json()
    exacto = cliente.get("/api/predicciones", params={"municipio": "madrid", "carburante": "gasoleo_a",
                                                      "exacto": "true"}).json()
    assert {e["id"] for e in parecido["estaciones"]} == {"3", "4"}        # 'Humanes de Madrid' contiene 'Madrid'
    assert [e["id"] for e in exacto["estaciones"]] == ["3"]
    assert exacto["estaciones"][0]["rotulo"] is None                      # NaN → null en el JSON


def test_predicciones_sin_coincidencias_devuelve_lista_vacia(cliente):
    r = cliente.get("/api/predicciones", params={"provincia": "soria", "carburante": "gasoleo_a"})
    assert r.status_code == 200
    assert r.json()["total_estaciones"] == 0
    assert r.json()["estaciones"] == [] and r.json()["resumen"] == []


@pytest.mark.parametrize("params", [{"carburante": "diesel"}, {"top": 0}, {"top": 500}, {"top": "diez"}])
def test_predicciones_parametros_no_validos_dan_422(cliente, params):
    r = cliente.get("/api/predicciones", params=params)
    assert r.status_code == 422
    assert r.json()["error"] == "peticion_no_valida"
    assert r.json()["request_id"]


def test_sin_fichero_de_predicciones_da_503(carpetas):
    carpetas["predicciones"].unlink()
    r = crear_cliente_http(carpetas).get("/api/predicciones")
    assert r.status_code == 503
    assert r.json()["error"] == "sin_datos"
    assert "predecir" in r.json()["detalle"]                              # dice cómo arreglarlo


def test_recarga_las_predicciones_si_cambia_el_fichero(cliente, carpetas, predicciones):
    assert cliente.get("/api/predicciones").json()["total_estaciones"] == 4
    predicciones.iloc[:2].to_csv(carpetas["predicciones"], index=False)
    st = carpetas["predicciones"].stat()
    os.utime(carpetas["predicciones"], (st.st_atime, st.st_mtime + 10))  # el pipeline lo ha reescrito
    assert cliente.get("/api/predicciones").json()["total_estaciones"] == 1


def test_opciones_para_los_desplegables(cliente):
    cuerpo = cliente.get("/api/opciones", params={"provincia": "CÓRDOBA"}).json()
    assert cuerpo["provincias"] == ["CÓRDOBA", "MADRID"]
    assert cuerpo["municipios"] == ["Córdoba", "Lucena"]
    assert [c["id"] for c in cuerpo["carburantes"]] == list(CAMPOS_PRECIO)
    assert cuerpo["marcas"] == ["CEPSA", "PLENOIL", "REPSOL"]


def test_los_carburantes_de_la_api_son_los_del_contrato():
    assert typing.get_args(api.Carburante) == CAMPOS_PRECIO


# --- /api/estaciones/{id} --------------------------------------------------------------------

def test_estacion_con_prevision_e_historial(cliente):
    r = cliente.get("/api/estaciones/1")
    assert r.status_code == 200
    cuerpo = r.json()
    assert (cuerpo["rotulo"], cuerpo["municipio"], cuerpo["latitud"]) == ("REPSOL", "Córdoba", 37.88)
    assert [p["carburante"] for p in cuerpo["prevision"]] == ["gasolina_95", "gasoleo_a"]
    assert len(cuerpo["historial"]) == 3
    assert cuerpo["historial"][-1]["fecha"] == date.today().isoformat()
    assert cuerpo["historial"][-1]["gasolina_98"] is None                 # no la vende


def test_estacion_limita_los_dias(cliente):
    assert len(cliente.get("/api/estaciones/1", params={"dias": 2}).json()["historial"]) == 2
    assert cliente.get("/api/estaciones/1", params={"dias": 0}).status_code == 422


def test_estacion_inexistente_da_404(cliente):
    r = cliente.get("/api/estaciones/999")
    assert r.status_code == 404
    assert r.json()["error"] == "no_encontrado"


# --- /api/modelo y /api/explicar ---------------------------------------------------------------

def test_modelo_devuelve_las_metricas(cliente):
    cuerpo = cliente.get("/api/modelo").json()
    assert cuerpo["hiperparametros"]["learning_rate"] == 0.05
    assert cuerpo["metricas_test"]["gradient_boosting"]["acierto_direccion"] == 86.0


def test_modelo_sin_entrenar_da_503(carpetas):
    (carpetas["modelos"] / "metricas.json").unlink()
    r = crear_cliente_http(carpetas).get("/api/modelo")
    assert r.status_code == 503
    assert r.json()["error"] == "sin_modelo"


def test_explicar_con_el_mock(cliente):
    r = cliente.post("/api/explicar", json={"provincia": "córdoba", "carburante": "gasoleo_a"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["proveedor"] == "mock"
    assert cuerpo["estaciones"] == 2
    assert "03/12/2026" in cuerpo["texto"]
    assert cuerpo["resumen"]["carburantes"][0]["carburante"] == "gasoleo_a"


def test_explicar_sin_coincidencias_da_404(cliente):
    assert cliente.post("/api/explicar", json={"provincia": "soria"}).status_code == 404


def test_explicar_usa_el_mock_si_falla_la_ia(carpetas):
    class IACaida:
        def explicar(self, resumen):
            raise IAError("Hugging Face no responde")

    r = crear_cliente_http(carpetas, IACaida()).post("/api/explicar", json={})
    assert r.status_code == 200
    assert r.json()["proveedor"] == "mock"                                 # respaldo, no un error


# --- Errores inesperados y página web -----------------------------------------------------------

def test_error_inesperado_da_500_sin_detalles_internos(carpetas):
    cliente = crear_cliente_http(carpetas, raise_server_exceptions=False)

    def falla():
        raise RuntimeError("detalle interno que no debe salir")

    cliente.app.state.almacen.predicciones = falla
    r = cliente.get("/api/predicciones")
    assert r.status_code == 500
    assert r.json()["error"] == "error_interno"
    assert "detalle interno" not in r.text


def test_pagina_web_y_ficheros_estaticos(cliente):
    r = cliente.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Carburantes DSIA" in r.text
    for fichero in ("app.js", "estilos.css"):
        assert cliente.get(f"/static/{fichero}").status_code == 200


def test_documentacion_de_la_api(cliente):
    rutas = cliente.get("/openapi.json").json()["paths"]
    assert {"/health", "/api/predicciones", "/api/estaciones/{id_estacion}", "/api/explicar"} <= set(rutas)


# --- Comando web --------------------------------------------------------------------------------

def test_comando_web_arranca_uvicorn(monkeypatch):
    llamadas = []
    monkeypatch.setitem(sys.modules, "uvicorn", types.SimpleNamespace(run=lambda *a, **k: llamadas.append((a, k))))
    assert cli.main(["web", "--puerto", "9000"]) == 0
    assert llamadas[0][0] == ("pipeline_dsia.api:app",)
    assert llamadas[0][1]["port"] == 9000 and llamadas[0][1]["host"] == "127.0.0.1"
