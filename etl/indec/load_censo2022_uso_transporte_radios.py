"""Carga el uso de transporte publico del Censo 2022 (INDEC) por radio censal.

Destino: demo.censo2022_transporte_radio.
Fuente:  data/raw_indec/UsoTransporte_2022/UsoTransporte_2022.shp

Solo se persisten los totales de uso diario (USOS_TREN / USOS_COLEC /
USOS_SUBTE), no las columnas parciales con sufijos.
No crea entidades geograficas: se vincula por REDCODE a los radios censales que
creo etl/indec/load_censo2022_radios.py.

Uso:
    python etl/indec/load_censo2022_uso_transporte_radios.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.models.demo import Censo2022TransporteRadio
from etl.indec.common_radios import cargar_indicadores_por_radio, entero

SHAPEFILE = "UsoTransporte_2022/UsoTransporte_2022.shp"


def mapear_fila(fila):
    return {
        "source": "INDEC_CENSO_2022",
        "t_train": entero(fila.get("USOS_TREN")),
        "t_bus": entero(fila.get("USOS_COLEC")),
        "t_subway": entero(fila.get("USOS_SUBTE")),
    }


def main():
    cargar_indicadores_por_radio(
        shapefile_relativo=SHAPEFILE,
        modelo=Censo2022TransporteRadio,
        mapear_fila=mapear_fila,
        source_system="INDEC Censo 2022 Transporte",
        created_by="etl/indec/load_censo2022_uso_transporte_radios.py",
        etiqueta="Uso de transporte",
    )


if __name__ == "__main__":
    main()
