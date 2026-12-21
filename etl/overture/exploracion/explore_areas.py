"""Explora la distribucion de areas de footprint de Overture Buildings, para calibrar
config.AREA_MIN_M2 / AREA_MAX_M2 con datos reales antes de correr el filtro de ruido.

Uso:
    python etl/overture/exploracion/explore_areas.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from sqlalchemy import text

import area
import config
from database.connection.database import get_engine


QUERY = """
WITH areas AS (
    SELECT ST_Area(ST_Transform(geom, :srid_metrico)) AS area_m2
    FROM overture.buildings
)
SELECT
    count(*)                                                    AS total,
    round(min(area_m2)::numeric, 1)                             AS minimo,
    round(percentile_cont(0.01) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p01,
    round(percentile_cont(0.05) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p05,
    round(percentile_cont(0.25) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p25,
    round(percentile_cont(0.50) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS mediana,
    round(percentile_cont(0.75) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p75,
    round(percentile_cont(0.95) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p95,
    round(percentile_cont(0.99) WITHIN GROUP (ORDER BY area_m2)::numeric, 1) AS p99,
    round(max(area_m2)::numeric, 1)                             AS maximo
FROM areas;
"""

TRAMOS = """
WITH areas AS (
    SELECT ST_Area(ST_Transform(geom, :srid_metrico)) AS area_m2
    FROM overture.buildings
)
SELECT
    CASE
        WHEN area_m2 <   10 THEN 'a) menos de 10 m2'
        WHEN area_m2 <   20 THEN 'b) 10-20 m2'
        WHEN area_m2 <   50 THEN 'c) 20-50 m2'
        WHEN area_m2 <  100 THEN 'd) 50-100 m2'
        WHEN area_m2 <  300 THEN 'e) 100-300 m2'
        WHEN area_m2 < 1000 THEN 'f) 300-1000 m2'
        WHEN area_m2 < 5000 THEN 'g) 1000-5000 m2'
        ELSE                     'h) mas de 5000 m2'
    END AS tramo,
    count(*) AS edificios,
    round(100.0 * count(*) / SUM(count(*)) OVER (), 2) AS porcentaje
FROM areas
GROUP BY 1
ORDER BY 1;
"""


def main():
    engine = get_engine()
    with engine.connect() as conn:
        print("=" * 60)
        print(f"Distribucion de area de footprint - {area.actual().departamento_nombre}")
        print("=" * 60)

        row = conn.execute(text(QUERY), {"srid_metrico": area.actual().epsg_metrico}).one()
        print(f"\nTotal de edificios: {row.total:,}")
        print(f"  minimo   {row.minimo:>12} m2")
        print(f"  p01      {row.p01:>12} m2")
        print(f"  p05      {row.p05:>12} m2")
        print(f"  p25      {row.p25:>12} m2")
        print(f"  mediana  {row.mediana:>12} m2")
        print(f"  p75      {row.p75:>12} m2")
        print(f"  p95      {row.p95:>12} m2")
        print(f"  p99      {row.p99:>12} m2")
        print(f"  maximo   {row.maximo:>12} m2")

        print("\nPor tramos:")
        for t in conn.execute(text(TRAMOS), {"srid_metrico": area.actual().epsg_metrico}).all():
            print(f"  {t.tramo:<22} {t.edificios:>8,}  ({t.porcentaje:>5}%)")

        print("\nUmbrales actuales en config.py:")
        print(f"  AREA_MIN_M2 = {config.AREA_MIN_M2}")
        print(f"  AREA_MAX_M2 = {config.AREA_MAX_M2}")
        print("\nAjustar config.py si estos cortes no se condicen con la distribucion.")


if __name__ == "__main__":
    main()
