# Informe del modelo

Generado automáticamente por `python -m pipeline_dsia entrenar` el 2026-12-14 10:22.

## Datos

- Entrenamiento: 2026-06-08 → 2026-11-05 (5,063,747 filas)
- Test: 2026-11-06 → 2026-12-13 (1,278,736 filas)
- Una fila = estación × carburante × día. Objetivo: variación del precio al día siguiente (€/l).

## Hiperparámetros elegidos

- `learning_rate` = 0.05
- `max_iter` = 100
- `max_leaf_nodes` = 31

### Búsqueda (validación cruzada temporal, RMSE medio en céntimos)

| learning_rate | max_iter | max_leaf_nodes | rmse_validacion_cts |
| --- | --- | --- | --- |
| 0.05 | 100 | 31 | 2.2633 |
| 0.05 | 300 | 31 | 2.2848 |
| 0.05 | 100 | 15 | 2.2896 |
| 0.05 | 300 | 15 | 2.2987 |
| 0.1 | 100 | 15 | 2.3102 |
| 0.1 | 100 | 31 | 2.3204 |
| 0.1 | 300 | 15 | 2.3227 |
| 0.1 | 300 | 31 | 2.3339 |

## Métricas en test (céntimos de €/l)

| modelo | mae_cts | rmse_cts | acierto_direccion |
| --- | --- | --- | --- |
| persistencia | 0.6975 | 1.611 | 0.0 |
| ridge | 0.8619 | 1.5843 | 64.8 |
| gradient_boosting | 0.8891 | 1.5465 | 86.1 |

El modelo **mejora** a la persistencia un 4.0 % en RMSE.

- `mae_cts`: error medio absoluto. `rmse_cts`: castiga más los errores grandes.
- `acierto_direccion`: % de aciertos de subida/bajada cuando el precio cambió.
- En MAE la persistencia es muy difícil de batir: la mayoría de los días el precio no cambia, así que predecir 0 acierta de pleno casi siempre. El modelo se entrena para reducir el error cuadrático, es decir, para fallar menos los días en que el precio sí se mueve.

## Importancia de las variables

Aumento del RMSE (céntimos) al desordenar cada variable en el test:

| variable | aumento_rmse_cts |
| --- | --- |
| var_nacional_1 | 0.019 |
| dif_precio_3 | 0.0104 |
| dia_semana | 0.0101 |
| dif_provincia | 0.0062 |
| dif_precio_1 | 0.0056 |
| var_brent_7 | 0.0036 |
| var_brent_14 | 0.0031 |
| dif_precio_7 | 0.0028 |
| var_provincia_1 | 0.0026 |
| latitud | 0.0025 |
| brent_eur | 0.0023 |
| id_provincia | 0.0016 |
| longitud | 0.0001 |
| tipo_venta | 0.0 |
| var_brent_3 | -0.001 |
| carburante | -0.0145 |
| precio | -0.0233 |
