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

import hashlib
import shutil
import tempfile
import urllib.request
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

# SHA-256 de cada archivo del Release config.INDEC_RELEASE_URL
# (indec-censo2022-v2). Fijados aca, y no leidos del SHA256SUMS del Release,
# para que un archivo reemplazado alla no pase el control. La v2 solo cambia
# Departamentos_2010.parquet (comunas de CABA armadas con sus radios y uniones
# validas en UTM); los otros siete son los mismos bytes que la v1.
SHA256_RELEASE = {
    "Censo2022.parquet": "fd74a6e2ded8e8e5dbc35b12f99a48cea23ec0dcff02bde1c5b7d20584319ead",
    "Departamentos_2010.parquet": "09f461558092043937cae701615cd96e0d7f8b761725020c120c26b52dcde148",
    "EntornoUrbano_2022.parquet": "318b3b253a5bfc54b8db1b5f4088feaba5b2a130bbe9bdd564fe93ddd925073e",
    "EstratificacionRadios_2022.parquet": "0779ecc01b46c5601d7553f765fad981e6af541640e4749083843ae215237d7a",
    "IndicadoresHogares_2022.parquet": "fceaa8cf727b2be33a28d08ff1caad5e2b67854cfc1cedec75402efbea6fb411",
    "IndicadoresPersonas_2022.parquet": "9eda3086db38b46bdeb30a1e15b4ef10b6c8ce28b5848c3e1717f81e2fc4700d",
    "Provincias_2010.parquet": "69f705754e4ff1c8236e5dc275d3271ead84b87d26620c2086c81849a972d6bd",
    "UsoTransporte_2022.parquet": "227791332cb109e78a4218224e15f59b78facf28510ee81dee198dc1d04d9fb7",
}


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


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def descargar_release(destino: Path | None = None, url_base: str | None = None) -> list[Path]:
    """Baja del Release de datos los parquet nacionales que falten.

    Verifica el SHA-256 de cada archivo contra SHA256_RELEASE antes de dejarlo
    en `destino` (por defecto config.INDEC_PARQUET_DIR). Un archivo que ya
    esta no se vuelve a bajar. Devuelve los archivos bajados.
    """
    destino = Path(destino or config.INDEC_PARQUET_DIR)
    url_base = (url_base or config.INDEC_RELEASE_URL).rstrip("/")
    destino.mkdir(parents=True, exist_ok=True)
    bajados = []
    for nombre, esperado in SHA256_RELEASE.items():
        final = destino / nombre
        if final.exists():
            continue
        print(f"  bajando {nombre}...")
        with tempfile.NamedTemporaryFile(dir=destino, suffix=".part", delete=False) as tmp:
            parcial = Path(tmp.name)
            try:
                with urllib.request.urlopen(f"{url_base}/{nombre}", timeout=120) as resp:
                    shutil.copyfileobj(resp, tmp)
            except Exception:
                parcial.unlink(missing_ok=True)
                raise
        obtenido = sha256(parcial)
        if obtenido != esperado:
            parcial.unlink(missing_ok=True)
            raise ValueError(f"{nombre}: SHA-256 {obtenido}, se esperaba {esperado}")
        parcial.replace(final)
        bajados.append(final)
    return bajados


def censo_nacional_disponible() -> bool:
    """True si estan los 8 parquet nacionales en config.INDEC_PARQUET_DIR."""
    return all(ruta_parquet(c).exists() for c in DATASETS)


def leer(clave: str, codigos, *, geometria: bool = True, radios=None):
    """Lee un dataset del INDEC acotado a `codigos` (departamentos o provincias).

    Args:
        clave: una de DATASETS.
        codigos: codigos de departamento (5 digitos) o de provincia (2), segun
            el filtro del dataset.
        geometria: si False, devuelve un DataFrame sin geometria.
        radios: si se pasa (codigos de 9 digitos), solo esas filas. Vale para
            el censo y los indicadores.

    Devuelve las columnas originales mas la de filtro. Puede devolver cero
    filas: algunos datasets (transporte) no cubren todo el pais.
    """
    if radios and clave not in ("censo", *INDICADORES):
        raise ValueError(f"{clave} no tiene radios: no se puede filtrar por radio")
    df = _leer(clave, codigos, geometria=geometria)
    if radios:
        df = df[redcodes(df).isin(set(radios))].reset_index(drop=True)
    return df


def _leer(clave: str, codigos, *, geometria: bool):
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
