"""Explora, con la metrica de cobertura agregada, si un footprint de GBA ya
esta representado en Overture.

Para cada edificio de GBA se calcula que fraccion de su propia area queda
cubierta por la union de todos los overture.buildings (fuente='overture')
que lo tocan. No fija ningun umbral: imprime la distribucion real para elegir
el corte con dato (config.GBA_COBERTURA_THRESHOLD).

Prerrequisito: etl/gba/load_gba.py ya corrido.

Uso:
    python etl/gba/exploracion/explore_cobertura_solapamiento.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from sqlalchemy import text

import area
from database.connection.database import get_engine


BUILD_COVERAGE_TABLE = """
DROP TABLE IF EXISTS tmp_gba_cobertura;

CREATE TEMP TABLE tmp_gba_cobertura AS
WITH candidatos AS (
    SELECT
        g.gba_id,
        b.geom AS geom_overture
    FROM gba.buildings g
    JOIN overture.buildings b
      ON b.fuente = 'overture'
     AND ST_Intersects(g.geom, b.geom)
),
agregado AS (
    SELECT
        gba_id,
        ST_Union(geom_overture) AS union_overture
    FROM candidatos
    GROUP BY gba_id
)
SELECT
    g.gba_id,
    CASE WHEN a.union_overture IS NULL THEN NULL ELSE true END AS tiene_overlap,
    ST_Area(ST_Transform(ST_Intersection(g.geom, a.union_overture), :srid_metrico))
        / NULLIF(ST_Area(ST_Transform(g.geom, :srid_metrico)), 0) AS cobertura
FROM gba.buildings g
LEFT JOIN agregado a ON a.gba_id = g.gba_id;

CREATE INDEX ON tmp_gba_cobertura (gba_id);
ANALYZE tmp_gba_cobertura;
"""

RESUMEN_GENERAL = """
SELECT
    count(*)                                       AS total_gba,
    count(*) FILTER (WHERE tiene_overlap)          AS con_algun_overlap,
    count(*) FILTER (WHERE tiene_overlap IS NULL)  AS sin_ningun_overlap
FROM tmp_gba_cobertura;
"""

PERCENTILES_COBERTURA = """
SELECT
    count(*)                                                                    AS con_overlap,
    round(min(cobertura)::numeric, 3)                                           AS minimo,
    round(percentile_cont(0.05) WITHIN GROUP (ORDER BY cobertura)::numeric, 3)  AS p05,
    round(percentile_cont(0.25) WITHIN GROUP (ORDER BY cobertura)::numeric, 3)  AS p25,
    round(percentile_cont(0.50) WITHIN GROUP (ORDER BY cobertura)::numeric, 3)  AS mediana,
    round(percentile_cont(0.75) WITHIN GROUP (ORDER BY cobertura)::numeric, 3)  AS p75,
    round(percentile_cont(0.95) WITHIN GROUP (ORDER BY cobertura)::numeric, 3)  AS p95,
    round(max(cobertura)::numeric, 3)                                           AS maximo
FROM tmp_gba_cobertura
WHERE tiene_overlap;
"""

TRAMOS_COBERTURA = """
SELECT
    CASE
        WHEN tiene_overlap IS NULL THEN 'a) sin ningun overlap (ST_Intersects vacio)'
        WHEN cobertura <  0.10     THEN 'b) 0.00-0.10'
        WHEN cobertura <  0.30     THEN 'c) 0.10-0.30'
        WHEN cobertura <  0.50     THEN 'd) 0.30-0.50'
        WHEN cobertura <  0.70     THEN 'e) 0.50-0.70'
        WHEN cobertura <  0.80     THEN 'f) 0.70-0.80'
        WHEN cobertura <  0.90     THEN 'g) 0.80-0.90'
        WHEN cobertura <  0.95     THEN 'h) 0.90-0.95'
        ELSE                            'i) 0.95-1.00'
    END AS tramo,
    count(*) AS edificios_gba,
    round(100.0 * count(*) / SUM(count(*)) OVER (), 2) AS porcentaje
FROM tmp_gba_cobertura
GROUP BY 1
ORDER BY 1;
"""

SENSIBILIDAD_CORTES = """
SELECT
    corte,
    count(*) FILTER (
        WHERE tiene_overlap IS NULL OR cobertura < corte
    ) AS candidatos_a_faltante
FROM tmp_gba_cobertura, (VALUES (0.50), (0.60), (0.70), (0.80), (0.90), (0.95)) AS c(corte)
GROUP BY corte
ORDER BY corte;
"""


def main():
    engine = get_engine()

    print("=" * 70)
    print(f"Cobertura agregada Overture x GBA - {area.actual().departamento_nombre}")
    print("=" * 70)
    print("\nConstruyendo cobertura (ST_Intersects + ST_Union + interseccion)...")
    print("puede tardar unos minutos.")

    with engine.begin() as conn:
        conn.execute(text(BUILD_COVERAGE_TABLE), {"srid_metrico": area.actual().epsg_metrico})

        resumen = conn.execute(text(RESUMEN_GENERAL)).one()
        print(f"\nTotal edificios GBA:                    {resumen.total_gba:,}")
        print(f"  con al menos un overlap en Overture:  {resumen.con_algun_overlap:,}")
        print(f"  sin NINGUN overlap:                   {resumen.sin_ningun_overlap:,}"
              f"  <- 'faltantes' sin ambiguedad, cualquier umbral los incluye")

        print("\nDistribucion de cobertura (solo los que SI tienen overlap):")
        p = conn.execute(text(PERCENTILES_COBERTURA)).one()
        print(f"  con overlap   {p.con_overlap:>10,}")
        print(f"  minimo        {p.minimo:>10}")
        print(f"  p05           {p.p05:>10}")
        print(f"  p25           {p.p25:>10}")
        print(f"  mediana       {p.mediana:>10}")
        print(f"  p75           {p.p75:>10}")
        print(f"  p95           {p.p95:>10}")
        print(f"  maximo        {p.maximo:>10}")

        print("\nPor tramos de cobertura:")
        for t in conn.execute(text(TRAMOS_COBERTURA)).all():
            print(f"  {t.tramo:<45} {t.edificios_gba:>8,}  ({t.porcentaje:>5}%)")

        print("\nSensibilidad: cuantos GBA quedarian como 'candidato a faltante'")
        print("segun donde se ponga el corte de cobertura (sin overlap + cobertura < corte):")
        for s in conn.execute(text(SENSIBILIDAD_CORTES)).all():
            print(f"  corte cobertura < {s.corte:<5} -> {s.candidatos_a_faltante:>8,} candidatos")

    print("\n" + "=" * 70)
    print("Este script no fija ningun umbral -- eso vive en config.GBA_COBERTURA_THRESHOLD.")
    print("Consumido por: etl/gba/01_conflation_faltantes.sql")
    print("=" * 70)


if __name__ == "__main__":
    main()
