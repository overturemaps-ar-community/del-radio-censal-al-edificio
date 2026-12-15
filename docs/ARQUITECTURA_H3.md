# Arquitectura H3 — modelo de datos y decisiones de diseño

> Documento de arquitectura de la capa espacial del proyecto. Describe el modelo
> de datos vigente y las decisiones de diseño (con su trade-off explícito) que lo
> sostienen. **No es un instructivo**: el estado de implementación de cada
> componente está en `docs/ROADMAP_H3.md`.
>
> Alcance operativo: **solo Mar del Plata**. El modelo está diseñado para que
> ampliar el alcance más adelante sea agregar datos, no rehacerlo.

---

## 1. Por qué H3

> **H3 como identidad canónica: sí. Materializar Argentina completa: no.**

Son dos decisiones distintas y conviene no confundirlas.

### 1.1 Por qué H3 real

**a. El `h3_index` es un identificador global y determinístico.** Un `bigint`
que codifica resolución y posición, calculable desde lat/lon sin base de datos,
idéntico en Postgres, Python, DuckDB o cualquier otra herramienta.

**b. Asignar edificio → celda y POI → celda es una columna calculada.** Sin
índice espacial y sin join:

```sql
h3_lat_lng_to_cell(punto_representativo, 10)
```

**c. Es geodésica y global.** Sin zonas UTM, sin deformación.

**d. La jerarquía es exacta y gratuita.** `h3_cell_to_parent(cell, 9)` es
determinístico: cada celda de res 10 tiene exactamente un padre en res 9.
Agregar conteos hacia arriba es exacto y no requiere ninguna operación
geométrica.

**e. Habilita vecindad.** `h3_grid_disk(cell, k)` da los vecinos a k pasos sin
tocar geometría — la base de *spatial lag features* (población en un radio de
3 celdas, distancia a la celda más cercana con supermercado).

### 1.2 Por qué no materializar el país

| Estrategia | Celdas | Almacenamiento estimado |
|---|---:|---:|
| Argentina densa, res 8 | ~3,8 M | ~1,2 GB |
| Argentina densa, res 9 | ~26,5 M | ~8 GB |
| Argentina densa, res 10 | **~185 M** | **~55–60 GB** |
| Argentina dispersa res 10 (solo donde hay datos) | ~1,5–3 M | ~0,6–1 GB |

Con H3 la grilla ya es fija y persistente por definición matemática. Materializar
182 millones de hexágonos vacíos de la Patagonia, la puna y el Atlántico para
poder decir que "la grilla es fija" es pagar 60 GB por una propiedad que ya se
tiene gratis.

**Regla:** grilla canónica = definición (H3 + resolución base fija).
Materialización = dispersa, incremental y por `UPSERT`, nunca `DROP`.

---

## 2. Decisiones y trade-offs

Cada decisión con su alternativa descartada y el motivo. Este es el núcleo del
documento: si alguien se pregunta "¿por qué está hecho así?", la respuesta
debería estar acá.

### D1 — H3 dentro de Postgres (`h3-pg`), no en Python

| Opción | Pro | Contra |
|---|---|---|
| **`h3-pg` en la imagen** ✅ | Funciones H3 disponibles en SQL: asignación, padres, vecindad, área real | Requiere Dockerfile propio sobre `postgis/postgis:18-3.6` |
| `h3` de Python | Sin cambios de infra | Obliga a round-trips Python en un pipeline que es SQL-first |
| Extensión H3 de DuckDB | DuckDB ya es dependencia | Solo sirve en la carga; el 90% de la lógica vive en SQL de Postgres |

**Decisión: `h3-pg`.** El pipeline son archivos SQL numerados corridos por un
driver Python delgado; sacar H3 de SQL rompería esa propiedad. El costo es un
`Dockerfile` de ~10 líneas y unos minutos de build, una sola vez.

**Mitigación del riesgo de dependencia:** ver D3 — se persisten las columnas de
padre, así que todo el análisis *downstream* (rollups, agregaciones, QGIS)
funciona aunque la extensión no esté disponible en tiempo de consulta. La
dependencia dura queda acotada al ETL.

### D2 — Resolución base: 10

| Res | Área media (global H3) | Lado (global) | Comentario |
|---|---:|---:|---|
| 9 | 105.332 m² | 174 m | Pierde el detalle de manzana |
| **10** ✅ | **15.047 m²** | **66 m** | Resolución base del modelo |
| 11 | 2.149 m² | 25 m | Fragmenta edificios; ×7 celdas sin ganancia |

Las áreas de la tabla son los promedios **globales** de H3. H3 no es
equiárea: en Mar del Plata (latitud ~38° S) el área real de una celda res 10,
medida con `h3_cell_area()` sobre las 154.041 celdas de `h3.cell`, es de
**~9.475 m²** (rango 9.380–9.562 m², lado ~60 m). Por eso `h3.cell.area_m2`
persiste el área real de cada celda en vez de usar una constante.

**Decisión: res 10 como resolución base única**, con rollups derivados a 9, 8 y
7 por jerarquía. No se mantienen dos resoluciones base con asignaciones
independientes: se desincronizarían y los totales dejarían de cerrar entre
escalas.

Para renderizar a escalas más chicas (QGIS a zoom lejano) está disponible el
rollup a res 9 sin recalcular nada (ver D3): cambia la capa que se muestra, no
el ETL.

**Reversibilidad:** si algún día hiciera falta res 11, es un `UPDATE` de una
columna por tabla fuente (función pura de lat/lon).

### D3 — Persistir las columnas de padre

`h3_cell_to_parent()` es determinístico y podría no persistirse. Se persiste
igual porque:

- 3 columnas `bigint` × ~150k celdas (MdP) son un costo despreciable. Incluso a
  escala nacional dispersa (~3 M celdas) son ~72 MB.
- A cambio: los rollups pasan a ser `GROUP BY parent_r9` **sobre una columna
  indexable**, en vez de una llamada a función por fila.
- Desacopla el análisis de que la extensión H3 esté disponible en tiempo de
  consulta (ver D1).

**Decisión: se persisten `parent_r9`, `parent_r8`, `parent_r7` en `h3.cell`.**

### D4 — Materialización: departamento completo ahora, configurable siempre

La grilla materializada cubre hoy el departamento entero (154.041 celdas en
res 10, ~83% con población cero) — necesario para que la forma del partido se
lea en el mapa y para el heatmap.

**Decisión: parámetro `config.H3_COBERTURA` con tres modos:**

| Modo | Qué materializa | Cuándo |
|---|---|---|
| `"departamento"` ✅ (activo) | Todas las celdas que intersectan la geometría administrativa cargada | Alcance actual: Mar del Plata |
| `"con_datos"` | Solo celdas con edificios o POIs | Escala nacional (declarado, no implementado) |
| `"con_datos+corona"` | Lo anterior + `h3_grid_disk(k)` alrededor | ML, cuando hagan falta negativos (declarado, no implementado) |

Que la estrategia sea un parámetro y no una decisión hardcodeada es lo que hace
que ampliar el alcance geográfico sea cambiar una constante, no reescribir el
ETL.

**Sobre las celdas vacías:** no se borran ni se rellenan con ceros. Una celda
sin datos existe en `h3.cell` (si el modo lo incluye) y simplemente no tiene
fila en las tablas de features. `NULL` significa "sin dato", `0` significa
"medido y da cero" — la distinción importa y se sostiene en todo el modelo.

### D5 — Ancho para censo, largo para POIs

| Dataset | Formato | Motivo |
|---|---|---|
| **Censo** | Ancho: una fila por celda, ~103 columnas | El set de variables de un censo es **cerrado y estable**, y cambia cada 10 años. Largo daría decenas de millones de filas y obligaría a pivotear en cada consulta |
| **POIs** | Largo: `(h3_index, snapshot_id, categoria, n)` | El set de categorías es **abierto y creciente**: 713 categorías distintas solo en MdP, y cada release de Overture puede traer más. Una categoría nueva es una *fila*, no un `ALTER TABLE` |

La elección de formato sigue a la cardinalidad y a la volatilidad del esquema
de la fuente, no a una preferencia estilística.

### D6 — DDL explícito, lógica de distribución config-driven

Trade-off: si `dim.census_variable` generara también el DDL de
`feat.h3_census`, el esquema se volvería invisible (no habría modelo que leer,
ni diff que revisar).

**Decisión híbrida:**
- El **DDL** de `feat.h3_census` se declara explícitamente en
  `database/models/` — greppable, versionado en git, revisable en un PR.
- La **lógica de distribución** (qué variable se reparte, con qué universo, si
  es aditiva) vive en `dim.census_variable` — reclasificar una variable es un
  `UPDATE` a una fila, no tocar SQL.

Mismo criterio para POIs: `dim.poi_category` externaliza a datos las listas de
categorías que definen qué excluye el filtro dasimétrico
(`etl/overture/02_join_buildings_places.sql`).

### D7 — `snapshot_id` desde el modelo, bitemporalidad no

| Opción | Veredicto |
|---|---|
| Sin versionado | ❌ Se pierde de qué release de cada fuente salió cada fila |
| **`snapshot_id` + `meta.snapshot`** ✅ | Una columna y una tabla chica. Modela exactamente lo que hay: snapshots discretos por fuente |
| `valid_from` / `valid_to` (SCD2) | ❌ Overengineering. Resuelve consultas "cómo se veía el 3 de marzo" que el proyecto no necesita |

El argumento decisivo es de costo asimétrico: agregar versionado a una tabla
nueva es una columna; retrofitearlo después es modificar la PK de tablas de
millones de filas con SQL escrito asumiendo una fila por celda.

**Trade-off asumido:** las vistas de consumo (QGIS) tienen que filtrar al
snapshot vigente. Se resuelve con `meta.snapshot.es_actual` y vistas que lo
filtran.

**Retención: solo el snapshot vigente.** Las tablas de features con
`snapshot_id` en la PK (`feat.h3_population`, `h3.cell_radio_share`,
`feat.h3_pois`, `feat.h3_buildings`) conservan únicamente las filas del
snapshot vigente de su fuente: `etl/h3/12_purgar_snapshots_no_vigentes.sql`
borra el resto al final de cada build (antes se acumulaban: dos builds
duplicaban `feat.h3_population`). El historial de qué release se cargó y
cuándo queda en `meta.snapshot`, que no se purga.

`h3.cell` y `h3.cell_neighbor` **no** tienen `snapshot_id`: la geometría de la
grilla y su topología de vecindad son funciones puras de `(h3_index,
resolución)`, no dependen de ningún dataset externo versionado.

### D8 — No renombrar `overture.*` a `core.*`

La tabla `overture.buildings` ya contiene edificios agregados desde GBA, así
que el nombre del esquema no describe el 100% del contenido. Aun así:
`qgis/proyecto.qgz` guarda la fuente de cada capa por nombre de esquema —
renombrar rompe el proyecto de QGIS, `verify.py` y todo el SQL del pipeline.

**Decisión: `overture.buildings` y `overture.places` se quedan donde están.**
Los esquemas nuevos (`h3`, `feat`, `dim`, `meta`) se suman al costado. Si algún
día aparece una tercera fuente de edificios, se promueve a `core.building` con
una vista `overture.buildings` por compatibilidad.

### D9 — Tablas fuente sin `DROP`

`etl/overture/load_overture.py` usa `TRUNCATE` + `INSERT`, nunca `DROP TABLE`,
sobre `overture.buildings`/`places`. El DDL de esas tablas vive en
`database/models/overture.py` + `init_db.py`, no en el loader. Hoy ninguna
tabla tiene FK hacia `overture.*` (las features referencian `h3.cell` y
`meta.snapshot`), pero sí dependen de ellas vistas de QGIS y columnas que
agrega el pipeline con `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`: un `DROP`
las perdería. El invariante de no-`DROP` es transversal a todo el pipeline de
features (ver sección 4).

### D10 — El punto representativo del edificio es su ancla geométrica única

`overture.buildings.punto_representativo` (`ST_PointOnSurface`, no el
centroide — garantiza que el punto caiga dentro del footprint incluso en
geometrías no convexas) es el mismo punto que usan dos asignaciones distintas
del proyecto: decide en qué radio censal cae el edificio y desde el que se
calcula su `h3_index`. Que ambas asignaciones usen exactamente el mismo punto
es una garantía de coherencia: un edificio no puede terminar en el radio X pero
en una celda H3 asociada a un radio distinto.

Implementación: `etl/overture/05_indexar_punto_representativo.sql` persiste la
columna (con índice GIST) **antes** de la redistribución, y tanto
`03_redistribucion_dasimetrica.sql` (radio censal) como
`etl/h3/03_asignar_h3_index.sql` (celda) leen esa misma columna.

### D11 — Compatibilidad de vistas con QGIS

**Decisión: los nombres de vista y de columna que consume el `.qgz` no
cambian.** `overture.v_grilla_hexagonal_poblacion` existe, tiene
`poblacion_estimada`, `edificios`, `geom`, y expone `hex_id` como alias de
`h3_index` (además del `h3_index` real). Por debajo lee de
`feat.h3_population` sobre el dominio completo de `h3.cell` (`COALESCE(..., 0)`
donde no hay dato, para no romper la clasificación por rupturas naturales de
QGIS, que necesita ver la distribución completa incluidas las celdas vacías).

Esto evita reconfigurar simbologías, clasificaciones y filtros a mano en QGIS
cada vez que cambia la fuente de datos por debajo.

### D12 — Decisión de diseño: integridad sobre asignación total

Un edificio o POI recibe `h3_index` **solo si su celda ya existe en
`h3.cell`** (`etl/h3/03_asignar_h3_index.sql` hace el `UPDATE` con join contra
`h3.cell`, no con la función H3 sola). Quedan con `h3_index = NULL`:

- los edificios/POIs fuera del polígono real del partido: la descarga usa
  `config.BBOX`, un rectángulo más grande que la forma del departamento
  (~19.300 edificios);
- los que están dentro, pero en una celda de borde cuyo centro cae afuera:
  `h3_polygon_to_cells` solo genera celdas con el centro dentro del polígono
  (~150 edificios).

| Opción | Veredicto |
|---|---|
| Asignar `h3_index` a todo con `h3_lat_lng_to_cell` | ❌ Crea referencias a celdas que no existen en `h3.cell` (rompe FKs y joins) |
| Materializar también esas celdas | ❌ Amplía el dominio fuera del partido sin datos censales que lo respalden |
| **Asignar solo si la celda existe** ✅ | Integridad referencial garantizada; los excluidos nunca formaron parte del análisis |

Costo medido: la grilla por edificios captura 660.325 de los 660.569
habitantes (99,96%). Todas las tablas `feat.*` y `h3.cell_radio_share`
filtran `h3_index IS NOT NULL` por este motivo, y `verify.py` controla la
conservación de masa con umbral de 99,5%.

---

## 3. Modelo de datos

```
                      ┌──────────────────────────────────┐
   raw / fuentes      │ overture.buildings, .places      │  + snapshot_id
                      │ gba.buildings, demo.censo2022_*  │
                      └───────────────┬──────────────────┘
                                      │
   índice espacial    ┌───────────────▼──────────────────┐
   (transversal)      │ h3.cell             geometría    │
                      │ h3.cell_geo_entity  relación adm.│
                      │ h3.cell_radio_share pesos dasim. │
                      │ h3.cell_neighbor    vecindad     │
                      └───────────────┬──────────────────┘
                                      ▼
   features           ┌──────────────────────────────────┐
                      │ feat.h3_population                │
                      │ feat.h3_census      (ancho)      │
                      │ feat.h3_buildings                │
                      │ feat.h3_pois        (largo)      │
                      └───────────────┬──────────────────┘
                                      ▼
   consumo            │ mart.h3_features (matview) → QGIS / ML
```

### 3.1 Índice espacial

```sql
h3.cell (
    h3_index    bigint PRIMARY KEY,        -- H3 res 10
    resolution  smallint NOT NULL,
    geom        geometry(Polygon, 4326) NOT NULL,
    centroid    geometry(Point, 4326)   NOT NULL,
    area_m2     double precision,           -- real: H3 no es equiárea (±30%)
    parent_r9   bigint,
    parent_r8   bigint,
    parent_r7   bigint,
    tipo_celda  text,                       -- 'departamento' | 'con_datos' | 'corona'
    creada_en   timestamptz DEFAULT now()
)
-- índices: PK B-tree, GIST(geom) para QGIS, B-tree en parent_r9/r8

h3.cell_geo_entity (
    h3_index       bigint  REFERENCES h3.cell,
    geo_entity_id  int     REFERENCES geo.geo_entity,
    type_id        smallint,           -- 5=radio, 3=depto, 2=provincia
    fraccion_area  double precision,    -- del área de la celda en esa entidad
    es_dominante   boolean,             -- mayor fracción, para etiquetado
    PRIMARY KEY (h3_index, geo_entity_id)
)

h3.cell_radio_share (
    h3_index              bigint REFERENCES h3.cell,
    radio_geo_entity_id   int    REFERENCES geo.geo_entity,
    snapshot_id           int    REFERENCES meta.snapshot,
    share_sum             double precision,   -- suma de shares de edificios
    edificios             int,
    PRIMARY KEY (h3_index, radio_geo_entity_id, snapshot_id)
)

h3.cell_neighbor (
    h3_index            bigint REFERENCES h3.cell,
    k                   smallint,     -- 0 | 1 | 2 -- distancia de grilla H3
    neighbor_h3_index   bigint REFERENCES h3.cell,
    PRIMARY KEY (h3_index, k, neighbor_h3_index)
)
```

`cell_geo_entity` resuelve el problema de los límites administrativos (H3 no
los respeta): una celda de borde puede caer parcialmente en dos radios
censales distintos, y esta tabla precalcula esa relación en vez de que cada
consulta haga su propio `ST_Intersection` ad-hoc.

`cell_radio_share` es la pieza que hace barata toda la demografía por celda —
ver 3.3.

`cell_neighbor` es la topología de vecindad entre celdas — "la celda
`neighbor_h3_index` está a `k` pasos de `h3_index`" — calculada con
`h3_grid_disk_distances()` (función nativa de h3-pg, no geometría
aproximada). `k=0` es la propia celda (materializada a propósito, para poder
sumar "celda + vecindad" con `k <= N` sin un `UNION` aparte); `k=1`/`k=2` son
el primer y segundo anillo hexagonal. Es infraestructura pura: no calcula
ningún feature de vecindad (población de vecinos, POIs de vecinos,
competencia) — eso es una capa `feat.*`/`mart.*` futura que *lee*
`cell_neighbor`, no la modifica.

### 3.2 Entidades: H3 como atributo, no como padre

```sql
overture.buildings  (..., h3_index bigint, snapshot_id int)
overture.places     (..., h3_index bigint, snapshot_id int)
```

Matiz conceptual: **un edificio no "pertenece" a la celda, la celda es un
atributo del edificio.** El edificio tiene geometría propia y existe
independientemente. La demografía es distinta: no tiene geometría a nivel
celda, se *deriva* hacia ella. Esa asimetría está reflejada en el modelo.

### 3.3 Demografía: la identidad que lo hace barato

Como el peso de redistribución es único (`area_m2 × pisos_estimados`), la
fracción de cada edificio dentro de su radio (`share`) también lo es, y vale:

```
valor_celda(V) = Σ_radios [ V_radio × Σ_{edificios de ese radio en la celda} share ]
```

Es decir: no hace falta replicar decenas de columnas sobre los ~474.000
edificios. Alcanza con `h3.cell_radio_share` (unas pocas decenas de miles de
filas) y un join por tabla de `demo` produce todas las variables de una
pasada.

Verificable: `Σ (share_sum × p_total)` tiene que dar idéntico a
`feat.h3_population.poblacion` — es el test de no regresión del modelo.

**Supuesto que hay que sostener:** distribuir subgrupos (edad, sexo,
educación) con el peso de la población total implica **composición
demográfica homogénea dentro del radio**. Todas las celdas de un mismo radio
tienen idéntica proporción de mayores de 70. La ganancia es **espacial**
(poner cada subgrupo donde efectivamente hay gente, con borde de manzana), no
composicional. Es el estándar dasimétrico y conserva los totales exactamente,
pero es lo primero que va a preguntar alguien que mire el mapa.

### 3.4 Clasificación de variables censales

`dim.census_variable` registra, por variable, si es distribuible y cómo:

| Grupo | Tratamiento | Ejemplos |
|---|---|---|
| **A. Aditiva de personas** | Mismo peso, normalizada contra `p_total` del radio | edad × sexo, educación 18+, asistencia escolar, cobertura de salud, condición de actividad |
| **B. Aditiva de hogares** | Mismo peso, normalizada contra `h_total` del radio | `h_nbi`, `h_hacinami`, tenencia, jefatura, equipamiento, entorno urbano |
| **C. No aditiva** | No se distribuye. Se hereda del radio dominante | `e`, `segmento`, `densidad`, `h_totpers`, `c_secundar` |
| **D. Derivable** | No se distribuye: se calcula al final desde sus componentes | `p_a17`, `p_18a`, `radios_pob`, `radios_hog` |
| **E. Excluida** | No se carga al modelo: sin varianza o redundante | `altosbajad`, batería de edad de estratificación |
| **F. Secundaria** | Aditiva pero de generación no proporcional al volumen construido, y cobertura 71% | `t_train`, `t_bus`, `t_subway` |

#### Variables ambiguas resueltas por consulta directa a la base

Seis columnas de `censo2022_hogar_indicadores_radio` tienen comentario ambiguo
en el modelo ("indicador de calidad de techo", etc.): podían ser conteos de
hogares con esa condición (aditivas) o índices de calidad (no aditivas).

| Columna | `max` | Excede `h_total` | Radios en 0 | Suma / `h_total` | Veredicto |
|---|---:|---:|---:|---:|---|
| `h_techo` | 375 | 0 | 1 | 36% | ✅ Aditiva (grupo B) |
| `h_cielorra` | 322 | 0 | 4 | 19% | ✅ Aditiva (grupo B) |
| `h_piso` | 133 | 0 | 73 | 6% | ✅ Aditiva (grupo B) |
| `h_combusti` | 450 | 0 | 45 | 18% | ✅ Aditiva (grupo B) |
| `h_estructu` | 99 | 0 | 5 | 15% | ✅ Aditiva (grupo B) |
| `h_tamanio` | 331 | 0 | 0 | 30% | ✅ Aditiva (grupo B) |

Las seis se comportan como conteos: enteras, acotadas por `h_total` en los
1.084 radios, con ceros presentes y correlación positiva con `h_total`
(0,29–0,84). **Las seis entran como aditivas de hogares.**

Otros hallazgos que definen la clasificación vigente:

- **`h_totpers` no es un conteo de personas.** El rango real es **1,50 – 4,30**,
  el tamaño medio del hogar. **No se distribuye** — grupo C. Se deriva al
  final como `p_total_est / h_total_est`, lo cual además da un control de
  plausibilidad gratis.
- **`altosbajad` vale 2 en todos los radios**: varianza cero. **Se excluye del
  modelo.**
- **`h_marginal` excede `h_total` en 2 radios**, por 5 hogares como máximo —
  anomalía de la fuente. Se distribuye igual (error relativo despreciable),
  anotada en `dim.census_variable`.

#### Consistencia entre fuentes

Dos variables existen por duplicado en tablas distintas y coinciden
**exactamente**, así que la elección de fuente canónica es libre:

| Variable | `censo2022_radio` | Tabla de indicadores | ¿Coincide? |
|---|---:|---:|---|
| Población total | 660.569 | 660.569 (`personas`) | ✅ Exacto |
| Hogares | 259.623 (`households`) | 259.623 (`hogares.h_total`) | ✅ Exacto |

**Fuente canónica adoptada:** `demo.censo2022_radio.p_total` para población
(es la que usa el pipeline dasimétrico) y
`censo2022_hogar_indicadores_radio.h_total` para hogares (misma tabla que el
resto de las variables de hogar, evita un join extra).

**Estratificación queda descartada como fuente de edad**: tiene dato para 823
de los 1.084 radios, y su propio `p_total` suma 552.456 habitantes (83,6% de
los 660.569 del censo). Sus ~30 columnas
de grupo de edad se superponen con las de `personas` —que cubre el 100%— con
cortes distintos. Se usa únicamente para `segmento`/`e` como atributo
heredado.

**Regla transversal: los porcentajes nunca se distribuyen, se derivan al
final.** `pct_nbi` de una celda es `h_nbi_est / h_total_est` calculado sobre
conteos ya agregados — evita el error de promediar porcentajes.

**Cobertura parcial:** estratificación y entorno urbano cubren 823 de 1.084
radios (76%); transporte, 766 (71%). Las celdas cuyos radios no tienen dato
quedan en `NULL`, no en 0, y cada familia de variables lleva su propia columna
`cobertura_*`.

### 3.5 POIs

```sql
feat.h3_pois (h3_index, snapshot_id, categoria, n,
              PRIMARY KEY (h3_index, snapshot_id, categoria))

dim.poi_category (category_primary, grupo, subgrupo, uso_dasimetrico,
                  descripcion, notas, poi_count_referencia)
-- 'motorcycle_dealer' → grupo='automotor', subgrupo='motos'
-- 'hospital'          → grupo='salud',     uso_dasimetrico='institucional_duro'
-- 'supermarket'       → grupo='retail',    uso_dasimetrico='comercio_completo'
--                       (comercio de planta baja: excluye solo edificios bajos)
```

`dim.poi_category` cumple dos funciones a la vez: agrupa categorías para
features de negocio (`poi_count_retail`, `poi_count_salud`) y externaliza a
datos las listas que definen el filtro dasimétrico (qué POI descarta un
edificio del análisis). Reclasificar una categoría es un `UPDATE` a una fila,
no editar SQL. El catálogo vive versionado en
`database/seeds/data/poi_category.json` (713 categorías) y lo carga
`database/init_db.py`; el de variables censales, en `census_variable.json`.

La vista ancha (`poi_count`, `poi_count_<grupo>`, diversidad de Shannon) se
genera por pivot sobre `grupo`, con la lista leída de la dimensión.

### 3.6 Metadatos

```sql
meta.snapshot (
    id, dataset, source_version, fecha_referencia, cargado_at, es_actual, notas
)
-- 'overture' / '2026-07-22.0'
-- 'gba'      / <release>
-- 'censo'    / 'censo2022'
```

---

## 4. Pipeline

```
ETL 0  · dim/meta        catálogos + registro del snapshot de la corrida
ETL 1  · geo             INDEC: país → provincia → departamento → radios
ETL 2  · fuentes         Overture + GBA + censo (TRUNCATE+INSERT, por snapshot)
ETL 3  · h3.cell         UPSERT de celdas según config.H3_COBERTURA — nunca DROP
ETL 4  · h3.cell_geo     relación celda ↔ radio/departamento con fracción de área
ETL 5  · buildings       área, altura, filtros, apto_dasimetrico + h3_index
ETL 6  · places          + h3_index
ETL 7  · redistribución  radio → edificio (peso área × pisos) + share
ETL 8  · features        población · censo · buildings · POIs   ← independientes
ETL 9  · mart            feature table para QGIS y ML
```

Tres invariantes que definen la arquitectura:

1. **Ningún ETL crea, borra ni redefine la grilla.** Solo el ETL 3 la expande,
   y solo por `UPSERT`.
2. **Todo es idempotente por `(clave, snapshot_id)`.** `DELETE` scoped al
   snapshot que se está recalculando, nunca `DROP`. Al final de cada build se
   purgan las filas de snapshots que ya no son vigentes (ver D7).
3. **Los ETLs de features son independientes entre sí.** Actualizar POIs no
   toca población ni censo.

---

## 5. Qué está fuera de alcance

El objetivo del modelo es una base sólida, no un sistema completo:

| Fuera de alcance | Por qué |
|---|---|
| Materializar Argentina | Ver §1.2. Se habilita cambiando `H3_COBERTURA` cuando haga falta |
| Múltiples departamentos | El modelo lo soporta; el ETL de INDEC sigue acotado a `DEPARTAMENTO_CODIGO` |
| `valid_from` / `valid_to` | Ver D7 |
| Tablas de ML / predicciones | No hay modelo todavía. Se agregan cuando exista uno |
| Feature store dedicado | Postgres + export a Parquet cubre todo a esta escala |
| Renombrar `overture.*` | Ver D8 |
| Features de vecindad específicas (`population_k1/k2`, `poi_count_k1/k2`) | La infraestructura (`h3.cell_neighbor`) ya existe; las features en sí quedan para una etapa futura |

---

## 6. Cómo leer esto junto con el resto de la documentación

| Documento | Qué contiene |
|---|---|
| `docs/IMPLEMENTACION.md` | Cómo funciona el pipeline: pasos, filtros y valores medidos |
| `docs/DATOS_DEMOGRAFICOS.md` | Inventario de qué dato demográfico está en qué tabla |
| **`docs/ARQUITECTURA_H3.md`** (este) | Modelo de datos y por qué está hecho así |
| `docs/ROADMAP_H3.md` | Estado de cada componente: implementado, pendiente o fuera de alcance |
