"""Area geografica (area.py) y su conexion con el pipeline (etl/run_pipeline.py)."""

import math
import re
from dataclasses import replace

import pytest

import area
import config
from area import Area, BBox, epsg_utm, metros_por_grado_lon


# --- Proyeccion UTM ---------------------------------------------------------

@pytest.mark.parametrize("lon, lat, esperado", [
    (-57.78, -37.97, 32721),   # Mar del Plata (el valor que estaba fijo)
    (-59.13, -37.32, 32721),   # Tandil
    (-64.18, -31.42, 32720),   # Cordoba
    (-58.44, -34.61, 32721),   # CABA
    (-68.84, -32.89, 32719),   # Mendoza
    (-68.30, -54.80, 32719),   # Ushuaia
    (-65.41, -24.79, 32720),   # Salta
    (2.35, 48.86, 32631),      # hemisferio norte
    (180.0, 10.0, 32660),      # borde este: zona 60, no 61
])
def test_epsg_utm(lon, lat, esperado):
    assert epsg_utm(lon, lat) == esperado


def test_mar_del_plata_conserva_la_proyeccion_de_la_v1():
    assert area.MAR_DEL_PLATA.epsg_metrico == 32721
    assert area.MAR_DEL_PLATA.crs_metrico == "EPSG:32721"


# --- Prefiltro de POIs ------------------------------------------------------

@pytest.mark.parametrize("lat", [0, 20, 38.24, 45, 51, 55, 70])
def test_prefiltro_nunca_es_mas_chico_que_la_tolerancia(lat):
    # El radio en grados, convertido a metros con el valor REAL de un grado de
    # longitud a esa latitud, tiene que cubrir la tolerancia con margen.
    tolerancia_m = config.POI_MATCH_TOLERANCE_M
    grados = tolerancia_m / metros_por_grado_lon(lat)
    metros_reales = grados * area.METROS_POR_GRADO_ECUADOR * math.cos(math.radians(lat))
    assert metros_reales >= tolerancia_m * 1.2


def test_prefiltro_mar_del_plata_cubre_el_de_la_v1():
    # La v1.0 usaba 8 m / 70.000 m por grado. El nuevo radio tiene que ser
    # igual o mas grande: un prefiltro mas grande deja pasar los mismos
    # candidatos (o mas) al filtro exacto en metros, asi que el resultado
    # no cambia.
    nuevo = area.MAR_DEL_PLATA.poi_prefiltro_grados(8.0)
    viejo = 8.0 / 70_000.0
    assert nuevo >= viejo
    assert nuevo < viejo * 1.01


# --- BBox -------------------------------------------------------------------

def test_bbox_desde_texto():
    b = BBox.desde_texto(" -59.16, -37.35,-59.08 ,-37.29 ")
    assert (b.xmin, b.ymin, b.xmax, b.ymax) == (-59.16, -37.35, -59.08, -37.29)
    assert b.lat_abs_max == 37.35


@pytest.mark.parametrize("texto", [
    "",
    "1,2,3",
    "1,2,3,4,5",
    "a,b,c,d",
    "-59.08,-37.35,-59.16,-37.29",   # xmin > xmax
    "-59.16,-37.29,-59.08,-37.35",   # ymin > ymax
    "-59.16,-37.35,-59.16,-37.29",   # ancho cero
    "-200,-37.35,-59.08,-37.29",     # fuera de rango
    "nan,-37.35,-59.08,-37.29",
    "inf,-37.35,-59.08,-37.29",
])
def test_bbox_invalido(texto):
    with pytest.raises(ValueError):
        BBox.desde_texto(texto)


# --- Area -------------------------------------------------------------------

def test_nombres_de_archivo_de_mar_del_plata():
    a = area.MAR_DEL_PLATA
    r = config.OVERTURE_RELEASE
    assert a.buildings_parquet == config.OVERTURE_DIR / f"overture_buildings_mardelplata_{r}.parquet"
    assert a.places_parquet == config.OVERTURE_DIR / f"overture_places_mardelplata_{r}.parquet"
    assert a.gba_parquet == config.GBA_DIR / "gba_buildings_mardelplata.parquet"
    assert a.departamento_codigo == "06357"
    assert a.provincia_codigo == "06"


@pytest.mark.parametrize("slug", ["", "mar del plata", "../x", "a/b"])
def test_slug_invalido(slug):
    with pytest.raises(ValueError):
        Area(slug=slug, nombre="x", bbox=area.MAR_DEL_PLATA.bbox, provincia_codigo="06",
             provincia_nombre="x", departamento_codigo="06357", departamento_nombre="x")


def test_establecer_cambia_el_area_activa():
    otra = Area(slug="tandil", nombre="Tandil", bbox=BBox(-59.16, -37.35, -59.08, -37.29),
                provincia_codigo="06", provincia_nombre="Buenos Aires",
                departamento_codigo="06791", departamento_nombre="Tandil")
    try:
        area.establecer(otra)
        assert area.actual() is otra
        assert area.actual().gba_parquet.name == "gba_buildings_tandil.parquet"
    finally:
        area.establecer(area.MAR_DEL_PLATA)
    assert area.actual() is area.MAR_DEL_PLATA
    with pytest.raises(TypeError):
        area.establecer("mardelplata")


# --- Pipeline: cada paso recibe todos sus parametros ------------------------

BIND = re.compile(r"(?<![:\w]):([A-Za-z_]\w*)")


AREA_BBOX = replace(
    area.MAR_DEL_PLATA, slug="bbox_prueba", marcos_zonas_demo=(),
    bbox_pedido=BBox(-57.56, -38.01, -57.53, -37.99), radios=("063570101", "063570102"),
)


@pytest.mark.parametrize("el_area", [area.MAR_DEL_PLATA, AREA_BBOX], ids=["mardelplata", "bbox"])
def test_cada_paso_sql_recibe_todos_sus_parametros(monkeypatch, el_area):
    """Si un SQL usa :nombre y nadie lo pasa, el paso falla recien al correr el
    pipeline (despues de varios minutos). Esto lo detecta sin base de datos.

    SQLAlchemy toma como parametro cualquier :nombre del texto, incluso dentro
    de comentarios, asi que se busca en el archivo entero.
    """
    from etl import run_pipeline

    monkeypatch.setattr(area, "_actual", el_area)
    monkeypatch.setattr(
        run_pipeline, "construir_paso_features_censo",
        lambda *a, **k: ("features_censo (simulado)", "SELECT 1", {}),
    )
    pasos = run_pipeline.construir_pasos(None, snapshot_id_overture=2, snapshot_id_censo=1)
    comunes = run_pipeline.params_comunes(area.actual())

    faltantes = {}
    for paso in pasos:
        if len(paso) != 2:
            continue
        ruta, params = paso
        sql = ruta.read_text(encoding="utf-8")
        usados = set(BIND.findall(sql))
        disponibles = set(params) | set(run_pipeline.params_comunes_del_paso(sql, comunes))
        if usados - disponibles:
            faltantes[ruta.name] = sorted(usados - disponibles)
    assert not faltantes, f"pasos con parametros sin valor: {faltantes}"
    nombres = [p[0].name for p in pasos if len(p) == 2]
    assert ("00_recortar_a_radios.sql" in nombres) == bool(el_area.radios)


def test_ningun_sql_del_pipeline_tiene_la_proyeccion_fija():
    from etl import run_pipeline

    for carpeta in (run_pipeline.OVERTURE_SQL_DIR, run_pipeline.GBA_SQL_DIR, run_pipeline.H3_SQL_DIR):
        for ruta in carpeta.glob("*.sql"):
            codigo = "\n".join(
                linea for linea in ruta.read_text(encoding="utf-8").splitlines()
                if not linea.lstrip().startswith("--")
            )
            assert not re.search(r"\b327\d\d\b", codigo), f"{ruta.name} tiene un EPSG UTM fijo"


def test_params_comunes_del_paso_no_confunde_casts():
    from etl.run_pipeline import params_comunes_del_paso

    comunes = {"srid_metrico": 32721}
    assert params_comunes_del_paso("ST_Transform(g, :srid_metrico)", comunes) == comunes
    assert params_comunes_del_paso("x::srid_metrico", comunes) == {}
    assert params_comunes_del_paso(":srid_metrico_otro", comunes) == {}
    assert params_comunes_del_paso("SELECT 1", comunes) == {}
