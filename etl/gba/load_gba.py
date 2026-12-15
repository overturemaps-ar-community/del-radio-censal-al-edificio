"""Carga el parquet de GBA (footprint + altura cruda) a Postgres, schema gba.

Solo carga gba.buildings tal cual viene del parquet; el cruce contra
overture.buildings pasa despues (conflation + cruce de altura), ver
etl/run_pipeline.py para el orden completo.

Registra el snapshot de esta carga en meta.snapshot y lo persiste en
snapshot_id de cada fila. A diferencia de overture.buildings/places,
gba.buildings se recrea con DROP TABLE en cada corrida (no tiene FKs
entrantes desde otras tablas, asi que no aplica el mismo argumento de D9 de
docs/ARQUITECTURA_H3.md que blindo Overture).

GBA no publica un release versionado como Overture: config.GBA_SOURCE_VERSION
es un string fijo editado a mano (ver el comentario en config.py).

Uso:
    python etl/gba/load_gba.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from sqlalchemy import text

import config
from database.connection.database import get_database_url, get_engine, get_session
from etl.commons import registrar_snapshot

DDL_GBA = """
    CREATE SCHEMA IF NOT EXISTS gba;
    DROP TABLE IF EXISTS gba.buildings CASCADE;
    CREATE TABLE gba.buildings (
        gba_id       bigserial PRIMARY KEY,
        source_id    text,
        height       double precision,
        geom         geometry(Geometry, 4326) NOT NULL,
        snapshot_id  integer
    );
"""


def cargar_gba(engine, snapshot_id):
    import duckdb

    parquet_path = config.GBA_DIR / "gba_buildings_mardelplata.parquet"
    if not parquet_path.exists():
        raise FileNotFoundError(
            f"No se encuentra {parquet_path}\n"
            f"Correr primero: python etl/gba/download_gba.py"
        )

    print(f"Cargando gba.buildings desde {parquet_path.name}...")
    start = time.time()

    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL postgres; LOAD postgres;")
    con.execute(f"ATTACH '{get_database_url()}' AS pg (TYPE postgres);")
    con.execute(f"""
        INSERT INTO pg.gba.buildings (source_id, height, geom, snapshot_id)
        SELECT id, height, geometry AS geom, {snapshot_id} AS snapshot_id
        FROM read_parquet('{parquet_path}')
    """)
    con.close()

    with engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM gba.buildings")).scalar()
    print(f"  {n:,} filas en {time.time() - start:.1f}s")


def main():
    engine = get_engine()

    session = get_session()
    snapshot = registrar_snapshot(
        session,
        dataset="gba",
        source_version=config.GBA_SOURCE_VERSION,
        notas="etl/gba/load_gba.py",
    )
    session.commit()
    snapshot_id = snapshot.id
    session.close()
    print(f"Snapshot registrado: gba / {config.GBA_SOURCE_VERSION} (id={snapshot_id})")

    print("Creando gba.buildings...")
    with engine.connect() as conn:
        conn.execute(text(DDL_GBA))
        conn.commit()

    cargar_gba(engine, snapshot_id)

    print("Creando indice espacial en gba.buildings...")
    with engine.connect() as conn:
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_gba_buildings_geom ON gba.buildings USING GIST (geom)"))
        conn.execute(text("ANALYZE gba.buildings"))
        conn.commit()

    print("\nCarga completa. Siguiente paso: python etl/run_pipeline.py (con config.USAR_GBA=True)")
    print("Para recalibrar el umbral de cobertura: etl/gba/exploracion/explore_cobertura_solapamiento.py")


if __name__ == "__main__":
    main()
