"""Spike de cobertura de GlobalBuildingAtlas (GBA) para Mar del Plata.

No descarga ni carga nada a la base: chequea si vale la pena invertir en el
pipeline completo (cobertura real, orden de magnitud similar a Overture
Buildings, % de edificios con altura valida).

Fuente: version Parquet de GBA.LoD1 hosteada en Source Cooperative (Taylor
Geospatial), via DuckDB + httpfs, mismo patron que Overture.
https://source.coop/tge-labs/globalbuildingatlas-lod1
Licencia: CC BY-NC 4.0 (no comercial).

Uso:
    python etl/gba/exploracion/explore_coverage.py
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
    print("Spike de cobertura GlobalBuildingAtlas - Mar del Plata")
    print("=" * 64)
    print(f"Bbox: {bbox}")
    print(f"Fuente: {GBA_S3_PATH}\n")

    con = conectar_duckdb()

    print("Consultando (puede tardar un par de minutos, son 2.75B de edificios")
    print("globales aunque solo miremos un bbox chico)...\n")
    start = time.time()

    try:
        row = con.execute(f"""
            SELECT
                count(*) AS total_edificios,
                count(*) FILTER (WHERE height IS NOT NULL AND height > 0) AS con_altura,
                round(avg(height) FILTER (WHERE height IS NOT NULL AND height > 0), 2) AS altura_promedio,
                round(min(height) FILTER (WHERE height IS NOT NULL AND height > 0), 2) AS altura_min,
                round(max(height) FILTER (WHERE height IS NOT NULL AND height > 0), 2) AS altura_max
            FROM read_parquet('{GBA_S3_PATH}', filename=true, hive_partitioning=1)
            WHERE bbox.xmin BETWEEN {bbox['xmin']} AND {bbox['xmax']}
              AND bbox.ymin BETWEEN {bbox['ymin']} AND {bbox['ymax']}
        """).fetchone()
    except duckdb.Error as e:
        print(f"ERROR consultando el bucket: {e}")
        print("\nPosibles causas:")
        print("  - El schema de columnas cambio (no hay columna 'height' o 'bbox')")
        print("  - El bucket no es publico sin credenciales AWS")
        print("  - Problema de red")
        print("\nProbar primero una consulta minima para ver el schema real:")
        print(f"  DESCRIBE SELECT * FROM read_parquet('{GBA_S3_PATH}') LIMIT 1;")
        con.close()
        sys.exit(1)

    elapsed = time.time() - start
    total, con_altura, alt_prom, alt_min, alt_max = row

    print(f"Consulta completa en {elapsed:.1f}s\n")
    print(f"  Edificios GBA en el bbox:        {total:>10,}")
    if total:
        pct = 100.0 * con_altura / total
        print(f"  Con altura valida (>0):          {con_altura:>10,}  ({pct:.1f}%)")
        print(f"  Altura promedio:                  {alt_prom:>9} m")
        print(f"  Altura minima / maxima:            {alt_min} m / {alt_max} m")

    print("\n" + "-" * 64)
    print("Comparacion contra Overture Buildings (ya cargado en la base):")
    print("  Overture: 424.199 edificios en el mismo bbox")
    if total:
        ratio = total / 424199
        print(f"  GBA / Overture: {ratio:.2f}x")
        if ratio < 0.3 or ratio > 3:
            print("  ATENCION: orden de magnitud muy distinto a Overture.")
            print("  Revisar antes de seguir -- puede ser cobertura pobre en la zona,")
            print("  o un problema de filtro/columna.")
    print("-" * 64)

    print("\nSiguiente paso:")
    if total and total > 1000 and con_altura / max(total, 1) > 0.5:
        print("  Cobertura y % de altura razonables. Vale la pena seguir con")
        print("  la descarga y carga completa a la base (etl/gba/download_gba.py).")
    else:
        print("  Cobertura pobre o pocos edificios con altura valida.")
        print("  Antes de invertir en el pipeline completo, revisar los numeros")
        print("  de arriba con criterio -- puede no valer la pena para esta zona.")

    con.close()


if __name__ == "__main__":
    main()
