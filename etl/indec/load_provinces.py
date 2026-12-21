"""Carga la provincia de Buenos Aires desde el shapefile de INDEC.

Uso:
    python etl/indec/load_provinces.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import geopandas as gpd

import area
import config
from database.connection.database import get_session
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import create_trace_entry, normalize_text, to_multipolygon_wkt


def main():
    shapefile = config.indec_path("Provincias_2010/Provincias_2010.shp")
    if not shapefile.exists():
        raise FileNotFoundError(
            f"No se encuentra {shapefile}\n"
            f"Correr primero: bash scripts/descargar_datos.sh"
        )

    gdf = gpd.read_file(shapefile)
    gdf = gdf[gdf["CODIGO"].astype(str) == area.actual().provincia_codigo]
    if gdf.empty:
        raise ValueError(
            f"No se encontro la provincia con CODIGO={area.actual().provincia_codigo} "
            f"en el shapefile. Revisar area.actual().provincia_codigo."
        )

    session = get_session()
    try:
        type_country = session.query(GeoEntityType).filter_by(name="COUNTRY").one()
        type_province = session.query(GeoEntityType).filter_by(name="PROVINCE").one()
        country = session.query(GeoEntity).filter_by(type_id=type_country.id, code="AR").one()

        trace = create_trace_entry(
            session,
            source_system="INDEC Provincias 2010",
            created_by="etl/indec/load_provinces.py",
        )

        loaded = skipped = 0
        for _, row in gdf.iterrows():
            code = str(row["CODIGO"])
            name = row["NOMBRE"]

            existing = (
                session.query(GeoEntity)
                .filter_by(type_id=type_province.id, parent_id=country.id, code=code)
                .one_or_none()
            )
            if existing:
                skipped += 1
                continue

            session.add(GeoEntity(
                name=name,
                normalized_name=normalize_text(name),
                type_id=type_province.id,
                parent_id=country.id,
                code=code,
                source="INDEC_PROVINCIAS_2010",
                geom=to_multipolygon_wkt(row["geometry"]),
                trace_id=trace.id,
            ))
            loaded += 1

        session.commit()
        print(f"Provincias: {loaded} insertadas, {skipped} ya existian.")

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
