"""Distribucion real de altura de GBA en Mar del Plata, para detectar outliers
(el filtro "height > 0" del spike anterior es casi tautologico para un modelo
de regresion) y decidir el clamp minimo con datos.

Uso:
    python etl/gba/exploracion/explore_height_distribution.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

import duckdb

import area

GBA_S3_PATH = "s3://us-west-2.opendata.source.coop/tge-labs/globalbuildingatlas-lod1/*.parquet"


def conectar_duckdb():
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("SET s3_region='us-west-2';")
    return con


def main():
    bbox = area.actual().bbox.como_dict()
    print("=" * 64)
    print("Distribucion de altura GBA - Mar del Plata")
    print("=" * 64)

    con = conectar_duckdb()
    start = time.time()

    where = f"""bbox.xmin BETWEEN {bbox['xmin']} AND {bbox['xmax']}
                AND bbox.ymin BETWEEN {bbox['ymin']} AND {bbox['ymax']}"""

    print("Consultando percentiles (puede tardar ~4 min, mismo escaneo que el spike)...\n")
    row = con.execute(f"""
        SELECT
            count(*) AS total,
            round(percentile_cont(0.01) WITHIN GROUP (ORDER BY height), 2) AS p01,
            round(percentile_cont(0.05) WITHIN GROUP (ORDER BY height), 2) AS p05,
            round(percentile_cont(0.25) WITHIN GROUP (ORDER BY height), 2) AS p25,
            round(percentile_cont(0.50) WITHIN GROUP (ORDER BY height), 2) AS mediana,
            round(percentile_cont(0.75) WITHIN GROUP (ORDER BY height), 2) AS p75,
            round(percentile_cont(0.95) WITHIN GROUP (ORDER BY height), 2) AS p95,
            round(percentile_cont(0.99) WITHIN GROUP (ORDER BY height), 2) AS p99,
            round(max(height), 2) AS maximo
        FROM read_parquet('{GBA_S3_PATH}', filename=true, hive_partitioning=1)
        WHERE {where}
    """).fetchone()

    total, p01, p05, p25, mediana, p75, p95, p99, maximo = row
    print(f"Total edificios: {total:,}")
    print(f"  p01      {p01:>8} m")
    print(f"  p05      {p05:>8} m")
    print(f"  p25      {p25:>8} m")
    print(f"  mediana  {mediana:>8} m")
    print(f"  p75      {p75:>8} m")
    print(f"  p95      {p95:>8} m")
    print(f"  p99      {p99:>8} m")
    print(f"  maximo   {maximo:>8} m")

    print("\nTramos (umbral de 2.5m ~ 1 piso, valores por debajo son sospechosos):")
    tramos = con.execute(f"""
        SELECT
            CASE
                WHEN height < 1    THEN 'a) menos de 1 m  (implausible)'
                WHEN height < 2.5  THEN 'b) 1-2.5 m       (implausible para vivienda)'
                WHEN height < 4    THEN 'c) 2.5-4 m       (1 piso)'
                WHEN height < 7    THEN 'd) 4-7 m         (2 pisos)'
                WHEN height < 10   THEN 'e) 7-10 m        (3 pisos)'
                WHEN height < 20   THEN 'f) 10-20 m       (4-6 pisos)'
                ELSE                    'g) mas de 20 m   (torre)'
            END AS tramo,
            count(*) AS edificios,
            round(100.0 * count(*) / SUM(count(*)) OVER (), 2) AS porcentaje
        FROM read_parquet('{GBA_S3_PATH}', filename=true, hive_partitioning=1)
        WHERE {where}
        GROUP BY 1
        ORDER BY 1
    """).fetchall()

    for tramo, edificios, pct in tramos:
        print(f"  {tramo:<34} {edificios:>8,}  ({pct:>5}%)")

    print(f"\nCompleto en {time.time() - start:.1f}s")

    pct_implausible = sum(e for t, e, _ in tramos if t.startswith(("a)", "b)"))) / total * 100
    print(f"\n% de edificios con altura implausible (<2.5m): {pct_implausible:.1f}%")
    if pct_implausible > 15:
        print("ATENCION: porcentaje alto. Considerar un piso minimo de altura")
        print("(ej. descartar <1m, tratar 1-2.5m como 1 piso por defecto) antes")
        print("de usar esto como peso de redistribucion.")

    con.close()


if __name__ == "__main__":
    main()
