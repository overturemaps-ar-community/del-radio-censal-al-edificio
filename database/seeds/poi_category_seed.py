"""Seed de dim.poi_category (713 categorias de overture.places en Mar del Plata).

Datos: database/seeds/data/poi_category.json. Lo llama database/init_db.py;
tambien corre suelto:
    python database/seeds/poi_category_seed.py

uso_dasimetrico define que POIs excluyen un edificio del analisis
(etl/overture/02_join_buildings_places.sql): 'institucional_duro' siempre,
'comercio_completo' solo en edificios bajos.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from database.models.dim import PoiCategory
from database.seeds.common import leer_json, upsert

ARCHIVO = "poi_category.json"


def seed(engine) -> int:
    # borrar_sobrantes: el JSON es el catalogo completo de la taxonomia
    # vigente; las categorias de releases anteriores no deben quedar en la base.
    return upsert(engine, PoiCategory, leer_json(ARCHIVO), borrar_sobrantes=True)


if __name__ == "__main__":
    from database.connection.database import get_engine

    print(f"dim.poi_category: {seed(get_engine())} filas (upsert).")
