"""Con la base levantada: los modelos coinciden con las tablas reales."""

import pytest
from sqlalchemy import inspect

import database.init_db  # noqa: F401
from database.models.base import Base

pytestmark = pytest.mark.db


def test_columnas_y_nulabilidad_iguales_a_la_base(engine):
    insp = inspect(engine)
    for tabla in Base.metadata.sorted_tables:
        reales = insp.get_columns(tabla.name, schema=tabla.schema)
        assert reales, f"{tabla.fullname} no existe en la base"
        modelo = [(c.name, c.nullable) for c in tabla.columns]
        base = [(c["name"], c["nullable"]) for c in reales]
        assert modelo == base, tabla.fullname


def test_catalogos_iguales_a_la_base(engine, capsys):
    from database.seeds import verificar_dim

    with pytest.raises(SystemExit) as fin:
        verificar_dim.main()
    salida = capsys.readouterr().out
    assert fin.value.code == 0, salida
    assert salida.count("IGUALES") == 2, salida
