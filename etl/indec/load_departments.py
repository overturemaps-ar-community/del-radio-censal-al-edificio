"""Carga los departamentos del area desde los datos de INDEC (parquet o shapefile).

Con el parquet nacional, los departamentos que no existian en 2010 (comunas de
CABA, Lezama, Tolhuin, etc.) traen la union de sus radios como geometria; ver
scripts/preparar_indec_nacional.py.

Uso:
    python etl/indec/load_departments.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import area
from database.connection.database import get_session
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import create_trace_entry, normalize_text, to_multipolygon_wkt
from etl.indec import fuente


def main():
    codigos = area.actual().departamentos
    print(f"  Leyendo {fuente.origen('departamentos').name}...")
    gdf = fuente.leer("departamentos", codigos)
    faltan = set(codigos) - set(gdf["dpto"])
    if faltan:
        raise ValueError(f"No se encontraron los departamentos {sorted(faltan)} en los datos del INDEC.")

    session = get_session()
    try:
        type_province = session.query(GeoEntityType).filter_by(name="PROVINCE").one()
        type_department = session.query(GeoEntityType).filter_by(name="DEPARTMENT").one()

        trace = create_trace_entry(
            session,
            source_system="INDEC Departamentos 2010",
            created_by="etl/indec/load_departments.py",
        )

        loaded = skipped = 0
        for _, row in gdf.iterrows():
            code = row["dpto"]
            name = row["NOMBRE"]
            province_code = str(row["IDPROV"]).zfill(2)

            province = (
                session.query(GeoEntity)
                .filter_by(type_id=type_province.id, code=province_code)
                .one_or_none()
            )
            if not province:
                print(f"  Provincia {province_code} no encontrada para {name}. Se omite.")
                continue

            existing = (
                session.query(GeoEntity)
                .filter_by(type_id=type_department.id, parent_id=province.id, code=code)
                .one_or_none()
            )
            if existing:
                skipped += 1
                continue

            department = GeoEntity(
                name=name,
                normalized_name=normalize_text(name),
                type_id=type_department.id,
                parent_id=province.id,
                code=code,
                source=(
                    "INDEC_RADIOS_CENSO_2022"
                    if row.get("fuente") == "radios_censo2022"
                    else "INDEC_DEPARTAMENTOS_2010"
                ),
                geom=to_multipolygon_wkt(row["geometry"]),
                trace_id=trace.id,
            )
            session.add(department)
            session.flush()
            loaded += 1
            print(f"  {name} (codigo {code}) -> geo_entity.id={department.id}")

        session.commit()
        print(f"Departamentos: {loaded} insertados, {skipped} ya existian.")

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
