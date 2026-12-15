"""Carga los indicadores de hogares del Censo 2022 (INDEC) por radio censal.

Destino: demo.censo2022_hogar_indicadores_radio.
Fuente:  data/raw_indec/IndicadoresHogares_2022/IndicadoresHogares_2022.shp

No crea entidades geograficas: se vincula por REDCODE a los radios censales que
creo etl/indec/load_censo2022_radios.py. Solo se persisten las columnas totales
del shapefile (sin las parciales con sufijos _1, _2, ...).

Uso:
    python etl/indec/load_censo2022_hogares_radios.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.models.demo import Censo2022HogarIndicadoresRadio
from etl.indec.common_radios import cargar_indicadores_por_radio, entero

SHAPEFILE = "IndicadoresHogares_2022/IndicadoresHogares_2022.shp"


def mapear_fila(fila):
    return {
        "source": "INDEC_CENSO_2022",
        "h_total": entero(fila.get("H_TOTAL")),
        "h_nbi": entero(fila.get("H_NBI")),
        "h_computad": entero(fila.get("H_COMPUTAD")),
        "h_domestic": entero(fila.get("H_DOMESTIC")),
        "h_hacinami": entero(fila.get("H_HACINAMI")),
        "h_cadena": entero(fila.get("H_CADENA")),
        "h_agua_red": entero(fila.get("H_AGUA_RED")),
        "h_agua_viv": entero(fila.get("H_AGUA_VIV")),
        "h_cloaca": entero(fila.get("H_CLOACA")),
        "h_hoyo": entero(fila.get("H_HOYO")),
        "h_techo": entero(fila.get("H_TECHO")),
        "h_cielorra": entero(fila.get("H_CIELORRA")),
        "h_piso": entero(fila.get("H_PISO")),
        "h_celular": entero(fila.get("H_CELULAR")),
        "h_combusti": entero(fila.get("H_COMBUSTI")),
        "h_propieta": entero(fila.get("H_PROPIETA")),
        "h_inquilin": entero(fila.get("H_INQUILIN")),
        "h_ni_propi": entero(fila.get("H_NI_PROPI")),
        "h_jefe_muj": entero(fila.get("H_JEFE_MUJ")),
        "h_jefe_lim": entero(fila.get("H_JEFE_LIM")),
        "h_jefe_sol": entero(fila.get("H_JEFE_SOL")),
        "h_jefe_sec": entero(fila.get("H_JEFE_SEC")),
        "h_jefe_ter": entero(fila.get("H_JEFE_TER")),
        "h_jefe_uni": entero(fila.get("H_JEFE_UNI")),
        # Ojo: estas dos vienen con guion bajo al final en el shapefile.
        "h_conyuge": entero(fila.get("H_CONYUGE_")),
        "h_estructu": entero(fila.get("H_ESTRUCTU")),
        "h_tamanio": entero(fila.get("H_TAMANIO_")),
    }


def main():
    cargar_indicadores_por_radio(
        shapefile_relativo=SHAPEFILE,
        modelo=Censo2022HogarIndicadoresRadio,
        mapear_fila=mapear_fila,
        source_system="INDEC Censo 2022 Hogares",
        created_by="etl/indec/load_censo2022_hogares_radios.py",
        etiqueta="Indicadores de hogares",
    )


if __name__ == "__main__":
    main()
