"""Pipeline unico del analisis dasimetrico: filtro de ruido, join con Places,
redistribucion de poblacion, grilla H3, marcos de demo y (si
config.USAR_GBA=True) integracion de altura real de GlobalBuildingAtlas.

Prerrequisitos (no los corre este script):
  - overture.buildings / overture.places cargados:
      python etl/overture/download_overture.py
      python etl/overture/load_overture.py
  - Si config.USAR_GBA=True, ademas gba.buildings cargado:
      python etl/gba/download_gba.py
      python etl/gba/load_gba.py
  (scripts/build_all.sh ya hace todo esto en el orden correcto)

Orden de pasos (ver PASOS mas abajo):
  1. [si USAR_GBA] Conflation: agrega a overture.buildings los edificios que
     GBA ve y Overture no tiene mapeados.
  2. [si USAR_GBA] Cruza altura de GBA -> pisos_estimados / area_x_pisos.
  3. Filtro de area y ruido rural (01_area_y_filtro_ruido.sql) -- usa
     pisos_estimados real si esta disponible, o el default (1) si no.
  4. Join con Places -> apto_dasimetrico base (02_join_buildings_places.sql).
  5. [si USAR_GBA] Refina apto_dasimetrico por pisos (comercio generico de
     1 piso -> excluido).
  6. Indexa punto_representativo (05) -- ancla geometrica unica del edificio
     (D10 de docs/METODOLOGIA.md), usada tanto para el radio censal (paso 7)
     como para el h3_index (paso 11). Corre ANTES de la redistribucion para
     que ambas asignaciones lean la misma columna persistida.
  7. Redistribucion dasimetrica de poblacion (03).
  8. Capas finales antes/despues/control de totales (04).
  9. [h3] Genera/actualiza h3.cell (etl/h3/01_generar_celdas.sql) -- nunca
     dropea, solo agrega celdas nuevas.
  10. [h3] Relacion celda<->radio/departamento con fraccion de area
      (etl/h3/02_cell_geo_entity.sql).
  11. [h3] Asigna h3_index a edificios y POIs (etl/h3/03_asignar_h3_index.sql)
      -- solo si la celda calculada ya existe en h3.cell (ver el comentario
      de cabecera de ese archivo para el porque).
  11b. [h3] Rollups feat.v_h3_population_r9 / _r8 (etl/h3/04_rollups.sql) --
      vistas puras (CREATE OR REPLACE, sin parametros): no dependen de que
      feat.h3_population ya tenga datos, solo de que exista el esquema --
      por eso corren aca, junto al resto de los pasos H3, y no despues de
      06/09 (que si necesitan datos cargados).
  11b2. [h3] h3.cell_neighbor (etl/h3/11_cell_neighbor.sql) -- infraestructura
      GENERICA de vecindad topologica entre celdas (k=0,1,2), sin ninguna
      feature de vecindad especifica todavia. Solo depende de h3.cell (paso
      9); recompute completo en cada corrida + ON CONFLICT DO NOTHING
      (idempotente, no incremental -- ver el comentario de cabecera del
      archivo para el porque).
  11c. [h3] h3.cell_radio_share (etl/h3/05_cell_radio_share.sql) -- agrega
      "share" (persistida por el paso 6, mas arriba) por celda x radio -- la
      pieza que hace barata derivar cualquier variable censal por celda sin
      tocar los edificios individuales (ver el comentario de cabecera del
      archivo). Va aca porque necesita h3_index (recien asignado en el paso
      11) y share (ya calculado en el paso 6).
  11c2. [h3] feat.h3_pois (etl/h3/07_h3_pois.sql) -- POIs de overture.places
      agregados por celda x categoria, formato largo. Solo depende de
      overture.places.h3_index (paso 11); no depende de h3.cell_radio_share,
      va aca por orden narrativo junto al resto de los pasos [h3] de
      agregacion por celda.
  11c3. [h3] feat.h3_buildings (etl/h3/09_h3_buildings.sql) -- estadisticas
      del stock edilicio (cantidad, area, pisos, fuente de altura) por
      celda. Solo depende de overture.buildings.h3_index (paso 11) y de las
      columnas que ya calcularon los pasos de arriba (area_m2,
      apto_dasimetrico, pisos_estimados, altura_gba_m, fuente).
  11d. [h3] feat.h3_census (etl/h3/features_censo.py) -- SQL generado
      dinamicamente en Python a partir de las variables marcadas
      incluida_h3_census=true en dim.census_variable (no es un .sql estatico
      -- ver el docstring del archivo). Suma share_sum x variable_radio por
      celda para cada variable activa. Va justo despues de
      h3.cell_radio_share, que es lo unico que necesita.
  11e. [h3] feat.v_h3_census_derivado (etl/h3/06_vista_censo_derivada.sql) --
      vista pura con porcentajes y agregados derivados (p_a17_est/p_18a_est,
      personas_por_hogar, pct_nbi, etc.) sobre feat.h3_census. Mismo criterio
      que 11b (no depende de datos cargados, solo del esquema).
  11f. [h3] mart.v_h3_poi_features (etl/h3/08_mart_poi_features.sql) --
      vista pura, pivot ancho por grupo de negocio sobre feat.h3_pois (paso
      11c2). Filtra al snapshot vigente de 'overture' adentro de la vista
      misma (sin parametro). Mismo criterio que 11e.
  12. Grilla H3 de poblacion, metodologia por edificios (06): GROUP BY
      h3_index directo sobre overture.buildings, insertando en
      feat.h3_population (metodo='edificios').
  13. Marcos de zonas demo (07).
  14. Capas de altura (08_capas_altura.sql) -- corre siempre, con o sin GBA.
  15. Grilla H3 de poblacion, metodologia baseline solo-censo (09): lee
      h3.cell_geo_entity.fraccion_area en vez de calcular ST_Intersection al
      vuelo, insertando en feat.h3_population (metodo='areal_censal'). Cada
      metodo es independiente, unidos solo por compartir h3_index.
  16. [h3] Vistas de compatibilidad (11_vistas_compatibilidad_h3.sql) --
      recrea overture.v_grilla_hexagonal_poblacion / _censal / _comparacion
      con los mismos nombres/columnas que consume qgis/proyecto.qgz, leyendo
      de feat.h3_population sobre el dominio completo de h3.cell (COALESCE a
      0 donde no hay dato). Corre despues de los pasos 12 y 15 (los que
      pueblan feat.h3_population).
  16b. [h3] Purga de filas de snapshots no vigentes
      (etl/h3/12_purgar_snapshots_no_vigentes.sql) -- las tablas de features
      snapshot-scoped conservan solo el snapshot vigente de su fuente; el
      historial queda en meta.snapshot.
  17. [h3] mart.h3_features (etl/h3/10_mart_h3_features.sql) -- vista
      materializada que une poblacion + censo + edificios + POIs por celda --
      la capa analitica consolidada (docs/METODOLOGIA.md:
      "consumo | mart.h3_features (matview) -> QGIS / ML"). Va AL FINAL:
      depende de que todas las fuentes de features ya esten cargadas (pasos
      12, 15, feat.h3_census del paso 11d, feat.h3_buildings del paso 11c3,
      feat.h3_pois del 11c2). CREATE la primera vez, despues solo REFRESH
      MATERIALIZED VIEW CONCURRENTLY -- ver el comentario de cabecera del
      archivo para el detalle del ciclo de vida. Recibe el md5 del propio
      archivo: si el SELECT cambio desde la ultima corrida, la vista se
      recrea sola (antes habia que hacer DROP a mano).

Uso:
    python etl/run_pipeline.py
"""

import hashlib
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import text

import area
import config
from database.connection.database import get_engine
from etl.h3.features_censo import construir_paso_features_censo

OVERTURE_SQL_DIR = pathlib.Path(__file__).parent / "overture"
GBA_SQL_DIR = pathlib.Path(__file__).parent / "gba"
H3_SQL_DIR = pathlib.Path(__file__).parent / "h3"

# Parametros que dependen del area y que cualquier paso SQL puede usar: se
# agregan a los params de un paso solo si su SQL los menciona (ver
# params_comunes_del_paso). Hoy: srid_metrico, la zona UTM del area para
# calcular areas en m2 (antes, 32721 fijo en 7 archivos SQL).
def params_comunes(area_actual):
    return {"srid_metrico": area_actual.epsg_metrico}


def params_comunes_del_paso(sql, comunes):
    """Los params comunes que el SQL del paso usa como bind (:nombre, no ::cast)."""
    return {
        nombre: valor for nombre, valor in comunes.items()
        if re.search(rf"(?<!:):{nombre}\b", sql)
    }


def construir_pasos(engine, snapshot_id_overture, snapshot_id_censo):
    """Arma la lista de pasos a correr, condicionando los pasos de GBA a config.USAR_GBA.

    snapshot_id_overture: snapshot vigente del dataset 'overture' (meta.snapshot) --
    lo necesita el paso 06 (feat.h3_population.snapshot_id no puede quedar NULL).
    snapshot_id_censo: snapshot vigente del dataset 'censo2022' -- lo necesita
    el paso 09, por el mismo motivo (metodo='areal_censal' depende del censo,
    no de Overture).

    engine: necesario para construir_paso_features_censo, que lee
    dim.census_variable para armar el SQL de feat.h3_census dinamicamente,
    ANTES de empezar a ejecutar pasos (no en cada corrida, una sola vez al
    armar la lista).

    Cada elemento de la lista devuelta es una tupla de 2 o 3 posiciones:
      - (ruta: Path, params: dict)          -- paso de archivo .sql en disco
      - (etiqueta: str, sql: str, params: dict) -- paso con SQL generado en
        Python (hoy: unicamente el paso de features_censo.py)
    etl/run_pipeline.py:main() distingue por la longitud de la tupla.
    """
    pasos = []

    poi_prefiltro_grados = area.actual().poi_prefiltro_grados(config.POI_MATCH_TOLERANCE_M)

    # Area de bbox: primero se descarta lo descargado que no toca los radios
    # elegidos (ver el comentario de cabecera del SQL).
    if area.actual().radios:
        pasos.append((OVERTURE_SQL_DIR / "00_recortar_a_radios.sql", {
            "margen_m": config.POI_MATCH_TOLERANCE_M,
        }))

    if config.USAR_GBA:
        pasos.append((GBA_SQL_DIR / "01_conflation_faltantes.sql", {
            "cobertura_threshold": config.GBA_COBERTURA_THRESHOLD,
        }))
        pasos.append((GBA_SQL_DIR / "02_cruzar_altura_gba.sql", {
            "altura_min_m": config.GBA_HEIGHT_MIN_M,
            "metros_por_piso": config.GBA_METERS_PER_FLOOR,
        }))

    pasos.append((OVERTURE_SQL_DIR / "01_area_y_filtro_ruido.sql", {
        "area_min": config.AREA_MIN_M2,
        "area_max": config.AREA_MAX_M2,
        "galpon_pisos_min": config.GALPON_PISOS_MIN,
    }))
    pasos.append((OVERTURE_SQL_DIR / "02_join_buildings_places.sql", {
        "poi_comercio_pisos_min": config.POI_COMERCIO_PISOS_MIN,
        "poi_tolerancia_m": config.POI_MATCH_TOLERANCE_M,
        "poi_prefiltro_grados": poi_prefiltro_grados,
    }))

    if config.USAR_GBA:
        pasos.append((GBA_SQL_DIR / "03_refinar_apto_por_pisos.sql", {}))

    # Punto representativo ANTES de la redistribucion (D10 de
    # docs/METODOLOGIA.md): 03_redistribucion_dasimetrica.sql asigna el radio
    # censal con la columna punto_representativo persistida aca, y
    # h3/03_asignar_h3_index.sql calcula el h3_index con la misma columna.
    # Va despues de la conflation de GBA (los edificios agregados tambien
    # necesitan su punto).
    pasos.append((OVERTURE_SQL_DIR / "05_indexar_punto_representativo.sql", {}))
    pasos.append((OVERTURE_SQL_DIR / "03_redistribucion_dasimetrica.sql", {
        "peso_modo": config.PESO_REDISTRIBUCION,
        "censo_year": config.CENSO_YEAR,
    }))
    pasos.append((OVERTURE_SQL_DIR / "04_capas_finales.sql", {
        "censo_year": config.CENSO_YEAR,
    }))

    # [h3] Va DESPUES del paso 05 (necesita punto_representativo). Ningun
    # paso de aca hace DROP: 01 solo agrega celdas nuevas, 02/03 son
    # UPSERT/UPDATE incrementales.
    pasos.append((H3_SQL_DIR / "01_generar_celdas.sql", {
        "cobertura": area.actual().cobertura_h3,
        "resolucion": config.H3_RESOLUCION_BASE,
        "margen_m": config.H3_MARGEN_RADIOS_M,
    }))
    pasos.append((H3_SQL_DIR / "02_cell_geo_entity.sql", {}))
    pasos.append((H3_SQL_DIR / "03_asignar_h3_index.sql", {
        "resolucion": config.H3_RESOLUCION_BASE,
    }))
    pasos.append((H3_SQL_DIR / "04_rollups.sql", {}))

    # [h3] Infraestructura GENERICA de vecindad (h3.cell_neighbor). Solo
    # depende de h3.cell (recien poblado en el paso 01_generar_celdas.sql,
    # arriba) -- no de edificios, POIs ni censo. Va aca, junto al resto de la
    # infraestructura H3 "pura" (celdas + rollups), antes de los pasos que
    # calculan features sobre datos externos (share/POIs/censo/buildings) --
    # por orden narrativo (infraestructura antes que features), no por una
    # dependencia real: podria ir en cualquier punto despues de
    # 01_generar_celdas.sql.
    pasos.append((H3_SQL_DIR / "11_cell_neighbor.sql", {}))

    # [h3] Necesita tanto "share" (persistida por
    # 03_redistribucion_dasimetrica.sql, mas arriba en este pipeline) como
    # h3_index en overture.buildings (recien asignado por
    # h3/03_asignar_h3_index.sql, un paso mas arriba) -- por eso va aca y no
    # antes. snapshot_id_overture: mismo criterio que el paso 06 (ver el
    # comentario de cabecera de 05_cell_radio_share.sql).
    pasos.append((H3_SQL_DIR / "05_cell_radio_share.sql", {
        "snapshot_id": snapshot_id_overture,
    }))

    # [h3] POIs de overture.places agregados por celda x categoria, formato
    # largo -- ver el comentario de cabecera de h3/07_h3_pois.sql. Depende
    # unicamente de overture.places.h3_index (asignado por
    # h3/03_asignar_h3_index.sql, mas arriba) -- no depende de
    # h3.cell_radio_share ni de ningun paso de poblacion/censo, asi que
    # podria ir en cualquier punto despues de 03; se pone aca (junto al
    # resto de los pasos [h3] de agregacion por celda) por orden narrativo
    # del pipeline, no por una dependencia real.
    pasos.append((H3_SQL_DIR / "07_h3_pois.sql", {
        "snapshot_id": snapshot_id_overture,
    }))

    # [h3] Estadisticas del stock edilicio por celda -- ver el comentario de
    # cabecera de h3/09_h3_buildings.sql. Depende unicamente de
    # overture.buildings.h3_index (asignado por h3/03_asignar_h3_index.sql,
    # mas arriba) y de las columnas que calculan
    # 01_area_y_filtro_ruido.sql/02_join_buildings_places.sql/
    # gba/02_cruzar_altura_gba.sql (area_m2, apto_dasimetrico,
    # pisos_estimados, altura_gba_m, fuente) -- todas ya calculadas en este
    # punto del pipeline (van antes en construir_pasos()). Va junto al resto
    # de los pasos [h3] de agregacion por celda, por orden narrativo.
    pasos.append((H3_SQL_DIR / "09_h3_buildings.sql", {
        "snapshot_id": snapshot_id_overture,
    }))

    # [h3] SQL generado dinamicamente (no un .sql estatico) a partir de
    # dim.census_variable -- ver etl/h3/features_censo.py para el porque. Va
    # aca porque necesita h3.cell_radio_share (paso anterior, recien
    # calculado) y no depende de nada mas abajo en el pipeline (ni de la
    # grilla H3 de poblacion ni de las capas de altura).
    pasos.append(construir_paso_features_censo(
        engine, config.CENSO_YEAR, snapshot_id_overture, snapshot_id_censo,
    ))

    # [h3] Vista pura (CREATE OR REPLACE, sin parametros) con
    # porcentajes/agregados derivados sobre feat.h3_census -- mismo criterio
    # que feat.v_h3_population_r9/_r8 (h3/04_rollups.sql): no depende de que
    # la tabla ya tenga datos, solo de que exista el esquema. Va justo
    # despues del paso que llena feat.h3_census para mantener el orden
    # narrativo, aunque tecnicamente podria ir en cualquier lugar del
    # pipeline.
    pasos.append((H3_SQL_DIR / "06_vista_censo_derivada.sql", {}))

    # [h3] Vista pura (CREATE OR REPLACE, sin parametros) -- pivot ancho por
    # grupo de negocio sobre feat.h3_pois (paso anterior, mas arriba). Mismo
    # criterio que 06 y los rollups: no depende de datos cargados, solo del
    # esquema. Filtra al snapshot vigente de 'overture' adentro de la propia
    # vista (decision confirmada con el usuario) -- no necesita snapshot_id
    # como parametro.
    pasos.append((H3_SQL_DIR / "08_mart_poi_features.sql", {}))

    pasos.append((OVERTURE_SQL_DIR / "06_grilla_hexagonal_poblacion.sql", {
        "snapshot_id": snapshot_id_overture,
    }))
    pasos.append((OVERTURE_SQL_DIR / "07_marcos_zonas_demo.sql", {
        "etiquetas": [etiqueta for etiqueta, _ in area.actual().marcos_zonas_demo],
        "codigos": [codigo for _, codigo in area.actual().marcos_zonas_demo],
        "censo_year": config.CENSO_YEAR,
    }))
    pasos.append((OVERTURE_SQL_DIR / "08_capas_altura.sql", {}))
    pasos.append((OVERTURE_SQL_DIR / "09_grilla_hexagonal_poblacion_censal.sql", {
        "censo_year": config.CENSO_YEAR,
        "snapshot_id": snapshot_id_censo,
    }))
    pasos.append((OVERTURE_SQL_DIR / "11_vistas_compatibilidad_h3.sql", {}))

    # [h3] mart.h3_features -- vista materializada que une poblacion + censo
    # + edificios + POIs por celda. Va al FINAL de construir_pasos() a
    # proposito: depende de TODAS las fuentes de features del pipeline ya
    # cargadas -- feat.h3_population (ambos metodos, pasos 06/09 de arriba),
    # feat.h3_census, feat.h3_buildings (paso recien agregado arriba) y
    # feat.h3_pois + mart.v_h3_poi_features. Ver el comentario de cabecera
    # de h3/10_mart_h3_features.sql para el ciclo de vida (CREATE una vez +
    # REFRESH CONCURRENTLY en cada corrida, a diferencia del resto de los
    # pasos DELETE+INSERT).
    # Purga de snapshots no vigentes: despues de que todas las tablas de
    # features se recalcularon con el snapshot vigente (ver el comentario de
    # cabecera del archivo).
    pasos.append((H3_SQL_DIR / "12_purgar_snapshots_no_vigentes.sql", {}))

    # definicion_hash: md5 del propio archivo .sql. 10_mart_h3_features.sql
    # lo guarda como COMMENT de la vista materializada y, si en la proxima
    # corrida no coincide (se edito el SELECT), la recrea en vez de solo
    # refrescarla.
    ruta_mart = H3_SQL_DIR / "10_mart_h3_features.sql"
    pasos.append((ruta_mart, {
        "definicion_hash": hashlib.md5(ruta_mart.read_bytes()).hexdigest(),
    }))

    return pasos


def obtener_snapshot_vigente(engine, dataset):
    """Devuelve el id del snapshot vigente (es_actual=true) de un dataset en
    meta.snapshot. feat.h3_population necesita un snapshot_id no nulo por fila.

    Falla explicito si no hay snapshot vigente: es mejor cortar el pipeline
    aca que insertar con snapshot_id NULL o con un valor viejo por accidente.
    """
    with engine.connect() as conn:
        snapshot_id = conn.execute(text(
            "SELECT id FROM meta.snapshot WHERE dataset = :dataset AND es_actual = true"
        ), {"dataset": dataset}).scalar()
    if snapshot_id is None:
        raise RuntimeError(
            f"No hay snapshot vigente para dataset='{dataset}' en meta.snapshot.\n"
            f"Correr primero el loader correspondiente (etl/overture/load_overture.py"
            f" registra el snapshot 'overture')."
        )
    return snapshot_id


def main():
    engine = get_engine()

    poi_prefiltro_grados = area.actual().poi_prefiltro_grados(config.POI_MATCH_TOLERANCE_M)

    print("=" * 64)
    print("Pipeline dasimetrico (unificado)")
    print(f"  area:               {area.actual().nombre} (proyeccion metrica {area.actual().crs_metrico})")
    print(f"  GBA (altura real):  {'activado' if config.USAR_GBA else 'desactivado'}")
    print(f"  filtro de area:     {config.AREA_MIN_M2} - {config.AREA_MAX_M2} m2")
    print(f"  tolerancia POI:     {config.POI_MATCH_TOLERANCE_M} m "
          f"(pre-filtro indexado: {poi_prefiltro_grados:.7f} grados)")
    print(f"  peso redistribucion: {config.PESO_REDISTRIBUCION}")
    print("=" * 64)

    if config.USAR_GBA:
        with engine.connect() as conn:
            tiene_gba = conn.execute(text(
                "SELECT to_regclass('gba.buildings') IS NOT NULL"
            )).scalar()
        if not tiene_gba:
            raise RuntimeError(
                "config.USAR_GBA=True pero no existe gba.buildings.\n"
                "Correr primero:\n"
                "  python etl/gba/download_gba.py\n"
                "  python etl/gba/load_gba.py\n"
                "O poner config.USAR_GBA = False para correr solo con Overture."
            )

    snapshot_id_overture = obtener_snapshot_vigente(engine, "overture")
    snapshot_id_censo = obtener_snapshot_vigente(engine, "censo2022")
    print(f"  snapshot 'overture' vigente:  id={snapshot_id_overture}")
    print(f"  snapshot 'censo2022' vigente: id={snapshot_id_censo}")

    pasos = construir_pasos(engine, snapshot_id_overture, snapshot_id_censo)
    inicio = time.time()

    comunes = params_comunes(area.actual())
    for paso in pasos:
        # Ver el docstring de construir_pasos() para el formato de las tuplas
        # de 2 vs. 3 posiciones.
        if len(paso) == 2:
            ruta, params = paso
            if not ruta.exists():
                raise FileNotFoundError(f"Falta {ruta}")
            etiqueta = ruta.relative_to(pathlib.Path(__file__).parent)
            sql = ruta.read_text(encoding="utf-8")
        else:
            etiqueta, sql, params = paso

        print(f"\n> {etiqueta}")
        t0 = time.time()

        # Cada paso va en su propia transaccion: si uno falla, los
        # anteriores quedan aplicados y se puede retomar desde ahi.
        with engine.begin() as conn:
            conn.execute(text(sql), {**params_comunes_del_paso(sql, comunes), **params})

        print(f"  ok ({time.time() - t0:.1f}s)")

    print("\n" + "=" * 64)
    print("Control de totales:")
    with engine.connect() as conn:
        r = conn.execute(text("SELECT * FROM overture.v_control_totales")).one()
        print(f"  poblacion censo:          {r.poblacion_censo:>12,}")
        print(f"  poblacion redistribuida:  {r.poblacion_redistribuida:>12,.0f}")
        print(f"  poblacion no asignada:    {r.poblacion_no_asignada:>12,}")
        print(f"  radios sin edificios:     {r.radios_sin_edificios:>12,}")
        print(f"  edificios con poblacion:  {r.edificios_con_poblacion:>12,}")

        if r.poblacion_censo:
            pct = 100.0 * (r.poblacion_no_asignada or 0) / r.poblacion_censo
            print(f"\n  {pct:.2f}% de la poblacion quedo sin redistribuir.")
            if pct > 5:
                print("  ATENCION: mas del 5%. Revisar el filtro de area (config.py)")
                print("  y correr etl/overture/exploracion/explore_areas.py para recalibrarlo.")

        rh = conn.execute(text("""
            SELECT count(*) AS celdas,
                   count(*) FILTER (WHERE poblacion > 0) AS con_poblacion,
                   SUM(poblacion) AS poblacion_total
            FROM feat.h3_population
            WHERE metodo = 'edificios' AND snapshot_id = :snapshot_id
        """), {"snapshot_id": snapshot_id_overture}).one()
        print("\n  Grilla H3 (feat.h3_population) - metodologia edificios:")
        print(f"    celdas totales:          {rh.celdas:>12,}")
        print(f"    celdas con poblacion:    {rh.con_poblacion:>12,}")
        print(f"    poblacion en la grilla:  {rh.poblacion_total:>12,.0f}")

        rhc = conn.execute(text("""
            SELECT count(*) AS celdas,
                   count(*) FILTER (WHERE poblacion > 0) AS con_poblacion,
                   SUM(poblacion) AS poblacion_total
            FROM feat.h3_population
            WHERE metodo = 'areal_censal' AND snapshot_id = :snapshot_id
        """), {"snapshot_id": snapshot_id_censo}).one()
        print("\n  Grilla H3 (feat.h3_population) - metodologia baseline (solo censo):")
        print(f"    celdas totales:          {rhc.celdas:>12,}")
        print(f"    celdas con poblacion:    {rhc.con_poblacion:>12,}")
        print(f"    poblacion en la grilla:  {rhc.poblacion_total:>12,.0f}")

        rf = conn.execute(text("""
            SELECT
                count(*) FILTER (WHERE galpon_recuperado_por_altura) AS galpones_recuperados,
                count(*) FILTER (
                    WHERE tiene_poi_comercio_completo
                      AND COALESCE(pisos_estimados, 1) > :pisos_min
                ) AS comercio_recuperado_por_altura
            FROM overture.buildings
        """), {"pisos_min": config.POI_COMERCIO_PISOS_MIN}).one()
        print("\n  Recall del filtro (edificios recuperados vs. criterio de solo-area):")
        print(f"    galpones (area > {config.AREA_MAX_M2:.0f} m2) con >= {config.GALPON_PISOS_MIN} pisos:  {rf.galpones_recuperados:>8,}")
        print(f"    comercio de planta baja con > {config.POI_COMERCIO_PISOS_MIN} pisos:        {rf.comercio_recuperado_por_altura:>8,}")

        if config.USAR_GBA:
            rc = conn.execute(text("SELECT * FROM overture.v_conflation_resumen")).one()
            print("\n  Conflation Overture x GBA:")
            print(f"    edificios GBA totales:            {rc.total_gba:>10,}")
            print(f"    ya cubiertos por Overture:         {rc.total_overture_original:>10,}")
            print(f"    agregados desde GBA (faltantes):   {rc.total_agregados_desde_gba:>10,}")
            print(f"    overture.buildings final:          {rc.total_final:>10,}")

    print(f"\nPipeline completo en {time.time() - inicio:.1f}s")
    print("=" * 64)


if __name__ == "__main__":
    main()
