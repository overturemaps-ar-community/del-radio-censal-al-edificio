# Datos: qué tabla tiene qué

Base Postgres `overture_mdp` en `localhost:5435` (ver `.env`). Para analizar,
casi siempre alcanza con las **tablas de salida**.

## Tablas de salida

| Tabla o vista | Una fila por | Contenido |
|---|---|---|
| `mart.h3_features` | celda H3 | Todo junto: población (dos métodos), 98 variables del censo, edificios y lugares |
| `feat.v_h3_census_derivado` | celda H3 | Las variables del censo más porcentajes listos (`pct_nbi`, `pct_65mas`, `personas_por_hogar`…) |
| `feat.v_h3_population_r9`, `_r8` | celda de resolución 9 u 8 | Población agregada a celdas más grandes |
| `overture.buildings` | edificio | `poblacion_estimada`, `pisos_estimados`, `apto_dasimetrico`, `fuente` (`overture` o `gba`), `h3_index` |

`h3_index` se guarda como `bigint`. Para verlo como texto H3:
`h3_index::h3index::text`. La geometría de cada celda está en `h3.cell.geom`.

## Por esquema

| Esquema | Tablas | Para qué |
|---|---|---|
| `geo` | `geo_entity`, `geo_entity_type` | País, provincia, partido y radios censales con su geometría (`type_id = 5`: radio) |
| `demo` | `censo2022_radio` y 5 de indicadores (`hogar_indicadores`, `indicadores_personas`, `transporte`, `estratificacion`, `entorno_urbano`) | Censo 2022 por radio, tal como lo publica INDEC |
| `overture` | `buildings`, `places` | Edificios (con lo que calcula el pipeline) y lugares |
| `gba` | `buildings` | Edificios con altura de GlobalBuildingAtlas |
| `h3` | `cell`, `cell_geo_entity`, `cell_neighbor`, `cell_radio_share` | Grilla, relación celda–radio (`fraccion_area`), vecinos (`k` = 0, 1, 2) y pesos del reparto (`share_sum`) |
| `feat` | `h3_population`, `h3_census`, `h3_buildings`, `h3_pois` | Features por celda (`h3_population.metodo`: `edificios` o `areal_censal`) |
| `dim` | `census_variable`, `poi_category` | Catálogos: qué variable entra al modelo y cómo se clasifica cada lugar |
| `meta` | `snapshot` | Versión de cada fuente cargada (`es_actual`) |

Los radios de transporte, estratificación y entorno urbano no cubren todo el
partido (70,7 % y 75,9 % de los radios): ver [`LIMITACIONES.md`](LIMITACIONES.md).

## Datos del INDEC

El ETL (`etl/indec/`) lee cada dataset a través de `etl/indec/fuente.py`, de
uno de estos dos lugares:

1. **`data/indec/<Dataset>.parquet`**: GeoParquet nacional, que se genera una
   vez con `make indec-nacional SRC=<carpeta con los shapefiles nacionales>`.
   Cada archivo trae la columna `dpto` (o `prov`) y está ordenado por ella, así
   que leer un departamento no recorre el país. Los indicadores van sin
   geometría, y el censo lleva la columna `bbox` de GeoParquet 1.1.
2. **`data/raw_indec/<Dataset>/<Dataset>.shp`**: los shapefiles recortados a
   General Pueyrredon del Release v1.0. Se usan solo si falta el parquet.

Los dos dan las mismas filas y columnas. El departamento de un radio es su
`CODDPTO` del censo, no los primeros dígitos del `REDCODE` (no coinciden en un
radio de Santiago del Estero).

| Dataset | Filas | Con `REDCODE` del censo 2022 |
|---|---:|---:|
| `Censo2022` | 66.422 radios, 45.618.787 habitantes | — |
| `IndicadoresHogares_2022`, `IndicadoresPersonas_2022` | 66.422 | 66.420 |
| `UsoTransporte_2022` | 22.835 | 16.591 |
| `EstratificacionRadios_2022` | 52.374 | 42.523 |
| `EntornoUrbano_2022` | 52.276 | 42.444 |
| `Departamentos_2010` | 527 | — |
| `Provincias_2010` | 24 | — |

`Departamentos_2010.parquet` trae los 527 departamentos con radios en 2022.
507 conservan la geometría de 2010. Los otros 20 se arman uniendo sus radios,
y lo indica la columna `fuente`:

- Los 5 que no existían con ese código: Chascomús y Lezama; Río Grande,
  Tolhuin y Ushuaia.
- Las 15 comunas de CABA. Se renumeraron en 2022, y dos códigos se repiten con
  otro territorio: `02007` era la Comuna 7 y ahora es la Comuna 1; `02014` era
  la Comuna 14 y ahora es la Comuna 2.

La unión se hace en metros (UTM de cada departamento) con una grilla de 1 cm.
Unida en grados, dejaba astillas en los bordes internos que, al proyectar,
volvían inválida la geometría. Esa versión se publicó como
`indec-censo2022-v1` y se reemplazó por `indec-censo2022-v2`, que solo cambia
este archivo.

El censo trae además radios que se superponen en tiras de hasta unos 40 m²
(1.118 pares en CABA, 252 en Mar del Plata). Un edificio cuyo punto cae en una
de esas tiras se asigna a un solo radio, el de menor id
(`etl/overture/03_redistribucion_dasimetrica.sql`).

## Vistas del proyecto QGIS

`qgis/proyecto.qgz` lee `overture.v_coropleta_radios`,
`overture.v_grilla_hexagonal_poblacion`, `overture.v_grilla_hexagonal_poblacion_censal`,
`overture.v_marcos_zonas_demo`, `overture.v_altura_todos_los_edificios` y
`overture.v_altura_filtrado_places`.

## Consultas de ejemplo

Celdas más densas:

```sql
SELECT h3_index::h3index::text AS h3,
       round(poblacion_edificios) AS poblacion,
       round(poblacion_edificios / (celda_area_m2 / 1e6)) AS hab_km2
FROM mart.h3_features
WHERE poblacion_edificios > 0
ORDER BY hab_km2 DESC
LIMIT 10;
```

Hogares con NBI por celda, solo donde hay población suficiente:

```sql
SELECT h3_index::h3index::text AS h3, round(pct_nbi::numeric, 1) AS pct_nbi
FROM feat.v_h3_census_derivado
WHERE p_total_est >= 20
ORDER BY pct_nbi DESC NULLS LAST;
```

En cuántas celdas se reparte cada radio:

```sql
SELECT g.code AS radio, c.p_total AS poblacion, count(DISTINCT s.h3_index) AS celdas
FROM geo.geo_entity g
JOIN demo.censo2022_radio c ON c.radio_geo_entity_id = g.id
JOIN h3.cell_radio_share s ON s.radio_geo_entity_id = g.id
GROUP BY g.code, c.p_total
ORDER BY celdas DESC;
```
