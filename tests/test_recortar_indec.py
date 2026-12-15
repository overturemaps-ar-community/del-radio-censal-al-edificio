"""Reglas de filtro del recorte de shapefiles del INDEC (scripts/recortar_indec.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import recortar_indec as r  # noqa: E402


def test_normalizar_codigo():
    assert r.normalizar_codigo("6357", 5) == "06357"
    assert r.normalizar_codigo("63570607.0", 9) == "063570607"
    assert r.normalizar_codigo("  063570607 ", 9) == "063570607"
    assert r.normalizar_codigo("", 9) == ""


def test_conservar_por_dataset():
    assert r.conservar("Provincias_2010", "CODIGO", "06")
    assert not r.conservar("Provincias_2010", "CODIGO", "02")
    assert r.conservar("Departamentos_2010", "CODIGO", "06357")
    assert not r.conservar("Departamentos_2010", "CODIGO", "06356")
    assert r.conservar("Censo2022", "CODDPTO", "6357")
    assert r.conservar("IndicadoresHogares_2022", "REDCODE", "63570607")
    assert not r.conservar("IndicadoresHogares_2022", "REDCODE", "063560607")
