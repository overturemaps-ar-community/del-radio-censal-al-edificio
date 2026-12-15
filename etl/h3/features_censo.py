"""Genera dinamicamente el INSERT de feat.h3_census a partir de las variables
marcadas incluida_h3_census=true en dim.census_variable.

Por que un .py y no un .sql estatico (a diferencia del resto de etl/h3/*.sql):
la lista de columnas a sumar por celda depende de que filas de
dim.census_variable tengan incluida_h3_census=true -- ese es el mecanismo de
extensibilidad para incorporar variables nuevas facilmente. Con un SQL
estatico, agregar una variable requeriria editar este archivo a mano cada
vez (ademas del UPDATE a dim.census_variable y el ALTER TABLE de
feat.h3_census); con el enfoque dinamico, agregar una variable es SOLO los
pasos documentados en el docstring de feat.h3_census (database/models/feat.py)
-- este archivo se regenera solo en la proxima corrida del pipeline, sin
tocar codigo.

Sin prefijo numerico en el nombre (a diferencia de 01_generar_celdas.sql,
05_cell_radio_share.sql, etc): "06_features_censo" no es un identificador
Python valido (empieza con digito), no se puede importar con
`from etl.h3 import 06_features_censo`. El orden de ejecucion dentro del
pipeline se documenta en el comentario de construir_pasos() de
etl/run_pipeline.py, no en el nombre del archivo.

ALCANCE: se activan las 98 variables aditivas (grupos A+B+F de
dim.census_variable) sobre las 6 tablas fuente, incluyendo las tres de
cobertura parcial (estratificacion, entorno_urbano, transporte --
76%/76%/70,7%). Caso real de colision de nombre de columna: `h_telefono`
existe en DOS tablas activas (censo2022_estratificacion_radio = posesion
del hogar, censo2022_entorno_urbano_radio = infraestructura del entorno --
variables DISTINTAS que casualmente comparten `codigo`, ver dim.py).
Resuelto con COLUMNA_OVERRIDE mas abajo -- unico caso real hoy entre las 98
variables activas (ningun otro `codigo` se repite entre las 6 tablas).

Mapeo tabla_origen -> alias SQL: unico lugar que conoce las 6 tablas
fisicas. Si en el futuro se activa una variable de una tabla nueva, agregar
su alias en ALIAS_POR_TABLA y su JOIN en _construir_joins().
"""

from sqlalchemy import text

# tabla_origen (PK de dim.census_variable) -> alias SQL usado en el JOIN.
# Extender aca cuando se active una variable de una tabla nueva (ver el
# docstring de arriba).
ALIAS_POR_TABLA = {
    "censo2022_radio": "r",
    "censo2022_hogar_indicadores_radio": "h",
    "censo2022_indicadores_personas_radio": "p",
    "censo2022_estratificacion_radio": "e",
    "censo2022_entorno_urbano_radio": "u",
    "censo2022_transporte_radio": "t",
}

# (tabla_origen, codigo) -> nombre de columna a usar en feat.h3_census, para
# los casos donde el nombre default (f"{codigo}_est") no coincide con la
# columna real del modelo. Dos motivos distintos:
#   1. Colision real: el `codigo` por si solo se repite entre dos tablas
#      activas (h_telefono existe en estratificacion Y entorno_urbano, con
#      significados distintos -- ver el docstring de arriba).
#   2. Nombres truncados que ya terminan en "_" (limite de 10 caracteres del
#      shapefile .dbf de origen, ver census_variable_seed.py): el default
#      f"{codigo}_est" les agrega un SEGUNDO guion bajo
#      ("p1317_sin_" + "_est" = "p1317_sin__est"), que no coincide con el
#      nombre de columna que se eligio a mano en database/models/feat.py
#      ("p1317_sin_est", un solo guion). Estos son exactamente los 4 casos
#      entre las 98 variables activas, ningun otro.
COLUMNA_OVERRIDE = {
    ("censo2022_estratificacion_radio", "h_telefono"): "h_telefono_estrat_est",
    ("censo2022_entorno_urbano_radio", "h_telefono"): "h_telefono_entorno_est",
    ("censo2022_indicadores_personas_radio", "p1317_sin_"): "p1317_sin_est",
    ("censo2022_indicadores_personas_radio", "p1425_sin_"): "p1425_sin_est",
    ("censo2022_indicadores_personas_radio", "p1829_sin_"): "p1829_sin_est",
    ("censo2022_indicadores_personas_radio", "p_pension_"): "p_pension_est",
}

# etiqueta de cobertura (usada en el nombre de columna cobertura_<etiqueta>)
# -> alias SQL. Una fila por TABLA FISICA, no por "universo" -- dos tablas
# pueden compartir universo='hogares' (hogar_indicadores 100% cobertura,
# estratificacion 76%) y mezclarlas bajo una sola columna de cobertura
# ocultaria justamente la diferencia que esta columna existe para mostrar.
ALIAS_COBERTURA = {
    "personas": "p",
    "hogares": "h",
    "estratificacion": "e",
    "entorno": "u",
    "transporte": "t",
}


def _cargar_variables_activas(engine):
    """Lee dim.census_variable WHERE incluida_h3_census=true.
    Devuelve una lista de dicts (tabla_origen, codigo, universo)."""
    with engine.connect() as conn:
        filas = conn.execute(text(
            "SELECT tabla_origen, codigo, universo FROM dim.census_variable "
            "WHERE incluida_h3_census = true ORDER BY tabla_origen, codigo"
        )).mappings().all()
    if not filas:
        raise RuntimeError(
            "dim.census_variable no tiene ninguna fila con incluida_h3_census=true. "
            "Revisar database/seeds/data/census_variable.json "
            "y correr python database/init_db.py."
        )
    return [dict(f) for f in filas]


def _construir_joins(censo_year):
    """JOINs contra las 6 tablas fuente. 'r' (censo2022_radio) es INNER --
    h3.cell_radio_share.radio_geo_entity_id siempre tiene fila en
    censo2022_radio, por construccion (03_redistribucion_dasimetrica.sql ya
    filtra c.p_total > 0 contra la misma tabla). Las otras 5 son LEFT (para
    poder calcular cobertura_<etiqueta> en vez de descartar la celda entera
    si un radio no tiene dato en esa tabla -- especialmente importante para
    estratificacion/entorno_urbano/transporte, con 76%/76%/70.7% de
    cobertura real)."""
    return (
        f"JOIN demo.censo2022_radio r "
        f"ON r.radio_geo_entity_id = s.radio_geo_entity_id AND r.year = {censo_year}\n"
        f"LEFT JOIN demo.censo2022_hogar_indicadores_radio h "
        f"ON h.radio_geo_entity_id = s.radio_geo_entity_id AND h.year = {censo_year}\n"
        f"LEFT JOIN demo.censo2022_indicadores_personas_radio p "
        f"ON p.radio_geo_entity_id = s.radio_geo_entity_id AND p.year = {censo_year}\n"
        f"LEFT JOIN demo.censo2022_estratificacion_radio e "
        f"ON e.radio_geo_entity_id = s.radio_geo_entity_id AND e.year = {censo_year}\n"
        f"LEFT JOIN demo.censo2022_entorno_urbano_radio u "
        f"ON u.radio_geo_entity_id = s.radio_geo_entity_id AND u.year = {censo_year}\n"
        f"LEFT JOIN demo.censo2022_transporte_radio t "
        f"ON t.radio_geo_entity_id = s.radio_geo_entity_id AND t.year = {censo_year}"
    )


def construir_paso_features_censo(engine, censo_year, snapshot_id_overture, snapshot_id_censo):
    """Arma el paso (etiqueta, sql, params) de feat.h3_census para
    etl/run_pipeline.py, leyendo la lista de columnas activas de
    dim.census_variable en el momento en que se arma el pipeline (una sola
    vez, al construir los pasos -- no en cada corrida de verify.py).
    """
    variables = _cargar_variables_activas(engine)

    columnas_insert = ["h3_index", "censo", "snapshot_id"]
    expresiones_select = ["s.h3_index", ":censo_year", ":snapshot_id_censo"]

    vistos = set()
    for var in variables:
        tabla_origen = var["tabla_origen"]
        codigo = var["codigo"]
        alias = ALIAS_POR_TABLA.get(tabla_origen)
        if alias is None:
            raise RuntimeError(
                f"dim.census_variable tiene incluida_h3_census=true para "
                f"'{tabla_origen}.{codigo}' pero esa tabla no esta en "
                f"ALIAS_POR_TABLA (etl/h3/features_censo.py). Agregar su "
                f"alias y JOIN antes de correr el pipeline."
            )
        columna_est = COLUMNA_OVERRIDE.get((tabla_origen, codigo), f"{codigo}_est")
        if columna_est in vistos:
            raise RuntimeError(
                f"Colision de nombre de columna: '{columna_est}' ya fue generada "
                f"por otra variable (codigo '{codigo}' no es unico entre las "
                f"tablas activas -- ver la nota de PK compuesta en "
                f"database/models/dim.py). Agregar una entrada a "
                f"COLUMNA_OVERRIDE en este archivo para desambiguar."
            )
        vistos.add(columna_est)

        columnas_insert.append(columna_est)
        expresiones_select.append(f"SUM(s.share_sum * {alias}.{codigo}) AS {columna_est}")

    # Cobertura por tabla fisica -- fraccion del share_sum de la celda que
    # vino de un radio con dato real en esa tabla. LEFT JOIN, no INNER, para
    # que un radio sin dato en una tabla de cobertura parcial no descarte la
    # celda entera, solo baje su cobertura reportada.
    for etiqueta, alias in ALIAS_COBERTURA.items():
        columnas_insert.append(f"cobertura_{etiqueta}")
        expresiones_select.append(
            f"SUM(s.share_sum) FILTER (WHERE {alias}.radio_geo_entity_id IS NOT NULL) "
            f"/ NULLIF(SUM(s.share_sum), 0) AS cobertura_{etiqueta}"
        )

    joins = _construir_joins(censo_year)
    sep = ",\n    "

    sql = f"""
-- Generado dinamicamente por etl/h3/features_censo.py a partir de las
-- {len(variables)} variables con incluida_h3_census=true en
-- dim.census_variable. No editar a mano -- para agregar una variable, ver
-- el docstring de feat.h3_census en database/models/feat.py.
--
-- DELETE scoped SOLO por censo (no por snapshot_id): la PK de feat.h3_census
-- es (h3_index, censo), sin snapshot_id -- a diferencia de
-- h3.cell_radio_share/feat.h3_population (que SI incluyen snapshot_id en la
-- PK; sus snapshots viejos los purga 12_purgar_snapshots_no_vigentes.sql).
-- Si se filtrara tambien por
-- snapshot_id_censo, una corrida con un snapshot de censo distinto al de la
-- corrida anterior dejaria filas viejas sin borrar -> violacion de PK en el
-- INSERT de abajo. Full-refresh del censo entero en cada corrida es el
-- comportamiento correcto para esta tabla.
DELETE FROM feat.h3_census
WHERE censo = :censo_year;

INSERT INTO feat.h3_census ({", ".join(columnas_insert)})
SELECT
    {sep.join(expresiones_select)}
FROM h3.cell_radio_share s
{joins}
WHERE s.snapshot_id = :snapshot_id_overture
GROUP BY s.h3_index;

ANALYZE feat.h3_census;
""".strip()

    params = {
        "censo_year": censo_year,
        "snapshot_id_censo": snapshot_id_censo,
        "snapshot_id_overture": snapshot_id_overture,
    }

    return ("h3/features_censo.py (SQL generado)", sql, params)
