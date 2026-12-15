"""Inicializa la base: extensiones, schemas, tablas y seeds (tipos geograficos +
catalogos dim.census_variable / dim.poi_category).

Se corre una vez despues de levantar docker, antes de cualquier ETL. Idempotente:
sobre una base ya cargada solo crea lo que falte (create_all no toca tablas
existentes) y re-aplica los seeds de dim.* con UPSERT desde
database/seeds/data/*.json (el JSON pisa a la base -- ver database/seeds/common.py).

Uso:
    python database/init_db.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import text

from database.connection.database import get_engine, get_session
from database.models.base import Base
from database.models.trace import Trace  # noqa: F401
from database.models.geo import GeoEntity, GeoEntityType  # noqa: F401
from database.models.demo import (  # noqa: F401
    Censo2022EntornoUrbanoRadio,
    Censo2022EstratificacionRadio,
    Censo2022HogarIndicadoresRadio,
    Censo2022IndicadoresPersonasRadio,
    Censo2022Radio,
    Censo2022TransporteRadio,
)
from database.models.overture import Building, Place  # noqa: F401
from database.models.meta import Snapshot  # noqa: F401
from database.models.h3 import Cell, CellGeoEntity, CellNeighbor, CellRadioShare  # noqa: F401
from database.models.feat import H3Buildings, H3Census, H3Pois, H3Population  # noqa: F401
from database.models.dim import CensusVariable, PoiCategory  # noqa: F401
from database.seeds import census_variable_seed, poi_category_seed


GEO_ENTITY_TYPES = [
    (0, "WORLD", None, "Raiz - unico tipo con parent_id NULL"),
    (1, "COUNTRY", 0, "Pais"),
    (2, "PROVINCE", 1, "Provincia"),
    (3, "DEPARTMENT", 2, "Departamento / partido"),
    (4, "LOCALITY", 3, "Localidad"),
    (5, "RADIO_CENSAL", 3, "Radio censal (INDEC)"),
]


def init_db():
    print("Inicializando base de datos...")
    engine = get_engine()

    print("  Creando extension postgis...")
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        conn.commit()

    # postgis_raster: no la usa el pipeline directamente, pero h3_postgis la
    # declara como prerrequisito (funciones que devuelven geometry a partir
    # de celdas H3 se apoyan en tipos de postgis_raster). Se crea explicita
    # en vez de instalar h3_postgis con CASCADE para que la dependencia quede
    # visible en el codigo en vez de resolverse en silencio.
    print("  Creando extension postgis_raster...")
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis_raster"))
        conn.commit()

    # H3: indice espacial hexagonal usado por el refactor de la capa H3
    # (docs/ARQUITECTURA_H3.md). "h3" trae los tipos/funciones base (celdas,
    # jerarquia, vecindad); "h3_postgis" agrega la integracion con tipos
    # geometry de PostGIS (h3_cell_to_boundary -> geometry, etc), que hace
    # falta para persistir geom/centroid en h3.cell (Fase 2). Depende de
    # postgis, por eso va despues. Aditivo: nada del pipeline actual la usa
    # todavia.
    print("  Creando extension h3...")
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS h3"))
        conn.commit()

    print("  Creando extension h3_postgis...")
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS h3_postgis"))
        conn.commit()

    # dim: catalogos (census_variable, poi_category). mart: capa de consumo
    # (mart.v_h3_poi_features / mart.h3_features, creadas por los SQL de
    # etl/h3/ -- no tienen modelo, pero el schema tiene que existir antes).
    print("  Creando schemas (sys, geo, demo, overture, meta, h3, feat, dim, mart)...")
    with engine.connect() as conn:
        for schema in ["sys", "geo", "demo", "overture", "meta", "h3", "feat", "dim", "mart"]:
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        conn.commit()

    print("  Creando tablas...")
    Base.metadata.create_all(engine)

    # Catalogos dim.*: los necesita etl/run_pipeline.py antes del primer paso
    # (features_censo.py lee dim.census_variable; 02_join_buildings_places.sql
    # lee dim.poi_category). UPSERT desde database/seeds/data/*.json.
    print("  Sembrando dim.census_variable...")
    print(f"    {census_variable_seed.seed(engine)} filas (upsert).")
    print("  Sembrando dim.poi_category...")
    print(f"    {poi_category_seed.seed(engine)} filas (upsert).")

    print("  Sembrando geo_entity_type...")
    session = get_session()
    try:
        if session.query(GeoEntityType).count() == 0:
            session.add_all([
                GeoEntityType(id=i, name=n, parent_id=p, description=d)
                for i, n, p, d in GEO_ENTITY_TYPES
            ])
            session.commit()
            print(f"    {len(GEO_ENTITY_TYPES)} tipos insertados.")

            trace = Trace(source_system="DB_INIT", created_by="database/init_db.py")
            session.add(trace)
            session.flush()

            world = GeoEntity(
                name="World",
                normalized_name="WORLD",
                type_id=0,
                parent_id=None,
                code="WORLD",
                source="DB_INIT",
                geom=None,
                trace_id=trace.id,
            )
            session.add(world)
            session.commit()
            print(f"    Entidad raiz WORLD creada (id={world.id}).")
        else:
            print("    Ya existen tipos. Nada que hacer.")
    except Exception as e:
        session.rollback()
        print(f"ERROR sembrando tipos: {e}")
        raise
    finally:
        session.close()

    print("Base inicializada correctamente.")


if __name__ == "__main__":
    init_db()
