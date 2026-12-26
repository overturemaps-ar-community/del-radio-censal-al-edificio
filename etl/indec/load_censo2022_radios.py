"""Carga los radios censales de los departamentos del area (Censo 2022 INDEC).

Inserta en dos tablas:
  1. geo.geo_entity      -> el radio como entidad geografica (tipo RADIO_CENSAL)
  2. demo.censo2022_radio -> los datos demograficos, incluido p_total

Uso:
    python etl/indec/load_censo2022_radios.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import area
from database.connection.database import get_session
from database.models.demo import Censo2022Radio
from database.models.geo import GeoEntity, GeoEntityType
from etl.commons import (
    create_trace_entry,
    normalize_text,
    registrar_snapshot,
    safe_float,
    safe_int,
    to_multipolygon_wkt,
)
from etl.indec import fuente


def main():
    codigos = area.actual().departamentos
    radios = area.actual().radios
    print(f"Leyendo {fuente.origen('censo').name}...")
    gdf = fuente.leer("censo", codigos, radios=radios or None)
    print(f"  {len(gdf)} radios de {len(codigos)} departamento(s).")
    sin_radios = set(codigos) - set(gdf["dpto"])
    if sin_radios:
        raise ValueError(f"Departamentos sin radios en el censo: {sorted(sin_radios)}")
    if radios and len(gdf) != len(set(radios)):
        faltan = sorted(set(radios) - set(gdf["REDCODE"]))
        raise ValueError(f"{len(faltan)} radios del area no estan en el censo: {faltan[:5]}...")

    session = get_session()
    try:
        type_department = session.query(GeoEntityType).filter_by(name="DEPARTMENT").one()
        type_radio = session.query(GeoEntityType).filter_by(name="RADIO_CENSAL").one()

        departamento_por_codigo = {
            d.code: d
            for d in session.query(GeoEntity)
            .filter(GeoEntity.type_id == type_department.id, GeoEntity.code.in_(codigos))
            .all()
        }
        faltan = set(codigos) - set(departamento_por_codigo)
        if faltan:
            raise ValueError(
                f"No existen los departamentos {sorted(faltan)} en la base. "
                f"Correr primero load_departments.py"
            )

        trace = create_trace_entry(
            session,
            source_system="INDEC Censo 2022",
            created_by="etl/indec/load_censo2022_radios.py",
        )

        # El snapshot de esta carga se registra recien cuando aparece la
        # primera fila NUEVA (ver el loop), una unica vez -- todas las filas
        # nuevas de esta corrida comparten el mismo snapshot_id. Si la base ya
        # tenia todo cargado (facts_loaded = 0) no se registra ningun snapshot
        # nuevo: antes se registraba uno en cada corrida aunque no cargara
        # nada, y el snapshot vigente de 'censo2022' cambiaba sin que el dato
        # cambiara. Las filas ya existentes (facts_skipped) no se tocan:
        # conservan el snapshot_id de cuando se cargaron por primera vez.
        snapshot = None

        radios_loaded = radios_skipped = facts_loaded = facts_skipped = 0

        for _, row in gdf.iterrows():
            redcode = str(row.get("REDCODE", "")).strip()
            if not redcode:
                continue

            existing = (
                session.query(GeoEntity)
                .filter_by(type_id=type_radio.id, code=redcode)
                .one_or_none()
            )

            if existing:
                radio = existing
                radios_skipped += 1
            else:
                radio = GeoEntity(
                    name=f"Radio {redcode}",
                    normalized_name=normalize_text(f"Radio {redcode}"),
                    type_id=type_radio.id,
                    parent_id=departamento_por_codigo[row["dpto"]].id,
                    code=redcode,
                    source="INDEC_CENSO_2022",
                    geom=to_multipolygon_wkt(row["geometry"]),
                    trace_id=trace.id,
                )
                session.add(radio)
                session.flush()
                radios_loaded += 1

            year = safe_int(row.get("ANO", 2022)) or 2022
            gender = safe_int(row.get("SEXO", 1)) or 1

            existing_fact = (
                session.query(Censo2022Radio)
                .filter_by(radio_geo_entity_id=radio.id, year=year, gender=gender)
                .one_or_none()
            )
            if existing_fact:
                facts_skipped += 1
                continue

            if snapshot is None:
                snapshot = registrar_snapshot(
                    session,
                    dataset="censo2022",
                    source_version="censo2022",
                    notas="etl/indec/load_censo2022_radios.py",
                )

            session.add(Censo2022Radio(
                radio_geo_entity_id=radio.id,
                year=year,
                gender=gender,
                p_total=safe_int(row.get("P_TOTAL")),
                radios_pob=safe_int(row.get("RADIOS_POB")),
                employed=safe_int(row.get("OCUPADOS")),
                unemployed=safe_int(row.get("DESOCUPADO")),
                inactive=safe_int(row.get("INACTIVOS")),
                active=safe_int(row.get("ACTIVOS")),
                households=safe_int(row.get("RADIOS_HOG")),
                surface_area=safe_float(row.get("RADIOS_SUP")),
                lat=safe_float(row.get("RADIOS_LAT")),
                lon=safe_float(row.get("RADIOS_LON")),
                snapshot_id=snapshot.id,
            ))
            facts_loaded += 1

        session.commit()

        total_pob = (
            session.query(Censo2022Radio)
            .join(GeoEntity, GeoEntity.id == Censo2022Radio.radio_geo_entity_id)
            .filter(GeoEntity.parent_id.in_([d.id for d in departamento_por_codigo.values()]))
            .with_entities(Censo2022Radio.p_total)
            .all()
        )
        suma = sum(p[0] for p in total_pob if p[0] is not None)

        print(
            f"Radios: {radios_loaded} insertados, {radios_skipped} ya existian. "
            f"Datos censales: {facts_loaded} insertados, {facts_skipped} ya existian."
        )
        print(f"Poblacion total cargada para {area.actual().nombre}: {suma:,} habitantes.")
        if snapshot is None:
            print("Sin filas nuevas: no se registro un snapshot nuevo de 'censo2022' "
                  "(se mantiene el vigente).")
        else:
            print(f"Snapshot registrado: censo2022 (id={snapshot.id}).")

    except Exception as e:
        session.rollback()
        print(f"ERROR: {e}")
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
