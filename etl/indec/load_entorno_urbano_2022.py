"""Carga los indicadores de entorno urbano del Censo 2022 (INDEC) por radio censal.

Destino: demo.censo2022_entorno_urbano_radio.
Fuente:  EntornoUrbano_2022 de INDEC (data/indec/EntornoUrbano_2022.parquet o data/raw_indec/)

Infraestructura del entorno del hogar: transporte publico cercano, pavimento,
alumbrado, telefono publico y recoleccion de residuos. No crea entidades
geograficas: se vincula por REDCODE a los radios censales que creo
etl/indec/load_censo2022_radios.py. Los atributos geograficos del shapefile
(RADIOS_LAT/LON/SUP) no se guardan: la geometria del radio ya vive en
geo.geo_entity.

Uso:
    python etl/indec/load_entorno_urbano_2022.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.models.demo import Censo2022EntornoUrbanoRadio
from etl.indec.common_radios import cargar_indicadores_por_radio, entero

DATASET = "entorno"  # ver etl/indec/fuente.py


def mapear_fila(fila):
    return {
        "radios_pob": entero(fila.get("RADIOS_POB")),
        "radios_hog": entero(fila.get("RADIOS_HOG")),
        "h_total": entero(fila.get("H_TOTAL")),
        "h_transpor": entero(fila.get("H_TRANSPOR")),
        "h_paviment": entero(fila.get("H_PAVIMENT")),
        "h_alumbrad": entero(fila.get("H_ALUMBRAD")),
        "h_telefono": entero(fila.get("H_TELEFONO")),
        "h_residuos": entero(fila.get("H_RESIDUOS")),
    }


def main():
    cargar_indicadores_por_radio(
        dataset=DATASET,
        modelo=Censo2022EntornoUrbanoRadio,
        mapear_fila=mapear_fila,
        source_system="INDEC Censo 2022 Entorno Urbano",
        created_by="etl/indec/load_entorno_urbano_2022.py",
        etiqueta="Entorno urbano",
    )


if __name__ == "__main__":
    main()
