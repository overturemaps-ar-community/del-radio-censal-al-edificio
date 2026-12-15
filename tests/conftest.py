"""Configuracion de pytest.

Dos tipos de tests:
- sin marca: no necesitan base de datos (corren en la integracion continua);
- @pytest.mark.db: comparan contra la base levantada con `make build`. Si la
  base no responde, se saltean.

    pytest                 # todos (los de base se saltean si no hay base)
    pytest -m "not db"     # solo los que no necesitan base
"""

import os
import sys

import pytest

RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, RAIZ)


def pytest_configure(config):
    config.addinivalue_line("markers", "db: necesita la base levantada (make build)")


@pytest.fixture(scope="session")
def engine():
    """Engine contra la base del proyecto, o skip si no esta disponible."""
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from dotenv import load_dotenv

    load_dotenv(os.path.join(RAIZ, ".env"))
    if not os.getenv("POSTGRES_PASSWORD"):
        pytest.skip("sin .env: no hay base para comparar")
    from database.connection.database import get_database_url

    eng = sqlalchemy.create_engine(get_database_url(), connect_args={"connect_timeout": 3})
    try:
        with eng.connect() as conn:
            conn.execute(sqlalchemy.text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"la base no responde: {exc.__class__.__name__}")
    return eng
