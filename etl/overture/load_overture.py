"""Carga los parquet de Overture a Postgres (schema overture).

Las tablas overture.buildings/places las crea database/init_db.py (modelos en
database/models/overture.py). Este script no las crea ni las dropea: usa
TRUNCATE + INSERT, nunca DROP TABLE (D9 de docs/METODOLOGIA.md) -- el
esquema (incluidas columnas agregadas por el pipeline via ALTER TABLE ... ADD
COLUMN IF NOT EXISTS, o por una FK desde h3.*/feat.*) sobrevive intacto
entre corridas.

Ademas registra el snapshot de este release (meta.snapshot) y lo persiste en
snapshot_id de cada fila cargada, para que quede rastro en la base de que
version de Overture se uso.

Uso:
    python etl/overture/load_overture.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import duckdb
from sqlalchemy import text

import area
import config
from database.connection.database import get_database_url, get_engine, get_session
from etl.commons import registrar_snapshot


def cargar_tabla(engine, parquet_path, tabla, columnas, columnas_sql):
    """Copia un parquet a Postgres via DuckDB (streaming, no carga todo a memoria).

    columnas: lista explicita de columnas destino, en el mismo orden que las
    selecciona columnas_sql. Necesaria desde que overture.buildings/places
    tienen columnas de mas (h3_index, snapshot_id, y las que agrega el
    pipeline via ALTER TABLE) que esta carga no llena: sin la lista explicita,
    el INSERT posicional de DuckDB asume que hay tantos valores como columnas
    tenga la tabla completa y falla (o, peor, inserta en la columna
    equivocada si algun dia coincidiera la cuenta por casualidad).
    """
    if not parquet_path.exists():
        raise FileNotFoundError(
            f"No se encuentra {parquet_path}\n"
            f"Correr primero: python etl/overture/download_overture.py"
        )

    print(f"  Cargando {tabla} desde {parquet_path.name}...")
    start = time.time()

    columnas_str = ", ".join(columnas)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL postgres; LOAD postgres;")
    con.execute(f"ATTACH '{get_database_url()}' AS pg (TYPE postgres);")
    con.execute(f"INSERT INTO pg.overture.{tabla} ({columnas_str}) {columnas_sql}")
    con.close()

    with engine.connect() as conn:
        n = conn.execute(text(f"SELECT count(*) FROM overture.{tabla}")).scalar()
    print(f"    {n:,} filas en {time.time() - start:.1f}s")


def main():
    engine = get_engine()

    # Registra el snapshot de este release ANTES de cargar, para tener el id
    # disponible y poder setear snapshot_id en el INSERT de cada tabla.
    session = get_session()
    snapshot = registrar_snapshot(
        session,
        dataset="overture",
        source_version=config.OVERTURE_RELEASE,
        notas="etl/overture/load_overture.py",
    )
    session.commit()
    snapshot_id = snapshot.id
    session.close()
    print(f"Snapshot registrado: overture / {config.OVERTURE_RELEASE} (id={snapshot_id})")

    # TRUNCATE, no DROP: la tabla y su esquema (incluidas columnas que agrego
    # el pipeline o una FK de h3.*/feat.*) los crea init_db.py una unica
    # vez, y sobreviven a cada recarga. RESTART IDENTITY no tiene efecto real
    # aca (los PK son text, no seriales) pero se deja por si algun dia cambia;
    # CASCADE vacia tambien lo que dependa de estas tablas via FK.
    print("Vaciando overture.buildings / overture.places (TRUNCATE)...")
    with engine.connect() as conn:
        conn.execute(text("TRUNCATE TABLE overture.buildings, overture.places RESTART IDENTITY CASCADE"))
        conn.commit()

    cargar_tabla(
        engine, area.actual().buildings_parquet, "buildings",
        ["id", "name", "class", "subtype", "height", "num_floors", "geom", "snapshot_id"],
        f"""SELECT id, name, class, subtype, height, num_floors,
                   ST_Multi(geometry) AS geom, {snapshot_id} AS snapshot_id
            FROM read_parquet('{area.actual().buildings_parquet}')""",
    )
    cargar_tabla(
        engine, area.actual().places_parquet, "places",
        ["id", "name", "category_primary", "basic_category", "taxonomy_primary", "confidence", "geom", "snapshot_id"],
        f"""SELECT id, name, category_primary, basic_category, taxonomy_primary,
                   confidence, geometry AS geom, {snapshot_id} AS snapshot_id
            FROM read_parquet('{area.actual().places_parquet}')""",
    )

    print("Actualizando estadisticas (ANALYZE)...")
    with engine.connect() as conn:
        # Los indices (geom via GeoAlchemy2, category_primary declarado en el
        # modelo) ya los crea database/init_db.py -- database/models/overture.py.
        # No recrearlos aca: CREATE INDEX IF NOT EXISTS con un nombre distinto
        # al automatico crea un segundo indice GIST sobre la misma columna en
        # vez de detectar que ya existe uno.
        conn.execute(text("ANALYZE overture.buildings"))
        conn.execute(text("ANALYZE overture.places"))
        conn.commit()

    print("Overture cargado. Siguiente paso: los SQL numerados de etl/overture/")


if __name__ == "__main__":
    main()
