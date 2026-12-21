"""Lectura de los datos del INDEC, de una o varias zonas del pais.

Dos formatos de entrada, con el mismo resultado:

1. **GeoParquet nacional** en `data/indec/` (lo genera
   `scripts/preparar_indec_nacional.py` a partir de los shapefiles nacionales).
   Cada archivo trae una columna de filtro (`dpto` o `prov`) y esta ordenado
   por ella, asi que leer un departamento no recorre el pais entero.
2. **Shapefiles** en `data/raw_indec/` (los recortados a General Pueyrredon del
   Release v1.0, o los nacionales). Se usan solo si falta el parquet.

`leer()` devuelve siempre las columnas originales del INDEC mas la columna de
filtro, ya acotadas a los departamentos o provincias pedidos.
"""

from dataclasses import dataclass
from pathlib import Path

import geopandas as gpd
import pandas as pd

import config

# Longitud del REDCODE de INDEC (PPDDDFFRR: provincia, departamento, fraccion, radio).
REDCODE_LEN = 9

# EntornoUrbano_2022 trae el campo duplicado por un join previo de INDEC y en
# algunas filas el bueno es el segundo.
CAMPOS_REDCODE = ("REDCODE", "REDCODE_1")


@dataclass(frozen=True)
class Dataset:
    nombre: str        # nombre del shapefile y del parquet, sin extension
    filtro: str        # "dpto" o "prov"
    geometria: bool    # si el parquet conserva la geometria


DATASETS = {
    "provincias": Dataset("Provincias_2010", "prov", True),
    "departamentos": Dataset("Departamentos_2010", "dpto", True),
    "censo": Dataset("Censo2022", "dpto", True),
    # Los indicadores solo aportan atributos: la geometria del radio la trae
    # "censo". Sin ella, el parquet ocupa una fraccion del shapefile.
    "hogares": Dataset("IndicadoresHogares_2022", "dpto", False),
    "personas": Dataset("IndicadoresPersonas_2022", "dpto", False),
    "transporte": Dataset("UsoTransporte_2022", "dpto", False),
    "estratificacion": Dataset("EstratificacionRadios_2022", "dpto", False),
    "entorno": Dataset("EntornoUrbano_2022", "dpto", False),
}

INDICADORES = ("hogares", "personas", "transporte", "estratificacion", "entorno")


def normalizar_redcode(valor) -> str:
    """REDCODE como texto de 9 digitos con ceros a la izquierda ("" si no hay).

    Contempla que el driver lo haya leido como texto, entero o float (en cuyo
    caso str() le agregaria un ".0").
    """
    if valor is None:
        return ""
    if isinstance(valor, float):
        if valor != valor:  # NaN
            return ""
        valor = int(valor)
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return ""
    if texto.endswith(".0"):
        texto = texto[:-2]
    return texto.zfill(REDCODE_LEN)


def redcodes(df: pd.DataFrame) -> pd.Series:
    """REDCODE normalizado de cada fila; si falta REDCODE, usa REDCODE_1."""
    columnas = [c for c in CAMPOS_REDCODE if c in df.columns]
    if not columnas:
        raise ValueError(
            f"ninguna columna de REDCODE {CAMPOS_REDCODE}. Columnas: {list(df.columns)}"
        )
    codigos = df[columnas[0]].map(normalizar_redcode)
    for columna in columnas[1:]:
        codigos = codigos.where(codigos != "", df[columna].map(normalizar_redcode))
    return codigos


def columna_filtro(clave: str, df: pd.DataFrame, dpto_por_radio: dict | None = None) -> pd.Series:
    """Valor de la columna de filtro (`dpto` o `prov`) de cada fila.

    - provincias: CODIGO (2 digitos).
    - departamentos: CODIGO (5 digitos).
    - censo: CODDPTO, que es el departamento oficial del radio. En un radio
      (de Santiago del Estero) el REDCODE no empieza con su CODDPTO.
    - indicadores: el departamento del mismo radio en el censo, si se conoce
      (`dpto_por_radio`); si no, los 5 primeros digitos del REDCODE.
    """
    if clave == "provincias":
        return df["CODIGO"].astype(str).str.strip().str.zfill(2)
    if clave == "departamentos":
        return df["CODIGO"].astype(str).str.strip().str.zfill(5)
    if clave == "censo":
        return df["CODDPTO"].astype(str).str.strip().str.zfill(5)
    if clave in INDICADORES:
        codigos = redcodes(df)
        prefijo = codigos.str[:5]
        if dpto_por_radio:
            return codigos.map(dpto_por_radio).fillna(prefijo)
        return prefijo
    raise KeyError(f"dataset desconocido: {clave}")


def ruta_parquet(clave: str) -> Path:
    return config.INDEC_PARQUET_DIR / f"{DATASETS[clave].nombre}.parquet"


def ruta_shapefile(clave: str) -> Path:
    nombre = DATASETS[clave].nombre
    return config.indec_path(f"{nombre}/{nombre}.shp")


def origen(clave: str) -> Path:
    """Archivo del que se va a leer el dataset: el parquet si existe, si no el shapefile."""
    parquet = ruta_parquet(clave)
    if parquet.exists():
        return parquet
    shapefile = ruta_shapefile(clave)
    if shapefile.exists():
        return shapefile
    raise FileNotFoundError(
        f"No se encuentra {parquet.name} en {parquet.parent} ni {shapefile}.\n"
        f"Generar el parquet nacional con scripts/preparar_indec_nacional.py, "
        f"o bajar los datos de la v1.0 con: bash scripts/descargar_datos.sh"
    )


def leer(clave: str, codigos, *, geometria: bool = True):
    """Lee un dataset del INDEC acotado a `codigos` (departamentos o provincias).

    Args:
        clave: una de DATASETS.
        codigos: codigos de departamento (5 digitos) o de provincia (2), segun
            el filtro del dataset.
        geometria: si False, devuelve un DataFrame sin geometria.

    Devuelve las columnas originales mas la de filtro. Puede devolver cero
    filas: algunos datasets (transporte) no cubren todo el pais.
    """
    dataset = DATASETS[clave]
    codigos = sorted({str(c) for c in codigos})
    if not codigos:
        raise ValueError("leer() necesita al menos un codigo")
    archivo = origen(clave)

    if archivo.suffix == ".parquet":
        filtros = [(dataset.filtro, "in", codigos)]
        if geometria and dataset.geometria:
            return gpd.read_parquet(archivo, filters=filtros)
        columnas = None
        if dataset.geometria:
            # Sin leer la geometria ni la columna bbox de cobertura.
            import pyarrow.parquet as pq
            esquema = pq.read_schema(archivo)
            columnas = [n for n in esquema.names if n not in ("geometry", "bbox")]
        return pd.read_parquet(archivo, columns=columnas, filters=filtros)

    if geometria:
        df = gpd.read_file(archivo)
    else:
        df = gpd.read_file(archivo, ignore_geometry=True)
    df[dataset.filtro] = columna_filtro(clave, df)
    df = df[df[dataset.filtro].isin(codigos)]
    return df.reset_index(drop=True)
