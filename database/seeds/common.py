"""Carga y exportacion de los catalogos dim.* desde/hacia JSON.

Los JSON de database/seeds/data/ son la fuente de verdad versionada en git de
dim.census_variable y dim.poi_category. database/init_db.py los carga en cada
corrida con UPSERT (INSERT ... ON CONFLICT DO UPDATE): reclasificar una
variable o una categoria es editar el JSON y volver a correr init_db.py.

Si se reclasifica algo directamente en la base (UPDATE a mano), correr
database/seeds/export_dim.py para volcar el cambio al JSON -- si no, la
proxima corrida de init_db.py lo pisaria con el valor del JSON.
"""

import json
from decimal import Decimal
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert

DATA_DIR = Path(__file__).parent / "data"


def leer_json(nombre_archivo: str) -> list:
    """Lee un JSON de database/seeds/data/. parse_float=Decimal para que los
    numeric (ej. cobertura_pct = 76.0) entren a la base sin perder precision."""
    ruta = DATA_DIR / nombre_archivo
    if not ruta.exists():
        raise FileNotFoundError(f"No se encuentra el seed {ruta}")
    with open(ruta, encoding="utf-8") as f:
        return json.load(f, parse_float=Decimal)


def upsert(engine, modelo, filas: list) -> int:
    """INSERT ... ON CONFLICT (PK) DO UPDATE de todas las columnas no-PK.
    No borra filas que esten en la base y no en el JSON (nunca destructivo)."""
    if not filas:
        raise ValueError(f"Seed vacio para {modelo.__table__.fullname}")
    tabla = modelo.__table__
    pk = [c.name for c in tabla.primary_key.columns]
    stmt = insert(tabla).values(filas)
    stmt = stmt.on_conflict_do_update(
        index_elements=pk,
        set_={c.name: stmt.excluded[c.name] for c in tabla.columns if c.name not in pk},
    )
    with engine.begin() as conn:
        conn.execute(stmt)
    return len(filas)


def _a_json(valor):
    if isinstance(valor, Decimal):
        return float(valor)
    return valor


def exportar(engine, modelo, nombre_archivo: str) -> int:
    """Vuelca la tabla a su JSON (una fila por linea, ordenada por PK)."""
    tabla = modelo.__table__
    columnas = [c.name for c in tabla.columns]
    pk = [c.name for c in tabla.primary_key.columns]
    with engine.connect() as conn:
        filas = conn.execute(tabla.select().order_by(*[tabla.c[k] for k in pk])).mappings().all()
    lineas = [
        json.dumps({c: _a_json(f[c]) for c in columnas}, ensure_ascii=False)
        for f in filas
    ]
    with open(DATA_DIR / nombre_archivo, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(lineas) + "\n]\n")
    return len(filas)
