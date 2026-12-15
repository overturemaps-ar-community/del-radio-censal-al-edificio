"""Carga la estratificacion socioeconomica del Censo 2022 (INDEC) por radio censal.

Destino: demo.censo2022_estratificacion_radio.
Fuente:  data/raw_indec/EstratificacionRadios_2022/EstratificacionRadios_2022.shp

Trae el indice de estratificacion (E, SEGMENTO, ALTOSBAJAD), densidad, y una
bateria de indicadores de poblacion y hogares por radio. Solo se persisten las
columnas totales. No crea entidades geograficas: se
vincula por REDCODE a los radios censales que creo
etl/indec/load_censo2022_radios.py.

Uso:
    python etl/indec/load_censo2022_estratificacion_radios.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.models.demo import Censo2022EstratificacionRadio
from etl.indec.common_radios import cargar_indicadores_por_radio, decimal, entero

SHAPEFILE = "EstratificacionRadios_2022/EstratificacionRadios_2022.shp"


def mapear_fila(fila):
    return {
        "source": "INDEC_CENSO_2022",

        # Estratificacion
        "e": decimal(fila.get("E")),
        "segmento": entero(fila.get("SEGMENTO")),
        "altosbajad": entero(fila.get("ALTOSBAJAD")),
        "densidad": decimal(fila.get("DENSIDAD")),

        # Poblacion
        "p_total": decimal(fila.get("P_TOTAL")),
        "p_ninios": entero(fila.get("P_NINIOS")),
        "p_limitrof": entero(fila.get("P_LIMITROF")),
        "p_univ": entero(fila.get("P_UNIV")),

        # Poblacion por grupo de edad
        "p012_total": entero(fila.get("P012_TOTAL")),
        "p0304_total": entero(fila.get("P0304_TOTA")),
        "p0304_asis": entero(fila.get("P0304_ASIS")),
        "p0304_noasis": entero(fila.get("P0304_NOAS")),
        "p512_total": entero(fila.get("P512_TOTAL")),
        "p512_noasi": entero(fila.get("P512_NOASI")),
        "p1318_total": entero(fila.get("P1318_TOTA")),
        "p1318_noasis": entero(fila.get("P1318_NOAS")),
        "p1315_total": entero(fila.get("P1315_TOTA")),
        "p1617_total": entero(fila.get("P1617_TOTA")),
        "p18_total": entero(fila.get("P18_TOTAL")),
        "p18_limitr": entero(fila.get("P18_LIMITR")),
        "p18_compu": entero(fila.get("P18_COMPU")),
        "p18_primar": entero(fila.get("P18_PRIMAR")),
        "p18_secuso": entero(fila.get("P18_SECUSO")),
        "p18_secute": entero(fila.get("P18_SECUTE")),
        "p1425_total": entero(fila.get("P1425_TOTA")),
        "p1425_sin": entero(fila.get("P1425_SIN_")),
        "p1425_no_e": entero(fila.get("P1425_NO_E")),
        "p1829_total": entero(fila.get("P1829_TOTA")),
        "p1829_util": entero(fila.get("P1829_UTIL")),
        "p1829_noasis": entero(fila.get("P1829_NOAS")),
        "p1829_no_1": entero(fila.get("P1829_NO_1")),
        "p1865_total": entero(fila.get("P1865_TOTA")),
        "p1865_deso": entero(fila.get("P1865_DESO")),
        "p3054_total": entero(fila.get("P3054_TOTA")),
        "p55_total": decimal(fila.get("P55_TOTAL")),
        "p55_utiliz": entero(fila.get("P55_UTILIZ")),
        "p5569_total": entero(fila.get("P5569_TOTA")),
        "p70_total": entero(fila.get("P70_TOTAL")),

        # Hogares
        "h_total": entero(fila.get("H_TOTAL")),
        "h_totpers": decimal(fila.get("H_TOTPERS")),
        "h_nbi": entero(fila.get("H_NBI")),
        "h_computad": entero(fila.get("H_COMPUTAD")),
        "h_heladera": entero(fila.get("H_HELADERA")),
        "h_hacinami": entero(fila.get("H_HACINAMI")),
        "h_agua": entero(fila.get("H_AGUA")),
        "h_cloaca": entero(fila.get("H_CLOACA")),
        "h_hoyo": entero(fila.get("H_HOYO")),
        "h_piso": entero(fila.get("H_PISO")),
        "h_celular": entero(fila.get("H_CELULAR")),
        "h_telefono": entero(fila.get("H_TELEFONO")),
        "h_combusti": entero(fila.get("H_COMBUSTI")),
        "h_jefe_sec": entero(fila.get("H_JEFE_SEC")),
        "h_jefe_lim": entero(fila.get("H_JEFE_LIM")),
        "h_jefe_muj": entero(fila.get("H_JEFE_MUJ")),
        "h_domestic": entero(fila.get("H_DOMESTIC")),
        "h_jefe_con": entero(fila.get("H_JEFE_CON")),
        "h_jefe_c_1": entero(fila.get("H_JEFE_C_1")),
        "h_marginal": entero(fila.get("H_MARGINAL")),
        "h_margin_1": entero(fila.get("H_MARGIN_1")),
        "h_cadena": entero(fila.get("H_CADENA")),
        "h_propieta": entero(fila.get("H_PROPIETA")),
        "h_inquilin": entero(fila.get("H_INQUILIN")),
        "h_ni_propi": entero(fila.get("H_NI_PROPI")),
        "h_construc": entero(fila.get("H_CONSTRUC")),
        "h_constr_1": entero(fila.get("H_CONSTR_1")),

        # Comunidad
        "c_secundar": entero(fila.get("C_SECUNDAR")),
    }


def main():
    cargar_indicadores_por_radio(
        shapefile_relativo=SHAPEFILE,
        modelo=Censo2022EstratificacionRadio,
        mapear_fila=mapear_fila,
        source_system="INDEC Censo 2022 Estratificacion",
        created_by="etl/indec/load_censo2022_estratificacion_radios.py",
        etiqueta="Estratificacion socioeconomica",
    )


if __name__ == "__main__":
    main()
