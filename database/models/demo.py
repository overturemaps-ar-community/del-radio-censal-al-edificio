"""Modelos demograficos (schema demo).

Dos grupos de tablas:

1. **Censo2022Radio** -- la tabla que usa el pipeline dasimetrico: de aca sale
   `p_total`, la poblacion que se redistribuye sobre los footprints de Overture.

2. **Indicadores del Censo 2022 por radio censal** (hogares, personas,
   transporte, estratificacion, entorno urbano) -- informacion demografica
   adicional, disponible para analisis por radio y agregada por celda H3 en
   `feat.h3_census`. El pipeline dasimetrico NO depende de estas tablas: son
   aditivas y se pueden consultar/cruzar por `radio_geo_entity_id`.

Todas se vinculan a `geo.geo_entity` (tipo RADIO_CENSAL) por
`radio_geo_entity_id`, y todas quedan acotadas al departamento configurado en
`config.DEPARTAMENTO_CODIGO` (los shapefiles de INDEC son nacionales; los
loaders filtran antes de insertar).

Los nombres de columna siguen a los campos de los shapefiles de INDEC, en
minuscula, para poder rastrear cada valor hasta su fuente sin traducir nombres.
"""

from sqlalchemy import Column, ForeignKey, Index, Integer, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from database.models.base import Base
from database.models.geo import GeoEntity  # noqa: F401


class Censo2022Radio(Base):
    """Datos del Censo 2022 (INDEC) a nivel radio censal. Fuente: shapefile Censo2022.shp."""

    __tablename__ = "censo2022_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year", "gender",
            name="uq_censo2022_radio_entity_year_gender",
        ),
        Index("ix_censo2022_radio_entity_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    gender = Column(Integer, nullable=False, comment="Codigo de sexo de INDEC (campo SEXO)")

    p_total = Column(Integer, nullable=True, comment="Poblacion total (P_TOTAL)")
    radios_pob = Column(Integer, nullable=True, comment="Poblacion del radio (RADIOS_POB)")

    employed = Column(Integer, nullable=True, comment="Ocupados (OCUPADOS)")
    unemployed = Column(Integer, nullable=True, comment="Desocupados (DESOCUPADO)")
    inactive = Column(Integer, nullable=True, comment="Inactivos (INACTIVOS)")
    active = Column(Integer, nullable=True, comment="Activos (ACTIVOS)")

    households = Column(Integer, nullable=True, comment="Hogares (RADIOS_HOG)")

    surface_area = Column(Numeric, nullable=True, comment="Superficie en unidades del shapefile (RADIOS_SUP)")
    lat = Column(Numeric(10, 7), nullable=True, comment="Latitud (RADIOS_LAT)")
    lon = Column(Numeric(10, 7), nullable=True, comment="Longitud (RADIOS_LON)")

    # Snapshot del release de censo con el que se cargo esta fila (Fase 1 del
    # refactor H3, docs/ROADMAP_H3.md paso 1.3/1.4, meta.snapshot). Nullable
    # porque las filas cargadas antes de este cambio quedan en NULL -- no se
    # retrofitea historico, solo se empieza a poblar de aca en mas.
    snapshot_id = Column(Integer, nullable=True, index=True)

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_data")

    def __repr__(self):
        return f"<Censo2022Radio(radio_entity_id={self.radio_geo_entity_id}, p_total={self.p_total})>"


class Censo2022HogarIndicadoresRadio(Base):
    """Indicadores de hogares del Censo 2022 por radio censal.

    Fuente: shapefile IndicadoresHogares_2022.shp. Solo se persisten las
    columnas totales (sin las parciales con sufijos _1, _2, etc.).
    """

    __tablename__ = "censo2022_hogar_indicadores_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year",
            name="uq_demo_hogares_radio_year",
        ),
        Index("ix_censo2022_hogar_indicadores_entity_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    source = Column(Text, nullable=False, default="INDEC_CENSO_2022", comment="Dataset de origen")
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=False, index=True)

    h_total = Column(Integer, nullable=True, comment="Hogares totales (H_TOTAL)")
    h_nbi = Column(Integer, nullable=True, comment="Hogares con NBI (H_NBI)")
    h_computad = Column(Integer, nullable=True, comment="Hogares con computadora (H_COMPUTAD)")
    h_domestic = Column(Integer, nullable=True, comment="Hogares con servicio domestico (H_DOMESTIC)")
    h_hacinami = Column(Integer, nullable=True, comment="Hogares con hacinamiento (H_HACINAMI)")
    h_cadena = Column(Integer, nullable=True, comment="Hogares con inodoro con cadena (H_CADENA)")
    h_agua_red = Column(Integer, nullable=True, comment="Hogares con agua de red (H_AGUA_RED)")
    h_agua_viv = Column(Integer, nullable=True, comment="Hogares con agua dentro de la vivienda (H_AGUA_VIV)")
    h_cloaca = Column(Integer, nullable=True, comment="Hogares con cloaca (H_CLOACA)")
    h_hoyo = Column(Integer, nullable=True, comment="Hogares con hoyo/letrina (H_HOYO)")
    h_techo = Column(Integer, nullable=True, comment="Indicador de calidad de techo (H_TECHO)")
    h_cielorra = Column(Integer, nullable=True, comment="Hogares con cielorraso (H_CIELORRA)")
    h_piso = Column(Integer, nullable=True, comment="Indicador de calidad de piso (H_PISO)")
    h_celular = Column(Integer, nullable=True, comment="Hogares con celular (H_CELULAR)")
    h_combusti = Column(Integer, nullable=True, comment="Indicador de combustible para cocinar (H_COMBUSTI)")
    h_propieta = Column(Integer, nullable=True, comment="Hogares propietarios (H_PROPIETA)")
    h_inquilin = Column(Integer, nullable=True, comment="Hogares inquilinos (H_INQUILIN)")
    h_ni_propi = Column(Integer, nullable=True, comment="Hogares ni propietarios ni inquilinos (H_NI_PROPI)")
    h_jefe_muj = Column(Integer, nullable=True, comment="Hogares con jefa mujer (H_JEFE_MUJ)")
    h_jefe_lim = Column(Integer, nullable=True, comment="Hogares con jefe/a con limitacion (H_JEFE_LIM)")
    h_jefe_sol = Column(Integer, nullable=True, comment="Hogares con jefe/a solo/a (H_JEFE_SOL)")
    h_jefe_sec = Column(Integer, nullable=True, comment="Hogares con jefe/a con secundario (H_JEFE_SEC)")
    h_jefe_ter = Column(Integer, nullable=True, comment="Hogares con jefe/a con terciario (H_JEFE_TER)")
    h_jefe_uni = Column(Integer, nullable=True, comment="Hogares con jefe/a con universitario (H_JEFE_UNI)")
    h_conyuge = Column(Integer, nullable=True, comment="Hogares con conyuge presente (H_CONYUGE_)")
    h_estructu = Column(Integer, nullable=True, comment="Indicador de estructura del hogar (H_ESTRUCTU)")
    h_tamanio = Column(Integer, nullable=True, comment="Indicador de tamano del hogar (H_TAMANIO_)")

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_hogar_indicadores")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<Censo2022HogarIndicadoresRadio(radio_entity_id={self.radio_geo_entity_id}, h_total={self.h_total})>"


class Censo2022IndicadoresPersonasRadio(Base):
    """Indicadores de personas del Censo 2022 por radio censal.

    Fuente: shapefile IndicadoresPersonas_2022.shp. Formato "ancho": una fila
    por radio, con los cortes por sexo como columnas (P_ total, M_ mujeres,
    V_ varones). Los atributos geograficos (lat/lon/sup) no se guardan aca: la
    geometria vive en geo.geo_entity.
    """

    __tablename__ = "censo2022_indicadores_personas_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year",
            name="uq_demo_indic_personas_radio_year",
        ),
        Index("ix_demo_indic_personas_radio_year", "year"),
        Index("ix_demo_indic_personas_radio_radio_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=True)

    radios_pob = Column(Integer, nullable=True, comment="Poblacion del radio (RADIOS_POB)")
    radios_hog = Column(Integer, nullable=True, comment="Hogares del radio (RADIOS_HOG)")

    # Totales por sexo
    p_total = Column(Integer, nullable=True, comment="Poblacion total (P_TOTAL)")
    m_total = Column(Integer, nullable=True, comment="Mujeres (M_TOTAL)")
    v_total = Column(Integer, nullable=True, comment="Varones (V_TOTAL)")

    # Grupos de edad - total (P_)
    p_a17 = Column(Integer, nullable=True, comment="Poblacion menor de 18 (P_A17)")
    p_0a3 = Column(Integer, nullable=True, comment="Poblacion 0-3 anos (P_0A3)")
    p_4a5 = Column(Integer, nullable=True, comment="Poblacion 4-5 anos (P_4A5)")
    p_6a12 = Column(Integer, nullable=True, comment="Poblacion 6-12 anos (P_6A12)")
    p_13a17 = Column(Integer, nullable=True, comment="Poblacion 13-17 anos (P_13A17)")
    p_18a = Column(Integer, nullable=True, comment="Poblacion 18+ (P_18A)")
    p_18a29 = Column(Integer, nullable=True, comment="Poblacion 18-29 anos (P_18A29)")
    p_30a54 = Column(Integer, nullable=True, comment="Poblacion 30-54 anos (P_30A54)")
    p_55a69 = Column(Integer, nullable=True, comment="Poblacion 55-69 anos (P_55A69)")
    p_70a = Column(Integer, nullable=True, comment="Poblacion 70+ (P_70A)")

    # Grupos de edad - mujeres (M_)
    m_a17 = Column(Integer, nullable=True, comment="Mujeres menores de 18 (M_A17)")
    m_0a3 = Column(Integer, nullable=True, comment="Mujeres 0-3 anos (M_0A3)")
    m_4a5 = Column(Integer, nullable=True, comment="Mujeres 4-5 anos (M_4A5)")
    m_6a12 = Column(Integer, nullable=True, comment="Mujeres 6-12 anos (M_6A12)")
    m_13a17 = Column(Integer, nullable=True, comment="Mujeres 13-17 anos (M_13A17)")
    m_18a = Column(Integer, nullable=True, comment="Mujeres 18+ (M_18A)")
    m_18a29 = Column(Integer, nullable=True, comment="Mujeres 18-29 anos (M_18A29)")
    m_30a54 = Column(Integer, nullable=True, comment="Mujeres 30-54 anos (M_30A54)")
    m_55a69 = Column(Integer, nullable=True, comment="Mujeres 55-69 anos (M_55A69)")
    m_70a = Column(Integer, nullable=True, comment="Mujeres 70+ (M_70A)")

    # Grupos de edad - varones (V_)
    v_a17 = Column(Integer, nullable=True, comment="Varones menores de 18 (V_A17)")
    v_0a3 = Column(Integer, nullable=True, comment="Varones 0-3 anos (V_0A3)")
    v_4a5 = Column(Integer, nullable=True, comment="Varones 4-5 anos (V_4A5)")
    v_6a12 = Column(Integer, nullable=True, comment="Varones 6-12 anos (V_6A12)")
    v_13a17 = Column(Integer, nullable=True, comment="Varones 13-17 anos (V_13A17)")
    v_18a = Column(Integer, nullable=True, comment="Varones 18+ (V_18A)")
    v_18a29 = Column(Integer, nullable=True, comment="Varones 18-29 anos (V_18A29)")
    v_30a54 = Column(Integer, nullable=True, comment="Varones 30-54 anos (V_30A54)")
    v_55a69 = Column(Integer, nullable=True, comment="Varones 55-69 anos (V_55A69)")
    v_70a = Column(Integer, nullable=True, comment="Varones 70+ (V_70A)")

    # Nivel educativo alcanzado (poblacion 18+)
    p18a_sin_i = Column(Integer, nullable=True, comment="18+ sin instruccion (P18A_SIN_I)")
    p18a_prima = Column(Integer, nullable=True, comment="18+ con primario (P18A_PRIMA)")
    p18a_secun = Column(Integer, nullable=True, comment="18+ con secundario (P18A_SECUN)")
    p18a_solop = Column(Integer, nullable=True, comment="18+ solo primario (P18A_SOLOP)")
    p18a_solos = Column(Integer, nullable=True, comment="18+ solo secundario (P18A_SOLOS)")
    p18a_terci = Column(Integer, nullable=True, comment="18+ con terciario (P18A_TERCI)")
    p18a_unive = Column(Integer, nullable=True, comment="18+ con universitario (P18A_UNIVE)")

    # Asistencia escolar por grupo de edad
    p0a3_asist = Column(Integer, nullable=True, comment="0-3 que asisten (P0A3_ASIST)")
    p4a5_asist = Column(Integer, nullable=True, comment="4-5 que asisten (P4A5_ASIST)")
    p6a12_asis = Column(Integer, nullable=True, comment="6-12 que asisten (P6A12_ASIS)")
    p1317_asis = Column(Integer, nullable=True, comment="13-17 que asisten (P1317_ASIS)")
    p1317_sin_ = Column(Integer, nullable=True, comment="13-17 que no asisten (P1317_SIN_)")
    p1829_asis = Column(Integer, nullable=True, comment="18-29 que asisten (P1829_ASIS)")
    p1829_sin_ = Column(Integer, nullable=True, comment="18-29 que no asisten (P1829_SIN_)")
    p1425_asis = Column(Integer, nullable=True, comment="14-25 que asisten (P1425_ASIS)")
    p1425_sin_ = Column(Integer, nullable=True, comment="14-25 que no asisten (P1425_SIN_)")
    p1425 = Column(Integer, nullable=True, comment="Poblacion 14-25 (P1425)")

    # Cobertura de salud y previsional
    p_cobertur = Column(Integer, nullable=True, comment="Poblacion con cobertura de salud (P_COBERTUR)")
    p_cobert_1 = Column(Integer, nullable=True, comment="Cobertura tipo 1 (P_COBERT_1)")
    p_cobert_2 = Column(Integer, nullable=True, comment="Cobertura tipo 2 (P_COBERT_2)")
    p65_jubila = Column(Integer, nullable=True, comment="65+ jubilados (P65_JUBILA)")
    p65_pensio = Column(Integer, nullable=True, comment="65+ pensionados (P65_PENSIO)")
    p65_jubi_1 = Column(Integer, nullable=True, comment="65+ jubilados/pensionados (P65_JUBI_1)")
    p_pension_ = Column(Integer, nullable=True, comment="Poblacion con pension (P_PENSION_)")
    p65_total = Column(Integer, nullable=True, comment="Poblacion 65+ (P65_TOTAL)")

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_indicadores_personas")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<Censo2022IndicadoresPersonasRadio(radio_entity_id={self.radio_geo_entity_id}, p_total={self.p_total})>"


class Censo2022TransporteRadio(Base):
    """Uso de transporte publico del Censo 2022 por radio censal.

    Fuente: shapefile UsoTransporte_2022.shp. Solo se persisten los totales
    (USOS_TREN / USOS_COLEC / USOS_SUBTE), no las columnas parciales.
    """

    __tablename__ = "censo2022_transporte_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year",
            name="uq_censo2022_transporte_radio_entity_year",
        ),
        Index("ix_censo2022_transporte_radio_entity_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    source = Column(Text, nullable=False, default="INDEC_CENSO_2022", comment="Dataset de origen")
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=False, index=True)

    t_train = Column(Integer, nullable=True, comment="Usos diarios de tren (USOS_TREN)")
    t_bus = Column(Integer, nullable=True, comment="Usos diarios de colectivo (USOS_COLEC)")
    t_subway = Column(Integer, nullable=True, comment="Usos diarios de subte (USOS_SUBTE)")

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_transporte")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<Censo2022TransporteRadio(radio_entity_id={self.radio_geo_entity_id}, t_bus={self.t_bus})>"


class Censo2022EstratificacionRadio(Base):
    """Estratificacion socioeconomica del Censo 2022 por radio censal.

    Fuente: shapefile EstratificacionRadios_2022.shp. Trae el indice de
    estratificacion (E, SEGMENTO, ALTOSBAJAD), densidad, y una bateria de
    indicadores de poblacion y hogares por radio.
    """

    __tablename__ = "censo2022_estratificacion_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year",
            name="uq_censo2022_estratificacion_radio_entity_year",
        ),
        Index("ix_censo2022_estratificacion_radio_entity_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    source = Column(Text, nullable=False, default="INDEC_CENSO_2022", comment="Dataset de origen")
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=False, index=True)

    # Estratificacion
    e = Column(Numeric(10, 2), nullable=True, comment="Indice de estratificacion (E)")
    segmento = Column(Integer, nullable=True, comment="Segmento (SEGMENTO)")
    altosbajad = Column(Integer, nullable=True, comment="Clasificacion altos/bajos (ALTOSBAJAD)")
    densidad = Column(Numeric(20, 2), nullable=True, comment="Densidad de poblacion (DENSIDAD)")

    # Poblacion
    p_total = Column(Numeric(10, 2), nullable=True, comment="Poblacion total (P_TOTAL)")
    p_ninios = Column(Integer, nullable=True, comment="Ninios (P_NINIOS)")
    p_limitrof = Column(Integer, nullable=True, comment="Poblacion con limitaciones (P_LIMITROF)")
    p_univ = Column(Integer, nullable=True, comment="Poblacion universitaria (P_UNIV)")

    # Poblacion por grupo de edad
    p012_total = Column(Integer, nullable=True, comment="Poblacion 0-12 (P012_TOTAL)")
    p0304_total = Column(Integer, nullable=True, comment="Poblacion 3-4 (P0304_TOTA)")
    p0304_asis = Column(Integer, nullable=True, comment="3-4 que asisten (P0304_ASIS)")
    p0304_noasis = Column(Integer, nullable=True, comment="3-4 que no asisten (P0304_NOAS)")
    p512_total = Column(Integer, nullable=True, comment="Poblacion 5-12 (P512_TOTAL)")
    p512_noasi = Column(Integer, nullable=True, comment="5-12 que no asisten (P512_NOASI)")
    p1318_total = Column(Integer, nullable=True, comment="Poblacion 13-18 (P1318_TOTA)")
    p1318_noasis = Column(Integer, nullable=True, comment="13-18 que no asisten (P1318_NOAS)")
    p1315_total = Column(Integer, nullable=True, comment="Poblacion 13-15 (P1315_TOTA)")
    p1617_total = Column(Integer, nullable=True, comment="Poblacion 16-17 (P1617_TOTA)")
    p18_total = Column(Integer, nullable=True, comment="Poblacion 18+ (P18_TOTAL)")
    p18_limitr = Column(Integer, nullable=True, comment="18+ con limitaciones (P18_LIMITR)")
    p18_compu = Column(Integer, nullable=True, comment="18+ con computadora (P18_COMPU)")
    p18_primar = Column(Integer, nullable=True, comment="18+ con primario (P18_PRIMAR)")
    p18_secuso = Column(Integer, nullable=True, comment="18+ secundario incompleto (P18_SECUSO)")
    p18_secute = Column(Integer, nullable=True, comment="18+ secundario completo (P18_SECUTE)")
    p1425_total = Column(Integer, nullable=True, comment="Poblacion 14-25 (P1425_TOTA)")
    p1425_sin = Column(Integer, nullable=True, comment="14-25 sin (P1425_SIN_)")
    p1425_no_e = Column(Integer, nullable=True, comment="14-25 que no estudian (P1425_NO_E)")
    p1829_total = Column(Integer, nullable=True, comment="Poblacion 18-29 (P1829_TOTA)")
    p1829_util = Column(Integer, nullable=True, comment="18-29 que utilizan (P1829_UTIL)")
    p1829_noasis = Column(Integer, nullable=True, comment="18-29 que no asisten (P1829_NOAS)")
    p1829_no_1 = Column(Integer, nullable=True, comment="18-29 indicador alternativo (P1829_NO_1)")
    p1865_total = Column(Integer, nullable=True, comment="Poblacion 18-65 (P1865_TOTA)")
    p1865_deso = Column(Integer, nullable=True, comment="18-65 desocupados (P1865_DESO)")
    p3054_total = Column(Integer, nullable=True, comment="Poblacion 30-54 (P3054_TOTA)")
    p55_total = Column(Numeric(10, 2), nullable=True, comment="Poblacion 55+ (P55_TOTAL)")
    p55_utiliz = Column(Integer, nullable=True, comment="55+ que utilizan (P55_UTILIZ)")
    p5569_total = Column(Integer, nullable=True, comment="Poblacion 55-69 (P5569_TOTA)")
    p70_total = Column(Integer, nullable=True, comment="Poblacion 70+ (P70_TOTAL)")

    # Hogares
    h_total = Column(Integer, nullable=True, comment="Hogares totales (H_TOTAL)")
    h_totpers = Column(Numeric(10, 2), nullable=True, comment="Personas en hogares (H_TOTPERS)")
    h_nbi = Column(Integer, nullable=True, comment="Hogares con NBI (H_NBI)")
    h_computad = Column(Integer, nullable=True, comment="Hogares con computadora (H_COMPUTAD)")
    h_heladera = Column(Integer, nullable=True, comment="Hogares con heladera (H_HELADERA)")
    h_hacinami = Column(Integer, nullable=True, comment="Hogares con hacinamiento (H_HACINAMI)")
    h_agua = Column(Integer, nullable=True, comment="Hogares con agua (H_AGUA)")
    h_cloaca = Column(Integer, nullable=True, comment="Hogares con cloaca (H_CLOACA)")
    h_hoyo = Column(Integer, nullable=True, comment="Hogares con hoyo/letrina (H_HOYO)")
    h_piso = Column(Integer, nullable=True, comment="Hogares con piso adecuado (H_PISO)")
    h_celular = Column(Integer, nullable=True, comment="Hogares con celular (H_CELULAR)")
    h_telefono = Column(Integer, nullable=True, comment="Hogares con telefono (H_TELEFONO)")
    h_combusti = Column(Integer, nullable=True, comment="Indicador de combustible (H_COMBUSTI)")
    h_jefe_sec = Column(Integer, nullable=True, comment="Hogares con jefe/a con secundario (H_JEFE_SEC)")
    h_jefe_lim = Column(Integer, nullable=True, comment="Hogares con jefe/a con limitacion (H_JEFE_LIM)")
    h_jefe_muj = Column(Integer, nullable=True, comment="Hogares con jefa mujer (H_JEFE_MUJ)")
    h_domestic = Column(Integer, nullable=True, comment="Hogares con servicio domestico (H_DOMESTIC)")
    h_jefe_con = Column(Integer, nullable=True, comment="Condicion del jefe/a (H_JEFE_CON)")
    h_jefe_c_1 = Column(Integer, nullable=True, comment="Condicion del jefe/a, alternativa (H_JEFE_C_1)")
    h_marginal = Column(Integer, nullable=True, comment="Hogares marginales (H_MARGINAL)")
    h_margin_1 = Column(Integer, nullable=True, comment="Hogares marginales, alternativa (H_MARGIN_1)")
    h_cadena = Column(Integer, nullable=True, comment="Hogares con inodoro con cadena (H_CADENA)")
    h_propieta = Column(Integer, nullable=True, comment="Hogares propietarios (H_PROPIETA)")
    h_inquilin = Column(Integer, nullable=True, comment="Hogares inquilinos (H_INQUILIN)")
    h_ni_propi = Column(Integer, nullable=True, comment="Hogares ni propietarios ni inquilinos (H_NI_PROPI)")
    h_construc = Column(Integer, nullable=True, comment="Tipo de construccion (H_CONSTRUC)")
    h_constr_1 = Column(Integer, nullable=True, comment="Tipo de construccion, alternativa (H_CONSTR_1)")

    # Comunidad
    c_secundar = Column(Integer, nullable=True, comment="Escuelas secundarias en el area (C_SECUNDAR)")

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_estratificacion")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<Censo2022EstratificacionRadio(radio_entity_id={self.radio_geo_entity_id}, segmento={self.segmento})>"


class Censo2022EntornoUrbanoRadio(Base):
    """Entorno urbano del Censo 2022 por radio censal.

    Fuente: shapefile EntornoUrbano_2022.shp. Indicadores de infraestructura
    del entorno (transporte publico cercano, pavimento, alumbrado, telefono,
    recoleccion de residuos).
    """

    __tablename__ = "censo2022_entorno_urbano_radio"
    __table_args__ = (
        UniqueConstraint(
            "radio_geo_entity_id", "year",
            name="uq_demo_entorno_urbano_radio_year",
        ),
        Index("ix_demo_entorno_urbano_radio_year", "year"),
        Index("ix_demo_entorno_urbano_radio_radio_id", "radio_geo_entity_id"),
        {"schema": "demo"},
    )

    id = Column(Integer, primary_key=True)
    radio_geo_entity_id = Column(
        Integer,
        ForeignKey("geo.geo_entity.id"),
        nullable=False,
        comment="FK a geo_entity (tipo RADIO_CENSAL)",
    )
    year = Column(Integer, nullable=False, comment="Ano censal (2022)")
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=True)

    radios_pob = Column(Integer, nullable=True, comment="Poblacion del radio (RADIOS_POB)")
    radios_hog = Column(Integer, nullable=True, comment="Hogares del radio (RADIOS_HOG)")

    h_total = Column(Integer, nullable=True, comment="Hogares totales (H_TOTAL)")
    h_transpor = Column(Integer, nullable=True, comment="Hogares con transporte publico cercano (H_TRANSPOR)")
    h_paviment = Column(Integer, nullable=True, comment="Hogares con calle pavimentada (H_PAVIMENT)")
    h_alumbrad = Column(Integer, nullable=True, comment="Hogares con alumbrado publico (H_ALUMBRAD)")
    h_telefono = Column(Integer, nullable=True, comment="Hogares con telefono publico cercano (H_TELEFONO)")
    h_residuos = Column(Integer, nullable=True, comment="Hogares con recoleccion de residuos (H_RESIDUOS)")

    radio_geo_entity = relationship("GeoEntity", backref="censo2022_entorno_urbano")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<Censo2022EntornoUrbanoRadio(radio_entity_id={self.radio_geo_entity_id}, h_total={self.h_total})>"
