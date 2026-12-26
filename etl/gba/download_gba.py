"""Descarga GBA (GlobalBuildingAtlas) para Mar del Plata a un parquet local.

Se baja una sola vez; de ahi en mas se trabaja contra el archivo local, igual
que con Overture. Fuente: GBA.LoD1 (Taylor Geospatial / Source Cooperative),
CC BY-NC 4.0.

Uso:
    python etl/gba/download_gba.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import duckdb

import area
import config

GBA_S3_PATH = "s3://us-west-2.opendata.source.coop/tge-labs/globalbuildingatlas-lod1/*.parquet"


def main():
    output_path = area.actual().gba_parquet
    config.GBA_DIR.mkdir(parents=True, exist_ok=True)

    if output_path.exists():
        print(f"{output_path.name} ya existe. Se omite (borrar para re-bajar).")
        return

    bbox = area.actual().bbox.como_dict()
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region='us-west-2';")

    print(f"Descargando GBA para {area.actual().nombre} (~7-8 min, escanea el bucket global)...")
    start = time.time()

    con.execute(f"""
        COPY (
            SELECT
                id,
                height,
                geometry
            FROM read_parquet('{GBA_S3_PATH}', filename=true, hive_partitioning=1)
            -- Todo edificio que se cruza con el area, no solo los que tienen
            -- la esquina inferior izquierda adentro (el filtro de la v1.0
            -- perdia los del borde; el parquet de Mar del Plata se bajo con
            -- ese filtro y no se vuelve a bajar).
            WHERE bbox.xmax >= {bbox['xmin']} AND bbox.xmin <= {bbox['xmax']}
              AND bbox.ymax >= {bbox['ymin']} AND bbox.ymin <= {bbox['ymax']}
        ) TO '{output_path}' (FORMAT PARQUET);
    """)

    n = con.execute(f"SELECT count(*) FROM read_parquet('{output_path}')").fetchone()[0]
    print(f"{n:,} edificios en {time.time() - start:.1f}s -> {output_path.name}")
    con.close()


if __name__ == "__main__":
    main()
