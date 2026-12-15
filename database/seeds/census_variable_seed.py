"""Seed de dim.census_variable (174 variables de las 6 tablas demo.censo2022_*).

Datos: database/seeds/data/census_variable.json. Lo llama database/init_db.py;
tambien corre suelto:
    python database/seeds/census_variable_seed.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from database.models.dim import CensusVariable
from database.seeds.common import leer_json, upsert

ARCHIVO = "census_variable.json"


def seed(engine) -> int:
    return upsert(engine, CensusVariable, leer_json(ARCHIVO))


if __name__ == "__main__":
    from database.connection.database import get_engine

    print(f"dim.census_variable: {seed(get_engine())} filas (upsert).")
