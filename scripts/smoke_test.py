"""Prueba rápida (smoke test) de la API y la web, en local o desplegadas.

Uso:
    uv run python scripts/smoke_test.py https://carburantes-dsia.onrender.com
    uv run python scripts/smoke_test.py http://127.0.0.1:8000

Comprueba lo mínimo para saber que el despliegue funciona: /health, la página web, una
búsqueda, la ficha de una estación, la explicación con IA y que los errores se controlan
(422 y 404). Termina con código 0 si todo va bien y 1 si algo falla.

En el plan gratuito de Render el servicio se duerme tras 15 minutos sin visitas: la primera
petición lo despierta y puede tardar alrededor de un minuto, por eso /health se reintenta.
"""

import sys
import time

import requests

ESPERA_ARRANQUE = 90     # segundos máximos esperando a que el servicio despierte


def main(base: str) -> int:
    base = base.rstrip("/")
    fallos = 0

    def comprobar(nombre: str, correcto: bool, detalle: str = "") -> None:
        nonlocal fallos
        fallos += not correcto
        print(f"{'OK   ' if correcto else 'FALLA'} {nombre}{' · ' + detalle if detalle else ''}")

    # 1. /health, con reintentos mientras el servicio arranca
    inicio, salud = time.monotonic(), None
    while salud is None and time.monotonic() - inicio < ESPERA_ARRANQUE:
        try:
            salud = requests.get(f"{base}/health", timeout=30)
        except requests.RequestException:
            print("El servicio todavía no responde: reintento en 10 s")
            time.sleep(10)
    if salud is None:
        print(f"FALLA /health no responde tras {ESPERA_ARRANQUE} s")
        return 1
    estado = salud.json() if salud.ok else {}
    comprobar("GET /health", salud.status_code == 200 and estado.get("status") in ("ok", "degraded"),
              f"{estado.get('status')} · checks {estado.get('checks')} · request_id {salud.headers.get('X-Request-ID')}")

    # 2. Página web
    pagina = requests.get(f"{base}/", timeout=30)
    comprobar("GET / (página web)", pagina.status_code == 200 and "Carburantes DSIA" in pagina.text)

    # 3. Búsqueda de las más baratas mañana
    r = requests.get(f"{base}/api/predicciones", params={"carburante": "gasolina_95", "top": 3}, timeout=30)
    estaciones = r.json().get("estaciones", []) if r.ok else []
    comprobar("GET /api/predicciones", r.status_code == 200 and len(estaciones) > 0,
              f"previsión para el {r.json().get('fecha_prediccion')}" if r.ok else f"código {r.status_code}")

    # 4. Ficha de la primera estación encontrada
    if estaciones:
        id_estacion = estaciones[0]["id"]
        r = requests.get(f"{base}/api/estaciones/{id_estacion}", timeout=30)
        comprobar(f"GET /api/estaciones/{id_estacion}", r.status_code == 200 and len(r.json().get("historial", [])) > 0)

    # 5. Explicación con IA (mock o Hugging Face)
    r = requests.post(f"{base}/api/explicar", json={"carburante": "gasolina_95"}, timeout=60)
    comprobar("POST /api/explicar", r.status_code == 200 and bool(r.json().get("texto")),
              f"proveedor {r.json().get('proveedor')}" if r.ok else f"código {r.status_code}")

    # 6. Errores controlados
    r = requests.get(f"{base}/api/predicciones", params={"carburante": "diesel"}, timeout=30)
    comprobar("Carburante no válido → 422", r.status_code == 422 and r.json().get("error") == "peticion_no_valida")
    r = requests.get(f"{base}/api/estaciones/no-existe", timeout=30)
    comprobar("Estación inexistente → 404", r.status_code == 404 and r.json().get("error") == "no_encontrado")

    print("\nTodo correcto" if not fallos else f"\n{fallos} comprobaciones fallidas")
    return 1 if fallos else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
