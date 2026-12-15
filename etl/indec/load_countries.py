"""Carga Argentina como GeoEntity de tipo COUNTRY.

La geometria queda en NULL: este proyecto no necesita el poligono del pais,
solo el nodo de la jerarquia del que cuelga la provincia.

Uso:
    python etl/indec/load_countries.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.connection.database import get_session
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import create_trace_entry, normalize_text


def main():
    session = get_session()
    try:
        country_type = session.query(GeoEntityType).filter_by(name="COUNTRY").one()
        world = session.query(GeoEntity).filter_by(type_id=0, code="WORLD").one()

        existing = (
            session.query(GeoEntity)
            .filter_by(type_id=country_type.id, code="AR")
            .one_or_none()
        )
        if existing:
            print(f"Argentina ya existe (id={existing.id}). Nada que hacer.")
            return

        trace = create_trace_entry(
            session,
            source_system="INDEC",
            created_by="etl/indec/load_countries.py",
        )

        country = GeoEntity(
            name="Argentina",
            normalized_name=normalize_text("Argentina"),
            type_id=country_type.id,
            parent_id=world.id,
            code="AR",
            source="MANUAL",
            geom=None,
            trace_id=trace.id,
        )
        session.add(country)
        session.commit()

        print(f"Argentina cargada (id={country.id}).")

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
