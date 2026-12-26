"""Lectura del INDEC desde GeoParquet nacional o shapefile (etl/indec/fuente.py)."""

import importlib.util
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

import area
import config
from etl.indec import fuente

RAIZ = Path(__file__).resolve().parent.parent


def cargar_preparador():
    spec = importlib.util.spec_from_file_location(
        "preparar_indec_nacional", RAIZ / "scripts" / "preparar_indec_nacional.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def censo_de_prueba() -> gpd.GeoDataFrame:
    """Tres radios: dos de 06357, uno de 06218 (departamento que no existe en 2010)."""
    return gpd.GeoDataFrame(
        {
            "REDCODE": ["063570101", "063570102", "062180101"],
            "CODDPTO": ["06357", "06357", "06218"],
            "DPTO_1": ["General Pueyrredon", "General Pueyrredon", "Chascomus"],
            "CODPROV": ["06", "06", "06"],
            "PROV_1": ["Buenos Aires"] * 3,
            "P_TOTAL": [100, 200, 300],
        },
        geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(5, 5, 6, 6)],
        crs="EPSG:4326",
    )


def escribir_shapefile(gdf, carpeta: Path, nombre: str) -> None:
    (carpeta / nombre).mkdir(parents=True, exist_ok=True)
    gdf.to_file(carpeta / nombre / f"{nombre}.shp", engine="pyogrio")


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """Shapefiles de prueba en raw/ y su conversion a parquet en indec/."""
    raw = tmp_path / "raw"
    censo = censo_de_prueba()
    escribir_shapefile(censo, raw, "Censo2022")
    escribir_shapefile(
        gpd.GeoDataFrame({"CODIGO": ["06357", "06217"], "NOMBRE": ["General Pueyrredon", "Chascomus"],
                          "IDPROV": ["06", "06"], "PROV": ["Buenos Aires"] * 2},
                         geometry=[box(0, 0, 2, 1), box(5, 5, 6, 6)], crs="EPSG:4326"),
        raw, "Departamentos_2010")
    escribir_shapefile(
        gpd.GeoDataFrame({"CODIGO": ["06"], "NOMBRE": ["Buenos Aires"]},
                         geometry=[box(-1, -1, 10, 10)], crs="EPSG:4326"),
        raw, "Provincias_2010")
    # Indicadores: uno con REDCODE vacio y el bueno en REDCODE_1, y transporte
    # sin ninguna fila de 06218.
    indicador = gpd.GeoDataFrame(
        {"REDCODE": ["063570101", "", "062180101"],
         "REDCODE_1": ["063570101", "063570102", "062180101"],
         "H_TOTAL": [10.0, 20.0, 30.0]},
        geometry=censo.geometry, crs="EPSG:4326")
    for nombre in ("IndicadoresHogares_2022", "IndicadoresPersonas_2022",
                   "EstratificacionRadios_2022", "EntornoUrbano_2022"):
        escribir_shapefile(indicador, raw, nombre)
    escribir_shapefile(indicador.iloc[:2], raw, "UsoTransporte_2022")

    salida = tmp_path / "indec"
    monkeypatch.setattr("sys.argv", ["preparar", str(raw), str(salida)])
    cargar_preparador().main()

    monkeypatch.setattr(config, "INDEC_DIR", raw)
    monkeypatch.setattr(config, "INDEC_PARQUET_DIR", salida)
    return raw, salida


def test_normalizar_redcode():
    assert fuente.normalizar_redcode("63570101") == "063570101"
    assert fuente.normalizar_redcode(63570101) == "063570101"
    assert fuente.normalizar_redcode(63570101.0) == "063570101"
    assert fuente.normalizar_redcode("63570101.0") == "063570101"
    assert fuente.normalizar_redcode(None) == ""
    assert fuente.normalizar_redcode(float("nan")) == ""


def test_departamento_del_radio_sale_de_coddpto_y_no_del_redcode():
    # Caso real: el radio 100700103 es de Choya (86063), no de 10070.
    censo = pd.DataFrame({"REDCODE": ["100700103"], "CODDPTO": ["86063"]})
    assert fuente.columna_filtro("censo", censo).tolist() == ["86063"]
    hogares = pd.DataFrame({"REDCODE": ["100700103", "063570101"]})
    assert fuente.columna_filtro("hogares", hogares).tolist() == ["10070", "06357"]
    assert fuente.columna_filtro("hogares", hogares, {"100700103": "86063"}).tolist() == ["86063", "06357"]


@pytest.mark.parametrize("clave", list(fuente.DATASETS))
def test_parquet_y_shapefile_dan_lo_mismo(datos, monkeypatch, clave):
    raw, salida = datos
    codigos = ["06"] if clave == "provincias" else ["06357"]
    columnas_extra = ["fuente"]

    desde_parquet = fuente.leer(clave, codigos, geometria=False)
    monkeypatch.setattr(config, "INDEC_PARQUET_DIR", salida / "no_existe")
    desde_shapefile = fuente.leer(clave, codigos, geometria=False)

    desde_parquet = desde_parquet.drop(columns=columnas_extra, errors="ignore")
    assert sorted(desde_parquet.columns) == sorted(desde_shapefile.columns)
    pd.testing.assert_frame_equal(
        desde_parquet[desde_shapefile.columns].reset_index(drop=True),
        desde_shapefile.reset_index(drop=True),
        check_dtype=False,
    )
    assert len(desde_shapefile) > 0


def test_lee_varios_departamentos_y_conserva_geometria(datos):
    censo = fuente.leer("censo", ["06357", "06218"])
    assert isinstance(censo, gpd.GeoDataFrame)
    assert sorted(censo["REDCODE"]) == ["062180101", "063570101", "063570102"]
    assert censo["P_TOTAL"].sum() == 600


def test_dataset_sin_filas_en_la_zona_no_falla(datos):
    assert len(fuente.leer("transporte", ["06218"], geometria=False)) == 0


def test_departamento_nuevo_se_arma_con_sus_radios(datos):
    deps = fuente.leer("departamentos", ["06357", "06218", "06217"])
    por_codigo = deps.set_index("dpto")
    # 06217 no tiene radios en 2022: no se incluye.
    assert sorted(por_codigo.index) == ["06218", "06357"]
    assert por_codigo.loc["06357", "fuente"] == "Departamentos_2010"
    assert por_codigo.loc["06218", "fuente"] == "radios_censo2022"
    assert por_codigo.loc["06218", "NOMBRE"] == "Chascomus"
    # La union pasa por UTM ida y vuelta: mismo cuadrado, a menos de 1 cm.
    assert por_codigo.loc["06218", "geometry"].symmetric_difference(box(5, 5, 6, 6)).area < 1e-7


def test_parquet_ordenado_y_con_bbox(datos):
    import pyarrow.parquet as pq
    _, salida = datos
    esquema = pq.read_schema(salida / "Censo2022.parquet")
    assert "bbox" in esquema.names
    assert "geometry" not in pq.read_schema(salida / "IndicadoresHogares_2022.parquet").names
    dptos = pd.read_parquet(salida / "Censo2022.parquet", columns=["dpto"])["dpto"].tolist()
    assert dptos == sorted(dptos)


def test_sin_datos_explica_que_hacer(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INDEC_DIR", tmp_path / "raw")
    monkeypatch.setattr(config, "INDEC_PARQUET_DIR", tmp_path / "indec")
    with pytest.raises(FileNotFoundError, match="preparar_indec_nacional"):
        fuente.leer("censo", ["06357"])


def test_area_departamentos_y_provincias():
    mdp = area.MAR_DEL_PLATA
    assert mdp.departamentos == ("06357",)
    assert mdp.provincias == ("06",)
    from dataclasses import replace
    dos = replace(mdp, otros_departamentos=("14014", "06357"))
    assert dos.departamentos == ("06357", "14014")
    assert dos.provincias == ("06", "14")
    with pytest.raises(ValueError, match="5 digitos"):
        replace(mdp, otros_departamentos=("6357",))


def test_comunas_de_caba_salen_de_sus_radios_y_quedan_validas(tmp_path):
    """02007 existe en 2010 como Comuna 7 y en 2022 es la Comuna 1: tiene que
    salir de sus radios. Dos radios con una ranura de 1e-9 grados entre si
    tienen que quedar en un solo poligono valido, tambien en UTM."""
    prep = cargar_preparador()
    raw = tmp_path / "raw"
    escribir_shapefile(
        gpd.GeoDataFrame({"CODIGO": ["02007", "06357"], "NOMBRE": ["Comuna 7", "General Pueyrredon"],
                          "IDPROV": ["02", "06"], "PROV": ["CABA", "Buenos Aires"]},
                         geometry=[box(-58.53, -34.65, -58.50, -34.62), box(-57.7, -38.1, -57.5, -37.9)],
                         crs="EPSG:4326"),
        raw, "Departamentos_2010")
    censo = gpd.GeoDataFrame(
        {"REDCODE": ["020070101", "020070102", "063570101"], "dpto": ["02007", "02007", "06357"],
         "DPTO_1": ["Comuna 1", "Comuna 1", "General Pueyrredon"], "CODPROV": ["02", "02", "06"],
         "PROV_1": ["CABA", "CABA", "Buenos Aires"]},
        geometry=[box(-58.38, -34.61, -58.37, -34.60), box(-58.37 + 1e-9, -34.61, -58.36, -34.60),
                  box(-57.6, -38.0, -57.59, -37.99)],
        crs="EPSG:4326")

    deps = prep.departamentos(raw, censo).set_index("dpto")
    comuna = deps.loc["02007"]
    assert comuna["fuente"] == "radios_censo2022"
    assert comuna["NOMBRE"] == "Comuna 1"
    assert comuna.geometry.geom_type == "Polygon"
    assert comuna.geometry.is_valid
    assert gpd.GeoSeries([comuna.geometry], crs="EPSG:4326").to_crs(32721).iloc[0].is_valid
    assert comuna.geometry.bounds == pytest.approx((-58.38, -34.61, -58.36, -34.60), abs=1e-6)
    # Fuera de CABA, un codigo que existe en 2010 conserva esa geometria.
    assert deps.loc["06357", "fuente"] == "Departamentos_2010"
