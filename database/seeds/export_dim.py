"""Exporta dim.census_variable y dim.poi_category de la base a sus JSON.

Usarlo despues de reclasificar algo directamente en la base, para que el
cambio quede en git y no lo pise la proxima corrida de init_db.py.

Uso:
    python database/seeds/export_dim.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from database.connection.database import get_engine
from database.models.dim import CensusVariable, PoiCategory
from database.seeds.common import exportar


def main():
    engine = get_engine()
    n = exportar(engine, CensusVariable, "census_variable.json")
    print(f"dim.census_variable -> data/census_variable.json ({n} filas)")
    n = exportar(engine, PoiCategory, "poi_category.json")
    print(f"dim.poi_category    -> data/poi_category.json ({n} filas)")


if __name__ == "__main__":
    main()
