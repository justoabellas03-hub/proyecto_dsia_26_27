# Informe del modelo

Generado automáticamente por `python -m pipeline_dsia entrenar` el 2026-12-28 09:27.

## Datos

- Entrenamiento: 2026-06-08 → 2026-11-16 (5,432,857 filas)
- Test: 2026-11-17 → 2026-12-27 (1,381,297 filas)
- Una fila = estación × carburante × día. Objetivo: variación del precio al día siguiente (€/l).

## Hiperparámetros elegidos

- `learning_rate` = 0.05
- `max_iter` = 100
- `max_leaf_nodes` = 15

### Búsqueda (validación cruzada temporal, RMSE medio en céntimos)

| learning_rate | max_iter | max_leaf_nodes | rmse_validacion_cts |
| --- | --- | --- | --- |
| 0.05 | 100 | 15 | 2.3582 |
| 0.1 | 100 | 15 | 2.4001 |
| 0.05 | 300 | 15 | 2.4007 |
| 0.1 | 300 | 15 | 2.4378 |
| 0.05 | 100 | 31 | 2.5235 |
| 0.05 | 300 | 31 | 2.5629 |
| 0.1 | 100 | 31 | 2.5655 |
| 0.1 | 300 | 31 | 2.6036 |

## Métricas en test (céntimos de €/l)

| modelo | mae_cts | rmse_cts | acierto_direccion |
| --- | --- | --- | --- |
| persistencia | 0.6084 | 1.4797 | 0.0 |
| ridge | 0.759 | 1.4787 | 58.7 |
| gradient_boosting | 0.8013 | 1.409 | 79.0 |

El modelo **mejora** a la persistencia un 4.8 % en RMSE.

- `mae_cts`: error medio absoluto. `rmse_cts`: castiga más los errores grandes.
- `acierto_direccion`: % de aciertos de subida/bajada cuando el precio cambió.
- En MAE la persistencia es muy difícil de batir: la mayoría de los días el precio no cambia, así que predecir 0 acierta de pleno casi siempre. El modelo se entrena para reducir el error cuadrático, es decir, para fallar menos los días en que el precio sí se mueve.

## Importancia de las variables

Aumento del RMSE (céntimos) al desordenar cada variable en el test:

| variable | aumento_rmse_cts |
| --- | --- |
| var_nacional_1 | 0.0371 |
| dia_semana | 0.0239 |
| dif_precio_3 | 0.0159 |
| dif_provincia | 0.005 |
| var_brent_14 | 0.005 |
| brent_eur | 0.0046 |
| dif_precio_1 | 0.0032 |
| dif_precio_7 | 0.0028 |
| latitud | 0.0024 |
| var_provincia_1 | 0.0012 |
| id_provincia | 0.0008 |
| precio | 0.0004 |
| longitud | 0.0003 |
| carburante | 0.0001 |
| tipo_venta | 0.0 |
| var_brent_3 | -0.0039 |
| var_brent_7 | -0.0058 |
