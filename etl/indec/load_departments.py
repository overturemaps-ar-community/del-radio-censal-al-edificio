"""Carga el partido de General Pueyrredon desde el shapefile de INDEC.

Uso:
    python etl/indec/load_departments.py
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
    shapefile = config.indec_path("Departamentos_2010/Departamentos_2010.shp")
    if not shapefile.exists():
        raise FileNotFoundError(
            f"No se encuentra {shapefile}\n"
            f"Correr primero: bash scripts/descargar_datos.sh"
        )

    gdf = gpd.read_file(shapefile)
    gdf = gdf[gdf["CODIGO"].astype(str) == area.actual().departamento_codigo]
    if gdf.empty:
        raise ValueError(
            f"No se encontro el departamento con CODIGO={area.actual().departamento_codigo} "
            f"en el shapefile. Revisar area.actual().departamento_codigo."
        )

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
            code = str(row["CODIGO"])
            name = row["NOMBRE"]
            province_code = str(row["IDPROV"])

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
                source="INDEC_DEPARTAMENTOS_2010",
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
