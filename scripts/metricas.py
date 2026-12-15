"""Genera docs/METRICAS.md con las cifras del build, leidas de la base.

Las cifras que citan el README y los docs salen de aca: si cambia un umbral de
config.py o el release de alguna fuente, se re-corre el pipeline y despues
`make metricas`, y el diff de docs/METRICAS.md muestra que cambio.

Uso:
    python scripts/metricas.py            # escribe docs/METRICAS.md
    python scripts/metricas.py --check    # falla si el archivo no coincide con la base
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from sqlalchemy import text

from database.connection.database import get_engine

SALIDA = Path(__file__).resolve().parent.parent / "docs" / "METRICAS.md"

SNAP_OVERTURE = "(SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)"
PRE_REGLA = (
    "es_residencial_presunto AND NOT tiene_poi_institucional "
    "AND NOT (tiene_poi_comercio_completo AND COALESCE(pisos_estimados, 1) <= 2)"
)

# (seccion, metrica, sql que devuelve un valor, formato)
METRICAS = [
    ("Censo 2022", "Radios censales del partido",
     "SELECT count(*) FROM demo.censo2022_radio", "int"),
    ("Censo 2022", "Población censada",
     "SELECT sum(p_total) FROM demo.censo2022_radio", "int"),
    ("Censo 2022", "Hogares",
     "SELECT sum(h_total) FROM demo.censo2022_hogar_indicadores_radio", "int"),

    ("Edificios", "Edificios totales (Overture + faltantes de GBA)",
     "SELECT count(*) FROM overture.buildings", "int"),
    ("Edificios", "Edificios de Overture",
     "SELECT count(*) FROM overture.buildings WHERE fuente = 'overture'", "int"),
    ("Edificios", "Edificios agregados desde GBA",
     "SELECT count(*) FROM overture.buildings WHERE fuente = 'gba'", "int"),
    ("Edificios", "Edificios con altura de GBA",
     "SELECT count(*) FROM overture.buildings WHERE altura_gba_m IS NOT NULL", "int"),
    ("Edificios", "Edificios aptos (residenciales presuntos)",
     "SELECT count(*) FROM overture.buildings WHERE apto_dasimetrico", "int"),
    ("Edificios", "Edificios con población asignada",
     "SELECT count(*) FROM overture.buildings WHERE poblacion_estimada > 0", "int"),
    ("Edificios", "Población redistribuida en edificios",
     "SELECT sum(poblacion_estimada) FROM overture.buildings", "dec2"),

    ("Auditoría del filtro", "Edificios con área < 12 m²",
     "SELECT count(*) FROM overture.buildings WHERE area_m2 < 12", "int"),
    ("Auditoría del filtro", "Edificios con área > 500 m²",
     "SELECT count(*) FROM overture.buildings WHERE area_m2 > 500", "int"),
    ("Auditoría del filtro", "Galpones recuperados por altura (> 500 m², 3+ pisos)",
     "SELECT count(*) FROM overture.buildings WHERE galpon_recuperado_por_altura", "int"),
    ("Auditoría del filtro", "Galpones recuperados que terminan aptos",
     "SELECT count(*) FROM overture.buildings WHERE galpon_recuperado_por_altura AND apto_dasimetrico", "int"),
    ("Auditoría del filtro", "Edificios con POI institucional duro",
     "SELECT count(*) FROM overture.buildings WHERE tiene_poi_institucional", "int"),
    ("Auditoría del filtro", "Edificios con POI de comercio de planta baja",
     "SELECT count(*) FROM overture.buildings WHERE tiene_poi_comercio_completo", "int"),
    ("Auditoría del filtro", "… de esos, con más de 2 pisos (se conservan)",
     "SELECT count(*) FROM overture.buildings WHERE tiene_poi_comercio_completo AND pisos_estimados > 2", "int"),
    ("Auditoría del filtro", "Aptos antes de la regla de comercio genérico de 1 piso",
     f"SELECT count(*) FROM overture.buildings WHERE {PRE_REGLA}", "int"),
    ("Auditoría del filtro", "Excluidos por la regla de comercio genérico de 1 piso",
     f"SELECT count(*) FROM overture.buildings WHERE {PRE_REGLA} "
     "AND tiene_poi_generico AND COALESCE(pisos_estimados, 1) = 1", "int"),

    ("Grilla H3 (res 10)", "Celdas H3 del partido",
     "SELECT count(*) FROM h3.cell", "int"),
    ("Grilla H3 (res 10)", "Área media de celda (m²)",
     "SELECT avg(area_m2) FROM h3.cell", "int"),
    ("Grilla H3 (res 10)", "Área mínima de celda (m²)",
     "SELECT min(area_m2) FROM h3.cell", "int"),
    ("Grilla H3 (res 10)", "Área máxima de celda (m²)",
     "SELECT max(area_m2) FROM h3.cell", "int"),
    ("Grilla H3 (res 10)", "Pares de vecinos (k = 0, 1, 2)",
     "SELECT count(*) FROM h3.cell_neighbor", "int"),
    ("Grilla H3 (res 10)", "Celdas con población (método por edificios)",
     "SELECT count(*) FROM feat.h3_population WHERE metodo = 'edificios'", "int"),
    ("Grilla H3 (res 10)", "Población en la grilla (método por edificios)",
     "SELECT sum(poblacion) FROM feat.h3_population WHERE metodo = 'edificios'", "dec2"),
    ("Grilla H3 (res 10)", "Conservación de masa, método por edificios (%)",
     "SELECT 100 * sum(poblacion) / (SELECT sum(p_total) FROM demo.censo2022_radio) "
     "FROM feat.h3_population WHERE metodo = 'edificios'", "pct"),
    ("Grilla H3 (res 10)", "Celdas con población (método censal)",
     "SELECT count(*) FROM feat.h3_population WHERE metodo = 'areal_censal'", "int"),
    ("Grilla H3 (res 10)", "Población en la grilla (método censal)",
     "SELECT sum(poblacion) FROM feat.h3_population WHERE metodo = 'areal_censal'", "dec2"),
    ("Grilla H3 (res 10)", "Conservación de masa, método censal (%)",
     "SELECT 100 * sum(poblacion) / (SELECT sum(p_total) FROM demo.censo2022_radio) "
     "FROM feat.h3_population WHERE metodo = 'areal_censal'", "pct"),

    ("Features por celda", "Variables censales estimadas por celda",
     "SELECT count(*) FROM dim.census_variable WHERE incluida_h3_census", "int"),
    ("Features por celda", "Celdas en feat.h3_census",
     "SELECT count(*) FROM feat.h3_census", "int"),
    ("Features por celda", "POIs agregados en feat.h3_pois",
     f"SELECT sum(n) FROM feat.h3_pois WHERE snapshot_id = {SNAP_OVERTURE}", "int"),
    ("Features por celda", "Celdas en mart.h3_features",
     "SELECT count(*) FROM mart.h3_features", "int"),

    ("Cobertura de indicadores (radios con dato)", "Hogares",
     "SELECT count(*) FROM demo.censo2022_hogar_indicadores_radio", "int"),
    ("Cobertura de indicadores (radios con dato)", "Personas",
     "SELECT count(*) FROM demo.censo2022_indicadores_personas_radio", "int"),
    ("Cobertura de indicadores (radios con dato)", "Uso de transporte",
     "SELECT count(*) FROM demo.censo2022_transporte_radio", "int"),
    ("Cobertura de indicadores (radios con dato)", "Estratificación socioeconómica",
     "SELECT count(*) FROM demo.censo2022_estratificacion_radio", "int"),
    ("Cobertura de indicadores (radios con dato)", "Entorno urbano",
     "SELECT count(*) FROM demo.censo2022_entorno_urbano_radio", "int"),
]


def _formatear(valor, formato):
    if valor is None:
        return "—"
    if formato == "int":
        return f"{round(float(valor)):,}".replace(",", ".")
    if formato == "dec2":
        entero, dec = f"{float(valor):,.2f}".split(".")
        return f"{entero.replace(',', '.')},{dec}"
    if formato == "pct":
        return f"{float(valor):.2f}".replace(".", ",") + " %"
    raise ValueError(formato)


def generar(conn) -> str:
    fuentes = conn.execute(text(
        "SELECT dataset, source_version FROM meta.snapshot WHERE es_actual ORDER BY dataset"
    )).all()
    lineas = [
        "# Métricas del build",
        "",
        "Generado por `scripts/metricas.py` (`make metricas`) a partir de la base. No editar a mano.",
        "",
        "Snapshots vigentes: " + "; ".join(f"`{d}` {v}" for d, v in fuentes) + ".",
    ]
    seccion = None
    for sec, nombre, sql, formato in METRICAS:
        if sec != seccion:
            lineas += ["", f"## {sec}", "", "| Métrica | Valor |", "|---|---:|"]
            seccion = sec
        valor = conn.execute(text(sql)).scalar()
        lineas.append(f"| {nombre} | {_formatear(valor, formato)} |")
    return "\n".join(lineas) + "\n"


def main():
    with get_engine().connect() as conn:
        contenido = generar(conn)
    if "--check" in sys.argv:
        actual = SALIDA.read_text() if SALIDA.exists() else ""
        if actual != contenido:
            print(f"{SALIDA.name} no coincide con la base: correr make metricas.")
            sys.exit(1)
        print(f"{SALIDA.name} coincide con la base.")
        return
    SALIDA.write_text(contenido)
    print(f"Escrito {SALIDA} ({len(METRICAS)} metricas).")


if __name__ == "__main__":
    main()
