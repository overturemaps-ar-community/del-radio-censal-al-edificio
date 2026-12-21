"""Descarga Buildings y Places de Overture Maps para Mar del Plata.

Usa DuckDB + extension spatial contra el bucket publico de Overture en S3,
filtrando por el bbox del area activa (area.py).

Nota: cada release de Overture queda disponible en el bucket ~60 dias. Si este
script falla con "no such file", el release en config.OVERTURE_RELEASE expiro:
ver https://docs.overturemaps.org/release-calendar/ y actualizar config.py.

Uso:
    python etl/overture/download_overture.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import duckdb

import area
import config


def conectar_duckdb():
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region='us-west-2';")  # bucket publico, sin credenciales
    return con


def descargar(con, theme, type_, output_path, columnas):
    if output_path.exists():
        print(f"  {output_path.name} ya existe. Se omite (borrar para re-bajar).")
        return

    source = f"{config.OVERTURE_S3_BASE}/theme={theme}/type={type_}/*"
    bbox = area.actual().bbox.como_dict()

    print(f"  Descargando {theme}/{type_}...")
    print(f"    fuente: {source}")
    start = time.time()

    con.execute(f"""
        COPY (
            SELECT {columnas}
            FROM read_parquet('{source}', filename=true, hive_partitioning=1)
            -- Toda feature cuyo bbox se cruza con el del area. Hasta la v1.0
            -- se pedia que la esquina inferior izquierda cayera adentro, lo
            -- que perdia las que entran al area por el oeste o el sur.
            WHERE bbox.xmax >= {bbox['xmin']} AND bbox.xmin <= {bbox['xmax']}
              AND bbox.ymax >= {bbox['ymin']} AND bbox.ymin <= {bbox['ymax']}
        ) TO '{output_path}' (FORMAT PARQUET);
    """)

    n = con.execute(f"SELECT count(*) FROM read_parquet('{output_path}')").fetchone()[0]
    print(f"    {n:,} features en {time.time() - start:.1f}s -> {output_path.name}")


def main():
    print(f"Overture release pineado: {config.OVERTURE_RELEASE}")
    print(f"Bbox: {area.actual().departamento_nombre}")
    config.OVERTURE_DIR.mkdir(parents=True, exist_ok=True)

    con = conectar_duckdb()

    descargar(
        con, "buildings", "building", area.actual().buildings_parquet,
        columnas="""
            id,
            names.primary AS name,
            class,
            subtype,
            height,
            num_floors,
            ST_AsWKB(geometry) AS geometry
        """,
    )

    descargar(
        con, "places", "place", area.actual().places_parquet,
        columnas="""
            id,
            names.primary AS name,
            -- Esquema v2: categories ya no existe. category_primary (el
            -- nombre que usa todo el pipeline y dim.poi_category) pasa a
            -- guardar taxonomy.primary.
            taxonomy.primary AS category_primary,
            basic_category,
            taxonomy.primary AS taxonomy_primary,
            confidence,
            ST_AsWKB(geometry) AS geometry
        """,
    )

    con.close()
    print("\nDescarga completa. Siguiente paso: python etl/overture/load_overture.py")


if __name__ == "__main__":
    main()
