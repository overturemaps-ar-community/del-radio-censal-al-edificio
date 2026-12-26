"""Configuracion central del proyecto: rutas, alcance geografico y parametros del pipeline Overture/GBA."""

import os
import pathlib

PROJECT_ROOT = pathlib.Path(__file__).parent
DATA_DIR = PROJECT_ROOT / "data"
INDEC_DIR = DATA_DIR / "raw_indec"
# GeoParquet nacional del INDEC (scripts/preparar_indec_nacional.py). Si esta,
# el ETL lo usa en lugar de los shapefiles de raw_indec/.
INDEC_PARQUET_DIR = DATA_DIR / "indec"
OVERTURE_DIR = DATA_DIR / "overture_raw"
STATIC_DIR = DATA_DIR / "static"


def indec_path(filename: str) -> pathlib.Path:
    """Ruta a un archivo dentro de data/raw_indec/."""
    return INDEC_DIR / filename


# Alcance geografico: vive en area.py (bbox, provincia/departamento, proyeccion
# metrica, nombres de archivos y radios de la demo). Este archivo queda solo
# con los parametros del metodo, que no dependen de la zona procesada.

CRS_GEOGRAFICO = "EPSG:4326"


# Overture Maps
# Release vigente (esquema v2.1.0). Overture borra cada release de su bucket
# publico a los ~60 dias (este, hacia mediados de febrero de 2027): guardar
# una copia de los parquet descargados. La v1.0 del proyecto uso 2026-07-22.0,
# que todavia traia categories.primary; desde 2026-09-23.0 la clasificacion
# de los lugares es taxonomy.primary (ver database/seeds/construir_poi_category.py).
OVERTURE_RELEASE = "2026-12-16.0"
OVERTURE_S3_BASE = f"s3://overturemaps-us-west-2/release/{OVERTURE_RELEASE}"

# Los parquet descargados se nombran por area: ver Area.buildings_parquet /
# places_parquet / gba_parquet en area.py.


# GlobalBuildingAtlas (GBA): altura de edificios estimada por satelite. Fuente secundaria y
# opcional (aporta altura, que Overture Buildings no tiene). Licencia CC BY-NC 4.0.
#
# USAR_GBA controla si etl/run_pipeline.py integra el paso de altura (conflation + cruce de
# altura + refinamiento por pisos) en la misma corrida del pipeline principal, o si corre solo
# con los defaults (pisos_estimados=1 para todo edificio). Requiere que
# etl/gba/download_gba.py + etl/gba/load_gba.py ya hayan corrido (build_all.sh lo hace
# automaticamente si USAR_GBA=True).
#
# La variable de entorno USAR_GBA=false lo apaga sin tocar este archivo: es lo
# que usa la entrada use_gba de .github/workflows/process-area.yml. Sin la
# variable, queda activado.
USAR_GBA = os.environ.get("USAR_GBA", "true").strip().lower() not in ("0", "false", "no")

GBA_DIR = DATA_DIR / "gba_raw"

# GlobalBuildingAtlas no publica un release versionado como Overture
# (OVERTURE_RELEASE) -- es un dataset estatico servido desde un bucket S3 sin
# fecha de corte explicita en el propio parquet. Se deja un string fijo,
# editable a mano, para registrar en meta.snapshot: no hay ningun campo del
# que leerlo automaticamente como si pasa con OVERTURE_RELEASE.
GBA_SOURCE_VERSION = "GlobalBuildingAtlas LoD1 (Taylor Geospatial / Source Cooperative), descarga ago-2026"

GBA_HEIGHT_MIN_M = 2.5      # clamp minimo antes de convertir altura a pisos
GBA_METERS_PER_FLOOR = 3.0

# Umbral de conflation Overture x GBA: cobertura minima del area de un edificio GBA por la
# union de Overture para no insertarlo como faltante.
GBA_COBERTURA_THRESHOLD = 0.60


# Filtro de ruido para el analisis dasimetrico (descarta footprints demasiado chicos o
# grandes para representar vivienda) y peso de la redistribucion.
AREA_MIN_M2 = 12.0
AREA_MAX_M2 = 500.0

# Excepcion "galpon alto" al filtro de area (etl/overture/01_area_y_filtro_ruido.sql):
# un edificio con area_m2 > AREA_MAX_M2 se descarta como galpon/silo/ruido, EXCEPTO si
# tiene GALPON_PISOS_MIN pisos estimados (GBA) o mas -- un footprint grande de pocas
# plantas es compatible con un galpon, pero uno de varios pisos es casi siempre un
# edificio real (torre, complejo) y se conserva como apto. Si USAR_GBA=False (o un
# edificio no tiene match de altura), pisos_estimados queda en el default (1) y la
# excepcion no aplica: comportamiento identico al filtro de area puro. Ver
# docs/METODOLOGIA.md (seccion 3) y docs/METRICAS.md.
GALPON_PISOS_MIN = 3

# Tolerancia de matching espacial edificio<->POI en etl/overture/02_join_buildings_places.sql:
# distancia maxima (en metros, medida sobre geography -- isotropica, no depende de la latitud)
# para considerar que un POI de Overture Places "esta encima" de un edificio. Compensa el
# desfasaje de geocodificacion entre el punto del POI y el footprint del edificio.
#
# Calibrado con la distribucion real de distancias POI<->edificio en la base (ago. 2026):
# mediana 4.82 m, p75 7.47 m, p90 8.99 m. 8 m conserva ~90% de los matches originales sin
# arrastrar la cola larga (8-11 m) que mezclaba matches genuinos con "vecino equivocado".
# Medido en geography (no en grados) para que sea exacto en cualquier direccion --
# un buffer en grados seria anisotropico en Mar del Plata (lat ~-38): equivaldria a
# mas metros norte-sur que este-oeste, porque los grados de longitud se achican con
# el coseno de la latitud.
POI_MATCH_TOLERANCE_M = 8.0

# Categorias de Overture Places que marcan un uso de "comercio de planta baja"
# (shopping, supermercado, concesionaria, alquiler turistico) en
# etl/overture/02_join_buildings_places.sql. A diferencia de las categorias
# institucionales duras (gobierno, salud, educacion, hospedaje no residencial,
# religioso, industria), estas categorias suelen marcar solo el local en planta
# baja de un edificio que puede tener vivienda en los pisos superiores -- por eso
# solo descartan el edificio si tiene POI_COMERCIO_PISOS_MIN pisos o menos.
POI_COMERCIO_PISOS_MIN = 2

# Peso usado en etl/overture/03_redistribucion_dasimetrica.sql para repartir la poblacion
# de cada radio entre sus edificios aptos: "area" | "conteo" | "area_x_pisos".
# "area_x_pisos" pondera por area_m2 * pisos_estimados (pisos_estimados vale 1 por default
# si USAR_GBA=False; si USAR_GBA=True, etl/run_pipeline.py cruza la altura real antes de
# calcular este peso, en la misma corrida).
PESO_REDISTRIBUCION = "area_x_pisos"


# Ano censal usado para filtrar demo.censo2022_radio en los joins del pipeline.
# El modelo tiene UNIQUE (radio_geo_entity_id, year, gender): sin filtrar por
# year (ni gender), el dia que se cargue otro censo o el corte por sexo, la
# poblacion se multiplicaria en silencio (cada radio sumaria N filas en vez de
# 1). Inyectado como :censo_year en cada paso SQL que hace ese join, desde
# etl/run_pipeline.py.
CENSO_YEAR = 2022


# Los radios de la demo (overture.v_marcos_zonas_demo) dependen del area: ver
# Area.marcos_zonas_demo en area.py.


# Parametros H3 (docs/METODOLOGIA.md, seccion 5).

# Resolucion base: cada celda de esta resolucion es la unidad atomica del
# modelo (asignacion de edificios/POIs, agregacion de censo). El resto de las
# resoluciones se derivan por jerarquia (H3_RESOLUCIONES_ROLLUP), nunca se
# asignan de forma independiente -- si se hiciera, los totales entre escalas
# se desincronizarian.
#
# Calibracion (docs/METODOLOGIA.md, D2): res 10 tiene area media global de
# 15.047 m2 (lado ~66 m); H3 no es equiarea, y en Mar del Plata el area real
# medida es ~9.475 m2 (lado ~60 m). Res 9 (~7x mas grande) pierde el detalle de
# manzana; res 11 (~7x mas chica) fragmenta edificios sin ganancia real.
# Reversible: pasar a otra resolucion base es un UPDATE de una columna por
# tabla fuente (funcion pura de lat/lon), no un rediseno.
H3_RESOLUCION_BASE = 10

# Resoluciones a las que se hace rollup por jerarquia (h3_cell_to_parent),
# de mas fina a mas gruesa. Sirven para renderizar en QGIS a escalas chicas
# sin re-agregar geometria.
H3_RESOLUCIONES_ROLLUP = [9, 8, 7]

# Que tan lejos se materializa la grilla H3 (docs/METODOLOGIA.md, D4). Un
# parametro, no una decision hardcodeada, para que ampliar el alcance
# geografico mas adelante sea cambiar esta constante y no reescribir el ETL:
#   "departamento"      -- todas las celdas que intersectan la geometria
#                          administrativa cargada (alcance actual, Mar del
#                          Plata: 154.041 celdas en res 10).
#   "radios"            -- celdas de los radios cargados. Lo elige solo
#                          Area.cobertura_h3 cuando el area es un bbox
#                          (process_area.py): no hace falta tocarlo aca.
#   "con_datos"         -- solo celdas con edificios o POIs (escala nacional).
#   "con_datos+corona"  -- lo anterior + h3_grid_disk(k) alrededor (negativos
#                          para ML).
# Los dos ultimos modos quedan declarados pero sin implementar hasta que
# hagan falta.
H3_COBERTURA = "departamento"

# k (numero de anillos) para el modo "con_datos+corona". Sin efecto mientras
# H3_COBERTURA no sea ese modo.
H3_CORONA_K = 2

# Modo "radios": cuanto se ensancha cada radio antes de generar sus celdas,
# para que entren las del borde con el centro afuera (ver
# etl/h3/01_generar_celdas.sql). Tiene que superar el circunradio de una celda
# de H3_RESOLUCION_BASE (~76 m en res 10).
H3_MARGEN_RADIOS_M = 150.0

# ---------------------------------------------------------------------------
# Procesamiento por bbox (process_area.py, seleccion_area.py)
# ---------------------------------------------------------------------------
# Topes provisorios hasta medir en la etapa 6 del roadmap. Los de area efectiva
# y edificios equivalen a lo ya probado con el partido de General Pueyrredon
# (1.460 km2 y 474.521 edificios).
MAX_AREA_PEDIDA_KM2 = 100.0
MAX_AREA_EFECTIVA_KM2 = 1500.0
MAX_EDIFICIOS = 500_000

# Se toman los radios que tocan el bbox ensanchado en este margen. 200 m es
# mas que el diametro de una celda H3 de resolucion 10 (~150 m): asi entran
# todos los radios que tocan alguna celda del borde del bbox.
MARGEN_RADIOS_M = 200.0

# Margen alrededor de los radios elegidos para descargar edificios y lugares:
# los que estan sobre el borde de un radio no quedan afuera.
MARGEN_DESCARGA_M = 100.0

# Envolvente de la Argentina continental, Tierra del Fuego y Malvinas (grados).
ARGENTINA_BBOX = (-73.6, -55.1, -53.6, -21.7)

# Release de datos con el censo nacional en GeoParquet (etapa 3). La v2
# corrige los departamentos (ver etl/indec/fuente.py, SHA256_RELEASE).
INDEC_RELEASE_URL = (
    "https://github.com/overturemaps-ar-community/del-radio-censal-al-edificio/"
    "releases/download/indec-censo2022-v2"
)

