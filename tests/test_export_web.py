"""Recorte del visor a un bbox (scripts/export_web.py) y manifest.json (process_area.py)."""

import hashlib
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

import area
import process_area
from area import BBox

RAIZ = Path(__file__).resolve().parent.parent


def cargar_export():
    spec = importlib.util.spec_from_file_location("export_web", RAIZ / "scripts" / "export_web.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


AREA_BBOX = replace(area.MAR_DEL_PLATA, slug="bbox_x", marcos_zonas_demo=(),
                    bbox_pedido=BBox(-57.56, -38.01, -57.53, -37.99), radios=("063570101",))


def test_mar_del_plata_no_se_recorta():
    ew = cargar_export()
    assert ew.envolvente_recorte(area.MAR_DEL_PLATA) is None
    # Sin recorte, las consultas son exactamente las de la v1.0.
    assert ew._cruza("geom", None) == ""
    assert ew._cruza("geom", None, "WHERE") == ""


def test_area_de_bbox_se_recorta_al_bbox_pedido():
    ew = cargar_export()
    env = ew.envolvente_recorte(AREA_BBOX)
    assert env == "ST_MakeEnvelope(-57.56, -38.01, -57.53, -37.99, 4326)"
    assert ew._cruza("c.geom", env, "WHERE") == f" WHERE ST_Intersects(c.geom, {env})"


class _Conn:
    """Devuelve el release para la consulta de meta.snapshot y el lugar para la de geo_entity."""
    def execute(self, consulta, *a, **k):
        valor = "2026-12-16.0" if "meta.snapshot" in str(consulta) else "Tandil (Buenos Aires)"

        class R:
            def scalar(self):
                return valor
        return R()


def capa(**columnas):
    n = len(next(iter(columnas.values()))) if columnas else 0
    return gpd.GeoDataFrame(columnas, geometry=[Point(0, i) for i in range(n)], crs="EPSG:4326")


def test_resumen_del_recorte_y_capas_vacias():
    ew = cargar_export()
    capas = {
        "celdas": capa(pob=[10.4, 0.0, 5.3]),
        "celdas_censal": capa(pob=[1.0]),
        "radios": capa(pob=[100.0, 50.0]),
        "edificios": capa(pob=[3.0, 0.0]),
        "pois": capa(grupo=[]),
    }
    r = ew.resumen_recorte(_Conn(), capas, AREA_BBOX)
    assert r["poblacion"] == 16
    assert r["radios"] == 2
    assert (r["edificios"], r["edificios_con_pob"], r["celdas_con_pob"]) == (2, 1, 2)
    assert r["bbox"] == [-57.56, -38.01, -57.53, -37.99]
    assert r["capas"] == ["celdas", "celdas_censal", "radios", "edificios"]
    assert r["overture"] == "2026-12-16.0"
    assert r["lugar"] == "Tandil (Buenos Aires)"


def test_capa_vacia_no_deja_pmtiles_viejo(tmp_path):
    ew = cargar_export()
    viejo = tmp_path / "pois.pmtiles"
    viejo.write_bytes(b"de otra corrida")
    ew.tippecanoe("pois", [], tmp_path, tmp_path / "tmp")  # sin pois.fgb
    assert not viejo.exists()


def test_manifest_lista_todo_con_sha(tmp_path):
    (tmp_path / "web" / "valores").mkdir(parents=True)
    (tmp_path / "area.json").write_text("{}")
    (tmp_path / "web" / "valores" / "x.json").write_bytes(b"[1,2]")
    (tmp_path / "manifest.json").write_text("viejo")
    ruta = process_area.escribir_manifest(tmp_path, {"slug": "bbox_x"})
    m = json.loads(ruta.read_text())
    assert m["slug"] == "bbox_x"
    por_ruta = {a["ruta"]: a for a in m["archivos"]}
    assert set(por_ruta) == {"area.json", "web/valores/x.json"}
    assert por_ruta["web/valores/x.json"]["sha256"] == hashlib.sha256(b"[1,2]").hexdigest()
    assert por_ruta["web/valores/x.json"]["bytes"] == 5
    assert not (tmp_path / "manifest.json.part").exists()
