"""Carga los indicadores de personas del Censo 2022 (INDEC) por radio censal.

Destino: demo.censo2022_indicadores_personas_radio.
Fuente:  data/raw_indec/IndicadoresPersonas_2022/IndicadoresPersonas_2022.shp

Formato "ancho": una fila por radio, con los cortes por sexo como columnas
(P_ total, M_ mujeres, V_ varones). No crea entidades geograficas: se vincula
por REDCODE a los radios censales que creo etl/indec/load_censo2022_radios.py.
Los atributos geograficos del shapefile (RADIOS_LAT/LON/SUP) no se guardan: la
geometria del radio ya vive en geo.geo_entity.

Uso:
    python etl/indec/load_indicadores_personas_2022.py
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../")))

from database.models.demo import Censo2022IndicadoresPersonasRadio
from etl.indec.common_radios import cargar_indicadores_por_radio, entero

SHAPEFILE = "IndicadoresPersonas_2022/IndicadoresPersonas_2022.shp"


def mapear_fila(fila):
    return {
        # Metadatos del radio (conteos, no geometria)
        "radios_pob": entero(fila.get("RADIOS_POB")),
        "radios_hog": entero(fila.get("RADIOS_HOG")),

        # Totales por sexo
        "p_total": entero(fila.get("P_TOTAL")),
        "m_total": entero(fila.get("M_TOTAL")),
        "v_total": entero(fila.get("V_TOTAL")),

        # Grupos de edad - total
        "p_a17": entero(fila.get("P_A17")),
        "p_0a3": entero(fila.get("P_0A3")),
        "p_4a5": entero(fila.get("P_4A5")),
        "p_6a12": entero(fila.get("P_6A12")),
        "p_13a17": entero(fila.get("P_13A17")),
        "p_18a": entero(fila.get("P_18A")),
        "p_18a29": entero(fila.get("P_18A29")),
        "p_30a54": entero(fila.get("P_30A54")),
        "p_55a69": entero(fila.get("P_55A69")),
        "p_70a": entero(fila.get("P_70A")),

        # Grupos de edad - mujeres
        "m_a17": entero(fila.get("M_A17")),
        "m_0a3": entero(fila.get("M_0A3")),
        "m_4a5": entero(fila.get("M_4A5")),
        "m_6a12": entero(fila.get("M_6A12")),
        "m_13a17": entero(fila.get("M_13A17")),
        "m_18a": entero(fila.get("M_18A")),
        "m_18a29": entero(fila.get("M_18A29")),
        "m_30a54": entero(fila.get("M_30A54")),
        "m_55a69": entero(fila.get("M_55A69")),
        "m_70a": entero(fila.get("M_70A")),

        # Grupos de edad - varones
        "v_a17": entero(fila.get("V_A17")),
        "v_0a3": entero(fila.get("V_0A3")),
        "v_4a5": entero(fila.get("V_4A5")),
        "v_6a12": entero(fila.get("V_6A12")),
        "v_13a17": entero(fila.get("V_13A17")),
        "v_18a": entero(fila.get("V_18A")),
        "v_18a29": entero(fila.get("V_18A29")),
        "v_30a54": entero(fila.get("V_30A54")),
        "v_55a69": entero(fila.get("V_55A69")),
        "v_70a": entero(fila.get("V_70A")),

        # Nivel educativo alcanzado (18+)
        "p18a_sin_i": entero(fila.get("P18A_SIN_I")),
        "p18a_prima": entero(fila.get("P18A_PRIMA")),
        "p18a_secun": entero(fila.get("P18A_SECUN")),
        "p18a_solop": entero(fila.get("P18A_SOLOP")),
        "p18a_solos": entero(fila.get("P18A_SOLOS")),
        "p18a_terci": entero(fila.get("P18A_TERCI")),
        "p18a_unive": entero(fila.get("P18A_UNIVE")),

        # Asistencia escolar
        "p0a3_asist": entero(fila.get("P0A3_ASIST")),
        "p4a5_asist": entero(fila.get("P4A5_ASIST")),
        "p6a12_asis": entero(fila.get("P6A12_ASIS")),
        "p1317_asis": entero(fila.get("P1317_ASIS")),
        "p1317_sin_": entero(fila.get("P1317_SIN_")),
        "p1829_asis": entero(fila.get("P1829_ASIS")),
        "p1829_sin_": entero(fila.get("P1829_SIN_")),
        "p1425_asis": entero(fila.get("P1425_ASIS")),
        "p1425_sin_": entero(fila.get("P1425_SIN_")),
        "p1425": entero(fila.get("P1425")),

        # Cobertura de salud y previsional
        "p_cobertur": entero(fila.get("P_COBERTUR")),
        "p_cobert_1": entero(fila.get("P_COBERT_1")),
        "p_cobert_2": entero(fila.get("P_COBERT_2")),
        "p65_jubila": entero(fila.get("P65_JUBILA")),
        "p65_pensio": entero(fila.get("P65_PENSIO")),
        "p65_jubi_1": entero(fila.get("P65_JUBI_1")),
        "p_pension_": entero(fila.get("P_PENSION_")),
        "p65_total": entero(fila.get("P65_TOTAL")),
    }


def main():
    cargar_indicadores_por_radio(
        shapefile_relativo=SHAPEFILE,
        modelo=Censo2022IndicadoresPersonasRadio,
        mapear_fila=mapear_fila,
        source_system="INDEC Censo 2022 Personas",
        created_by="etl/indec/load_indicadores_personas_2022.py",
        etiqueta="Indicadores de personas",
    )


if __name__ == "__main__":
    main()
