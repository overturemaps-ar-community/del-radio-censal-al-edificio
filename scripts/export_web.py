"""Exporta las capas del visor web desde la base a PMTiles (web/data/).

Pasos:
  1. Lee cada capa de la base con geopandas y la escribe como FlatGeobuf en
     data/web_tmp/ (no versionado).
  2. Convierte cada FlatGeobuf a PMTiles con tippecanoe, en web/data/.
  3. Escribe web/data/variables.json (variables del selector, con los cortes
     de la leyenda calculados por cuantiles), web/data/resumen.json y los
     valores de cada variable por celda (web/data/celdas_indice.json +
     web/data/valores/<variable>.json), que el visor baja a demanda.

Con un area de bbox (AREA_ARCHIVO, ver area.py), las capas se recortan al
bbox pedido: celdas, edificios y lugares que lo tocan, y los radios completos
que lo tocan. resumen.json lleva entonces los totales de lo exportado, el bbox
(el visor abre ahi) y la lista de capas: una capa vacia (un area sin lugares)
no genera PMTiles, porque tippecanoe falla sin geometrias.

Requisitos: la base levantada y cargada (make build) y tippecanoe 2.17 o
posterior en el PATH (macOS: brew install tippecanoe).

Uso:
    python scripts/export_web.py                       # web/data/ y el zip del Release
    python scripts/export_web.py --salida results/x/web --sin-zip
"""

import argparse
import json
import os
import shutil
import zipfile
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import geopandas as gpd
import pandas as pd
from sqlalchemy import text

import area
from database.connection.database import get_engine
from etl.h3.features_censo import COLUMNA_OVERRIDE

RAIZ = Path(__file__).resolve().parent.parent
TMP = RAIZ / "data" / "web_tmp"
SALIDA = RAIZ / "web" / "data"

# Celdas con menos habitantes estimados que esto se muestran como "pocos
# habitantes" en los porcentajes: un % sobre tan poca gente es inestable
# (docs/LIMITACIONES.md, seccion 6).
POB_MIN_PORCENTAJES = 20
N_CLASES = 7
# Cortes fijos de densidad (hab/km2), redondos para leer la leyenda de un vistazo.
CORTES_DENSIDAD = [100, 500, 1000, 2500, 5000, 10000]
# Cortes fijos de habitantes por edificio (una casa tipica tiene 2 a 3).
CORTES_EDIFICIOS = [1, 2, 3, 5, 10, 25]
# Nota: los numeros van como float8 a FlatGeobuf. tippecanoe lee los enteros de
# FlatGeobuf como texto ("1"), y eso rompe las comparaciones del visor.

TABLAS = {
    "censo2022_radio": "Censo: población, sexo, actividad y hogares",
    "censo2022_indicadores_personas_radio": "Personas: edad, educación, salud y previsión",
    "censo2022_hogar_indicadores_radio": "Hogares: vivienda, servicios y equipamiento",
    "censo2022_estratificacion_radio": "Estratificación socioeconómica",
    "censo2022_entorno_urbano_radio": "Entorno urbano",
    "censo2022_transporte_radio": "Uso de transporte público",
}

PORCENTAJES = [
    ("pct_nbi", "Hogares con NBI (%)"),
    ("pct_hacinamiento", "Hogares con hacinamiento (%)"),
    ("pct_inquilinos", "Hogares inquilinos (%)"),
    ("pct_propietarios", "Hogares propietarios (%)"),
    ("pct_computadora", "Hogares con computadora (%)"),
    ("pct_secundario_18a", "Población de 18 años o más con secundario como nivel alcanzado (%)"),
    ("pct_universitario_18a", "Población de 18 años o más con universitario como nivel alcanzado (%)"),
    ("pct_desempleo", "Desocupados sobre población activa (%)"),
    ("pct_65mas", "Población de 65 años o más (%)"),
    ("personas_por_hogar", "Personas por hogar"),
]

ACENTOS = {
    "Poblacion": "Población", "poblacion": "población", "anios": "años",
    "basicas": "básicas", "educacion": "educación", "estratificacion": "estratificación",
    "condicion": "condición", "telefono": "teléfono", "publico": "público",
    "electrica": "eléctrica", "jubilacion": "jubilación", "pension": "pensión",
    "construccion": "construcción", "tecnico": "técnico", "tenencia": "tenencia",
}


def _acentuar(texto: str) -> str:
    palabras = texto.rstrip(".").split(" ")
    return " ".join(ACENTOS.get(p, p) for p in palabras)


def _cortes(serie: pd.Series) -> list:
    """N_CLASES-1 cortes por cuantiles sobre los valores positivos, sin repetidos."""
    valores = serie.dropna()
    valores = valores[valores > 0]
    if valores.empty:
        return []
    qs = [valores.quantile(i / N_CLASES) for i in range(1, N_CLASES)]
    # Los decimales se eligen por la mediana, no por el maximo: un valor extremo
    # no tiene que colapsar los cortes de la mayoria.
    mediana = valores.median()
    decimales = 0 if mediana >= 100 else (1 if mediana >= 1 else 2)
    cortes = []
    for q in qs:
        v = round(float(q), decimales)
        if not cortes or v > cortes[-1]:
            cortes.append(v)
    return cortes


def _leer(conn, sql: str) -> gpd.GeoDataFrame:
    return gpd.read_postgis(text(sql), conn, geom_col="geom")


def _variables_censo(conn) -> list:
    filas = conn.execute(text(
        "SELECT tabla_origen, codigo, universo, descripcion FROM dim.census_variable "
        "WHERE incluida_h3_census ORDER BY tabla_origen, codigo"
    )).mappings().all()
    salida = []
    for f in filas:
        columna = COLUMNA_OVERRIDE.get((f["tabla_origen"], f["codigo"]), f"{f['codigo']}_est")
        salida.append({
            "col": columna,
            "label": _acentuar(f["descripcion"] or f["codigo"]),
            "grupo": TABLAS.get(f["tabla_origen"], f["tabla_origen"]),
            "universo": f["universo"],
        })
    return salida


def envolvente_recorte(a) -> str | None:
    """SQL del rectangulo del bbox pedido, o None si el area no es de bbox."""
    if a.bbox_pedido is None:
        return None
    b = a.bbox_pedido
    return f"ST_MakeEnvelope({b.xmin!r}, {b.ymin!r}, {b.xmax!r}, {b.ymax!r}, 4326)"


def _cruza(columna: str, env: str | None, prefijo: str = "AND") -> str:
    """Condicion de recorte al bbox, o "" sin recorte (Mar del Plata: mismas consultas de siempre)."""
    return f" {prefijo} ST_Intersects({columna}, {env})" if env else ""


def exportar_capas(conn, salida: Path, tmp: Path, env: str | None = None) -> tuple[dict, dict]:
    """Escribe las capas en `tmp` (FlatGeobuf) y los valores por celda en `salida`.

    Devuelve (catalogo de variables, capas exportadas como GeoDataFrame)."""
    tmp.mkdir(parents=True, exist_ok=True)
    variables = _variables_censo(conn)
    cols_est = ", ".join(f"round(f.{v['col']}::numeric, 1)::float8 AS {v['col']}" for v in variables)
    cols_pct = ", ".join(f"round(d.{c}::numeric, 1)::float8 AS {c}" for c, _ in PORCENTAJES)

    capas = {}

    print("  celdas (H3 res 10, metodo por edificios)...")
    celdas = _leer(conn, """
        SELECT f.h3_index::h3index::text AS h3,
               round((f.celda_area_m2 / 1e6)::numeric, 5)::float8 AS area_km2,
               round(f.poblacion_edificios::numeric, 2)::float8 AS pob,
               round((f.poblacion_edificios / (f.celda_area_m2 / 1e6))::numeric, 0)::float8 AS dens,
               round(f.p_total_est::numeric, 2)::float8 AS p_total_est,
               f.n_aptos::float8 AS aptos,
               round(f.pisos_medio::numeric, 1)::float8 AS pisos_medio,
               f.poi_count::float8 AS pois,
               c.geom
        FROM mart.h3_features f
        JOIN h3.cell c ON c.h3_index = f.h3_index
    """ + _cruza("c.geom", env, "WHERE"))
    capas["celdas"] = celdas

    # Variables del censo por celda: NO van en las teselas (serian ~80 MB).
    # Se escriben como un indice de celdas + un archivo por variable, que el
    # visor baja solo cuando se elige esa variable.
    print("  valores de las variables del censo por celda...")
    # Mismas celdas que la capa: el indice tiene que coincidir con las teselas.
    recorte_valores = (
        "JOIN h3.cell c ON c.h3_index = f.h3_index" + _cruza("c.geom", env, "WHERE") if env else ""
    )
    valores = pd.read_sql(text(f"""
        SELECT f.h3_index::h3index::text AS h3, {cols_est}, {cols_pct}
        FROM mart.h3_features f
        LEFT JOIN feat.v_h3_census_derivado d ON d.h3_index = f.h3_index
        {recorte_valores}
        ORDER BY f.h3_index
    """), conn)
    dir_valores = salida / "valores"
    dir_valores.mkdir(parents=True, exist_ok=True)
    (salida / "celdas_indice.json").write_text(json.dumps(valores["h3"].tolist()))
    for col in valores.columns.drop("h3"):
        serie = valores[col].astype(object).where(valores[col].notna(), None)
        (dir_valores / f"{col}.json").write_text(json.dumps(serie.tolist(), separators=(",", ":")))

    print("  celdas_censal (H3 res 10, metodo solo censo)...")
    capas["celdas_censal"] = _leer(conn, """
        SELECT p.h3_index::h3index::text AS h3,
               round(p.poblacion::numeric, 2)::float8 AS pob,
               round((p.poblacion / (c.area_m2 / 1e6))::numeric, 0)::float8 AS dens,
               c.geom
        FROM feat.h3_population p
        JOIN h3.cell c ON c.h3_index = p.h3_index
        WHERE p.metodo = 'areal_censal'
    """ + _cruza("c.geom", env))

    print("  radios (radios censales, densidad uniforme)...")
    capas["radios"] = _leer(conn, """
        SELECT radio_code AS radio, poblacion::float8 AS pob,
               round(superficie_km2::numeric, 3)::float8 AS area_km2,
               round(densidad_hab_km2::numeric, 0)::float8 AS dens,
               geom
        FROM overture.v_coropleta_radios
    """ + _cruza("geom", env, "WHERE"))

    print("  edificios...")
    capas["edificios"] = _leer(conn, """
        SELECT round(COALESCE(poblacion_estimada, 0)::numeric, 1)::float8 AS pob,
               COALESCE(pisos_estimados, 1)::float8 AS pisos,
               round(altura_gba_m::numeric, 1)::float8 AS altura,
               (CASE WHEN apto_dasimetrico THEN 1 ELSE 0 END)::float8 AS apto,
               fuente,
               geom
        FROM overture.buildings
        WHERE h3_index IS NOT NULL
    """ + _cruza("geom", env))

    print("  pois (lugares de Overture)...")
    capas["pois"] = _leer(conn, """
        SELECT p.name AS nombre, p.category_primary AS categoria,
               COALESCE(c.grupo, 'otros') AS grupo, p.geom
        FROM overture.places p
        LEFT JOIN dim.poi_category c ON c.category_primary = p.category_primary
        WHERE p.h3_index IS NOT NULL
    """ + _cruza("p.geom", env))

    for nombre, gdf in capas.items():
        destino = tmp / f"{nombre}.fgb"
        destino.unlink(missing_ok=True)
        if gdf.empty:
            # tippecanoe falla sin geometrias: la capa no se genera y el visor
            # la saltea (resumen.json "capas").
            print(f"    {nombre}: sin features, no se genera esta capa")
            continue
        gdf.to_file(destino, driver="FlatGeobuf")
        print(f"    {nombre}: {len(gdf):,} features")

    # Leyendas: la densidad usa los MISMOS cortes fijos en radios y en las dos
    # grillas, para que el mapa "antes" y los "despues" se puedan comparar a ojo.
    catalogo = {
        "pob_min_porcentajes": POB_MIN_PORCENTAJES,
        "densidad": {"label": "Habitantes por km²", "breaks": CORTES_DENSIDAD},
        "edificios": {"label": "Habitantes estimados por edificio", "breaks": CORTES_EDIFICIOS},
        "porcentajes": [],
        "conteos": [],
        "grupos_poi": sorted(capas["pois"]["grupo"].dropna().unique().tolist()),
    }
    mascara = valores["p_total_est"].fillna(0) >= POB_MIN_PORCENTAJES
    for col, label in PORCENTAJES:
        catalogo["porcentajes"].append({"col": col, "label": label,
                                        "breaks": _cortes(valores.loc[mascara, col])})
    for v in variables:
        catalogo["conteos"].append({**v, "breaks": _cortes(valores[v["col"]])})
    return catalogo, capas


def resumen(conn) -> dict:
    fila = conn.execute(text("""
        SELECT (SELECT sum(p_total) FROM demo.censo2022_radio) AS poblacion,
               (SELECT count(*) FROM demo.censo2022_radio) AS radios,
               (SELECT count(*) FROM overture.buildings) AS edificios,
               (SELECT count(*) FROM overture.buildings WHERE poblacion_estimada > 0) AS edificios_con_pob,
               (SELECT count(*) FROM feat.h3_population WHERE metodo = 'edificios') AS celdas_con_pob,
               (SELECT source_version FROM meta.snapshot WHERE dataset = 'overture' AND es_actual) AS overture
    """)).mappings().one()
    return {k: (v if k == "overture" else int(v)) for k, v in fila.items()}


def resumen_recorte(conn, capas: dict, a) -> dict:
    """Totales de lo exportado para un area de bbox (lo que se ve en el visor,
    no el area efectiva entera, que incluye los radios completos del borde)."""
    overture = conn.execute(text(
        "SELECT source_version FROM meta.snapshot WHERE dataset = 'overture' AND es_actual"
    )).scalar()
    # "Tandil (Buenos Aires)", o varios separados por coma: el titulo del visor.
    lugar = conn.execute(text("""
        SELECT string_agg(d.name || ' (' || p.name || ')', ', ' ORDER BY d.name)
        FROM geo.geo_entity d
        JOIN geo.geo_entity p ON p.id = d.parent_id
        WHERE d.type_id = 3
    """)).scalar()
    b = a.bbox_pedido
    edificios = capas["edificios"]
    return {
        "poblacion": int(round(capas["celdas"]["pob"].sum())),
        "radios": len(capas["radios"]),
        "edificios": len(edificios),
        "edificios_con_pob": int((edificios["pob"] > 0).sum()) if len(edificios) else 0,
        "celdas_con_pob": int((capas["celdas"]["pob"] > 0).sum()),
        "overture": overture,
        "area": a.nombre,
        "lugar": lugar,
        "bbox": [b.xmin, b.ymin, b.xmax, b.ymax],
        "capas": [nombre for nombre, gdf in capas.items() if not gdf.empty],
    }


def tippecanoe(nombre: str, args: list, salida: Path, tmp: Path):
    origen = tmp / f"{nombre}.fgb"
    destino = salida / f"{nombre}.pmtiles"
    if not origen.exists():
        # Capa vacia: no queda un PMTiles viejo de otra corrida.
        destino.unlink(missing_ok=True)
        return
    cmd = ["tippecanoe", "-q", "--force", "-o", str(destino), "-l", nombre, *args, str(origen)]
    subprocess.run(cmd, check=True)
    print(f"    {destino.name}: {destino.stat().st_size / 1e6:.1f} MB")


def main(argv=None):
    p = argparse.ArgumentParser(description="Exporta las capas del visor a PMTiles.")
    p.add_argument("--salida", type=Path, default=SALIDA, help="carpeta de salida (por defecto web/data/)")
    p.add_argument("--sin-zip", action="store_true", help="no armar el zip del Release")
    args = p.parse_args(argv)
    salida = args.salida.resolve()
    por_defecto = salida == SALIDA.resolve()
    tmp = TMP if por_defecto else salida.parent / "web_tmp"

    if shutil.which("tippecanoe") is None:
        sys.exit("Falta tippecanoe (2.17 o posterior). En macOS: brew install tippecanoe")
    salida.mkdir(parents=True, exist_ok=True)
    a = area.actual()
    env = envolvente_recorte(a)

    print(f"Exportando capas desde la base ({a.nombre})...")
    if env:
        print(f"  recorte al bbox pedido: {a.bbox_pedido.como_texto()}")
    with get_engine().connect() as conn:
        catalogo, capas = exportar_capas(conn, salida, tmp, env)
        datos_resumen = resumen_recorte(conn, capas, a) if env else resumen(conn)

    print("Generando PMTiles con tippecanoe...")
    sin_limites = ["--no-feature-limit", "--no-tile-size-limit"]
    tippecanoe("radios", ["-Z8", "-z14", *sin_limites], salida, tmp)
    tippecanoe("celdas", ["-Z9", "-z14", *sin_limites], salida, tmp)
    tippecanoe("celdas_censal", ["-Z9", "-z14", *sin_limites], salida, tmp)
    tippecanoe("edificios", ["-Z13", "-z16", "--drop-densest-as-needed", "--extend-zooms-if-still-dropping"],
               salida, tmp)
    tippecanoe("pois", ["-Z12", "-z16", "-r1", *sin_limites], salida, tmp)

    (salida / "variables.json").write_text(json.dumps(catalogo, ensure_ascii=False, indent=1))
    (salida / "resumen.json").write_text(json.dumps(datos_resumen, ensure_ascii=False, indent=1))
    print("  variables.json y resumen.json escritos.")
    if not por_defecto:
        shutil.rmtree(tmp, ignore_errors=True)

    if por_defecto and not args.sin_zip:
        # Todo web/data/ en un zip para adjuntar al Release: el workflow de GitHub
        # Pages (.github/workflows/pages.yml) lo baja y lo descomprime en web/data/.
        destino_zip = RAIZ / "data" / "release" / "visor_datos_v1.0.zip"
        destino_zip.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(destino_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for archivo in sorted(salida.rglob("*")):
                if archivo.is_file():
                    z.write(archivo, archivo.relative_to(salida))
        print(f"  {destino_zip.relative_to(RAIZ)}: {destino_zip.stat().st_size / 1e6:.1f} MB (para el Release)")
    if por_defecto:
        print("Listo. Para verlo: make web-serve  (http://localhost:8000)")
    else:
        print(f"Listo en {salida}")


if __name__ == "__main__":
    main()
