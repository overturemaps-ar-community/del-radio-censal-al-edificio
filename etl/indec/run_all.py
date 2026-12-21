"""Corre todos los ETL de INDEC en orden.

Orden obligatorio: cada paso depende de que exista el nivel superior de la
jerarquia (el radio necesita el departamento, que necesita la provincia, que
necesita el pais). Los cinco ETL de indicadores del Censo 2022 (hogares,
personas, transporte, estratificacion, entorno urbano) van al final: no crean
entidades geograficas, solo cuelgan datos de los radios censales que carga el
paso anterior, asi que dependen de el pero no entre ellos.

Es idempotente: se puede volver a correr sin duplicar nada (los indicadores se
actualizan en lugar de insertarse de nuevo).

Uso:
    python etl/indec/run_all.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

import area
from etl.indec.load_censo2022_estratificacion_radios import main as load_estratificacion
from etl.indec.load_censo2022_hogares_radios import main as load_hogares
from etl.indec.load_censo2022_radios import main as load_radios
from etl.indec.load_censo2022_uso_transporte_radios import main as load_transporte
from etl.indec.load_countries import main as load_countries
from etl.indec.load_departments import main as load_departments
from etl.indec.load_entorno_urbano_2022 import main as load_entorno_urbano
from etl.indec.load_indicadores_personas_2022 import main as load_personas
from etl.indec.load_provinces import main as load_provinces


STEPS = [
    # Jerarquia geografica + poblacion base (la que usa el pipeline dasimetrico)
    ("Pais (Argentina)", load_countries),
    (f"Provincia ({area.actual().provincia_nombre})", load_provinces),
    (f"Departamento ({area.actual().departamento_nombre})", load_departments),
    ("Radios censales + Censo 2022", load_radios),
    # Indicadores del Censo 2022 por radio (aditivos: no los usa el pipeline,
    # quedan disponibles para analisis)
    ("Indicadores de hogares", load_hogares),
    ("Indicadores de personas", load_personas),
    ("Uso de transporte publico", load_transporte),
    ("Estratificacion socioeconomica", load_estratificacion),
    ("Entorno urbano", load_entorno_urbano),
]


def run_all():
    print("=" * 64)
    print(f"ETL INDEC - alcance: {area.actual().departamento_nombre}, {area.actual().provincia_nombre}")
    print("=" * 64)

    start = time.time()
    for i, (label, fn) in enumerate(STEPS, start=1):
        print(f"\n[{i}/{len(STEPS)}] {label}...")
        fn()

    print("\n" + "=" * 64)
    print(f"ETL INDEC completo en {time.time() - start:.1f}s")
    print("=" * 64)


if __name__ == "__main__":
    run_all()
