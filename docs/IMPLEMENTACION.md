# Documentación técnica — Del radio censal al edificio

Pipeline de mapeo dasimétrico sobre Mar del Plata (partido de General Pueyrredón):
redistribuye la población del Censo 2022 dentro de cada radio censal según dónde
hay edificios reales, usando footprints de **Overture Maps** y altura de edificios
de **GlobalBuildingAtlas (GBA)**, agregado sobre una grilla **H3**.

## 1. Objetivo

Una coropleta tradicional pinta cada radio censal de un color uniforme. En radios
grandes y periurbanos eso es engañoso: sugiere que la población está repartida por
todo el polígono cuando en realidad se concentra en unas pocas manzanas. El proyecto
usa la geometría de los edificios (y, cuando está disponible, su altura) para
repartir la población donde realmente hay construcciones, y agrega esa información
en dos niveles de lectura: por edificio individual (dasimétrico) y por celda H3
(heatmap agregado).

## 2. Arquitectura: repo autocontenido

- Base de datos propia, en su propio contenedor Docker (puerto `5435`), con su
  propio volumen.
- Todo sale de fuentes públicas: INDEC (geografía y censo), Overture Maps
  (edificios y lugares) y GlobalBuildingAtlas (alturas).
- El ETL corre desde cero contra esas fuentes.

Los datos de entrada (INDEC, Overture, GBA) no se versionan: se bajan del
Release v1.0 del repo con `scripts/descargar_datos.sh` (ver `data/README.md`).

## 3. Estructura del repo

```
del-radio-censal-al-edificio/
├── config.py                 Configuración de alcance, umbrales y parámetros del pipeline
├── Makefile                  Atajos: build, verify, metricas, test, lint
├── docker-compose.yml        Postgres 18 + PostGIS 3.6 + H3 (puerto 5435)
├── docs/                      Esta documentación (METRICAS.md se genera con make metricas)
├── data/                      Datos de entrada (no versionados): raw_indec, overture_raw, gba_raw
├── database/
│   ├── models/                geo, demo, overture, meta, h3, feat, dim
│   └── init_db.py             extensiones + schemas + tablas + seeds
├── etl/
│   ├── run_pipeline.py        Entry point único del pipeline (ver sección 5)
│   ├── commons/                utilidades compartidas
│   ├── indec/                  loaders de país/provincia/departamento/censo
│   │                            + indicadores demográficos (ver sección 9)
│   ├── overture/               descarga/carga de Overture + pasos SQL 01–09,11 del pipeline
│   │   └── exploracion/            scripts de calibración (no son pasos del pipeline)
│   ├── gba/                    descarga/carga de GBA + pasos SQL 01–03 de altura (opcional)
│   │   └── exploracion/            scripts de calibración (no son pasos del pipeline)
│   └── h3/                     grilla H3, relaciones espaciales y features por celda
│       └── exploracion/            validar_h3.py (no es un paso del pipeline)
├── scripts/                   build_all.sh, verify.py, metricas.py, descargar_datos.sh, recortar_indec.py
├── tests/                     pytest (catálogos, SQL generado, modelos; marca db contra la base)
└── qgis/                       proyecto QGIS con las capas finales
```

## 4. Datos

- **INDEC** (`data/raw_indec/`): shapefiles de provincias 2010, departamentos 2010 y
  Censo 2022. Se carga solo General Pueyrredón (1.084 radios censales). Resultado:
  **660.569 habitantes** cargados. Se suman cinco shapefiles de indicadores del
  Censo 2022 por radio censal (hogares, personas, uso de transporte,
  estratificación socioeconómica, entorno urbano) — ver sección 9.
- **Overture Maps** (`data/overture_raw/`): buildings y places, acotados al bbox del
  partido, release pineado en `config.py` (`OVERTURE_RELEASE`).
- **GBA — GlobalBuildingAtlas** (`data/gba_raw/`): altura de edificios estimada por
  satélite (Zhu et al. 2025, TU Munich), usada para derivar pisos por edificio y para
  completar footprints que Overture no tiene mapeados. Fuente: conversión de
  terceros a Parquet (Taylor Geospatial / Source Cooperative). Licencia CC BY-NC 4.0.

## 5. Pipeline dasimétrico

Ejecución con un único comando: `python etl/run_pipeline.py`. El flag
`config.USAR_GBA` (default `True`) decide si el pipeline integra los pasos de
altura de GBA (conflation + cruce de altura + refinamiento por pisos) en la misma
corrida, o si corre solo con Overture (en ese caso `pisos_estimados = 1` para
todo edificio, como default neutro).

Orden de ejecución (los pasos marcados *GBA* solo corren si `config.USAR_GBA=True`):

1. *(GBA)* **Conflation** (`etl/gba/01_conflation_faltantes.sql`) — cada
   footprint de GBA se compara contra la unión de todos los footprints de
   Overture que lo tocan. Si esa cobertura agregada es menor a
   `GBA_COBERTURA_THRESHOLD` (0,60) —o no toca ningún edificio de Overture—, se
   agrega como edificio nuevo (`fuente='gba'`).
2. *(GBA)* **Altura y pisos estimados** (`etl/gba/02_cruzar_altura_gba.sql`) —
   se cruza cada edificio con GBA para asignar `pisos_estimados` (altura mínima
   de 2,5 m antes de convertir a pisos, `GBA_HEIGHT_MIN_M`).
3. **Área de footprint y filtro de ruido** (`etl/overture/01_area_y_filtro_ruido.sql`)
   — se descartan edificios fuera del rango `AREA_MIN_M2` (12) – `AREA_MAX_M2`
   (500) m², con una excepción: un edificio con área mayor a `AREA_MAX_M2` se
   conserva si tiene `GALPON_PISOS_MIN` (3) pisos estimados o más — área grande
   + pocos pisos es un galpón/silo real; área grande + varios pisos es un
   edificio (torre, complejo). Sin GBA, `pisos_estimados` queda en 1 y la
   excepción no aplica: el filtro se comporta como un filtro de área puro.
4. **Filtro de edificios no residenciales** (`etl/overture/02_join_buildings_places.sql`)
   — se excluye un edificio si tiene encima, dentro de una tolerancia de
   `POI_MATCH_TOLERANCE_M` (8 m, medidos en `geography` para que sea exacto en
   cualquier dirección), un POI de Overture Places de uno de estos dos grupos
   (leídos de `dim.poi_category.uso_dasimetrico`):
   - **Institucional duro** (excluye siempre, sin importar la altura): gobierno,
     salud, seguridad/justicia, correo, educación, religioso, industria/logística/
     transporte, y hospedaje de estadía corta (`beach_resort`, `campground`).
   - **Comercio de planta baja** (excluye solo si el edificio tiene
     `POI_COMERCIO_PISOS_MIN` (2) pisos o menos): `shopping`, `supermarket`,
     `car_dealer`, `holiday_rental_home`, `beach`, `beach_bar`. Estas categorías
     suelen marcar solo el local en planta baja de un edificio que puede tener
     vivienda arriba, así que solo excluyen edificios bajos.

   Nota: `hotel`, `hostel` y `resort` **no** están en ninguno de los dos grupos
   —cuentan como edificio candidato normal, sujeto al resto de los filtros—
   porque en Mar del Plata gran parte de ese tipo de alojamiento aloja
   población de temporada que vive ahí efectivamente durante el verano.
5. *(GBA)* **Refinamiento por pisos** (`etl/gba/03_refinar_apto_por_pisos.sql`)
   — regla adicional sobre `apto_dasimetrico`: un edificio con comercio genérico
   encima (no institucional ni de planta baja — `restaurant`, `clothing_store`,
   etc.) se mantiene apto solo si tiene más de 1 piso estimado.
6. **Punto representativo** (`etl/overture/05_indexar_punto_representativo.sql`)
   — persiste el punto representativo (`ST_PointOnSurface`) de cada edificio
   en su propia columna indexada (GIST): es el ancla geométrica única que usan
   tanto la asignación al radio censal (paso 7) como el `h3_index` (paso 11).
   Corre antes de la redistribución para que ambas lean la misma columna.
7. **Redistribución** (`etl/overture/03_redistribucion_dasimetrica.sql`) — el
   `p_total` de cada radio censal se reparte entre sus edificios aptos,
   proporcional al peso elegido en `config.PESO_REDISTRIBUCION` (`"area"` |
   `"conteo"` | `"area_x_pisos"`, default `"area_x_pisos"`). Se persiste también
   `share` (la fracción del radio que le corresponde a cada edificio,
   independiente de cualquier variable censal), insumo de `h3.cell_radio_share`.
8. **Capas finales** (`etl/overture/04_capas_finales.sql`) — vistas para QGIS:
   coropleta "antes", mapa dasimétrico "después", control de
   totales.
9. **Genera/actualiza `h3.cell`** (`etl/h3/01_generar_celdas.sql`) — grilla H3
   res 10 sobre la geometría del departamento; nunca dropea, solo agrega
   celdas nuevas.
10. **`h3.cell_geo_entity`** (`etl/h3/02_cell_geo_entity.sql`) — fracción de
    área de cada celda dentro de cada radio censal y del departamento.
11. **Asigna `h3_index`** a edificios y POIs (`etl/h3/03_asignar_h3_index.sql`).
12. **`h3.cell_neighbor`** (`etl/h3/11_cell_neighbor.sql`) — topología de
    vecindad entre celdas (k=0/1/2).
13. **`h3.cell_radio_share`** (`etl/h3/05_cell_radio_share.sql`) — peso
    dasimétrico agregado por celda × radio.
14. **`feat.h3_pois`** (`etl/h3/07_h3_pois.sql`) — POIs agregados por celda ×
    categoría.
15. **`feat.h3_buildings`** (`etl/h3/09_h3_buildings.sql`) — estadísticas del
    stock edilicio por celda.
16. **`feat.h3_census`** (`etl/h3/features_censo.py`) — censo completo (98
    variables) agregado por celda, generado dinámicamente desde
    `dim.census_variable`.
17. **Vistas derivadas** — rollups de población a res 9/8
    (`etl/h3/04_rollups.sql`), porcentajes de censo
    (`etl/h3/06_vista_censo_derivada.sql`), pivot ancho de POIs
    (`etl/h3/08_mart_poi_features.sql`).
18. **Grilla H3 de población, por edificios** (`etl/overture/06_grilla_hexagonal_poblacion.sql`)
    — ver sección 6.
19. **Marcos de zonas demo** (`etl/overture/07_marcos_zonas_demo.sql`) — ver
    sección 7.
20. **Capas de altura** (`etl/overture/08_capas_altura.sql`) — vistas
    auxiliares para inspeccionar en QGIS la altura y las columnas de auditoría
    del filtro (`galpon_recuperado_por_altura`, `tiene_poi_comercio_completo`).
    Corre siempre, con o sin GBA.
21. **Grilla H3 de población, baseline solo-censo** (`etl/overture/09_grilla_hexagonal_poblacion_censal.sql`)
    — ver sección 8.
22. **Vistas de compatibilidad para QGIS** (`etl/overture/11_vistas_compatibilidad_h3.sql`)
    — recrean `overture.v_grilla_hexagonal_poblacion*` sobre `feat.h3_population`,
    con los mismos nombres/columnas que consume `qgis/proyecto.qgz`.
23. **Purga de snapshots no vigentes** (`etl/h3/12_purgar_snapshots_no_vigentes.sql`)
    — las tablas de features con `snapshot_id` en la PK conservan solo el
    snapshot vigente de su fuente (el historial queda en `meta.snapshot`).
24. **`mart.h3_features`** (`etl/h3/10_mart_h3_features.sql`) — vista
    materializada que une población + censo + edificios + POIs por celda. Se
    recrea sola si cambia su definición (guarda el md5 del archivo como
    `COMMENT`); si no cambió, solo se refresca.

Cada paso corre en su propia transacción: si uno falla, los anteriores quedan
aplicados y se puede retomar desde ahí. Pipeline completo (con GBA activado) en
el orden de 540-640 segundos.

Re-correr solo `python etl/run_pipeline.py` (sin recargar Overture/GBA) da el
mismo resultado que un build completo: el cruce de altura de GBA resetea
`altura_gba_m`/`pisos_estimados` antes de recalcular, y la conflation borra y
re-inserta los edificios `fuente='gba'`.

### 5.1 Auditoría del filtrado (falsos negativos)

Un filtro que solo mire el área del footprint o la presencia de un POI
descarta también edificios residenciales reales (falsos negativos). Con la
altura de GBA el pipeline recupera dos casos. Valores medidos en el build
vigente (474.521 edificios, 444.647 aptos):

| Regla | Qué hace | Medido |
|---|---|---:|
| Área mínima (`AREA_MIN_M2` = 12 m²) | Descarta fragmentos y ruido | 17.075 edificios < 12 m² |
| Área máxima (`AREA_MAX_M2` = 500 m²) | Descarta galpones/silos | 6.429 edificios > 500 m² |
| **Excepción galpón alto** (`GALPON_PISOS_MIN` = 3) | Un edificio > 500 m² con 3+ pisos es una torre o complejo, no un galpón: se conserva | 1.117 recuperados (1.008 terminan aptos) |
| POI institucional duro | Excluye siempre (hospital, escuela, gobierno, industria...) | 2.191 edificios |
| **POI de comercio de planta baja** (`POI_COMERCIO_PISOS_MIN` = 2) | Excluye solo si el edificio tiene 2 pisos o menos; arriba puede haber vivienda | 1.434 con POI: 1.084 excluidos, **350 conservados** por altura |
| Comercio genérico de 1 piso (solo con GBA) | Un local de 1 piso con POI comercial es casi seguro 100% comercial | 4.411 excluidos (449.058 aptos antes de la regla → 444.647) |

Las columnas de auditoría `galpon_recuperado_por_altura` y
`tiene_poi_comercio_completo` quedan en `overture.buildings` y se ven en QGIS
con las capas de altura (`overture.v_altura_todos_los_edificios` /
`v_altura_filtrado_places`). `etl/run_pipeline.py` imprime el recall al
final de cada corrida.

`hotel`, `hostel` y `resort` no están en ninguna lista de exclusión: en Mar
del Plata alojan población de temporada que vive ahí durante el verano.
`beach_resort` y `campground` sí son institucionales duros (alojamiento de
días, uso muy distinto a la vivienda).

#### 5.1.1 Playa y parador (`beach`, `beach_bar`)

Estas dos categorías están en el grupo de **comercio de planta baja**, no en
el institucional duro: marcan la playa o la costa, no necesariamente el
edificio completo. Tratadas como institucionales excluirían torres
residenciales de la costa solo por estar a menos de 8 m de un POI de playa.

Medido: 234 edificios quedan a 8 m o menos de un POI `beach`/`beach_bar`.
Con la regla de planta baja se excluyen los 191 bajos (paradores, quioscos)
y se conservan los **43 de 3 pisos o más**, que como institucionales duros se
hubieran perdido.

## 6. Grilla H3 de población — por edificios

Heatmap complementario a la redistribución por edificio individual: agrega
`poblacion_estimada` por celda H3 (res 10) sobre todo el departamento, para
que la audiencia identifique de un vistazo dónde se concentra la población sin
depender de la escala irregular de cada footprint.

**Input:** exclusivamente `overture.buildings` con `apto_dasimetrico = true` y
`h3_index IS NOT NULL` — los mismos edificios que ya pasaron el filtro de
Places del paso 4, dentro de la cobertura real de `h3.cell`.

**Cálculo:** `GROUP BY h3_index` sobre `overture.buildings.poblacion_estimada`
— sin join espacial: cada edificio ya trae su celda calculada desde el paso 11
(`h3_lat_lng_to_cell`), así que agregar por celda es una agregación directa
sobre una columna, no una intersección geométrica.

**Salida:** `feat.h3_population` (`metodo='edificios'`), con `DELETE` scoped al
snapshot que se está recalculando (nunca `DROP`). Expuesta a QGIS vía la vista
de compatibilidad `overture.v_grilla_hexagonal_poblacion`.

**Capa QGIS:** `3. Heatmap Poblacional - Hexágonos`. Simbología graduada por
**rupturas naturales (Jenks)** — con la mayoría de las celdas en población
cero o casi cero, intervalos iguales o cuantiles no distinguen bien el resto;
Jenks reparte las clases según cómo se agrupan los valores reales. Rampa de
color roja, 7 clases, **40% de opacidad** (para que las capas de abajo —
edificios, satelital— sigan siendo visibles).

Estado medido: 25.083 de las 154.041 celdas del departamento tienen población
estimada por este método, con 660.325 de los 660.569 habitantes censados
(99,96%) capturados en la grilla — el resto corresponde a edificios cuyo punto
representativo cae fuera de la cobertura real de `h3.cell` (ver
`docs/ARQUITECTURA_H3.md`, D4 y §3.1).

## 7. Marcos de zonas demo

Radios censales marcados para hacer zoom/resaltar durante la demo en vivo, sin
depender de una capa `memory` dibujada a mano en QGIS (esas no persisten datos
en el `.qgz`, se pierden al reabrir el proyecto).

**Fuente única de verdad:** `config.MARCOS_ZONAS_DEMO`, una lista de tuplas
`(etiqueta, código de radio)`. `07_marcos_zonas_demo.sql` arma la vista
`overture.v_marcos_zonas_demo` a partir de esa lista — agregar o sacar un caso
de demo es solo tocar `config.py`, no el SQL.

```python
MARCOS_ZONAS_DEMO = [
    ("Demo 1", "063579203"),
    ("Demo 2", "063574603"),
]
```

- **Demo 1 — radio `063579203`**: 498 habitantes en ~7,5 km², periurbano/rural.
  Hoy la coropleta pinta todo el polígono de un solo color de baja densidad; con
  la redistribución por edificios, la población aparece concentrada en 492
  edificios puntuales, con el resto del radio prácticamente vacío. El contraste
  antes/después más claro para mostrar en poco tiempo.

**Capa QGIS:** `0. Marcos de zonas demo`. Contorno azul punteado, sin relleno ni
etiqueta, para no tapar las capas de abajo.

## 8. Segunda metodología de grilla H3: baseline solo-censo

Segunda forma de poblar las mismas celdas, pensada para poder comparar,
celda por celda, la ventaja de incorporar edificios y altura contra una
estimación que solo usa los radios censales.

**Archivo:** `etl/overture/09_grilla_hexagonal_poblacion_censal.sql`.

**Mismas celdas, otra metodología de población.** Este paso lee
`h3.cell_geo_entity.fraccion_area` (ya precalculada por
`etl/h3/02_cell_geo_entity.sql`) en vez de calcular `ST_Intersection` al
vuelo: la identidad de H3 (mismo `h3_index` en cualquier tabla) reemplaza a
compartir una tabla de geometrías generada aparte.

**Metodología — interpolación areal simple:** a cada radio censal se le asume
densidad de población **uniforme** dentro de su polígono. La población de una
celda es la suma, sobre todos los radios que la intersectan, de:

```
poblacion_celda = SUM( p_total_radio * area_interseccion(celda, radio) / area_total(radio) )
```

No usa `overture.buildings` en ningún punto: ni geometría de edificios, ni
conteo, ni `apto_dasimetrico`. Es la estimación "base" —equivalente a pintar
cada celda con la densidad promedio del radio que la cubre— contra la que se
mide la ganancia de usar edificios y altura.

**Salida:** `feat.h3_population` (`metodo='areal_censal'`). Dos vistas de
compatibilidad para QGIS:
- `overture.v_grilla_hexagonal_poblacion_censal`.
- `overture.v_grilla_hexagonal_comparacion`, con ambas poblaciones por celda
  lado a lado (`poblacion_edificios`, `poblacion_censal`, `diferencia_abs`,
  `diferencia_pct`) — pensada para una simbología divergente en QGIS que
  resalte dónde la metodología por edificios corrige más a la baseline censal
  (radios grandes/vacíos, donde la censal sobreestima por asumir densidad
  uniforme) y dónde la sube (zonas con torres, donde la censal subestima por
  no ver la concentración vertical real).

Estado medido: 153.859 de las 154.041 celdas tienen población estimada por
este método, con 659.076 de los 660.569 habitantes censados (99,77%)
capturados.

## 9. Datos demográficos del Censo 2022 por radio censal (schema `demo`)

> Inventario completo (qué tabla, qué columnas, cómo consultarlas):
> **`docs/DATOS_DEMOGRAFICOS.md`**. Esta sección cubre las decisiones de
> implementación; esa otra pagina es el punto de entrada para "dónde está tal dato".

Además de `demo.censo2022_radio` —la tabla que alimenta el pipeline dasimétrico—
el proyecto carga los cinco datasets de indicadores del Censo 2022 que INDEC
publica a nivel de radio censal. **El pipeline
dasimétrico no depende de ellos**: son aditivos y quedan disponibles para
análisis futuros, cruzables por `radio_geo_entity_id` contra cualquier capa del
proyecto (radios, edificios, celdas H3). Todas las variables aditivas de
estos seis datasets están además agregadas por celda H3 en `feat.h3_census`
(ver sección 3.4 de `docs/ARQUITECTURA_H3.md`).

| Shapefile (`data/raw_indec/`) | Tabla destino (`demo.`) | Contenido |
|---|---|---|
| `Censo2022` | `censo2022_radio` | Población, ocupación y hogares por radio y sexo. **La usa el pipeline** (`p_total`). |
| `IndicadoresHogares_2022` | `censo2022_hogar_indicadores_radio` | NBI, hacinamiento, agua/cloaca, tenencia, jefatura de hogar, equipamiento. |
| `IndicadoresPersonas_2022` | `censo2022_indicadores_personas_radio` | Grupos de edad y educación con corte por sexo (`P_`/`M_`/`V_`), asistencia escolar, cobertura de salud y previsional. |
| `UsoTransporte_2022` | `censo2022_transporte_radio` | Usos diarios de tren, colectivo y subte. |
| `EstratificacionRadios_2022` | `censo2022_estratificacion_radio` | Índice de estratificación (`E`, `SEGMENTO`, `ALTOSBAJAD`), densidad y batería de indicadores de población y hogares. |
| `EntornoUrbano_2022` | `censo2022_entorno_urbano_radio` | Transporte público cercano, pavimento, alumbrado, teléfono público, recolección de residuos. |

Los nombres de columna siguen a los campos de los shapefiles de INDEC, en
minúscula, para poder rastrear cada valor hasta su fuente.

### Ejecución

Los cinco loaders están integrados a `etl/indec/run_all.py`, que a su vez ya lo
corre `scripts/build_all.sh`. **No hay ningún script suelto que
haya que recordar correr aparte**: `bash scripts/build_all.sh` sobre una base
vacía deja todo cargado.

```
etl/indec/run_all.py
  1. load_countries.py                       ┐
  2. load_provinces.py                       │ jerarquía geográfica
  3. load_departments.py                     ┘
  4. load_censo2022_radios.py                → crea los radios (geo.geo_entity) + p_total
  5. load_censo2022_hogares_radios.py        ┐
  6. load_indicadores_personas_2022.py       │ indicadores: solo cuelgan datos
  7. load_censo2022_uso_transporte_radios.py │ de los radios del paso 4
  8. load_censo2022_estratificacion_radios.py│
  9. load_entorno_urbano_2022.py             ┘
```

Cada loader también corre suelto (`python etl/indec/load_entorno_urbano_2022.py`)
para re-cargar un dataset puntual sin rehacer todo.

**Dependencias:** los pasos 5–9 dependen únicamente del paso 4 (necesitan los
radios censales ya creados), no entre ellos. El orden entre los cinco es
indiferente.

### Vínculo con la geografía

Ninguno de los cinco loaders crea entidades geográficas. Todos se enganchan por
**REDCODE** (`PPDDDFFRR`: 2 dígitos de provincia + 3 de departamento + 2 de
fracción + 2 de radio) contra `geo.geo_entity.code` de las entidades tipo
`RADIO_CENSAL` que creó `load_censo2022_radios.py`. Los atributos geométricos
que traen los shapefiles (`RADIOS_LAT`/`LON`/`SUP`) no se persisten: la geometría
vive una sola vez, en `geo.geo_entity.geom`.

### Motor compartido: `etl/indec/common_radios.py`

Los cinco loaders hacen exactamente lo mismo salvo por tres cosas: el shapefile
de entrada, la tabla destino y el mapeo de campos. Toda la mecánica común
(lectura, filtro, lookup, trazabilidad, commits por lote, idempotencia) vive en
`common_radios.py`; cada loader queda reducido a esas tres cosas. Tres
decisiones de diseño:

1. **Filtro al departamento antes de tocar la base.** Los shapefiles de
   indicadores de INDEC son nacionales (~52.000 radios). Acá sólo se carga
   General Pueyrredón, así que se filtra
   antes por el prefijo del REDCODE (`config.DEPARTAMENTO_CODIGO`): evita
   recorrer ~51.000 filas para tirarlas y evita imprimir un "radio no
   encontrado" por cada una.
2. **Lectura sin geometría** (`ignore_geometry=True`). Estos shapefiles sólo
   aportan atributos; la geometría del radio ya está cargada. Saltear el parseo
   acelera bastante la lectura (el de personas pesa ~73 MB).
3. **Upsert en vez de skip.** Si ya existe la fila `(radio, año)` se actualizan
   sus valores. Sobre una base vacía el resultado es idéntico al de skip; sobre
   una base ya cargada, además permite re-correr el ETL para refrescar datos
   sin borrar nada a mano.

Además, la conversión a entero **redondea** en lugar de truncar (los DBF de INDEC
guardan los conteos como `double`, así que un 32 puede llegar como
`31.999999999999996`).

### Salvaguardas

- Si falta un shapefile → `FileNotFoundError` con el comando para conseguirlo.
- Si el filtro por departamento no deja ninguna fila → error explícito (mejor
  fallar fuerte que cargar una tabla vacía en silencio).
- Si ninguna fila del departamento matchea un radio de la base → error, con la
  pista de que probablemente no corrió `load_censo2022_radios.py`.
- `scripts/verify.py` chequea que las cinco tablas tengan filas, informa la
  cobertura de cada una sobre los 1.084 radios, y falla si alguna tiene filas
  colgando de un `radio_geo_entity_id` que no es un radio censal válido.

### Qué quedó afuera

Dos datasets de INDEC quedaron fuera del alcance:

- `Censo2010_AmpliadaPorRadio` — indicadores del Censo 2010 ampliado por radio.
- `ProyeccionesDepartamento_2010-2025` — proyecciones de población por
  departamento.

Si en algún momento se quieren, alcanza con copiar esas dos carpetas a
`data/raw_indec/`, agregar el modelo en `database/models/demo.py`, un loader que
use `common_radios.cargar_indicadores_por_radio` (para el de radios) y sumarlo a
`STEPS` en `etl/indec/run_all.py`, y a `scripts/recortar_indec.py` y
`scripts/descargar_datos.sh`. El de proyecciones es el único que no encaja en el motor
compartido: se vincula a departamentos, no a radios.

## 10. Estado actual

Resumen del build vigente. Todas las cifras, generadas desde la base:
`docs/METRICAS.md`.

| Métrica | Valor |
|---|---|
| Edificios en `overture.buildings` (tras conflation con GBA) | 474.521 |
| — de los cuales aportados por GBA (`fuente='gba'`) | 50.322 |
| Población censo cargada | 660.569 |
| Población redistribuida | 660.569 (100,00%) |
| Edificios aptos para redistribución (`apto_dasimetrico`) | 444.647 |
| Edificios con población asignada | 427.603 |
| Celdas H3 (`h3.cell`, res 10) en el departamento | 154.041 |
| Celdas con población > 0 (`metodo='edificios'`) | 25.083 (660.325 hab, 99,96%) |
| Celdas con población > 0 (`metodo='areal_censal'`) | 153.859 (659.076 hab, 99,77%) |

Pipeline completo (con GBA activado): entre 590 y 660 segundos en una MacBook
Air con Apple Silicon; el build completo (`make build`), unos 15 minutos.


---
