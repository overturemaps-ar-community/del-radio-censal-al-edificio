# Metodología

El Censo 2022 publica la población por radio censal. Este proyecto la reparte
entre los edificios residenciales de cada radio, según su superficie por su
cantidad de pisos, y después la agrega en una grilla H3 de resolución 10.

Las cifras de cada paso están en [`METRICAS.md`](METRICAS.md); lo que el método
no puede saber, en [`LIMITACIONES.md`](LIMITACIONES.md).

## 1. Fuentes

| Fuente | Qué aporta |
|---|---|
| INDEC, Censo 2022 | Radios censales del partido (1.084), su población y 5 datasets de indicadores |
| Overture Maps, release `2026-12-16.0` (la v1.0 usó `2026-07-22.0`) | Edificios (footprints) y lugares (POIs) |
| GlobalBuildingAtlas (GBA) | Altura de cada edificio y edificios que faltan en Overture |

Parámetros del método en `config.py`; zona procesada (bbox, departamento, proyección) en `area.py`.

## 2. Edificios y alturas

1. **Completar con GBA.** Un edificio de GBA se agrega si los de Overture
   cubren menos del 60 % de su superficie (`GBA_COBERTURA_THRESHOLD`).
2. **Pisos.** `pisos = altura de GBA / 3 m`, con altura mínima de 2,5 m. Sin
   altura de GBA, el edificio cuenta como de 1 piso.

## 3. Qué edificios son residenciales

Un edificio es **apto** para recibir población si pasa todas estas reglas:

| Regla | Criterio |
|---|---|
| Área | Entre 12 y 500 m². Más de 500 m² solo si tiene 3 pisos o más (torre, no galpón) |
| Uso institucional | Se excluye si tiene a 8 m o menos un lugar de Overture de salud, educación, gobierno, culto, industria, transporte, camping, etc. |
| Comercio de planta baja | Supermercado, shopping, concesionaria, parador, alquiler temporario: excluye solo si el edificio tiene 2 pisos o menos |
| Otros lugares | Cualquier otro lugar a 8 m o menos (restaurante, local, oficina) excluye solo edificios de 1 piso |

Hoteles y hostels no se excluyen: en Mar del Plata alojan población de
temporada. La clasificación de cada categoría de lugar está en
`database/seeds/data/poi_category.json`, construido sobre la taxonomía de
Overture (`taxonomy.primary`) por `database/seeds/construir_poi_category.py` a
partir de la equivalencia medida con los datos de julio de 2026, que traían
las dos clasificaciones.

## 4. Reparto de la población

Dentro de cada radio, cada edificio apto recibe:

```
población_edificio = población_radio × (área × pisos) / Σ(área × pisos de los aptos del radio)
```

El edificio se asigna al radio que contiene su **punto representativo**
(`ST_PointOnSurface`, siempre dentro del footprint). La población de cada
radio se conserva exactamente.

## 5. Grilla H3

- Celdas de **resolución 10** (unos 9.475 m², una o dos manzanas) que cubren el
  partido: 154.041. Se generan con la extensión `h3-pg` dentro de Postgres.
- Cada edificio y cada lugar toma la celda de su punto representativo.
- Dos poblaciones por celda, para comparar:
  - **por edificios**: suma de la población de sus edificios;
  - **solo por área** (línea de base): cada radio con densidad uniforme,
    repartido según la fracción de su superficie que cae en la celda.
- Agregados a resoluciones 9 y 8 por jerarquía de H3, sin recalcular.

## 6. Variables del censo por celda

Las 98 variables aditivas del censo (edad, sexo, educación, hogares, NBI,
servicios, transporte) se reparten con el **mismo peso** que la población:

```
valor_celda = Σ_radios valor_radio × (fracción del peso del radio que cae en la celda)
```

Esa fracción se calcula una sola vez (`h3.cell_radio_share`) y sirve para todas
las variables. Supone que dentro de un radio todos los edificios tienen la
misma composición: la ganancia es de **ubicación**, no de composición.

Cada variable del catálogo `dim.census_variable` tiene un grupo:

| Grupo | Tratamiento |
|---|---|
| A, B | Aditivas de personas (A) o de hogares (B): se reparten |
| C | No aditivas (índices, densidades): no se reparten |
| D | Derivables: se calculan al final (`feat.v_h3_census_derivado`) |
| E | Excluidas: sin varianza o redundantes |
| F | Aditivas pero de cobertura parcial (transporte): se reparten con aviso |

## 7. Validación

`scripts/verify.py` (`make verify`) corre más de 60 controles sobre la base:

- Conservación: los 660.569 habitantes quedan en los edificios; las grillas
  conservan el 99,96 % (edificios) y el 99,77 % (solo área).
- Variables por celda: igualan a la población por edificios, conservan entre
  el 99,27 % y el 99,99 % de cada total, mujeres + varones = total, ningún
  valor negativo y personas por hogar entre 1 y 6.
- Integridad: sin duplicados, vecindad H3 completa, catálogos iguales a los JSON.

`make test` corre los tests del código y `make metricas` regenera las cifras.

## 8. Decisiones de diseño

Los comentarios del código las citan por número.

| | Decisión |
|---|---|
| D1 | H3 se calcula en Postgres con `h3-pg` (imagen de Docker propia): el pipeline es SQL. |
| D2 | Resolución 10 como base única; las demás se derivan por jerarquía. |
| D3 | Las celdas guardan sus padres (`parent_r9/r8/r7`) para agregar con un `GROUP BY`. |
| D4 | La grilla cubre el partido entero (`config.H3_COBERTURA`). En las tablas de features, sin fila = sin dato. |
| D5 | Censo en formato ancho (variables fijas); POIs en formato largo (categorías abiertas). |
| D6 | Las columnas de `feat.h3_census` están en el modelo; qué variable entra lo decide `dim.census_variable`. |
| D7 | Cada fila lleva el `snapshot_id` de la fuente (`meta.snapshot`); solo se conserva el vigente. |
| D8 | `overture.buildings` conserva su nombre aunque incluya edificios de GBA: lo usan QGIS y el pipeline. |
| D9 | Las tablas fuente se vacían con `TRUNCATE`, nunca se borran con `DROP`. |
| D10 | El punto representativo del edificio decide su radio y su celda: nunca quedan inconsistentes. |
| D11 | Las vistas que usa el proyecto de QGIS mantienen nombres y columnas. |
| D12 | Integridad antes que asignación total: lo que cae fuera de la grilla queda sin celda, no se fuerza. |
