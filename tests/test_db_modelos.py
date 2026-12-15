"""Con la base levantada: los modelos coinciden con las tablas reales."""

import re
from pathlib import Path

import pytest
from sqlalchemy import inspect

import database.init_db  # noqa: F401
from database.models.base import Base

pytestmark = pytest.mark.db

RAIZ = Path(__file__).resolve().parent.parent
_ADD_COLUMN = re.compile(
    r"ALTER\s+TABLE\s+([a-z0-9_]+\.[a-z0-9_]+)\s+ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z0-9_]+)",
    re.IGNORECASE,
)


def _columnas_agregadas_por_el_pipeline():
    """{tabla: {columnas}} declaradas con ALTER TABLE ... ADD COLUMN en etl/**/*.sql."""
    agregadas = {}
    for sql in (RAIZ / "etl").rglob("*.sql"):
        for tabla, columna in _ADD_COLUMN.findall(sql.read_text()):
            agregadas.setdefault(tabla.lower(), set()).add(columna.lower())
    return agregadas


def test_columnas_y_nulabilidad_iguales_a_la_base(engine):
    """Las columnas del modelo son las primeras de la tabla real, en el mismo
    orden y con la misma nulabilidad. Las que siguen solo pueden ser las que
    agrega el pipeline con ALTER TABLE ... ADD COLUMN (por ejemplo, las de
    overture.buildings que calculan los pasos 01-05)."""
    insp = inspect(engine)
    agregadas = _columnas_agregadas_por_el_pipeline()
    for tabla in Base.metadata.sorted_tables:
        reales = insp.get_columns(tabla.name, schema=tabla.schema)
        assert reales, f"{tabla.fullname} no existe en la base"
        modelo = [(c.name, c.nullable) for c in tabla.columns]
        base = [(c["name"], c["nullable"]) for c in reales]
        assert base[: len(modelo)] == modelo, tabla.fullname
        extra = {nombre for nombre, _ in base[len(modelo):]}
        no_declaradas = extra - agregadas.get(tabla.fullname, set())
        assert not no_declaradas, f"{tabla.fullname}: columnas sin modelo ni ADD COLUMN: {no_declaradas}"


def test_catalogos_iguales_a_la_base(engine, capsys):
    from database.seeds import verificar_dim

    with pytest.raises(SystemExit) as fin:
        verificar_dim.main()
    salida = capsys.readouterr().out
    assert fin.value.code == 0, salida
