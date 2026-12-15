"""Compara los JSON de database/seeds/data/ contra dim.* en la base (solo lectura).

Calcula un checksum MD5 por tabla de los dos lados con exactamente el mismo
formato de fila, y si difieren, lista las filas distintas. No escribe nada.
Correrlo antes de init_db.py cuando haya dudas de si el JSON y la base estan
sincronizados (init_db.py hace UPSERT: el JSON pisa a la base).

Uso:
    python database/seeds/verificar_dim.py
"""

import hashlib
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from sqlalchemy import text

from database.connection.database import get_engine
from database.seeds.common import leer_json

TABLAS = [
    ("dim.census_variable", "census_variable.json",
     ["tabla_origen", "codigo", "universo", "grupo", "aditiva", "descripcion",
      "notas", "cobertura_pct", "incluida_h3_census"],
     ["tabla_origen", "codigo"]),
    ("dim.poi_category", "poi_category.json",
     ["category_primary", "grupo", "subgrupo", "uso_dasimetrico", "descripcion",
      "notas", "poi_count_referencia"],
     ["category_primary"]),
]


def _fmt(valor):
    if valor is None:
        return "<NULL>"
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return str(valor)


def _filas_json(archivo, columnas, pk):
    filas = leer_json(archivo)
    filas.sort(key=lambda f: tuple(f[k].encode() for k in pk))
    return {tuple(f[k] for k in pk): "|".join(_fmt(f[c]) for c in columnas) for f in filas}


def _filas_base(conn, tabla, columnas, pk):
    exprs = ", ".join(
        f"coalesce({c}::text, '<NULL>')" for c in columnas
    )
    orden = ", ".join(f'{k} COLLATE "C"' for k in pk)
    filas = conn.execute(text(
        f"SELECT {', '.join(pk)}, concat_ws('|', {exprs}) FROM {tabla} ORDER BY {orden}"
    )).all()
    return {tuple(f[:len(pk)]): f[len(pk)] for f in filas}


def _md5(diccionario):
    return hashlib.md5("\n".join(diccionario[k] for k in sorted(diccionario, key=lambda t: tuple(x.encode() for x in t))).encode()).hexdigest()


def main():
    engine = get_engine()
    ok = True
    with engine.connect() as conn:
        for tabla, archivo, columnas, pk in TABLAS:
            js = _filas_json(archivo, columnas, pk)
            bd = _filas_base(conn, tabla, columnas, pk)
            iguales = _md5(js) == _md5(bd)
            print(f"{tabla:<22} json={len(js):>4} filas  base={len(bd):>4} filas  "
                  f"{'IGUALES' if iguales else 'DISTINTOS'}")
            if not iguales:
                ok = False
                for k in sorted(set(js) | set(bd)):
                    if js.get(k) != bd.get(k):
                        print(f"   {k}:\n     json: {js.get(k)}\n     base: {bd.get(k)}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
