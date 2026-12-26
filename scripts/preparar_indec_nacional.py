"""Convierte los 8 shapefiles nacionales del INDEC a GeoParquet.

Lee la carpeta con los shapefiles nacionales (la misma estructura que
data/raw_indec/: <Dataset>/<Dataset>.shp) y escribe un parquet por dataset.
Se corre una vez; el resultado se publica en un Release de datos y el ETL lo
lee de data/indec/ (ver etl/indec/fuente.py).

Que cambia respecto de los shapefiles:

- Cada archivo lleva una columna de filtro (`dpto` o `prov`) y esta ordenado
  por ella, en grupos chicos: leer un departamento no recorre el pais.
- Los indicadores (hogares, personas, transporte, estratificacion, entorno)
  van sin geometria: el ETL nunca la usa, la del radio viene del censo.
- El censo lleva ademas la columna `bbox` de GeoParquet 1.1, para filtrar por
  zona en la etapa 4.
- Departamentos: solo los 527 que tienen radios en el censo 2022. 507
  conservan la geometria de Departamentos_2010. Se arman uniendo sus radios:
  - los que no existen en 2010 (Chascomus y Lezama; Rio Grande, Tolhuin y
    Ushuaia);
  - las 15 comunas de CABA (provincia 02): se renumeraron en 2022 y dos
    codigos se repiten con otro territorio (02007 era la Comuna 7 y ahora es
    la Comuna 1; 02014 era la 14 y ahora es la 2).
  La union se hace en metros (UTM de cada departamento) con una grilla de
  1 cm: unir en grados deja astillas en los bordes internos que, al
  proyectar, vuelven invalida la geometria. Cada departamento se controla
  valido en grados y en su UTM. La columna `fuente` dice de donde sale.

Todas las columnas originales se conservan, con los mismos nombres.

Uso:
    python scripts/preparar_indec_nacional.py <carpeta_shapefiles> [carpeta_salida]

    carpeta_salida: por defecto data/indec/
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import geopandas as gpd
import pandas as pd
import shapely

import config
from area import epsg_utm
from etl.indec.fuente import DATASETS, columna_filtro

# Filas por grupo del parquet: con grupos chicos, el filtro por departamento
# salta casi todo el archivo sin leerlo.
FILAS_POR_GRUPO = 2048

CRS_ESPERADO = "EPSG:4326"


def leer_shapefile(carpeta: Path, clave: str, geometria: bool):
    nombre = DATASETS[clave].nombre
    ruta = carpeta / nombre / f"{nombre}.shp"
    if not ruta.exists():
        raise FileNotFoundError(f"No se encuentra {ruta}")
    if geometria:
        gdf = gpd.read_file(ruta)
        if gdf.crs is None or gdf.crs.to_string() != CRS_ESPERADO:
            raise ValueError(f"{ruta.name}: CRS {gdf.crs}, se esperaba {CRS_ESPERADO}")
        return gdf
    return gpd.read_file(ruta, ignore_geometry=True)


def escribir(df, destino: Path, filtro: str, bbox: bool = False) -> None:
    df = df.sort_values([filtro]).reset_index(drop=True)
    if isinstance(df, gpd.GeoDataFrame):
        df.to_parquet(
            destino,
            index=False,
            compression="zstd",
            row_group_size=FILAS_POR_GRUPO,
            schema_version="1.1.0",
            write_covering_bbox=bbox,
        )
    else:
        df.to_parquet(destino, index=False, compression="zstd", row_group_size=FILAS_POR_GRUPO)


# Provincias cuyos departamentos 2022 se arman siempre con sus radios: CABA
# renumero sus comunas y los codigos 02007 y 02014 existen en 2010 con otro
# territorio.
PROVINCIAS_RENUMERADAS = ("02",)

# Grilla (en metros) de la union de radios: borra las astillas de los bordes
# internos sin mover nada visible.
GRILLA_UNION_M = 0.01


def _poligonal(geom):
    """make_valid y, si queda una coleccion, solo sus poligonos."""
    geom = shapely.make_valid(geom)
    if geom.geom_type == "GeometryCollection":
        geom = shapely.union_all([g for g in geom.geoms if g.geom_type in ("Polygon", "MultiPolygon")])
    return geom


def unir_radios(radios: gpd.GeoDataFrame):
    """Union de los radios de un departamento, valida en grados y en su UTM."""
    centro = radios.geometry.iloc[0].representative_point()
    epsg = epsg_utm(centro.x, centro.y)
    union = _poligonal(shapely.union_all(radios.to_crs(epsg).geometry.values, grid_size=GRILLA_UNION_M))
    en_grados = _poligonal(gpd.GeoSeries([union], crs=epsg).to_crs(radios.crs).iloc[0])
    reproyectada = gpd.GeoSeries([en_grados], crs=radios.crs).to_crs(epsg).iloc[0]
    if not (en_grados.is_valid and reproyectada.is_valid):
        raise ValueError(f"la union de los radios de {radios['dpto'].iloc[0]} no queda valida en EPSG:{epsg}")
    return en_grados


def departamentos(carpeta: Path, censo: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Departamentos del censo 2022 (ver el docstring del modulo)."""
    dep2010 = leer_shapefile(carpeta, "departamentos", geometria=True)
    dep2010["dpto"] = columna_filtro("departamentos", dep2010)
    dep2010["fuente"] = "Departamentos_2010"

    codigos_2022 = set(censo["dpto"])
    sobran = sorted(set(dep2010["dpto"]) - codigos_2022)
    faltan = sorted((codigos_2022 - set(dep2010["dpto"]))
                    | {c for c in codigos_2022 if c[:2] in PROVINCIAS_RENUMERADAS})

    filas = []
    for codigo in faltan:
        radios = censo[censo["dpto"] == codigo]
        primero = radios.iloc[0]
        filas.append({"dpto": codigo, "NOMBRE": primero["DPTO_1"], "IDPROV": primero["CODPROV"],
                      "PROV": primero["PROV_1"], "geometry": unir_radios(radios)})
    nuevos = gpd.GeoDataFrame(filas, geometry="geometry", crs=censo.crs)
    nuevos["CODIGO"] = nuevos["dpto"]
    nuevos["fuente"] = "radios_censo2022"
    nuevos = nuevos[["CODIGO", "NOMBRE", "IDPROV", "PROV", "dpto", "fuente", "geometry"]]

    con_2010 = dep2010[dep2010["dpto"].isin(codigos_2022) & ~dep2010["dpto"].isin(faltan)]
    resultado = pd.concat([con_2010, nuevos], ignore_index=True)
    resultado = gpd.GeoDataFrame(resultado, geometry="geometry", crs=dep2010.crs)

    print(f"    {len(resultado)} departamentos: {len(resultado) - len(nuevos)} con geometria 2010, "
          f"{len(nuevos)} armados con sus radios ({', '.join(faltan)})")
    print(f"    sin radios en 2022, no se incluyen: {', '.join(sobran)}")
    return resultado


def main():
    if len(sys.argv) not in (2, 3):
        print(__doc__)
        sys.exit(2)
    origen = Path(sys.argv[1]).expanduser().resolve()
    destino = Path(sys.argv[2]).expanduser().resolve() if len(sys.argv) == 3 else config.INDEC_PARQUET_DIR
    destino.mkdir(parents=True, exist_ok=True)
    inicio = time.time()

    print(f"Origen:  {origen}\nDestino: {destino}\n")

    print("> Censo2022")
    censo = leer_shapefile(origen, "censo", geometria=True)
    censo["dpto"] = columna_filtro("censo", censo)
    if censo["REDCODE"].duplicated().any():
        raise ValueError("Censo2022: hay REDCODE repetidos")
    dpto_por_radio = dict(zip(censo["REDCODE"], censo["dpto"]))
    escribir(censo, destino / "Censo2022.parquet", "dpto", bbox=True)
    print(f"    {len(censo):,} radios, {censo['P_TOTAL'].sum():,} habitantes, "
          f"{censo['dpto'].nunique()} departamentos")

    print("> Departamentos_2010")
    escribir(departamentos(origen, censo), destino / "Departamentos_2010.parquet", "dpto")

    print("> Provincias_2010")
    provincias = leer_shapefile(origen, "provincias", geometria=True)
    provincias["prov"] = columna_filtro("provincias", provincias)
    escribir(provincias, destino / "Provincias_2010.parquet", "prov")
    print(f"    {len(provincias)} provincias")

    for clave in ("hogares", "personas", "transporte", "estratificacion", "entorno"):
        nombre = DATASETS[clave].nombre
        print(f"> {nombre}")
        df = leer_shapefile(origen, clave, geometria=False)
        df["dpto"] = columna_filtro(clave, df, dpto_por_radio)
        en_censo = df["REDCODE"].isin(dpto_por_radio).sum()
        escribir(df, destino / f"{nombre}.parquet", "dpto")
        print(f"    {len(df):,} filas; {en_censo:,} con REDCODE del censo 2022, "
              f"{len(df) - en_censo:,} con otro")

    print("\nArchivos:")
    for archivo in sorted(destino.glob("*.parquet")):
        print(f"  {archivo.name:<36} {archivo.stat().st_size / 1e6:7.1f} MB")
    print(f"\nListo en {time.time() - inicio:.0f}s")


if __name__ == "__main__":
    main()
