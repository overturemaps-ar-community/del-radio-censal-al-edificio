"""Validacion de la extension H3 (h3-pg). Solo lectura: no crea, altera ni
borra nada en la base (no es un paso del pipeline, igual que
etl/overture/exploracion/ y etl/gba/exploracion/).

Que valida, en orden:
  1. Que la extension responde: h3_lat_lng_to_cell sobre un punto del partido.
  2. Cuantas celdas res config.H3_RESOLUCION_BASE cubren el departamento.
  3. Distribucion real de area (h3_cell_area) sobre esas celdas -- confirma
     que se usa el area real (H3 no es equiarea, +-30%) y no una constante.
  4. Ausencia de pentagonos en el area de interes (h3_is_pentagon).
  5. Exporta GeoJSON para inspeccion visual en QGIS: la grilla H3 (resolucion
     base, generada en memoria -- este script no persiste nada en la base),
     el rollup a la resolucion inmediata superior, y (si esta disponible)
     overture.v_grilla_hexagonal_poblacion como tercer punto de referencia.
     NOTA: esa vista hoy lee de feat.h3_population (D11 de ARQUITECTURA_H3.md),
     no de una grilla independiente de 92 m -- util igual como tercera capa
     visual, pero ya no es un punto de comparacion metodologicamente distinto
     de la grilla H3.

Uso:
    python etl/h3/exploracion/validar_h3.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

import config
from database.connection.database import get_engine


# Punto de prueba fijo dentro del bbox de Mar del Plata (config.BBOX).
PUNTO_PRUEBA_LON = -57.55
PUNTO_PRUEBA_LAT = -38.0

GRID_GEOJSON_PATH = config.STATIC_DIR / f"h3_grid_validacion_res{config.H3_RESOLUCION_BASE}.geojson"
GRILLA_92M_GEOJSON_PATH = config.STATIC_DIR / "grilla_92m_actual.geojson"


def validar_extension_responde(conn):
    print("=" * 70)
    print("1. La extension responde")
    print("=" * 70)
    query = text(
        "SELECT h3_lat_lng_to_cell(ST_Point(:lon, :lat), :res) AS h3index"
    )
    row = conn.execute(
        query, {"lon": PUNTO_PRUEBA_LON, "lat": PUNTO_PRUEBA_LAT, "res": config.H3_RESOLUCION_BASE}
    ).one()
    print(f"  h3_lat_lng_to_cell(({PUNTO_PRUEBA_LON}, {PUNTO_PRUEBA_LAT}), {config.H3_RESOLUCION_BASE})")
    print(f"    -> {row.h3index}")
    print("  OK: la extension calcula celdas.\n")


def generar_celdas_temp(conn):
    """Genera (sin persistir en tablas permanentes) las celdas H3 que cubren
    el departamento, en una tabla temporal de sesion -- vive solo mientras
    dura esta conexion, se descarta sola al cerrarla."""
    print("=" * 70)
    print(f"2. Celdas res {config.H3_RESOLUCION_BASE} que cubren el departamento")
    print("=" * 70)

    conn.execute(text("DROP TABLE IF EXISTS h3_validacion_celdas"))
    conn.execute(
        text(
            """
            CREATE TEMP TABLE h3_validacion_celdas AS
            SELECT h3_polygon_to_cells(e.geom, :res) AS h3index
            FROM geo.geo_entity e
            WHERE e.type_id = 3
            """
        ),
        {"res": config.H3_RESOLUCION_BASE},
    )
    conn.execute(text("CREATE INDEX ix_h3_validacion_celdas ON h3_validacion_celdas (h3index)"))
    conn.execute(text("ANALYZE h3_validacion_celdas"))

    total = conn.execute(text("SELECT count(*) AS n FROM h3_validacion_celdas")).one().n
    print(f"  Celdas generadas: {total:,}")

    # Contexto: area real del departamento vs. area cubierta por la grilla,
    # para poder juzgar a ojo si el conteo de celdas es razonable.
    area_depto = conn.execute(
        text(
            "SELECT round((ST_Area(ST_Transform(geom, 32721)) / 1e6)::numeric, 1) AS km2 "
            "FROM geo.geo_entity WHERE type_id = 3"
        )
    ).one()
    print(f"  Area real del departamento (ST_Area, UTM 21S): {area_depto.km2:,} km2")
    print("  (154.041 celdas x ~0.015 km2/celda ~= area cubierta por la grilla;")
    print("  comparar contra el area real de arriba si el conteo parece raro.)")

    if total == 0:
        raise RuntimeError(
            "0 celdas generadas -- revisar que geo.geo_entity tenga el departamento "
            "cargado (type_id=3) antes de correr este script."
        )
    print()
    return total


def validar_areas(conn):
    print("=" * 70)
    print("3. Distribucion real de area (h3_cell_area)")
    print("=" * 70)
    row = conn.execute(
        text(
            """
            SELECT
                round(min(h3_cell_area(h3index, 'm^2'))::numeric, 1)    AS minimo,
                round(avg(h3_cell_area(h3index, 'm^2'))::numeric, 1)    AS promedio,
                round(max(h3_cell_area(h3index, 'm^2'))::numeric, 1)    AS maximo
            FROM h3_validacion_celdas
            """
        )
    ).one()
    print(f"  min     {row.minimo:>12} m2")
    print(f"  avg     {row.promedio:>12} m2")
    print(f"  max     {row.maximo:>12} m2")
    print(
        "  Referencia de calibracion (ARQUITECTURA_H3.md, D2): area media "
        "teorica de la resolucion 10 es 15.047 m2."
    )
    print(
        "  Si min == avg == max, el area NO se esta calculando por celda "
        "(revisar la llamada a h3_cell_area) -- H3 no es equiarea, variacion "
        "de hasta +-30% es la esperada.\n"
    )


def validar_pentagonos(conn):
    print("=" * 70)
    print("4. Ausencia de pentagonos")
    print("=" * 70)
    n = conn.execute(
        text("SELECT count(*) AS n FROM h3_validacion_celdas WHERE h3_is_pentagon(h3index)")
    ).one().n
    print(f"  Pentagonos encontrados: {n}")
    if n == 0:
        print("  OK: ninguno en el area de interes (esperado -- los 12 pentagonos")
        print("  globales de H3 caen fuera de cualquier recorte urbano chico).\n")
    else:
        print("  ATENCION: hay pentagonos en el area de interes. Revisar antes de")
        print("  avanzar -- rompen supuestos de vecindad/jerarquia uniforme.\n")


def exportar_grilla_h3_geojson(conn):
    print("=" * 70)
    print("5a. Export GeoJSON -- grilla H3 nueva (para QGIS)")
    print("=" * 70)
    row = conn.execute(
        text(
            """
            SELECT json_build_object(
                'type', 'FeatureCollection',
                'features', json_agg(
                    json_build_object(
                        'type', 'Feature',
                        'geometry', ST_AsGeoJSON(geom)::json,
                        'properties', json_build_object(
                            'h3index', h3index::text,
                            'area_m2', round(h3_cell_area(h3index, 'm^2')::numeric, 1)
                        )
                    )
                )
            ) AS fc
            FROM (
                SELECT h3index, h3_cell_to_boundary(h3index)::geometry AS geom
                FROM h3_validacion_celdas
            ) t
            """
        )
    ).one()

    config.STATIC_DIR.mkdir(parents=True, exist_ok=True)
    with open(GRID_GEOJSON_PATH, "w") as f:
        json.dump(row.fc, f)
    print(f"  Escrito: {GRID_GEOJSON_PATH}\n")


def exportar_grilla_92m_geojson(conn):
    print("=" * 70)
    print("5b. Export GeoJSON -- grilla de 92 m actual (para comparar)")
    print("=" * 70)
    try:
        row = conn.execute(
            text(
                """
                SELECT json_build_object(
                    'type', 'FeatureCollection',
                    'features', json_agg(
                        json_build_object(
                            'type', 'Feature',
                            'geometry', ST_AsGeoJSON(geom)::json,
                            'properties', json_build_object(
                                'hex_id', hex_id,
                                'poblacion_estimada', poblacion_estimada,
                                'edificios', edificios
                            )
                        )
                    )
                ) AS fc
                FROM overture.v_grilla_hexagonal_poblacion
                """
            )
        ).one()
    except ProgrammingError:
        conn.rollback()
        print(
            "  overture.v_grilla_hexagonal_poblacion no existe todavia -- "
            "corre bash scripts/build_all.sh (o al menos el pipeline hasta "
            "el paso 06) antes de pedir esta comparacion.\n"
        )
        return

    config.STATIC_DIR.mkdir(parents=True, exist_ok=True)
    with open(GRILLA_92M_GEOJSON_PATH, "w") as f:
        json.dump(row.fc, f)
    print(f"  Escrito: {GRILLA_92M_GEOJSON_PATH}\n")


def exportar_rollup_res9_geojson(conn):
    """Tercer punto de comparacion visual, ademas de la grilla H3 res base y la
    grilla de 92 m actual: el rollup a la resolucion inmediata superior
    (config.H3_RESOLUCIONES_ROLLUP[0], hoy 9), agrupando por
    h3_cell_to_parent -- exactamente la opcion que D2 de ARQUITECTURA_H3.md
    deja disponible "sin recalcular nada" si la resolucion base no convence
    visualmente para la capa de QGIS."""
    res_rollup = config.H3_RESOLUCIONES_ROLLUP[0]
    print("=" * 70)
    print(f"5c. Export GeoJSON -- rollup a res {res_rollup} (tercer punto de comparacion)")
    print("=" * 70)

    row = conn.execute(
        text(
            """
            SELECT json_build_object(
                'type', 'FeatureCollection',
                'features', json_agg(
                    json_build_object(
                        'type', 'Feature',
                        'geometry', ST_AsGeoJSON(geom)::json,
                        'properties', json_build_object(
                            'h3index', h3index::text,
                            'area_m2', round(h3_cell_area(h3index, 'm^2')::numeric, 1)
                        )
                    )
                )
            ) AS fc
            FROM (
                SELECT DISTINCT
                    h3_cell_to_parent(h3index, :res_rollup) AS h3index,
                    h3_cell_to_boundary(h3_cell_to_parent(h3index, :res_rollup))::geometry AS geom
                FROM h3_validacion_celdas
            ) t
            """
        ),
        {"res_rollup": res_rollup},
    ).one()

    path = config.STATIC_DIR / f"h3_grid_validacion_rollup_res{res_rollup}.geojson"
    config.STATIC_DIR.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(row.fc, f)
    print(f"  Escrito: {path}\n")
    return path


def main():
    engine = get_engine()
    with engine.connect() as conn:
        validar_extension_responde(conn)
        generar_celdas_temp(conn)
        validar_areas(conn)
        validar_pentagonos(conn)
        exportar_grilla_h3_geojson(conn)
        exportar_grilla_92m_geojson(conn)
        exportar_rollup_res9_geojson(conn)
        # TEMP TABLE se descarta sola al cerrar la conexion -- no hace falta
        # DROP explicito, y no se hizo ningun commit: este script no escribe
        # nada permanente en la base.

    print("=" * 70)
    print("Listo. Abrir los GeoJSON en QGIS para la comparacion visual.")
    print("=" * 70)


if __name__ == "__main__":
    main()
