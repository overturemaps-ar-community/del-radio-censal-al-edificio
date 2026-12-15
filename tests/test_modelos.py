"""Los modelos compilan a DDL de Postgres y sus schemas los crea init_db.py."""

import re
from pathlib import Path

from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

import database.init_db  # noqa: F401  (registra todos los modelos en Base.metadata)
from database.models.base import Base

RAIZ = Path(__file__).resolve().parent.parent


def test_ddl_compila():
    tablas = Base.metadata.sorted_tables
    assert len(tablas) >= 20
    for tabla in tablas:
        CreateTable(tabla).compile(dialect=postgresql.dialect())


def test_schemas_creados_por_init_db():
    codigo = (RAIZ / "database" / "init_db.py").read_text()
    lista = re.search(r"for schema in \[([^\]]*)\]", codigo).group(1)
    creados = set(re.findall(r'"([a-z0-9_]+)"', lista))
    usados = {t.schema for t in Base.metadata.sorted_tables}
    assert usados <= creados, usados - creados
