# Estado de la capa H3

> Estado de implementación de cada componente del modelo de datos descrito en
> `docs/ARQUITECTURA_H3.md`. Este documento refleja el estado **actual** del
> repositorio, no el orden en que se construyó.
>
> Alcance operativo: Mar del Plata (General Pueyrredón). Todo lo diseñado para
> escalar queda parametrizado, no implementado (ver sección 4).

---

## Resumen por componente

| Componente | Estado |
|---|---|
| `h3.cell` (grilla H3, res 10) | ✅ Implementado |
| Tablas fuente (`overture.buildings`/`places`) con snapshot y sin `DROP` | ✅ Implementado |
| `h3.cell_geo_entity` (relación celda↔radio/departamento) | ✅ Implementado |
| `h3_index` en edificios y POIs | ✅ Implementado |
| `feat.h3_population` (población por celda, dos metodologías) | ✅ Implementado |
| Vistas de compatibilidad para QGIS | ✅ Implementado |
| `h3.cell_radio_share` (peso dasimétrico por celda×radio) | ✅ Implementado |
| `dim.census_variable` (catálogo de variables censales) | ✅ Implementado |
| `feat.h3_census` (98 variables censales por celda) | ✅ Implementado y validado (5 criterios en `verify.py`) |
| `feat.v_h3_census_derivado` (porcentajes derivados) | ✅ Implementado |
| `dim.poi_category` + `feat.h3_pois` | ✅ Implementado |
| `mart.v_h3_poi_features` (pivot ancho de POIs) | ✅ Implementado |
| `feat.h3_buildings` (estadísticas del stock edilicio por celda) | ✅ Implementado |
| `mart.h3_features` (vista materializada consolidada) | ✅ Implementado |
| `h3.cell_neighbor` (infraestructura de vecindad, k=0/1/2) | ✅ Implementado |
| Features de vecindad específicas (población de vecinos, POIs de vecinos) | ⏳ No implementado — infraestructura lista, sin fecha |
| Escala nacional / múltiples departamentos | ⏳ Fuera de alcance (ver sección 4) |

---

## 1. Componentes implementados

### Índice espacial

`h3.cell` cubre todas las celdas res 10 que intersectan la geometría del
departamento cargado (154.041 celdas, modo `config.H3_COBERTURA =
"departamento"`). Se genera con `etl/h3/01_generar_celdas.sql`: `UPSERT`
puro, nunca recrea la tabla.

`h3.cell_geo_entity` (`etl/h3/02_cell_geo_entity.sql`) precalcula, para cada
celda, la fracción de su área que cae en cada radio censal y en el
departamento, con recompute completo en cada corrida (`ON CONFLICT ... DO
UPDATE`, porque la geometría de un radio podría cambiar si se recarga INDEC).

`overture.buildings`/`places` tienen `h3_index` calculado por
`etl/h3/03_asignar_h3_index.sql`: un edificio o POI solo recibe `h3_index` si
la celda correspondiente ya existe en `h3.cell` (prioriza integridad de
referencia sobre cobertura total — un punto fuera del polígono real del
departamento, o en el borde donde `h3_polygon_to_cells` no generó celda,
queda con `h3_index = NULL`, que es semánticamente correcto: nunca formó
parte del análisis y el pipeline dasimétrico ya lo excluye aguas abajo).

`h3.cell_neighbor` (`etl/h3/11_cell_neighbor.sql`) materializa la topología
de vecindad hasta k=2 para todo el dominio de `h3.cell`, con recompute
completo por corrida (`ON CONFLICT DO NOTHING`). Es infraestructura pura: no
calcula ningún feature de vecindad todavía.

### Población

`feat.h3_population` tiene dos metodologías independientes, discriminadas por
columna `metodo`:

- `'edificios'`: agregación de `poblacion_estimada` por `h3_index`, sobre los
  edificios con `apto_dasimetrico = true`
  (`etl/overture/06_grilla_hexagonal_poblacion.sql`).
- `'areal_censal'`: interpolación areal directa desde los radios censales,
  usando `h3.cell_geo_entity.fraccion_area` — no depende de
  `overture.buildings` en ningún punto
  (`etl/overture/09_grilla_hexagonal_poblacion_censal.sql`).

Tres vistas de compatibilidad (`etl/overture/11_vistas_compatibilidad_h3.sql`)
exponen ambas metodologías con los nombres y columnas que consume
`qgis/proyecto.qgz` (`overture.v_grilla_hexagonal_poblacion`,
`..._poblacion_censal`, `..._comparacion`), sobre el dominio completo de
`h3.cell` (`COALESCE(..., 0)` donde no hay dato).

### Demografía completa

`h3.cell_radio_share` (`etl/h3/05_cell_radio_share.sql`) agrega, por celda ×
radio, la suma de `share` (la fracción de población de un radio que le
corresponde a cada edificio) de los edificios que caen en esa celda. Es la
pieza que permite derivar cualquier variable censal aditiva por celda sin
volver a tocar los edificios individuales.

`dim.census_variable` clasifica las 174 columnas de las seis tablas
`demo.censo2022_*` según su tratamiento (aditiva de personas/hogares, no
aditiva, derivable, excluida, secundaria — ver
`docs/ARQUITECTURA_H3.md` §3.4). Las 98 variables aditivas están todas
materializadas como columna `<código>_est` en `feat.h3_census`
(`incluida_h3_census = true`).

`feat.h3_census` se puebla con SQL generado dinámicamente por
`etl/h3/features_censo.py` a partir de esa clasificación — no hay un `.sql`
estático con las 98 columnas escritas a mano. `feat.v_h3_census_derivado`
agrega encima los porcentajes y agregados de edad derivados.

**Validación formal (implementada en `scripts/verify.py`,
`validar_h3_census`).** Cinco criterios, medidos sobre el build del
15-dic-2026:

| # | Criterio | Resultado medido |
|---|---|---|
| 1 | No regresión: `p_total_est` = `feat.h3_population.poblacion` (edificios), celda por celda y mismo dominio | dif. máx. 2,27e-13; 0 celdas fuera de dominio |
| 2 | Conservación por variable: Σ celdas / Σ radios del modelo entre 98% y 100% | 96 variables con total > 0: mín. 99,27% (`t_bus_est`), máx. 99,99% |
| 3 | Coherencia por celda: mujeres + varones = total; suma de tramos de edad = total | dif. máx. 1,1e-13 en ambas |
| 4 | Rangos: ninguna estimación negativa; coberturas en [0, 1] | 0 celdas fuera de rango |
| 5 | Plausibilidad: personas por hogar entre 1 y 6 en toda celda con hogares | 0 celdas fuera de rango |

`t_train` y `t_subway` valen 0 en todos los radios del partido (no hay tren
ni subte urbano), por eso el criterio 2 cubre 96 de las 98 variables.

### POIs

`dim.poi_category` clasifica las 713 categorías reales de
`overture.places.category_primary` en grupos de negocio (`grupo`, `subgrupo`)
y en el uso que tienen para el filtro dasimétrico (`uso_dasimetrico`).
`feat.h3_pois` agrega POIs por celda × categoría en formato largo
(`etl/h3/07_h3_pois.sql`). `mart.v_h3_poi_features`
(`etl/h3/08_mart_poi_features.sql`) pivotea a formato ancho por grupo de
negocio y diversidad de Shannon sobre la distribución de grupos.

### Edificios

`feat.h3_buildings` (`etl/h3/09_h3_buildings.sql`) agrega, por celda, cantidad
de edificios, área, pisos promedio/máximo y cobertura de altura real (GBA).

### Capa de consumo

`mart.h3_features` (`etl/h3/10_mart_h3_features.sql`) es una vista
materializada que une las cuatro familias de features por celda (población,
censo, edificios, POIs) sobre el dominio de celdas con al menos un dato en
cualquiera de las fuentes dependientes de Overture. Se crea una vez y se
refresca con `REFRESH MATERIALIZED VIEW CONCURRENTLY` en cada build; si se
edita su definición (`10_mart_h3_features.sql`), el pipeline la detecta por el
md5 del archivo y la recrea sola.

### Mantenimiento

- **Retención de snapshots** (`etl/h3/12_purgar_snapshots_no_vigentes.sql`):
  las tablas de features con `snapshot_id` en la PK conservan solo el
  snapshot vigente; `verify.py` controla que no queden filas viejas.
- **Catálogos `dim.*`** versionados en `database/seeds/data/*.json`
  (ver README); `verificar_dim.py` compara
  JSON y base.

---

## 2. Pendiente

- **Features de vecindad específicas** (`population_k1/k2`, `poi_count_k1/k2`,
  `pharmacy_count_k1/k2`, scores de competencia): la infraestructura
  (`h3.cell_neighbor`) está lista y validada; ninguna feature concreta está
  implementada todavía.

---

## 3. Registro de riesgos activos

| Riesgo | Mitigación |
|---|---|
| `h3-pg` deja de estar disponible en tiempo de consulta | Los padres (`parent_r9/r8/r7`) están persistidos en `h3.cell`, así que el análisis downstream no depende de la extensión (D3 de ARQUITECTURA_H3.md) |
| El `.qgz` se rompe si cambia el esquema de las vistas de consumo | Vistas de compatibilidad con nombres y columnas idénticos (D11). Verificar abriendo QGIS antes de modificar cualquier vista de consumo |
| La demografía no conserva masa al activar una variable nueva | Validación formal de `feat.h3_census` en `verify.py` (sección 1): no regresión + conservación por variable |

---

## 4. Fuera de alcance

Documentado para que el punto de extensión quede claro, no como plan de
trabajo:

- **Escala nacional**: cambiar `config.H3_COBERTURA` a `"con_datos"`,
  convertir `config.DEPARTAMENTO_CODIGO` en una lista, y hacer incrementales
  los ETLs de INDEC/Overture por área.
- **ML**: `ml.model_run` y `ml.h3_prediction` cuando exista un modelo real.
- **Bitemporalidad**: `valid_from`/`valid_to` si aparecen consultas
  históricas que `snapshot_id` no cubra.
- **`core.building`**: si aparece una tercera fuente de edificios.
- **Features de vecindad específicas** (ver sección 2).

---

## 5. Historial de fases (referencias en comentarios del código)

Los comentarios del código citan pasos de la construcción por fases ("Fase 3,
paso 3.2", etc.). Este documento ya no lista el plan por pasos, así que se
deja la equivalencia para poder seguir esas referencias:

| Referencia | Qué fue |
|---|---|
| Fase 0 | Validación de la extensión h3-pg (`etl/h3/exploracion/validar_h3.py`) |
| 1.1 | Modelos `overture.buildings`/`places` en SQLAlchemy (`database/models/overture.py`) |
| 1.2 | `load_overture.py` pasa de `DROP` a `TRUNCATE` + `INSERT` (D9) |
| 1.3 / 1.4 | `meta.snapshot` y poblado de `snapshot_id` en las fuentes (D7) |
| 1.5 | Parámetro `:censo_year` en los SQL que leen `demo.censo2022_radio` |
| 2.1 | `h3.cell` y `h3.cell_geo_entity` (`database/models/h3.py`, `etl/h3/01`/`02`) |
| 2.x | Asignación de `h3_index` a edificios y POIs (`etl/h3/03`, D12) |
| 3.1 | `feat.h3_population` (`database/models/feat.py`) |
| 3.2 / 3.3 | Migración a H3 de `06_grilla_hexagonal_poblacion.sql` / `09_..._censal.sql` |
| 3.4 | Vistas de compatibilidad para QGIS (`11_vistas_compatibilidad_h3.sql`, D11) |
| 3.5 | Rollups r9/r8 (`etl/h3/04_rollups.sql`) |
| 4.3 / 4.4 | Clasificación de variables censales (`dim.census_variable`, §3.4 de ARQUITECTURA) |
| 4.6 | `feat.h3_census` (`etl/h3/features_censo.py`) |
| 5.3 / 5.4 | Pivot de POIs (`08_mart_poi_features.sql`) y filtro dasimétrico leyendo `dim.poi_category` |

Las referencias a secciones de `ARQUITECTURA_H3.md` en las columnas
`notas`/comentarios de `dim.*` (por ejemplo "ARQUITECTURA_H3.md 4.4") son
anteriores a la renumeración y corresponden a la sección 3 actual.
