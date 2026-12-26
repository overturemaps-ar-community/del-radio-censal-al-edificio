"""Del bbox pedido al area efectiva (seleccion_area.py) y area.json (area.py)."""

import hashlib

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

import area
import config
import process_area
from area import Area, BBox
from etl.indec import fuente
from seleccion_area import AreaInvalida, area_km2, seleccionar, slug_de

# Grilla de radios de ~550 x 440 m cerca de Mar del Plata, en dos
# departamentos (columna x < 5: 06357; x >= 5: 06280), y un radio rural
# enorme al sur.
LADO = 0.005
X0, Y0 = -57.60, -38.00


def radios_de_prueba() -> gpd.GeoDataFrame:
    filas, geoms = [], []
    for i in range(10):
        for j in range(6):
            dpto = "06357" if i < 5 else "06280"
            filas.append({
                "REDCODE": f"{dpto}{i:02d}{j:02d}",
                "dpto": dpto,
                "DPTO_1": "General Pueyrredon" if dpto == "06357" else "General Alvarado",
                "CODPROV": "06",
                "PROV_1": "Buenos Aires",
                "P_TOTAL": 100,
            })
            geoms.append(box(X0 + i * LADO, Y0 + j * LADO, X0 + (i + 1) * LADO, Y0 + (j + 1) * LADO))
    # Radio rural de ~45 x 45 km pegado al sur de la grilla.
    filas.append({"REDCODE": "063579999", "dpto": "06357", "DPTO_1": "General Pueyrredon",
                  "CODPROV": "06", "PROV_1": "Buenos Aires", "P_TOTAL": 50})
    geoms.append(box(X0, Y0 - 0.4, X0 + 0.5, Y0))
    return gpd.GeoDataFrame(filas, geometry=geoms, crs="EPSG:4326")


@pytest.fixture
def censo(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INDEC_PARQUET_DIR", tmp_path)
    radios_de_prueba().to_parquet(tmp_path / "Censo2022.parquet", schema_version="1.1.0",
                                  write_covering_bbox=True)
    return tmp_path


def bbox_celdas(i0, j0, i1, j1, margen=0.0005) -> BBox:
    """Bbox que cubre las celdas [i0, i1) x [j0, j1) de la grilla, metido hacia adentro."""
    return BBox(X0 + i0 * LADO + margen, Y0 + j0 * LADO + margen,
                X0 + i1 * LADO - margen, Y0 + j1 * LADO - margen)


def test_elige_los_radios_que_toca_mas_el_margen(censo):
    sel = seleccionar(bbox_celdas(2, 2, 4, 4))
    # El bbox toca 2x2 radios; con el margen de 200 m entra el anillo de al lado.
    i_j = {(int(r[5:7]), int(r[7:9])) for r in sel.area.radios}
    assert i_j == {(i, j) for i in range(1, 5) for j in range(1, 5)}
    assert sel.poblacion == 1600
    assert sel.area.departamentos == ("06357",)
    assert sel.area.cobertura_h3 == "radios"


def test_bbox_de_descarga_cubre_los_radios_completos(censo):
    sel = seleccionar(bbox_celdas(2, 2, 4, 4))
    d = sel.area.bbox
    assert d.contiene(BBox(X0 + 1 * LADO, Y0 + 1 * LADO, X0 + 5 * LADO, Y0 + 5 * LADO))
    assert sel.area.bbox_pedido == bbox_celdas(2, 2, 4, 4)
    assert sel.area_efectiva_km2 > sel.area_pedida_km2


def test_dos_departamentos(censo):
    sel = seleccionar(bbox_celdas(4, 3, 6, 5))
    assert sel.area.departamentos == ("06280", "06357")
    assert {d[0] for d in sel.departamentos} == {"06280", "06357"}
    assert sel.area.provincias == ("06",)


def test_radio_rural_enorme_supera_el_area_efectiva(censo):
    with pytest.raises(AreaInvalida, match="063579999"):
        seleccionar(bbox_celdas(2, 0, 4, 2))
    # Con un tope mas alto, pasa y el radio rural queda en el area.
    sel = seleccionar(bbox_celdas(2, 0, 4, 2), max_efectiva_km2=5000)
    assert "063579999" in sel.area.radios
    assert sel.radio_mayor[0] == "063579999"


def test_bbox_en_el_mar(censo):
    with pytest.raises(AreaInvalida, match="no toca ningun radio"):
        seleccionar(BBox(-57.40, -37.90, -57.35, -37.85))


def test_bbox_fuera_de_argentina_o_grande():
    with pytest.raises(AreaInvalida, match="Argentina"):
        seleccionar(BBox(-3.8, 40.3, -3.6, 40.5))
    with pytest.raises(AreaInvalida, match="maximo es 100"):
        seleccionar(BBox(-59.5, -37.5, -58.5, -36.8))


def test_area_km2_aproximada():
    # Un cuadrado de 0,1 x 0,1 grados a 38 S mide ~11,1 x 8,8 km.
    assert area_km2(BBox(-57.6, -38.05, -57.5, -37.95)) == pytest.approx(97.6, rel=0.02)


def test_slug_estable_y_redondeado():
    a = BBox(-57.56, -38.01, -57.53, -37.99)
    b = BBox(-57.560001, -38.010001, -57.530001, -37.990001)
    assert slug_de(a) == slug_de(b)
    assert slug_de(a) != slug_de(BBox(-57.56, -38.01, -57.53, -37.98))
    assert slug_de(a).startswith("bbox_")


def test_sin_censo_nacional_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "INDEC_PARQUET_DIR", tmp_path)
    with pytest.raises(FileNotFoundError, match="censo nacional"):
        seleccionar(BBox(-57.56, -38.01, -57.53, -37.99))


def test_area_json_ida_y_vuelta(censo, tmp_path):
    sel = seleccionar(bbox_celdas(4, 3, 6, 5))
    ruta = tmp_path / "x" / "area.json"
    sel.area.guardar(ruta)
    assert Area.cargar(ruta) == sel.area
    assert Area.desde_dict(area.MAR_DEL_PLATA.como_dict()) == area.MAR_DEL_PLATA


def test_actual_lee_area_archivo(censo, tmp_path, monkeypatch):
    sel = seleccionar(bbox_celdas(2, 2, 4, 4))
    ruta = tmp_path / "area.json"
    sel.area.guardar(ruta)
    monkeypatch.setattr(area, "_actual", None)
    monkeypatch.setenv(area.VARIABLE_AREA, str(ruta))
    assert area.actual() == sel.area
    monkeypatch.setattr(area, "_actual", None)
    monkeypatch.delenv(area.VARIABLE_AREA)
    assert area.actual() is area.MAR_DEL_PLATA
    assert area.MAR_DEL_PLATA.cobertura_h3 == config.H3_COBERTURA


def test_radios_invalidos():
    from dataclasses import replace
    with pytest.raises(ValueError, match="9 digitos"):
        replace(area.MAR_DEL_PLATA, radios=("0635701",))


def test_leer_filtra_por_radio(censo):
    df = fuente.leer("censo", ["06357"], geometria=False, radios=["063570203", "063570204"])
    assert sorted(df["REDCODE"]) == ["063570203", "063570204"]
    with pytest.raises(ValueError, match="no tiene radios"):
        fuente.leer("provincias", ["06"], radios=["063570203"])


def test_descargar_release_verifica_sha(tmp_path, monkeypatch):
    origen = tmp_path / "release"
    origen.mkdir()
    (origen / "a.parquet").write_bytes(b"contenido")
    (origen / "b.parquet").write_bytes(b"otro")
    bueno = hashlib.sha256(b"contenido").hexdigest()
    destino = tmp_path / "indec"

    monkeypatch.setattr(fuente, "SHA256_RELEASE", {"a.parquet": bueno})
    bajados = fuente.descargar_release(destino, origen.as_uri())
    assert [p.name for p in bajados] == ["a.parquet"]
    assert fuente.descargar_release(destino, origen.as_uri()) == []  # ya estaba

    monkeypatch.setattr(fuente, "SHA256_RELEASE", {"b.parquet": bueno})
    with pytest.raises(ValueError, match="SHA-256"):
        fuente.descargar_release(destino, origen.as_uri())
    assert not (destino / "b.parquet").exists()
    assert not list(destino.glob("*.part"))


def test_process_area_solo_area(censo, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(fuente, "censo_nacional_disponible", lambda: True)
    b = bbox_celdas(2, 2, 4, 4)
    salida = tmp_path / "res"
    assert process_area.main([f"--bbox={b.como_texto()}", "--output", str(salida), "--solo-area"]) == 0
    carpeta = salida / slug_de(b)
    assert Area.cargar(carpeta / "area.json").radios
    assert pd.read_json(carpeta / "seleccion.json", typ="series")["radios"] == 16
    assert process_area.main(["--bbox=1,2,3", "--output", str(salida)]) == 2
    assert "ERROR" in capsys.readouterr().err


def test_nombre_de_base_y_resguardo():
    assert process_area.nombre_base("bbox_247e06e3cc") == "radio_bbox_247e06e3cc"
    # Nunca se crea ni borra una base que no sea de una corrida por bbox.
    with pytest.raises(ValueError, match="solo se manejan"):
        process_area.preparar_base("overture_mdp", rehacer=True)


def test_verify_umbrales_de_un_area_de_bbox(censo):
    import importlib.util
    spec = importlib.util.spec_from_file_location("verify", process_area.RAIZ / "scripts" / "verify.py")
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)

    assert verify.checks_para(area.MAR_DEL_PLATA) is verify.CHECKS
    sel = seleccionar(bbox_celdas(4, 3, 6, 5))
    checks = {nombre: (esperado, op) for nombre, _, esperado, op in verify.checks_para(sel.area)}
    assert checks["Departamento cargado"] == (2, "=")
    assert checks["Radios censales"] == (len(sel.area.radios), "=")
    assert checks["Edificios aptos dasimetrico"] == (0, ">")
    assert checks["Uso de transporte"] == (-1, ">")
    # Los invariantes no cambian.
    assert checks["Radios con poblacion repartida distinta del censo"] == (0, "=")
    assert len(checks) == len(verify.CHECKS)


def test_corrida_registra_tiempos_aunque_falle(tmp_path):
    import json
    import os
    malo = tmp_path / "malo.py"
    malo.write_text("print('hola'); raise SystemExit(3)\n")
    bueno = tmp_path / "bueno.py"
    bueno.write_text("print('todo bien')\n")
    corrida = process_area.Corrida(tmp_path, dict(os.environ))
    corrida.script("bueno", str(bueno))
    with pytest.raises(process_area.FalloPaso, match="codigo 3"):
        corrida.script("malo", str(malo))
    corrida.cerrar()
    tiempos = json.loads((tmp_path / "tiempos.json").read_text())
    assert [(t["paso"], t["estado"]) for t in tiempos] == [("bueno", "ok"), ("malo", "fallo")]
    log = (tmp_path / "corrida.log").read_text()
    assert "todo bien" in log and "hola" in log


def test_conservacion_con_poblacion_sin_edificios_y_decimal():
    import importlib.util
    from decimal import Decimal
    spec = importlib.util.spec_from_file_location("verify", process_area.RAIZ / "scripts" / "verify.py")
    verify = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify)

    # Mar del Plata: mismo texto que la v1.0.
    estado, linea, ok = verify.linea_conservacion("edificios", 660333.14, 660569, 0)
    assert ok and linea == "edificios           660,333 hab (99.96% de 660,569 censados)"
    # Zona rural: 300 hab en radios sin edificios, con los tipos que devuelve Postgres.
    estado, linea, ok = verify.linea_conservacion("edificios", Decimal("700.0"), 1000, Decimal("300"))
    assert ok and "100.00% de 700 censados en radios con edificios" in linea
    # El metodo por area se sigue midiendo contra el censo entero.
    estado, linea, ok = verify.linea_conservacion("areal_censal", 999.0, Decimal("1000"), Decimal("300"))
    assert ok and "99.90% de 1,000 censados" in linea
    assert not verify.linea_conservacion("edificios", 600.0, 1000, 300)[2]


def test_sin_red_para_el_censo_da_mensaje(tmp_path, monkeypatch, capsys):
    def falla(*a, **k):
        raise OSError("sin conexion")
    monkeypatch.setattr(fuente, "censo_nacional_disponible", lambda: False)
    monkeypatch.setattr(fuente, "descargar_release", falla)
    assert process_area.main(["--bbox=-57.56,-38.01,-57.53,-37.99", "--output", str(tmp_path)]) == 2
    assert "no se pudo bajar el censo nacional" in capsys.readouterr().err


@pytest.mark.parametrize("valor,esperado", [(None, True), ("true", True), ("1", True),
                                            ("false", False), ("0", False), (" FALSE ", False), ("no", False)])
def test_usar_gba_desde_el_entorno(valor, esperado):
    import os
    import subprocess
    import sys
    entorno = {k: v for k, v in os.environ.items() if k != "USAR_GBA"}
    if valor is not None:
        entorno["USAR_GBA"] = valor
    salida = subprocess.run([sys.executable, "-c", "import config; print(config.USAR_GBA)"],
                            cwd=process_area.RAIZ, env=entorno, capture_output=True, text=True, check=True)
    assert salida.stdout.strip() == str(esperado)


def test_sin_gba_usa_carpeta_propia(censo, tmp_path, monkeypatch):
    monkeypatch.setattr(fuente, "censo_nacional_disponible", lambda: True)
    monkeypatch.setattr(config, "USAR_GBA", False)
    b = bbox_celdas(2, 2, 4, 4)
    assert process_area.main([f"--bbox={b.como_texto()}", "--output", str(tmp_path), "--solo-area"]) == 0
    assert (tmp_path / f"{slug_de(b)}_sin_gba" / "area.json").exists()
    assert not (tmp_path / slug_de(b)).exists()
    assert process_area.nombre_base(f"{slug_de(b)}_sin_gba").startswith("radio_bbox_")
