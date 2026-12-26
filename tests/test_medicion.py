"""Corridas de medicion de la etapa 6 (scripts/medicion.py)."""

import importlib.util
import json
import re
from pathlib import Path

import pytest

from seleccion_area import area_km2

RAIZ = Path(__file__).resolve().parent.parent


def cargar():
    spec = importlib.util.spec_from_file_location("medicion", RAIZ / "scripts" / "medicion.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("km2", [25, 50, 100])
@pytest.mark.parametrize("lat", [-34.6, -38.7, -55.0])
def test_cuadrado_tiene_la_superficie_pedida(km2, lat):
    m = cargar()
    b = m.cuadrado(-60.0, lat, km2)
    assert area_km2(b) == pytest.approx(km2, rel=0.01)
    assert b.xmin < -60.0 < b.xmax and b.ymin < lat < b.ymax


def test_nueve_corridas_con_job_id_valido_para_el_workflow():
    m = cargar()
    lista = list(m.corridas())
    assert len(lista) == 9
    ids = [c[0] for c in lista]
    assert len(set(ids)) == 9
    # La misma regla que valida process-area.yml.
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", i) for i in ids)


def _artifact(carpeta: Path, completa: bool):
    sub = carpeta / "bbox_abc"
    (sub / "web").mkdir(parents=True)
    (sub / "seleccion.json").write_text(json.dumps(
        {"area_efectiva_km2": 34.2, "radios": 1134, "poblacion": 855385}))
    (sub / "resumen.json").write_text(json.dumps({"edificios": 100, "lugares": 10, "celdas": 50}))
    tiempos = [{"paso": "overture_descarga", "segundos": 120.0, "estado": "ok"},
               {"paso": "gba_descarga", "segundos": 240.0, "estado": "ok"},
               {"paso": "pipeline", "segundos": 60.0, "estado": "ok" if completa else "fallo"}]
    (sub / "tiempos.json").write_text(json.dumps(tiempos))
    (carpeta / "recursos.json").write_text(json.dumps(
        {"memoria_max_postgres_bytes": 2_000_000_000, "memoria_max_python_bytes": None,
         "tamano_bases_bytes": 500_000_000, "disco_usado_por_la_corrida_bytes": 3_000_000_000}))
    if completa:
        (sub / "manifest.json").write_text(json.dumps({"archivos": [
            {"ruta": "web/celdas.pmtiles", "bytes": 1_500_000},
            {"ruta": "web/edificios.pmtiles", "bytes": 2_500_000},
            {"ruta": "resumen.json", "bytes": 500}]}))


def test_fila_de_una_corrida_completa(tmp_path):
    m = cargar()
    _artifact(tmp_path, completa=True)
    f = m.fila_de(tmp_path, "medicion-densa-25", "Centro de CABA", 25)
    assert f["estado"] == "ok"
    assert f["minutos_total"] == 7.0
    assert (f["s_gba_descarga"], f["s_web"]) == (240.0, None)
    assert f["web_mb"] == 4.0
    assert (f["postgres_mem_mb"], f["python_mem_mb"], f["bases_mb"]) == (2000, None, 500)
    assert (f["radios"], f["habitantes"], f["edificios"]) == (1134, 855385, 100)


def test_fila_de_una_corrida_fallida(tmp_path):
    m = cargar()
    _artifact(tmp_path, completa=False)
    f = m.fila_de(tmp_path, "medicion-densa-25", "Centro de CABA", 25)
    assert f["estado"] == "fallo en pipeline"
    assert f["web_mb"] is None


def test_informe_en_markdown(tmp_path, monkeypatch):
    m = cargar()
    _artifact(tmp_path, completa=True)
    monkeypatch.setattr(m, "INFORME", tmp_path / "MEDICION.md")
    filas = [m.fila_de(tmp_path, "medicion-densa-25", "Centro de CABA", 25)]
    m.escribir_informe(filas, {"town_hall": {"basic_category": "government_office", "lugares": 7, "corridas": 1}})
    texto = (tmp_path / "MEDICION.md").read_text()
    assert "| medicion-densa-25 | 25 | 34,2 | 1.134 | 855.385 |" in texto
    assert "sin clasificar en las 1 corridas: 1" in texto


def test_lanzar_reintenta_si_falla_la_red(monkeypatch):
    m = cargar()
    llamadas = []

    class R:
        def __init__(self, codigo):
            self.returncode = codigo

    respuestas = iter([1, 0] + [0] * 8)  # la primera falla, el reintento anda
    monkeypatch.setattr(m.subprocess, "run", lambda cmd: llamadas.append(cmd) or R(next(respuestas)))
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    m.lanzar()
    assert len(llamadas) == 10
    assert llamadas[0] == llamadas[1]


def test_lanzar_se_corta_si_no_hay_red(monkeypatch):
    m = cargar()
    monkeypatch.setattr(m.subprocess, "run", lambda cmd: type("R", (), {"returncode": 1})())
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="medicion-densa-25"):
        m.lanzar()


class _Gh:
    """Simula gh: `api` devuelve el artifact mas nuevo; `run download` escribe recursos.json."""
    def __init__(self, artifact):
        self.artifact = artifact
        self.bajadas = []

    def __call__(self, cmd, capture_output=True, text=True):
        R = type("R", (), {})
        r = R()
        r.returncode, r.stderr, r.stdout = 0, "", ""
        if cmd[:2] == ["gh", "api"]:
            r.stdout = f"{self.artifact} 99\n" if self.artifact else ""
        elif cmd[:3] == ["gh", "run", "download"]:
            self.bajadas.append(cmd[3])
            destino = Path(cmd[cmd.index("-D") + 1])
            (destino / "recursos.json").write_text(json.dumps({"artifact": self.artifact}))
        return r


def test_bajar_reemplaza_por_el_artifact_mas_nuevo(tmp_path, monkeypatch):
    m = cargar()
    monkeypatch.setattr(m, "DESTINO", tmp_path)
    gh = _Gh(artifact=None)
    monkeypatch.setattr(m.subprocess, "run", gh)
    assert m.bajar("medicion-densa-25") is None           # todavia no hay

    gh.artifact = 111
    carpeta = m.bajar("medicion-densa-25")
    assert json.loads((carpeta / "recursos.json").read_text())["artifact"] == 111
    m.bajar("medicion-densa-25")                          # el mismo: no se vuelve a bajar
    assert gh.bajadas == ["99"]

    gh.artifact = 222                                      # se relanzo la medicion
    (carpeta / "viejo.txt").write_text("de la corrida anterior")
    m.bajar("medicion-densa-25")
    assert json.loads((carpeta / "recursos.json").read_text())["artifact"] == 222
    assert not (carpeta / "viejo.txt").exists()


def test_lanzar_solo_una_zona(monkeypatch):
    m = cargar()
    lanzadas = []
    monkeypatch.setattr(m.subprocess, "run",
                        lambda cmd: lanzadas.append(cmd[-1]) or type("R", (), {"returncode": 0})())
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    m.lanzar(["densa"])
    assert lanzadas == ["job_id=medicion-densa-25", "job_id=medicion-densa-50", "job_id=medicion-densa-100"]
