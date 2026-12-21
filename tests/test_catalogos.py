"""Los catalogos dim.* (JSON versionados) son coherentes entre si y con los modelos."""

import re

from database.models.dim import CensusVariable, PoiCategory
from database.seeds.common import leer_json


def _valores_permitidos(modelo, nombre_check):
    for c in modelo.__table__.constraints:
        if getattr(c, "name", None) == nombre_check:
            return set(re.findall(r"'([^']+)'", str(c.sqltext)))
    raise AssertionError(f"{modelo.__name__} no tiene {nombre_check}")


def test_census_variable_completo_y_sin_duplicados():
    filas = leer_json("census_variable.json")
    assert len(filas) == 174
    claves = [(f["tabla_origen"], f["codigo"]) for f in filas]
    assert len(set(claves)) == len(claves)


def test_census_variable_respeta_checks():
    filas = leer_json("census_variable.json")
    grupos = _valores_permitidos(CensusVariable, "ck_census_variable_grupo")
    universos = _valores_permitidos(CensusVariable, "ck_census_variable_universo")
    for f in filas:
        assert f["grupo"] in grupos, f
        assert f["universo"] in universos, f


def test_census_variable_98_activas_y_aditivas():
    activas = [f for f in leer_json("census_variable.json") if f["incluida_h3_census"]]
    assert len(activas) == 98
    assert all(f["aditiva"] for f in activas)


def test_census_variable_columnas_del_modelo():
    columnas = {c.name for c in CensusVariable.__table__.columns}
    for f in leer_json("census_variable.json"):
        assert set(f) <= columnas, set(f) - columnas


def test_poi_category_completo_y_respeta_checks():
    filas = leer_json("poi_category.json")
    assert len(filas) == 746
    claves = [f["category_primary"] for f in filas]
    assert len(set(claves)) == len(claves)
    usos = _valores_permitidos(PoiCategory, "ck_poi_category_uso_dasimetrico")
    for f in filas:
        assert f["uso_dasimetrico"] is None or f["uso_dasimetrico"] in usos, f
    columnas = {c.name for c in PoiCategory.__table__.columns}
    for f in filas:
        assert set(f) <= columnas, set(f) - columnas


def test_poi_category_se_reconstruye_igual_desde_las_equivalencias():
    """poi_category.json es exactamente lo que genera construir_poi_category.py
    a partir de la tabla de equivalencias: nadie lo edito a mano sin
    actualizar el script (o al reves)."""
    from database.seeds import construir_poi_category as c

    generado = c.construir(leer_json(c.EQUIVALENCIAS.name))
    actual = leer_json("poi_category.json")
    assert [dict(f) for f in actual] == generado


def test_poi_category_conserva_las_exclusiones_de_la_v1():
    """Toda taxonomia cuya categoria vieja excluia edificios en la v1.0 sigue
    excluyendolos, salvo las decididas explicitamente (grocery_store)."""
    from database.seeds import construir_poi_category as c

    catalogo = {f["category_primary"]: f for f in leer_json("poi_category.json")}
    for eq in leer_json(c.EQUIVALENCIAS.name):
        t = eq["taxonomy_primary"]
        if eq["uso_dasimetrico"] and t not in c.DECISIONES:
            assert catalogo[t]["uso_dasimetrico"] == eq["uso_dasimetrico"], (t, eq)
    assert catalogo["grocery_store"]["uso_dasimetrico"] is None
    assert catalogo["religious_organization"]["uso_dasimetrico"] == "institucional_duro"
    assert {"motorcycle_dealer", "motorcycle_repair", "motorsports_store"} <= {
        t for t, f in catalogo.items() if f["subgrupo"] == "motos"
    }
