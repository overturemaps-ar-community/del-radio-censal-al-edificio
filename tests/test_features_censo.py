"""El SQL generado para feat.h3_census coincide con el catalogo y con el modelo."""

import re

from database.models.feat import H3Census
from database.seeds.common import leer_json
from etl.h3 import features_censo


def _paso(monkeypatch):
    activas = [
        {"tabla_origen": f["tabla_origen"], "codigo": f["codigo"], "universo": f["universo"]}
        for f in leer_json("census_variable.json")
        if f["incluida_h3_census"]
    ]
    monkeypatch.setattr(features_censo, "_cargar_variables_activas", lambda engine: activas)
    return features_censo.construir_paso_features_censo(
        engine=None, censo_year=2022, snapshot_id_overture=2, snapshot_id_censo=1
    )


def test_columnas_insert_iguales_al_modelo(monkeypatch):
    _, sql, params = _paso(monkeypatch)
    insert = re.search(r"INSERT INTO feat\.h3_census \(([^)]*)\)", sql).group(1)
    columnas_sql = [c.strip() for c in insert.split(",")]
    assert len(columnas_sql) == len(set(columnas_sql))
    columnas_modelo = {c.name for c in H3Census.__table__.columns}
    assert set(columnas_sql) == columnas_modelo
    assert sum(c.endswith("_est") or c in features_censo.COLUMNA_OVERRIDE.values()
               for c in columnas_sql) == 98
    assert params == {"censo_year": 2022, "snapshot_id_censo": 1, "snapshot_id_overture": 2}


def test_todas_las_tablas_activas_tienen_alias(monkeypatch):
    _, sql, _ = _paso(monkeypatch)
    tablas = {f["tabla_origen"] for f in leer_json("census_variable.json") if f["incluida_h3_census"]}
    assert tablas <= set(features_censo.ALIAS_POR_TABLA)
    for tabla in tablas:
        assert f"demo.{tabla}" in sql
