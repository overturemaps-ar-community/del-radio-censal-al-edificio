# Datos demográficos del proyecto

Inventario de **toda** la información demográfica disponible actualmente en
este proyecto: qué tabla, qué contiene, de dónde sale, y cómo llegar a
ella. Pensado como punto de entrada único — si en algún momento hace falta un
dato de población, hogares, educación, transporte o infraestructura por radio
censal de General Pueyrredón, la respuesta debería estar acá o en la tabla que
esta página señala.

Todo lo que sigue vive en el schema **`demo`** de la base de este proyecto
(`overture_mdp`, puerto `5435`), salvo las secciones 3 (agregados poblacionales
y censo completo por celda H3, schemas `h3`/`feat`/`dim`/`overture`).

La sección 3 describe la capa de agregados por celda: `h3.cell` +
`feat.h3_population`/`feat.h3_census`, con vistas de compatibilidad que
mantienen los nombres de capa que usa `qgis/proyecto.qgz` (ver D11 de
`docs/ARQUITECTURA_H3.md`).

## 1. Mapa rápido

| Necesito... | Tabla / vista | Sección |
|---|---|---|
| Población total por radio censal (la que usa el pipeline) | `demo.censo2022_radio` | [2.1](#21-demo_censo2022_radio--población-base) |
| Detalle por edad y sexo, educación, cobertura de salud | `demo.censo2022_indicadores_personas_radio` | [2.3](#23-demo_censo2022_indicadores_personas_radio--personas) |
| NBI, hacinamiento, tenencia, jefatura de hogar | `demo.censo2022_hogar_indicadores_radio` | [2.2](#22-demo_censo2022_hogar_indicadores_radio--hogares) |
| Nivel socioeconómico / estratificación de un radio | `demo.censo2022_estratificacion_radio` | [2.4](#24-demo_censo2022_estratificacion_radio--estratificación-socioeconómica) |
| Uso de tren/colectivo/subte | `demo.censo2022_transporte_radio` | [2.5](#25-demo_censo2022_transporte_radio--uso-de-transporte-público) |
| Pavimento, alumbrado, recolección de residuos | `demo.censo2022_entorno_urbano_radio` | [2.6](#26-demo_censo2022_entorno_urbano_radio--entorno-urbano) |
| Población redistribuida por edificio (dasimétrico) | `overture.buildings.poblacion_estimada` | [3.1](#31-población-por-celda--feath3_population) |
| Población/hogares por celda H3 (heatmap) | `feat.h3_population` (+ vistas de compatibilidad `overture.v_grilla_hexagonal_*`) | [3.1](#31-población-por-celda--feath3_population) |
| **Censo completo por celda H3** (98 variables: edad, sexo, educación, NBI, tenencia, entorno, transporte) | `feat.h3_census` | [3.2](#32-censo-completo-por-celda--feath3_census) |
| Porcentajes ya calculados por celda (`pct_nbi`, `pct_65mas`, `personas_por_hogar`, etc.) | `feat.v_h3_census_derivado` | [3.3](#33-vista-derivada-con-porcentajes--featv_h3_census_derivado) |
| Qué variable censal existe y si está activa en el modelo de celdas | `dim.census_variable` | [3.5](#35-catálogo-de-variables--dimcensus_variable) |

## 2. Censo 2022 (INDEC) por radio censal — schema `demo`

Seis tablas, todas cargadas por `etl/indec/run_all.py` (ver [sección 4](#4-cómo-se-carga)),
todas acotadas a General Pueyrredón (`config.DEPARTAMENTO_CODIGO = "06357"`) y
todas vinculadas a `geo.geo_entity` (tipo `RADIO_CENSAL`) por
`radio_geo_entity_id`. **Ninguna crea entidades geográficas propias** — la
geometría del radio vive una sola vez, en `geo.geo_entity.geom`.

Los nombres de columna siguen a los campos de los shapefiles de INDEC, en
minúscula, para poder rastrear cada valor hasta su fuente sin traducir nombres.

Estado actual de la base (departamento completo, 1.084 radios censales):

| Tabla | Filas | Cobertura sobre 1.084 radios |
|---|---:|---:|
| `demo.censo2022_radio` | 1.084 | 100% |
| `demo.censo2022_hogar_indicadores_radio` | 1.084 | 100% |
| `demo.censo2022_indicadores_personas_radio` | 1.084 | 100% |
| `demo.censo2022_estratificacion_radio` | 823 | 76% |
| `demo.censo2022_entorno_urbano_radio` | 823 | 76% |
| `demo.censo2022_transporte_radio` | 766 | 71% |

La cobertura parcial de las últimas tres **no es un error de carga**: esos
tres shapefiles de INDEC (`EstratificacionRadios_2022`, `EntornoUrbano_2022`,
`UsoTransporte_2022`) usan una delimitación de radios censales más
subdividida (y de universo más chico, ~52.000 radios nacionales) que
`Censo2022.shp` (~66.400 radios nacionales), de donde salen los 1.084 radios
de esta base. El repo trae los shapefiles ya recortados al partido
(`scripts/recortar_indec.py`); las cifras nacionales describen las
descargas originales de INDEC. Los radios que faltan existen en el shapefile de origen pero con
un `REDCODE` que no tiene contraparte en `Censo2022.shp` — ver el detalle en
`docs/IMPLEMENTACION.md`, sección 9.

Los 261 radios sin dato en `censo2022_estratificacion_radio` son exactamente
los mismos 261 sin dato en `censo2022_entorno_urbano_radio` (mismo origen de
fuente INDEC, ambos módulos se completan o faltan juntos).

### 2.1 `demo.censo2022_radio` — población base

**La única que usa el pipeline dasimétrico** (`p_total`, redistribuida sobre
los footprints de Overture). Fuente: `Censo2022.shp`.

| Columna | Contenido |
|---|---|
| `p_total` | Población total del radio |
| `radios_pob` | Población del radio (campo `RADIOS_POB` del shapefile) |
| `employed` / `unemployed` / `inactive` / `active` | Condición de actividad |
| `households` | Hogares del radio |
| `surface_area`, `lat`, `lon` | Atributos geográficos del shapefile (la geometría real del radio está en `geo.geo_entity.geom`, no acá) |
| `gender` | Código de sexo de INDEC (la tabla trae una fila por radio y sexo) |

### 2.2 `demo.censo2022_hogar_indicadores_radio` — hogares

Fuente: `IndicadoresHogares_2022.shp`. Solo columnas totales (sin las
parciales con sufijos `_1`, `_2`, etc.).

| Grupo | Columnas |
|---|---|
| NBI y hacinamiento | `h_nbi`, `h_hacinami` |
| Servicios (agua, cloaca, techo, piso) | `h_agua_red`, `h_agua_viv`, `h_cloaca`, `h_hoyo`, `h_cadena`, `h_techo`, `h_cielorra`, `h_piso` |
| Equipamiento | `h_computad`, `h_celular`, `h_combusti` |
| Tenencia | `h_propieta`, `h_inquilin`, `h_ni_propi` |
| Jefatura de hogar | `h_jefe_muj`, `h_jefe_lim`, `h_jefe_sol`, `h_jefe_sec`, `h_jefe_ter`, `h_jefe_uni`, `h_conyuge` |
| Servicio doméstico / estructura | `h_domestic`, `h_estructu`, `h_tamanio` |
| Total | `h_total` |

### 2.3 `demo.censo2022_indicadores_personas_radio` — personas

Fuente: `IndicadoresPersonas_2022.shp`. Formato ancho: una fila por radio,
con corte por sexo en el prefijo de cada columna (`P_` total, `M_` mujeres,
`V_` varones).

| Grupo | Columnas |
|---|---|
| Totales | `p_total`, `m_total`, `v_total`, `radios_pob`, `radios_hog` |
| Grupos de edad (×3: total/mujeres/varones) | `p_a17`…`p_70a`, `m_a17`…`m_70a`, `v_a17`…`v_70a` (0-3, 4-5, 6-12, 13-17, 18+, 18-29, 30-54, 55-69, 70+) |
| Nivel educativo (18+) | `p18a_sin_i`, `p18a_prima`, `p18a_secun`, `p18a_solop`, `p18a_solos`, `p18a_terci`, `p18a_unive` |
| Asistencia escolar por edad | `p0a3_asist`, `p4a5_asist`, `p6a12_asis`, `p1317_asis`, `p1317_sin_`, `p1829_asis`, `p1829_sin_`, `p1425_asis`, `p1425_sin_`, `p1425` |
| Cobertura de salud / previsional | `p_cobertur`, `p_cobert_1`, `p_cobert_2`, `p65_jubila`, `p65_pensio`, `p65_jubi_1`, `p_pension_`, `p65_total` |

### 2.4 `demo.censo2022_estratificacion_radio` — estratificación socioeconómica

Fuente: `EstratificacionRadios_2022.shp`. Modelo:
`Censo2022EstratificacionRadio`.

| Grupo | Columnas |
|---|---|
| Índice de estratificación | `e`, `segmento`, `altosbajad`, `densidad` |
| Población por grupo de edad (bateria detallada) | `p012_total`…`p70_total` (~30 columnas, cortes finos: 0-12, 3-4, 5-12, 13-15, 13-18, 16-17, 18+, 18-29, 18-65, 30-54, 55+, 55-69, 70+) |
| Hogares | `h_total`, `h_totpers`, `h_nbi`, `h_computad`, `h_heladera`, `h_hacinami`, `h_agua`, `h_cloaca`, `h_hoyo`, `h_piso`, `h_celular`, `h_telefono`, `h_combusti` |
| Jefatura y tenencia | `h_jefe_sec`, `h_jefe_lim`, `h_jefe_muj`, `h_domestic`, `h_jefe_con`, `h_jefe_c_1`, `h_marginal`, `h_margin_1`, `h_cadena`, `h_propieta`, `h_inquilin`, `h_ni_propi`, `h_construc`, `h_constr_1` |
| Comunidad | `c_secundar` (escuelas secundarias en el área) |

Es la tabla con más columnas (71) — para un uso puntual conviene ir directo
al modelo (`database/models/demo.py`) o a `\d demo.censo2022_estratificacion_radio`
en vez de memorizar la lista.

La mayoría de estas columnas son **cortes metodológicos distintos** de las
mismas variables en `hogar_indicadores_radio`/`indicadores_personas_radio`
(no duplicados exactos — verificado con `IS DISTINCT FROM` contra la base
real), y por eso quedan excluidas del modelo de celdas (`dim.census_variable`,
grupo E) a favor de la tabla de mayor cobertura. Solo 8 columnas de esta tabla, sin
análogo en `hogar_indicadores_radio`, entran al modelo — ver [3.5](#35-catálogo-de-variables--dimcensus_variable).

### 2.5 `demo.censo2022_transporte_radio` — uso de transporte público

Fuente: `UsoTransporte_2022.shp`. La más chica de las seis (solo 3 columnas
de dato, además de las de vínculo):

| Columna | Contenido |
|---|---|
| `t_train` | Usos diarios de tren |
| `t_bus` | Usos diarios de colectivo |
| `t_subway` | Usos diarios de subte |

`t_train` y `t_subway` son **cero en los 766 radios con dato** para General
Pueyrredón — el partido no tiene servicio de tren ni subte urbano, es un dato
real de la fuente, no un problema de carga.

### 2.6 `demo.censo2022_entorno_urbano_radio` — entorno urbano

Fuente: `EntornoUrbano_2022.shp`. Infraestructura del entorno del hogar (no
del hogar en sí):

| Columna | Contenido |
|---|---|
| `h_transpor` | Hogares con transporte público cercano |
| `h_paviment` | Hogares con calle pavimentada |
| `h_alumbrad` | Hogares con alumbrado público |
| `h_telefono` | Hogares con teléfono público cercano |
| `h_residuos` | Hogares con recolección de residuos |
| `h_total`, `radios_pob`, `radios_hog` | Totales de referencia del radio |

Su `h_telefono` **no es la misma variable** que
`censo2022_estratificacion_radio.h_telefono` (uno es infraestructura del
entorno, el otro posesión del hogar) — en `feat.h3_census` quedan
desambiguadas como `h_telefono_entorno_est` / `h_telefono_estrat_est`.

## 3. Población y censo completo por celda H3 — schemas `h3` / `feat` / `dim`

No es dato de INDEC "crudo": es la redistribución dasimétrica que hace el
pipeline (`etl/run_pipeline.py`) a partir de `demo.censo2022_radio.p_total`
(y de las 98 variables aditivas de las 6 tablas de la sección 2) + footprints
de Overture Buildings (+ altura de GlobalBuildingAtlas si
`config.USAR_GBA=True`). Se documenta acá porque también es "información
demográfica del proyecto", aunque conceptualmente sea un derivado, no una
fuente.

La grilla vive sobre `h3.cell` (celdas H3 res 10, ~9.475 m² de área media).
Las vistas `overture.v_grilla_hexagonal_*` existen **solo como capa de
compatibilidad** con `qgis/proyecto.qgz` (D11 de `docs/ARQUITECTURA_H3.md`) y
por debajo leen de `feat.h3_population`.

### 3.1 Población por celda — `feat.h3_population`

| Columna | Contenido |
|---|---|
| `h3_index` | Celda H3 res 10 (`h3.cell`) |
| `snapshot_id` | Snapshot vigente del dataset del que depende cada método (`overture` para `edificios`, `censo2022` para `areal_censal`) |
| `metodo` | `'edificios'` (dasimétrico, por footprint) \| `'areal_censal'` (interpolación areal directa del radio, baseline sin edificios) |
| `poblacion` | Población estimada agregada en la celda |
| `edificios` | Cantidad de edificios aptos agregados (solo `metodo='edificios'`) |

Vistas de compatibilidad (dominio completo: 154.041 filas, todas las celdas
de `h3.cell`, con `COALESCE(..., 0)` donde no hay dato — para no romper la
clasificación Jenks de QGIS):

- `overture.v_grilla_hexagonal_poblacion` (metodología por edificios)
- `overture.v_grilla_hexagonal_poblacion_censal` (metodología baseline)
- `overture.v_grilla_hexagonal_comparacion` (ambas lado a lado)

Población redistribuida a nivel de edificio individual (antes de agregar por
celda): `overture.buildings.poblacion_estimada`.

### 3.2 Censo completo por celda — `feat.h3_census`

Extiende la idea de `feat.h3_population` (que solo tiene `p_total`) a **98
variables censales** por celda: toda variable clasificada como aditiva
(grupos A, B y F de `dim.census_variable`, ver [3.5](#35-catálogo-de-variables--dimcensus_variable))
tiene su columna `<codigo>_est` acá.

| Columna | Contenido |
|---|---|
| `h3_index`, `censo` | PK (`censo` = año, hoy siempre 2022) |
| `snapshot_id` | Trazabilidad — snapshot vigente de `'censo2022'` (no PK) |
| `p_total_est`, `employed_est`, `unemployed_est`, `inactive_est` | De `censo2022_radio` (4 variables) |
| `h_total_est`, `h_nbi_est`, `h_hacinami_est`, ... (27 en total) | De `censo2022_hogar_indicadores_radio` |
| `m_total_est`, `v_total_est`, pirámide de edad (16 columnas), educación, asistencia escolar, salud, jubilación/65+ (51 en total) | De `censo2022_indicadores_personas_radio` |
| `h_heladera_est`, `h_telefono_estrat_est`, `h_marginal_est`, ... (8 en total) | De `censo2022_estratificacion_radio` — solo las variables sin análogo en `hogar_indicadores_radio` |
| `h_transpor_est`, `h_paviment_est`, `h_telefono_entorno_est`, ... (5 en total) | De `censo2022_entorno_urbano_radio` |
| `t_train_est`, `t_bus_est`, `t_subway_est` (3 en total) | De `censo2022_transporte_radio` (grupo F) |
| `cobertura_personas`, `cobertura_hogares`, `cobertura_estratificacion`, `cobertura_entorno`, `cobertura_transporte` | Fracción del `share_sum` de la celda que vino de un radio con dato real en cada tabla física (no por "universo" — dos tablas pueden compartir universo `hogares` con coberturas reales distintas) |

Lista completa de las 98 columnas, con comentario por variable: `database/models/feat.py`
(clase `H3Census`) — es el DDL explícito y es la referencia autoritativa, más
detallada que esta tabla resumen.

**Cómo se calcula:** `etl/h3/features_censo.py` genera el `INSERT` dinámicamente
a partir de `dim.census_variable WHERE incluida_h3_census = true`, usando la
identidad de `h3.cell_radio_share.share_sum` (ver [3.4](#34-supuesto-de-composición-homogénea)).
No hay SQL estático con las 98 columnas escritas a mano — agregar una
variable nueva es (1) marcar la fila en `dim.census_variable`, (2) agregar
una columna al modelo, (3) el generador la recoge solo. Detalle completo en
el docstring de ese archivo.

**Test de no regresión** (criterio de aceptación del modelo demográfico, ver
`docs/ROADMAP_H3.md`): `p_total_est` de `feat.h3_census` tiene que ser
idéntico a `poblacion` de `feat.h3_population` (método `edificios`). La
última corrida registrada, sobre las 25.083 celdas con dato, dio una
diferencia máxima de 2,27e-13 (error de punto flotante). La validación
formal completa (cinco criterios: no regresión, conservación por variable,
coherencia, rangos y plausibilidad) corre en cada `scripts/verify.py`; ver
resultados en `docs/ROADMAP_H3.md`, sección 1.

### 3.3 Vista derivada con porcentajes — `feat.v_h3_census_derivado`

`SELECT c.*` de `feat.h3_census` más columnas calculadas, para no repetir
estas cuentas en cada consumidor:

| Columna | Cálculo | Universo de normalización |
|---|---|---|
| `p_a17_est`, `p_18a_est` | Suma de los tramos finos 0-17 / 18+ | — (agregado, grupo D) |
| `personas_por_hogar` | `p_total_est / h_total_est` | — (derivación de `h_totpers`, ver [§3.4 de ARQUITECTURA_H3.md](./ARQUITECTURA_H3.md)) |
| `pct_nbi`, `pct_hacinamiento`, `pct_inquilinos`, `pct_propietarios`, `pct_computadora` | `100 × valor / h_total_est` | Hogares |
| `pct_secundario_18a`, `pct_universitario_18a` | `100 × valor / (suma tramos 18+)` | Población 18+ (no población total — normalizar contra el total subestimaría el porcentaje) |
| `pct_desempleo` | `100 × unemployed_est / (employed_est + unemployed_est)` | Población económicamente activa (no población total — es la definición estándar de la tasa) |
| `pct_65mas` | `100 × p65_total_est / p_total_est` | Población total — **exacto** (usa la variable propia de INDEC para 65+, no una aproximación con los tramos 55-69/70+ de esta misma tabla) |

Todos los porcentajes usan `NULLIF` en el denominador (división por cero →
`NULL`, nunca error ni `0` engañoso).

### 3.4 Supuesto de composición homogénea

**Hay que sostener esto al mostrar cualquier variable de `feat.h3_census` que
no sea población total.** Resumen de `docs/ARQUITECTURA_H3.md` §3.3:

> Distribuir subgrupos (edad, sexo, educación) con el peso de la población
> total implica **composición demográfica homogénea dentro del radio**. Todos
> los hexágonos de un mismo radio van a tener idéntica proporción de mayores
> de 70. La ganancia es **espacial** (poner cada subgrupo donde efectivamente
> hay gente, con borde de manzana), no composicional. Es el estándar
> dasimétrico y conserva los totales exactamente, pero es lo primero que va a
> preguntar alguien que mire el mapa.

En otras palabras: si un radio tiene una torre de jóvenes profesionales y una
casa de jubilados, ambas quedan con la misma proporción de "65+" en
`feat.h3_census` — la redistribución mueve la *cantidad* de gente a donde
está el volumen construido, pero no infiere *quiénes* viven en cada edificio.

### 3.5 Catálogo de variables — `dim.census_variable`

Una fila por variable de las 6 tablas de la sección 2 (174 en total),
clasificada según §3.4 de `docs/ARQUITECTURA_H3.md`:

| Columna | Contenido |
|---|---|
| `tabla_origen`, `codigo` | PK — de qué tabla `demo.*` sale la variable |
| `universo` | `'personas'` \| `'hogares'` \| `'otro'` — contra qué total se normaliza |
| `grupo` | `A` aditiva de personas · `B` aditiva de hogares · `C` no aditiva (heredada del radio dominante) · `D` derivable (se calcula, no se distribuye) · `E` excluida · `F` secundaria (aditiva, cobertura parcial) |
| `aditiva` | `true` solo para A/B/F — si la variable se distribuye con `share_sum` |
| `descripcion`, `notas` | Qué mide, y anomalías/supuestos verificados contra la base real |
| `cobertura_pct` | Cobertura aproximada sobre los 1.084 radios |
| `incluida_h3_census` | `true` si ya tiene columna `<codigo>_est` materializada en `feat.h3_census` |

Distribución actual (174 filas): A=55, B=40, C=6, D=12, E=58, F=3. Las 98
filas con `aditiva=true` (A+B+F) están todas con `incluida_h3_census=true`
hoy — no queda ninguna variable aditiva sin materializar.

```sql
-- Qué variables estan activas en el modelo de celdas, por tabla de origen
SELECT tabla_origen, grupo, count(*) 
FROM dim.census_variable 
WHERE incluida_h3_census 
GROUP BY tabla_origen, grupo 
ORDER BY tabla_origen;
```

## 4. Cómo se carga

```
etl/indec/run_all.py
  1. load_countries.py                        ┐
  2. load_provinces.py                        │ jerarquía geográfica
  3. load_departments.py                      ┘
  4. load_censo2022_radios.py                 → crea los radios censales + demo.censo2022_radio
  5. load_censo2022_hogares_radios.py         ┐
  6. load_indicadores_personas_2022.py        │ los cinco indicadores: solo
  7. load_censo2022_uso_transporte_radios.py  │ cuelgan datos de los radios
  8. load_censo2022_estratificacion_radios.py │ que crea el paso 4
  9. load_entorno_urbano_2022.py              ┘
```

Ya integrado al build principal: `bash scripts/build_all.sh` corre todo esto
solo (paso 4 de 7). Cada loader también corre suelto
(`python etl/indec/load_entorno_urbano_2022.py`) para refrescar un dataset
puntual sin rehacer todo — es idempotente (upsert por `radio_geo_entity_id` +
`year`).

Motor compartido de los cinco loaders de indicadores:
`etl/indec/common_radios.py`. Detalle de las tres decisiones de diseño
(filtro por departamento antes de tocar la base, lectura sin geometría,
upsert en vez de skip) en `docs/IMPLEMENTACION.md`, sección 9.

`scripts/verify.py` chequea que las seis tablas tengan filas, informa la
cobertura de cada una sobre los 1.084 radios, y falla si alguna tiene filas
colgando de un `radio_geo_entity_id` que no es un radio censal válido.

`feat.h3_census` y `dim.census_variable` se cargan como parte del pipeline
principal y de `database/init_db.py` respectivamente — ver
`etl/h3/features_censo.py` y `database/seeds/census_variable_seed.py`.

## 5. Cómo consultar

Todas las tablas de la sección 2 comparten la misma clave de vínculo, así que
cruzarlas es siempre el mismo patrón — `radio_geo_entity_id` + `year`:

```sql
-- Población, hogares y estratificación de un radio, lado a lado
SELECT
    g.code AS redcode,
    c.p_total AS poblacion,
    h.h_nbi AS hogares_con_nbi,
    h.h_total AS hogares_total,
    e.segmento AS segmento_socioeconomico
FROM geo.geo_entity g
JOIN demo.censo2022_radio c
    ON c.radio_geo_entity_id = g.id AND c.year = 2022
LEFT JOIN demo.censo2022_hogar_indicadores_radio h
    ON h.radio_geo_entity_id = g.id AND h.year = 2022
LEFT JOIN demo.censo2022_estratificacion_radio e
    ON e.radio_geo_entity_id = g.id AND e.year = 2022
WHERE g.type_id = 5  -- RADIO_CENSAL
  AND g.code = '063572501';
```

Para el censo completo por celda H3 (sección 3), el patrón es sobre
`feat.v_h3_census_derivado` directamente — no hace falta ningún join, ya
viene resuelto por celda:

```sql
-- Perfil demografico de las celdas con mas poblacion del departamento
SELECT
    h3_index,
    round(p_total_est::numeric, 0)     AS poblacion,
    round(pct_nbi::numeric, 1)         AS pct_nbi,
    round(pct_65mas::numeric, 1)       AS pct_65mas,
    round(personas_por_hogar::numeric, 2) AS personas_por_hogar,
    round(cobertura_estratificacion::numeric, 2) AS cobertura_estrat
FROM feat.v_h3_census_derivado
ORDER BY p_total_est DESC
LIMIT 10;
```

Para cruzar con la geometría de la celda (mapas, QGIS), unir contra
`h3.cell` por `h3_index`.

## 6. Qué NO está cargado

Dos datasets de INDEC útiles quedaron fuera del alcance de este proyecto:

- **Censo 2010 ampliado por radio** (`Censo2010_AmpliadaPorRadio`) —
  discapacidad, pueblos originarios, población afrodescendiente.
- **Proyecciones de población por departamento 2010–2025**
  (`ProyeccionesDepartamento_2010-2025`) — series anuales proyectadas, a nivel
  departamento (no radio).

Si en algún momento hacen falta, el procedimiento para sumarlos está en
`docs/IMPLEMENTACION.md`, sección 9 ("Qué quedó afuera").
