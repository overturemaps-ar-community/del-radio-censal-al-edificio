"""Verifica que la base este completa y consistente.

Uso:
    python scripts/verify.py

Con el area de Mar del Plata, los umbrales de CHECKS son los de su escala
(1 departamento, mas de 500 radios, etc.). Con un area de bbox
(AREA_ARCHIVO, ver area.py), checks_para() los cambia: departamentos y
radios tienen que coincidir exacto con el area, y el resto solo tiene que no
estar vacio. Los controles de invariantes (los "= 0") son los mismos.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import text

import area
import config
from database.connection.database import get_engine
from etl.h3.features_censo import COLUMNA_OVERRIDE

CHECKS = [
    ("Departamento cargado",
     "SELECT count(*) FROM geo.geo_entity WHERE type_id = 3", 1, "="),
    ("Radios censales",
     "SELECT count(*) FROM geo.geo_entity WHERE type_id = 5", 500, ">"),
    ("Datos censales",
     "SELECT count(*) FROM demo.censo2022_radio", 500, ">"),
    ("Poblacion total",
     "SELECT COALESCE(SUM(p_total), 0) FROM demo.censo2022_radio", 100000, ">"),
    # Cada radio con edificios reparte exactamente su poblacion del censo
    # (tolerancia de medio habitante por redondeo). Los radios sin edificios
    # aptos quedan en overture.radios_sin_edificios y el control de totales
    # del pipeline los informa aparte.
    ("Radios con poblacion repartida distinta del censo",
     f"""SELECT count(*) FROM (
            SELECT c.radio_geo_entity_id, c.p_total,
                   COALESCE(SUM(d.poblacion_estimada), 0) AS repartida
            FROM demo.censo2022_radio c
            LEFT JOIN overture.poblacion_dasimetrica d
                   ON d.radio_geo_entity_id = c.radio_geo_entity_id
            WHERE c.year = {config.CENSO_YEAR}
            GROUP BY c.radio_geo_entity_id, c.p_total
        ) x
        WHERE ABS(repartida - p_total) > 0.5
          AND NOT EXISTS (
              SELECT 1 FROM overture.radios_sin_edificios s
              WHERE s.radio_geo_entity_id = x.radio_geo_entity_id)""", 0, "="),
    # Indicadores demograficos del Censo 2022 (aditivos, no los usa el
    # pipeline dasimetrico). Umbral bajo a proposito: lo que se verifica es que
    # el ETL corrio y la tabla no quedo vacia, no la cobertura exacta, que
    # varia entre datasets (ver el bloque de cobertura mas abajo).
    # Cada edificio reparte la poblacion de un solo radio, aunque su punto
    # caiga en una superposicion de dos radios del censo (ver
    # etl/overture/03_redistribucion_dasimetrica.sql).
    ("Edificios asignados a mas de un radio",
     """SELECT count(*) FROM (
            SELECT building_id FROM overture.poblacion_dasimetrica
            GROUP BY building_id HAVING count(*) > 1
        ) x""", 0, "="),
    ("Indicadores de hogares",
     "SELECT count(*) FROM demo.censo2022_hogar_indicadores_radio", 100, ">"),
    ("Indicadores de personas",
     "SELECT count(*) FROM demo.censo2022_indicadores_personas_radio", 100, ">"),
    ("Uso de transporte",
     "SELECT count(*) FROM demo.censo2022_transporte_radio", 100, ">"),
    ("Estratificacion socioeconomica",
     "SELECT count(*) FROM demo.censo2022_estratificacion_radio", 100, ">"),
    ("Entorno urbano",
     "SELECT count(*) FROM demo.censo2022_entorno_urbano_radio", 100, ">"),
    ("Overture buildings",
     "SELECT count(*) FROM overture.buildings", 10000, ">"),
    ("Overture places",
     "SELECT count(*) FROM overture.places", 1000, ">"),
    ("Edificios con area calculada",
     "SELECT count(*) FROM overture.buildings WHERE area_m2 IS NOT NULL", 10000, ">"),
    ("Edificios aptos dasimetrico",
     "SELECT count(*) FROM overture.buildings WHERE apto_dasimetrico", 1000, ">"),
    ("Edificios con poblacion asignada",
     "SELECT count(*) FROM overture.poblacion_dasimetrica", 1000, ">"),
    ("Edificios con poblacion_estimada persistida en buildings",
     "SELECT count(*) FROM overture.buildings WHERE poblacion_estimada IS NOT NULL", 1000, ">"),
    ("h3.cell (grilla H3 base)",
     "SELECT count(*) FROM h3.cell", 100000, ">"),
    ("h3.cell_geo_entity (celda <-> radio/departamento)",
     "SELECT count(*) FROM h3.cell_geo_entity", 100000, ">"),
    ("Snapshot vigente 'overture'",
     "SELECT count(*) FROM meta.snapshot WHERE dataset = 'overture' AND es_actual = true", 0, ">"),
    ("Snapshot vigente 'censo2022'",
     "SELECT count(*) FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual = true", 0, ">"),
    # OJO: filtrado al snapshot vigente. feat.h3_population es snapshot-scoped
    # por diseno (D7, docs/METODOLOGIA.md) -- cada build registra un snapshot
    # NUEVO y solo hace DELETE scoped a (metodo, snapshot_id) antes de
    # insertar, nunca DROP. Al final del pipeline,
    # etl/h3/12_purgar_snapshots_no_vigentes.sql borra las filas de snapshots
    # que ya no son vigentes (ver el check "Snapshots no vigentes purgados");
    # igual se filtra al vigente para no depender de que esa purga corrio.
    # Cada metodo depende de un dataset de snapshot DISTINTO (ver el
    # comentario de cabecera de 06_grilla_hexagonal_poblacion.sql y
    # 09_grilla_hexagonal_poblacion_censal.sql, y database/models/feat.py):
    # 'edificios' usa el snapshot vigente de 'overture' (necesita
    # overture.buildings), 'areal_censal' usa el de 'censo2022' (solo usa
    # geometria de radios + p_total, no toca overture.buildings). Filtrar
    # ambos por dataset='overture' hace desaparecer 'areal_censal' por
    # completo (su snapshot_id nunca coincide con el de 'overture').
    ("feat.h3_population -- metodo edificios (snapshot vigente)",
     """SELECT count(*) FROM feat.h3_population
        WHERE metodo = 'edificios'
          AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)""", 1000, ">"),
    ("feat.h3_population -- metodo areal_censal (snapshot vigente)",
     """SELECT count(*) FROM feat.h3_population
        WHERE metodo = 'areal_censal'
          AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual)""", 1000, ">"),
    ("Vistas de compatibilidad -- dominio completo (poblacion)",
     "SELECT count(*) FROM overture.v_grilla_hexagonal_poblacion", 100, ">"),
    ("Vistas de compatibilidad -- dominio completo (censal)",
     "SELECT count(*) FROM overture.v_grilla_hexagonal_poblacion_censal", 100, ">"),
    ("Marcos de zonas demo",
     "SELECT count(*) FROM overture.v_marcos_zonas_demo", 1, ">"),
    # Demografia completa por celda. Mismo criterio de snapshot vigente que
    # feat.h3_population arriba -- h3.cell_radio_share es snapshot-scoped por
    # 'overture' (PK incluye snapshot_id; las filas de snapshots viejos las
    # borra 12_purgar_snapshots_no_vigentes.sql). feat.h3_census
    # NO es snapshot-scoped en su PK (PK es (h3_index, censo) -- ver
    # database/models/feat.py), asi que no necesita ese filtro: cada build
    # hace DELETE+INSERT completo del censo vigente, sin acumular filas
    # viejas.
    ("h3.cell_radio_share (snapshot vigente 'overture')",
     """SELECT count(*) FROM h3.cell_radio_share
        WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)""", 1000, ">"),
    ("feat.h3_census -- filas (98 variables por celda)",
     f"SELECT count(*) FROM feat.h3_census WHERE censo = {config.CENSO_YEAR}", 1000, ">"),
    ("feat.h3_census -- sin duplicados de h3_index",
     f"SELECT count(*) - count(DISTINCT h3_index) FROM feat.h3_census WHERE censo = {config.CENSO_YEAR}", 0, "="),
    # Mismo criterio de snapshot vigente que h3.cell_radio_share --
    # feat.h3_pois depende del snapshot de 'overture' (no de 'censo2022'), y
    # tiene snapshot_id en su PK (nunca DROP; los snapshots viejos los
    # borra 12_purgar_snapshots_no_vigentes.sql).
    ("feat.h3_pois -- filas (snapshot vigente 'overture')",
     """SELECT count(*) FROM feat.h3_pois
        WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)""", 1000, ">"),
    # SUM(n) tiene que ser EXACTO a la cantidad de POIs con h3_index y
    # categoria asignados (ver el comentario de cabecera de
    # etl/h3/07_h3_pois.sql). Se implementa como una resta que debe dar 0 en
    # vez de dos checks separados, para no depender de que ambos valores
    # absolutos se lean en el mismo instante.
    ("feat.h3_pois -- SUM(n) coincide con POIs elegibles de overture.places",
     """SELECT (
            SELECT COALESCE(SUM(n), 0) FROM feat.h3_pois
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ) - (
            SELECT count(*) FROM overture.places
            WHERE h3_index IS NOT NULL AND category_primary IS NOT NULL
        )""", 0, "="),
    ("dim.census_variable -- catalogo completo",
     "SELECT count(*) FROM dim.census_variable", 100, ">"),
    ("dim.census_variable -- variables aditivas activas en feat.h3_census",
     "SELECT count(*) FROM dim.census_variable WHERE incluida_h3_census", 50, ">"),
    # Catalogo de categorias de overture.places. El umbral (600) es menor a
    # las 713 categorias reales medidas en Mar del Plata -- deja margen para
    # que un release nuevo de Overture traiga menos categorias sin que el
    # check falle en falso, pero sigue siendo un piso que detecta un seed
    # vacio o mal cargado.
    ("dim.poi_category -- catalogo completo",
     "SELECT count(*) FROM dim.poi_category", 600, ">"),
    ("dim.poi_category -- sin PKs duplicadas",
     "SELECT count(*) - count(DISTINCT category_primary) FROM dim.poi_category", 0, "="),
    # Mismo criterio de snapshot vigente 'overture' que
    # h3.cell_radio_share/feat.h3_pois -- feat.h3_buildings depende
    # exclusivamente de overture.buildings.
    ("feat.h3_buildings -- filas (snapshot vigente 'overture')",
     """SELECT count(*) FROM feat.h3_buildings
        WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)""", 1000, ">"),
    # SUM(n_edificios) tiene que ser EXACTO a la cantidad de edificios con
    # h3_index asignado -- mismo criterio de conservacion que feat.h3_pois
    # (SUM(n) vs. POIs elegibles). Implementado como resta que debe dar 0,
    # no dos checks separados, para no depender de leer ambos valores en
    # instantes distintos.
    ("feat.h3_buildings -- SUM(n_edificios) coincide con edificios con h3_index",
     """SELECT (
            SELECT COALESCE(SUM(n_edificios), 0) FROM feat.h3_buildings
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ) - (
            SELECT count(*) FROM overture.buildings WHERE h3_index IS NOT NULL
        )""", 0, "="),
    # SUM(n_aptos) tiene que coincidir con la cantidad total de edificios
    # apto_dasimetrico=true CON h3_index asignado -- mismo filtro que arriba,
    # mas la condicion de apto. No compara contra el total global de aptos
    # (444.647): ese total incluye los ~19.484 edificios sin h3_index, que
    # esta tabla excluye por diseno.
    ("feat.h3_buildings -- SUM(n_aptos) coincide con aptos con h3_index",
     """SELECT (
            SELECT COALESCE(SUM(n_aptos), 0) FROM feat.h3_buildings
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ) - (
            SELECT count(*) FROM overture.buildings WHERE h3_index IS NOT NULL AND apto_dasimetrico
        )""", 0, "="),
    # Invariante logico basico: nunca puede haber mas aptos que edificios
    # totales en la misma celda.
    ("feat.h3_buildings -- ninguna celda con n_aptos > n_edificios",
     "SELECT count(*) FROM feat.h3_buildings WHERE n_aptos > n_edificios", 0, "="),
    # pct_* fuera de [0, 100] seria un bug de calculo (division mal armada).
    ("feat.h3_buildings -- pct_con_altura_gba/pct_fuente_gba dentro de [0,100]",
     """SELECT count(*) FROM feat.h3_buildings
        WHERE pct_con_altura_gba NOT BETWEEN 0 AND 100
           OR pct_fuente_gba NOT BETWEEN 0 AND 100""", 0, "="),
    # mart.h3_features es una vista MATERIALIZADA (no una tabla ni una vista
    # comun) -- se consulta igual (SELECT), pero el chequeo de "sin
    # duplicados" es mas relevante aca que en el resto: la tabla depende de
    # un REFRESH manual (ver el comentario de cabecera de
    # h3/10_mart_h3_features.sql), asi que un duplicado indicaria que el
    # REFRESH CONCURRENTLY fallo silenciosamente o que el indice unico se
    # corrompio.
    ("mart.h3_features -- filas (dominio: celdas con al menos una fuente de datos)",
     "SELECT count(*) FROM mart.h3_features", 1000, ">"),
    ("mart.h3_features -- sin duplicados de h3_index",
     "SELECT count(*) - count(DISTINCT h3_index) FROM mart.h3_features", 0, "="),
    # Coherencia entre mart.h3_features y su fuente de poblacion: donde hay
    # poblacion_edificios, tiene que coincidir exacto con feat.h3_population
    # (metodo='edificios', snapshot vigente) -- no es una transformacion, es
    # un passthrough directo, asi que la tolerancia es solo error de punto
    # flotante, no una diferencia real.
    ("mart.h3_features -- poblacion_edificios coincide con feat.h3_population",
     """SELECT count(*) FROM mart.h3_features m
        JOIN feat.h3_population p
          ON p.h3_index = m.h3_index
         AND p.metodo = 'edificios'
         AND p.snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        WHERE ABS(m.poblacion_edificios - p.poblacion) > 0.01""", 0, "="),
    # poi_count nunca puede ser NULL dentro del dominio de mart.h3_features
    # -- el dominio de Places cubre todo el departamento, asi que "sin POI"
    # es 0 medido, no falta de dato (D4 de docs/METODOLOGIA.md).
    # shannon_diversidad_grupos SI puede ser NULL (no definida para
    # poi_count=0) -- por eso este check es solo sobre poi_count, no sobre
    # toda la fila.
    ("mart.h3_features -- poi_count nunca NULL",
     "SELECT count(*) FROM mart.h3_features WHERE poi_count IS NULL", 0, "="),
    # Infraestructura generica de vecindad. Magnitud esperada medida contra
    # la base real: k=0 -> 154.041 (una por celda), k=1 -> ~920.254 de
    # 924.246 posibles (99,57%), k=2 -> ~1.833.918 de 1.848.492 posibles
    # (99,21%) -- el umbral (>2.000.000 en total) deja margen sin dejar de
    # detectar una tabla vacia o mal cargada.
    ("h3.cell_neighbor -- filas totales (k=0,1,2)",
     "SELECT count(*) FROM h3.cell_neighbor", 2000000, ">"),
    ("h3.cell_neighbor -- sin duplicados de (h3_index, k, neighbor_h3_index)",
     """SELECT count(*) - count(DISTINCT (h3_index, k, neighbor_h3_index))
        FROM h3.cell_neighbor""", 0, "="),
    # Integridad referencial explicita (ademas de las FK declaradas en el
    # modelo): ningun h3_index/neighbor_h3_index puede existir en
    # h3.cell_neighbor sin existir tambien en h3.cell -- criterio de
    # "integridad sobre asignacion total" (docs/METODOLOGIA.md), y el
    # mecanismo central por el que esta tabla respeta el dominio de h3.cell
    # sin inventar celdas nuevas.
    ("h3.cell_neighbor -- h3_index (origen) siempre existe en h3.cell",
     """SELECT count(*) FROM h3.cell_neighbor n
        LEFT JOIN h3.cell c ON c.h3_index = n.h3_index
        WHERE c.h3_index IS NULL""", 0, "="),
    ("h3.cell_neighbor -- neighbor_h3_index siempre existe en h3.cell",
     """SELECT count(*) FROM h3.cell_neighbor n
        LEFT JOIN h3.cell c ON c.h3_index = n.neighbor_h3_index
        WHERE c.h3_index IS NULL""", 0, "="),
    ("h3.cell_neighbor -- k solo en {0, 1, 2}",
     "SELECT count(*) FROM h3.cell_neighbor WHERE k NOT IN (0, 1, 2)", 0, "="),
    # k=0 tiene que corresponder EXACTO a la propia celda, en ambos
    # sentidos: toda fila k=0 es h3_index=neighbor_h3_index, y ninguna fila
    # k=1/k=2 lo es (una celda no puede ser su propio vecino a distancia > 0).
    ("h3.cell_neighbor -- k=0 coincide exacto con la propia celda (y solo k=0)",
     """SELECT count(*) FROM h3.cell_neighbor
        WHERE (k = 0) IS DISTINCT FROM (h3_index = neighbor_h3_index)""", 0, "="),
    # Toda celda de h3.cell tiene que tener su fila de auto-relacion k=0 --
    # el JOIN de dominio en 11_cell_neighbor.sql nunca puede excluir a la
    # propia celda (siempre esta en su propio dominio).
    ("h3.cell_neighbor -- toda celda de h3.cell tiene su fila k=0",
     """SELECT count(*) FROM h3.cell c
        LEFT JOIN h3.cell_neighbor n
          ON n.h3_index = c.h3_index AND n.k = 0 AND n.neighbor_h3_index = c.h3_index
        WHERE n.h3_index IS NULL""", 0, "="),
    # Coherencia con la topologia H3: ninguna celda puede tener MAS vecinos
    # que el maximo teorico de cada anillo (6 en k=1, 12 en k=2) -- de mas
    # indicaria un bug real (duplicados que la PK no debería permitir, o un
    # error en la funcion de vecindad). De MENOS es esperable en el borde
    # del departamento (dominio incompleto, documentado), no se chequea como
    # falla aca.
    ("h3.cell_neighbor -- ninguna celda con mas de 6 vecinos en k=1",
     """SELECT count(*) FROM (
            SELECT h3_index FROM h3.cell_neighbor WHERE k = 1
            GROUP BY h3_index HAVING count(*) > 6
        ) x""", 0, "="),
    ("h3.cell_neighbor -- ninguna celda con mas de 12 vecinos en k=2",
     """SELECT count(*) FROM (
            SELECT h3_index FROM h3.cell_neighbor WHERE k = 2
            GROUP BY h3_index HAVING count(*) > 12
        ) x""", 0, "="),
    # Purga de snapshots no vigentes (etl/h3/12_purgar_snapshots_no_vigentes.sql):
    # las tablas de features snapshot-scoped tienen que tener SOLO filas del
    # snapshot vigente de su fuente. Antes de esa purga cada build sumaba
    # filas nuevas sin borrar las del snapshot anterior.
    ("Snapshots no vigentes purgados (feat.*, h3.cell_radio_share)",
     """SELECT
          (SELECT count(*) FROM feat.h3_population
            WHERE (metodo = 'edificios' AND snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual))
               OR (metodo = 'areal_censal' AND snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual)))
        + (SELECT count(*) FROM h3.cell_radio_share
            WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual))
        + (SELECT count(*) FROM feat.h3_pois
            WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual))
        + (SELECT count(*) FROM feat.h3_buildings
            WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual))""", 0, "="),
    # Chequeo "blando" de plausibilidad: la gran mayoria de las celdas (no de
    # borde) tiene el anillo k=1 COMPLETO (6 vecinos). Medido contra la base
    # real: 152.085/154.041 = 98,73%. Umbral en 95% (146.339) para dejar
    # margen sin dejar de detectar una regresion real (ej. un bug que
    # trunque el dominio de golpe).
    ("h3.cell_neighbor -- celdas con anillo k=1 completo (6 vecinos)",
     """SELECT count(*) FROM (
            SELECT h3_index FROM h3.cell_neighbor WHERE k = 1
            GROUP BY h3_index HAVING count(*) = 6
        ) x""", 146339, ">"),
]

VISTAS = [
    "overture.v_coropleta_radios",
    "overture.v_dasimetrico",
    "overture.v_control_totales",
    "overture.v_grilla_hexagonal_poblacion",
    "overture.v_grilla_hexagonal_poblacion_censal",
    "overture.v_grilla_hexagonal_comparacion",
    "overture.v_marcos_zonas_demo",
    # 08_capas_altura.sql corre siempre (con o sin GBA), asi que estas dos
    # tambien son parte del contrato estable con QGIS.
    "overture.v_altura_todos_los_edificios",
    "overture.v_altura_filtrado_places",
    # Rollups de feat.h3_population a resolucion mas gruesa. No son de
    # consumo directo de QGIS todavia, pero son parte del contrato estable
    # del esquema feat.
    "feat.v_h3_population_r9",
    "feat.v_h3_population_r8",
    # Porcentajes y agregados derivados sobre feat.h3_census. Tampoco es de
    # consumo directo de QGIS todavia, pero es parte del contrato estable.
    "feat.v_h3_census_derivado",
    # Pivot ancho de POIs por celda x grupo de negocio. Candidata a capa
    # nueva en QGIS (densidad de POIs por celda), pendiente de confirmar
    # antes de agregarla al .qgz.
    "mart.v_h3_poi_features",
]

# Conservacion de masa: umbral porcentual, no un rango fijo de habitantes --
# un rango fijo (ej. BETWEEN 660.000 AND 660.569) solo tiene sentido para un
# metodo en particular, y con dos metodologias que pierden distinta cantidad
# de poblacion en el borde de h3.cell ('edificios' da 99,96%, 'areal_censal'
# da 99,77%, ambas por el mismo efecto de borde de h3_polygon_to_cells) un
# umbral porcentual comun a ambas es mas robusto que mantener dos rangos
# distintos. 99.5% deja margen sobre el peor caso medido (99,77%) sin dejar
# de detectar una regresion real (por ejemplo, si H3_COBERTURA cambiara y de
# golpe la perdida subiera al 5%, esto fallaria).
UMBRAL_CONSERVACION_MASA_PCT = 99.5

# Checks que un area de bbox puede tener vacios con datos correctos: el INDEC
# no publica transporte, estratificacion ni entorno para todos los radios, una
# zona puede no tener lugares de Overture, y los marcos de la demo son de Mar
# del Plata.
PUEDEN_FALTAR_EN_BBOX = {
    "Uso de transporte",
    "Estratificacion socioeconomica",
    "Entorno urbano",
    "Overture places",
    "feat.h3_pois -- filas (snapshot vigente 'overture')",
    "Marcos de zonas demo",
}


def linea_conservacion(metodo: str, poblacion_grilla, poblacion_censo, no_asignada=0):
    """(estado, texto, ok) de la conservacion de masa de un metodo.

    El metodo por edificios se mide contra la poblacion de los radios que
    tienen edificios aptos: la de los radios sin edificios no se puede
    repartir por edificios. Los valores llegan de Postgres como Decimal o
    float: se pasan todos a float antes de operar.
    """
    grilla, censo, sin_edificios = float(poblacion_grilla), float(poblacion_censo), float(no_asignada or 0)
    base = censo - sin_edificios if metodo == "edificios" else censo
    pct = 100.0 * grilla / base if base else 0.0
    ok = pct >= UMBRAL_CONSERVACION_MASA_PCT
    referencia = (f"{base:,.0f} censados en radios con edificios"
                  if metodo == "edificios" and sin_edificios else f"{censo:,.0f} censados")
    return ("OK " if ok else "FALLA"), f"{metodo:<14} {grilla:>12,.0f} hab ({pct:.2f}% de {referencia})", ok


def checks_para(a) -> list:
    """CHECKS con los umbrales del area `a` (ver el docstring del modulo)."""
    if not a.radios:
        return CHECKS
    exactos = {
        "Departamento cargado": len(a.departamentos),
        "Radios censales": len(a.radios),
        "Datos censales": len(a.radios),
    }
    salida = []
    for nombre, sql, esperado, op in CHECKS:
        if nombre in exactos:
            esperado, op = exactos[nombre], "="
        elif op == ">":
            esperado = -1 if nombre in PUEDEN_FALTAR_EN_BBOX else 0
        salida.append((nombre, sql, esperado, op))
    return salida


# Validacion formal de feat.h3_census (docs/METODOLOGIA.md, seccion 7).
# Tolerancias:
#   - TOL_FLOAT: error de punto flotante para igualdades exactas por celda.
#   - CONSERVACION_MIN: SUM(<var>_est) sobre las celdas / SUM(<var>) sobre los
#     radios que entran al modelo. Nunca puede pasar de 1 (no se crea
#     poblacion); queda por debajo de 1 solo por los edificios cuyo punto cae
#     fuera de h3.cell en el borde del partido. Medido: poblacion 99,96%, la
#     peor variable (t_bus) 99,27% -- 98% deja margen sin dejar pasar una
#     columna mal mapeada (que daria un ratio muy distinto).
TOL_FLOAT = 1e-6
CONSERVACION_MIN = 0.98
CONSERVACION_MAX = 1.000001


def validar_h3_census(conn):
    """Cinco criterios sobre feat.h3_census. Devuelve la cantidad de fallos."""
    fallos = 0
    anio = config.CENSO_YEAR

    def informar(ok, texto):
        nonlocal fallos
        if not ok:
            fallos += 1
        print(f"  [{'OK ' if ok else 'FALLA'}] {texto}")

    print("\n  Validacion formal de feat.h3_census:")

    # 1. No regresion: p_total_est es identico a la poblacion del metodo
    #    edificios, celda por celda, y sobre el mismo dominio de celdas.
    r = conn.execute(text(f"""
        WITH pop AS (
            SELECT h3_index, poblacion FROM feat.h3_population
            WHERE metodo = 'edificios'
              AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ), c AS (SELECT h3_index, p_total_est FROM feat.h3_census WHERE censo = {anio})
        SELECT
            (SELECT COALESCE(max(abs(c.p_total_est - pop.poblacion)), 0) FROM c JOIN pop USING (h3_index)) AS max_dif,
            (SELECT count(*) FROM c FULL JOIN pop USING (h3_index)
              WHERE c.h3_index IS NULL OR pop.h3_index IS NULL) AS dominio_distinto
    """)).one()
    informar(r.max_dif < TOL_FLOAT and r.dominio_distinto == 0,
             f"1. no regresion p_total_est = feat.h3_population (edificios): "
             f"dif. maxima {r.max_dif:.2e}, celdas fuera de dominio {r.dominio_distinto}")

    # 2. Conservacion por variable: cada una de las variables activas suma,
    #    sobre todas las celdas, entre CONSERVACION_MIN y CONSERVACION_MAX de
    #    su total en los radios que entran al modelo (p_total > 0).
    variables = conn.execute(text(
        "SELECT tabla_origen, codigo FROM dim.census_variable "
        "WHERE incluida_h3_census ORDER BY tabla_origen, codigo"
    )).all()
    columnas = {(t, c): COLUMNA_OVERRIDE.get((t, c), f"{c}_est") for t, c in variables}
    sumas_celdas = conn.execute(text(
        "SELECT " + ", ".join(f"SUM({col})" for col in columnas.values())
        + f" FROM feat.h3_census WHERE censo = {anio}"
    )).one()
    sumas_celdas = dict(zip(columnas.values(), sumas_celdas))
    ratios = {}
    for tabla in sorted({t for t, _ in variables}):
        codigos = [c for t, c in variables if t == tabla]
        if tabla == "censo2022_radio":
            origen = (f"FROM demo.censo2022_radio x "
                      f"WHERE x.year = {anio} AND x.p_total > 0")
        else:
            origen = (f"FROM demo.{tabla} x "
                      f"JOIN demo.censo2022_radio r ON r.radio_geo_entity_id = x.radio_geo_entity_id "
                      f"AND r.year = {anio} WHERE x.year = {anio} AND r.p_total > 0")
        fila = conn.execute(text(
            "SELECT " + ", ".join(f"SUM(x.{c})" for c in codigos) + " " + origen
        )).one()
        for codigo, total_fuente in zip(codigos, fila):
            col = columnas[(tabla, codigo)]
            if total_fuente:
                ratios[col] = float(sumas_celdas[col] or 0) / float(total_fuente)
    fuera = {c: v for c, v in ratios.items() if not CONSERVACION_MIN <= v <= CONSERVACION_MAX}
    peor = min(ratios, key=ratios.get) if ratios else None
    informar(not fuera and len(ratios) > 0,
             f"2. conservacion por variable: {len(ratios)} variables con total > 0, "
             f"ratio min {ratios[peor]:.4%} ({peor}), max {max(ratios.values()):.4%}"
             if ratios else "2. conservacion por variable: sin variables")
    for col, v in sorted(fuera.items()):
        print(f"        fuera de [{CONSERVACION_MIN:.0%}, 100%]: {col} = {v:.4%}")

    # 3. Coherencia interna por celda: mujeres + varones = total, y la suma
    #    de los tramos de edad = total (identidades exactas en la fuente).
    r = conn.execute(text(f"""
        SELECT
            COALESCE(max(abs(m_total_est + v_total_est - p_total_est)), 0) AS sexo,
            COALESCE(max(abs(p_0a3_est + p_4a5_est + p_6a12_est + p_13a17_est
                             + p_18a29_est + p_30a54_est + p_55a69_est + p_70a_est
                             - p_total_est)), 0) AS edades
        FROM feat.h3_census WHERE censo = {anio}
    """)).one()
    informar(r.sexo < TOL_FLOAT and r.edades < TOL_FLOAT,
             f"3. coherencia por celda: |M+V-total| max {r.sexo:.2e}, "
             f"|suma edades-total| max {r.edades:.2e}")

    # 4. Rangos: ninguna estimacion negativa, coberturas en [0, 1].
    cols_est = list(columnas.values())
    r = conn.execute(text(f"""
        SELECT
            count(*) FILTER (WHERE LEAST({', '.join(cols_est)}) < 0) AS negativas,
            count(*) FILTER (WHERE
                cobertura_personas NOT BETWEEN 0 AND 1 + {TOL_FLOAT}
                OR cobertura_hogares NOT BETWEEN 0 AND 1 + {TOL_FLOAT}
                OR cobertura_estratificacion NOT BETWEEN 0 AND 1 + {TOL_FLOAT}
                OR cobertura_entorno NOT BETWEEN 0 AND 1 + {TOL_FLOAT}
                OR cobertura_transporte NOT BETWEEN 0 AND 1 + {TOL_FLOAT}) AS cobertura_fuera
        FROM feat.h3_census WHERE censo = {anio}
    """)).one()
    informar(r.negativas == 0 and r.cobertura_fuera == 0,
             f"4. rangos: celdas con alguna estimacion negativa {r.negativas}, "
             f"con cobertura fuera de [0,1] {r.cobertura_fuera}")

    # 5. Plausibilidad: personas por hogar entre 1 y 6 en toda celda con
    #    hogares (en la fuente, el tamanio medio del hogar va de 1,50 a 4,30).
    r = conn.execute(text(f"""
        SELECT count(*) AS raras,
               min(p_total_est / h_total_est) AS minimo,
               max(p_total_est / h_total_est) AS maximo
        FROM feat.h3_census
        WHERE censo = {anio} AND h_total_est > 0
    """)).one()
    raras = conn.execute(text(f"""
        SELECT count(*) FROM feat.h3_census
        WHERE censo = {anio} AND h_total_est > 0
          AND p_total_est / h_total_est NOT BETWEEN 1 AND 6
    """)).scalar()
    informar(raras == 0,
             f"5. plausibilidad: personas por hogar entre {r.minimo:.2f} y {r.maximo:.2f} "
             f"({raras} celdas fuera de [1, 6])")

    return fallos


def main():
    engine = get_engine()
    fallos = 0

    print("=" * 60)
    print("Verificacion de la base")
    print("=" * 60)

    with engine.connect() as conn:
        for nombre, sql, esperado, op in checks_para(area.actual()):
            try:
                valor = conn.execute(text(sql)).scalar() or 0
                ok = valor > esperado if op == ">" else valor == esperado
                estado = "OK " if ok else "FALLA"
                if not ok:
                    fallos += 1
                print(f"  [{estado}] {nombre:<34} {valor:>12,}")
            except Exception as e:
                fallos += 1
                print(f"  [FALLA] {nombre:<34} {type(e).__name__}")

        # Categorias de overture.places sin clasificar en dim.poi_category.
        # Aviso, no falla: un release nuevo de Overture puede traer
        # taxonomias nuevas. Esos lugares se cuentan en poi_count_otros y no
        # excluyen edificios; para clasificarlos, agregarlos a DECISIONES o a
        # database/seeds/data/poi_category.json.
        print("\n  Categorias de lugares sin clasificar (dim.poi_category):")
        try:
            sin_clasificar = conn.execute(text("""
                SELECT p.category_primary, count(*) AS n
                FROM overture.places p
                LEFT JOIN dim.poi_category c ON c.category_primary = p.category_primary
                WHERE p.category_primary IS NOT NULL AND c.category_primary IS NULL
                GROUP BY 1 ORDER BY 2 DESC, 1
            """)).all()
            if not sin_clasificar:
                print("  [OK ] todas las categorias estan clasificadas")
            else:
                total = sum(f.n for f in sin_clasificar)
                print(f"  [AVISO] {len(sin_clasificar)} categorias ({total:,} lugares) sin clasificar; cuentan como 'otros':")
                for f in sin_clasificar[:30]:
                    print(f"          {f.category_primary:<45} {f.n:>6,}")
                if len(sin_clasificar) > 30:
                    print(f"          ... y {len(sin_clasificar) - 30} mas")
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] {type(e).__name__}: {e}")

        print("\n  Vistas para QGIS:")
        for vista in VISTAS:
            try:
                conn.execute(text(f"SELECT 1 FROM {vista} LIMIT 1"))
                print(f"  [OK ] {vista}")
            except Exception:
                fallos += 1
                print(f"  [FALLA] {vista} no existe o no se puede leer")

        # Cobertura de los indicadores demograficos sobre los radios del
        # departamento. Informativo salvo que alguna tabla tenga filas
        # colgando de radios que no existen (eso si es un error real).
        print("\n  Cobertura de indicadores demograficos (sobre radios censales):")
        try:
            radios = conn.execute(text(
                "SELECT count(*) FROM geo.geo_entity WHERE type_id = 5"
            )).scalar() or 0
            tablas_demo = [
                ("hogares", "demo.censo2022_hogar_indicadores_radio"),
                ("personas", "demo.censo2022_indicadores_personas_radio"),
                ("transporte", "demo.censo2022_transporte_radio"),
                ("estratificacion", "demo.censo2022_estratificacion_radio"),
                ("entorno urbano", "demo.censo2022_entorno_urbano_radio"),
            ]
            for etiqueta, tabla in tablas_demo:
                filas = conn.execute(text(f"SELECT count(*) FROM {tabla}")).scalar() or 0
                huerfanas = conn.execute(text(f"""
                    SELECT count(*) FROM {tabla} t
                    LEFT JOIN geo.geo_entity g ON g.id = t.radio_geo_entity_id
                    WHERE g.id IS NULL OR g.type_id <> 5
                """)).scalar() or 0
                pct = (100.0 * filas / radios) if radios else 0.0
                if huerfanas:
                    fallos += 1
                    print(f"  [FALLA] {etiqueta:<16} {filas:>6,} filas, "
                          f"{huerfanas:,} sin radio censal valido")
                else:
                    print(f"  [OK ] {etiqueta:<16} {filas:>6,} filas "
                          f"({pct:.1f}% de los {radios:,} radios)")
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] {type(e).__name__}: {e}")

        # Conservacion de masa: SUM(poblacion) de cada metodo en
        # feat.h3_population, sobre la poblacion total del censo, contra
        # UMBRAL_CONSERVACION_MASA_PCT (definido arriba). Cada metodo pierde
        # poblacion por un motivo distinto en el borde de h3.cell (ver el
        # comentario de esa constante) asi que se reporta por separado, no
        # como un total combinado -- sumar ambos metodos no tendria sentido
        # (representan la misma poblacion contada dos veces con dos
        # metodologias distintas, no dos poblaciones que se suman).
        print(f"\n  Conservacion de masa (umbral {UMBRAL_CONSERVACION_MASA_PCT}%):")
        try:
            poblacion_censo = conn.execute(text(
                "SELECT COALESCE(SUM(p_total), 0) FROM demo.censo2022_radio"
            )).scalar() or 0
            if poblacion_censo == 0:
                fallos += 1
                print("  [FALLA] poblacion censo = 0, no se puede calcular conservacion de masa")
            else:
                # Mismo filtro de snapshot vigente que los checks de arriba,
                # pero por dataset segun el metodo -- 'edificios' depende del
                # snapshot de 'overture', 'areal_censal' del de 'censo2022'
                # (ver el comentario junto a los checks de CHECKS para el
                # detalle completo). Un solo dataset para ambos metodos hace
                # desaparecer uno de los dos silenciosamente.
                filas_metodo = conn.execute(text("""
                    SELECT metodo, SUM(poblacion) AS poblacion_total
                    FROM feat.h3_population
                    WHERE (metodo = 'edificios'     AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture'  AND es_actual))
                       OR (metodo = 'areal_censal'  AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual))
                    GROUP BY metodo
                    ORDER BY metodo
                """)).all()
                metodos_esperados = {"edificios", "areal_censal"}
                metodos_encontrados = {f.metodo for f in filas_metodo}
                # Un radio con poblacion y sin edificios aptos (zona rural sin
                # mapear) no puede repartirse por edificios: el pipeline la
                # informa como "poblacion no asignada". El metodo por edificios
                # se mide contra el resto, y esa poblacion va como aviso.
                no_asignada = conn.execute(text(
                    "SELECT COALESCE(SUM(poblacion_no_asignada), 0) FROM overture.radios_sin_edificios"
                )).scalar() or 0
                if no_asignada:
                    print(f"  [AVISO] {int(no_asignada):,} hab en radios sin edificios aptos: "
                          f"no se reparten por edificios (overture.radios_sin_edificios)")
                for f in filas_metodo:
                    estado, linea, ok = linea_conservacion(
                        f.metodo, f.poblacion_total, poblacion_censo, no_asignada)
                    if not ok:
                        fallos += 1
                    print(f"  [{estado}] {linea}")
                faltantes_metodo = metodos_esperados - metodos_encontrados
                if faltantes_metodo:
                    fallos += 1
                    print(f"  [FALLA] metodos esperados sin fila en feat.h3_population: {faltantes_metodo}")
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] {type(e).__name__}: {e}")

        try:
            fallos += validar_h3_census(conn)
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] validacion de feat.h3_census: {type(e).__name__}: {e}")

        # Casos de demo: fuente unica de verdad es area.actual().marcos_zonas_demo.
        print("\n  Casos de la demo (Area.marcos_zonas_demo en area.py):")
        try:
            filas = conn.execute(text("""
                SELECT demo_label, radio_code, poblacion, superficie_km2
                FROM overture.v_marcos_zonas_demo
                ORDER BY demo_label
            """)).all()
            etiquetas_config = {etiqueta for etiqueta, _ in area.actual().marcos_zonas_demo}
            etiquetas_db = {f.demo_label for f in filas}
            for f in filas:
                print(f"  [OK ] {f.demo_label}: radio {f.radio_code}, "
                      f"{f.poblacion} hab, {f.superficie_km2:,.1f} km2")
            faltantes = etiquetas_config - etiquetas_db
            if faltantes:
                fallos += 1
                print(f"  [FALLA] casos definidos en config.py pero no encontrados en la base: {faltantes}")
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] {type(e).__name__}: {e}")

        # GBA es opcional (config.USAR_GBA): informativo, no cuenta como fallo si esta desactivado.
        print(f"\n  Altura de edificios (GBA, config.USAR_GBA={config.USAR_GBA}):")
        try:
            tiene_columna = conn.execute(text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema='overture' AND table_name='buildings' AND column_name='fuente'"
            )).scalar()
            if tiene_columna:
                r = conn.execute(text("SELECT * FROM overture.v_conflation_resumen")).one()
                print(f"  [OK ] corrida -- {r.total_agregados_desde_gba:,} edificios agregados desde GBA "
                      f"({r.total_final:,} total, {r.total_overture_original:,} originales de Overture)")
            elif config.USAR_GBA:
                fallos += 1
                print("  [FALLA] config.USAR_GBA=True pero la conflation no corrio "
                      "(falta la columna overture.buildings.fuente). Revisar etl/run_pipeline.py.")
            else:
                print("  [--] config.USAR_GBA=False, no se usa altura real "
                      "(pisos_estimados=1 para todos los edificios).")
        except Exception as e:
            fallos += 1
            print(f"  [FALLA] {type(e).__name__}: {e}")

    print("\n" + "=" * 60)
    if fallos:
        print(f"{fallos} verificacion(es) fallaron. Revisar antes de presentar.")
        sys.exit(1)
    print("Todo OK. La base esta lista.")
    print("=" * 60)


if __name__ == "__main__":
    main()
