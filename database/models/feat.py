"""Modelos SQLAlchemy para features agregadas por celda H3 (schema feat).

Fase 3 del refactor H3 (docs/ROADMAP_H3.md, paso 3.1; docs/ARQUITECTURA_H3.md
seccion 4, modelo de datos destino, capa "features").

feat.h3_population unifica en una sola tabla las dos metodologias que hoy
viven en tablas separadas y no relacionadas entre si
(overture.grilla_hexagonal_poblacion / ..._censal, ambas sobre la vieja
grilla ST_HexagonGrid de 92 m):

  - metodo = 'edificios'     -> reemplaza a overture.grilla_hexagonal_poblacion
                                 (06_grilla_hexagonal_poblacion.sql)
  - metodo = 'areal_censal'  -> reemplaza a
                                 overture.grilla_hexagonal_poblacion_censal
                                 (09_grilla_hexagonal_poblacion_censal.sql)

Discriminar por columna en vez de por tabla hace que la comparacion entre
metodologias (hoy overture.v_grilla_hexagonal_comparacion, un JOIN manual
por hex_id entre dos tablas) pase a ser un self-join o un PIVOT sobre esta
misma tabla.

snapshot_id es por fila, no por corrida: cada metodo depende de una fuente
de datos distinta (edificios -> snapshot del dataset 'overture'; areal_censal
-> snapshot del dataset 'censo2022'), asi que dos filas de la misma celda con
metodos distintos pueden (y en general van a) tener snapshot_id diferente.
Ver etl/overture/06_grilla_hexagonal_poblacion.sql y
etl/overture/09_grilla_hexagonal_poblacion_censal.sql (Fase 3, pasos 3.2/3.3)
para como se resuelve cada uno en tiempo de pipeline.

No se declara aca una columna "edificios" generica para ambos metodos con
otro nombre neutro (ej. "unidades_fuente"): el roadmap (3.1) la nombra
"edificios" explicitamente y solo tiene sentido para metodo='edificios'. Para
metodo='areal_censal' queda NULL -- no aplica (no hay conteo de edificios en
la interpolacion areal), distinto de 0 (que significaria "se contaron cero
edificios"). Mismo criterio NULL-vs-0 que D4 de ARQUITECTURA_H3.md aplica a
las celdas sin datos.

radios_intersectados (columna que si tiene la tabla censal vieja,
overture.grilla_hexagonal_poblacion_censal) no se persiste aca a proposito:
el roadmap 3.1 especifica 5 columnas para esta tabla, y ese dato es derivable
de h3.cell_geo_entity (COUNT de radios con fraccion_area > 0 para la celda)
si hace falta exponerlo en la vista de compatibilidad (paso 3.4).
"""

from sqlalchemy import CheckConstraint, Column, Float, ForeignKey, Index, Integer, Text
from sqlalchemy.dialects.postgresql import BIGINT

from database.models.base import Base


class H3Population(Base):
    """feat.h3_population -- poblacion estimada por celda H3, por metodo y snapshot.

    PK compuesta (h3_index, snapshot_id, metodo): una misma celda puede tener
    una fila por cada metodo vigente, y en principio una fila por snapshot si
    se conservara historial (hoy no se conserva -- ver Fase 3, snapshot_id
    siempre es el vigente de cada dataset al momento de correr el pipeline;
    bitemporalidad completa queda descartada por D7 de ARQUITECTURA_H3.md).
    """

    __tablename__ = "h3_population"
    __table_args__ = (
        CheckConstraint("metodo IN ('edificios', 'areal_censal')", name="ck_h3_population_metodo"),
        Index("ix_feat_h3_population_metodo", "metodo"),
        Index("ix_feat_h3_population_snapshot", "snapshot_id"),
        {"schema": "feat"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    snapshot_id = Column(Integer, ForeignKey("meta.snapshot.id"), primary_key=True)
    metodo = Column(Text, primary_key=True, comment="'edificios' | 'areal_censal'")

    poblacion = Column(Float, nullable=False, comment="Poblacion estimada agregada en la celda")
    edificios = Column(
        Integer,
        nullable=True,
        comment="Cantidad de edificios aptos agregados en la celda. Solo aplica a metodo='edificios'; NULL para 'areal_censal'",
    )

    def __repr__(self):
        return f"<H3Population(h3_index={self.h3_index}, snapshot_id={self.snapshot_id}, metodo={self.metodo!r})>"


class H3Census(Base):
    """feat.h3_census -- 98 variables censales aditivas estimadas por celda H3.

    Formato ANCHO (D5 de ARQUITECTURA_H3.md): el set de variables de un censo
    es cerrado y estable, una columna por variable evita pivotear en cada
    consulta. Cada columna <codigo>_est = SUM(share_sum x variable_radio) sobre
    h3.cell_radio_share (seccion 3.3). La poblan etl/h3/features_censo.py,
    que genera el INSERT a partir de dim.census_variable WHERE
    incluida_h3_census = true.

    PK (h3_index, censo), SIN snapshot_id: cada build hace DELETE + INSERT
    completo del censo vigente (ver features_censo.py). snapshot_id queda como
    columna de trazabilidad (snapshot de 'censo2022'), no como parte de la PK.

    cobertura_<tabla>: fraccion del share_sum de la celda que viene de radios
    con dato real en cada tabla fisica (estratificacion/entorno/transporte
    tienen cobertura parcial: 76%/76%/70,7%). NULL en una _est significa "sin
    dato", no 0.

    Para agregar una variable nueva:
      1. Marcarla incluida_h3_census=true en database/seeds/data/census_variable.json.
      2. Agregar su columna <codigo>_est aca (y crearla en la base con ALTER TABLE).
      3. Correr database/init_db.py y el pipeline: features_censo.py la recoge solo.
    El orden de columnas replica el de la base (no es alfabetico).
    """

    __tablename__ = "h3_census"
    __table_args__ = (
        Index("ix_feat_h3_census_snapshot", "snapshot_id"),
        {"schema": "feat"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    censo = Column(Integer, primary_key=True, comment="Anio del censo (2022) -- config.CENSO_YEAR")
    snapshot_id = Column(
        Integer, ForeignKey("meta.snapshot.id"), nullable=False,
        comment="Snapshot vigente de 'censo2022' al momento del build (trazabilidad, no PK)",
    )

    p_total_est = Column(
        Float, nullable=False,
        comment="censo2022_radio.p_total -- debe igualar feat.h3_population.poblacion (metodo edificios)",
    )
    h_total_est = Column(Float, nullable=False, comment="censo2022_hogar_indicadores_radio.h_total")
    m_total_est = Column(Float, comment="indicadores_personas_radio.m_total")
    v_total_est = Column(Float, comment="indicadores_personas_radio.v_total")
    p_0a3_est = Column(Float)
    p_4a5_est = Column(Float)
    p_6a12_est = Column(Float)
    p_13a17_est = Column(Float)
    p_18a29_est = Column(Float)
    p_30a54_est = Column(Float)
    p_55a69_est = Column(Float)
    p_70a_est = Column(Float)
    employed_est = Column(Float)
    unemployed_est = Column(Float)
    inactive_est = Column(Float)
    p18a_secun_est = Column(Float, comment="Poblacion 18+ con secundario")
    p18a_unive_est = Column(Float, comment="Poblacion 18+ con universitario")
    h_nbi_est = Column(Float, comment="Hogares con NBI")
    h_hacinami_est = Column(Float, comment="Hogares con hacinamiento")
    h_propieta_est = Column(Float, comment="Hogares propietarios")
    h_inquilin_est = Column(Float, comment="Hogares inquilinos")
    h_computad_est = Column(Float, comment="Hogares con computadora")
    cobertura_personas = Column(
        Float,
        comment="Fraccion de la poblacion de la celda que viene de radios con dato en indicadores_personas_radio",
    )
    cobertura_hogares = Column(
        Float,
        comment="Fraccion de los hogares de la celda que viene de radios con dato en hogar_indicadores_radio",
    )

    # Hogares (censo2022_hogar_indicadores_radio)
    h_domestic_est = Column(Float)
    h_cadena_est = Column(Float)
    h_agua_red_est = Column(Float)
    h_agua_viv_est = Column(Float)
    h_cloaca_est = Column(Float)
    h_hoyo_est = Column(Float)
    h_techo_est = Column(Float)
    h_cielorra_est = Column(Float)
    h_piso_est = Column(Float)
    h_celular_est = Column(Float)
    h_combusti_est = Column(Float)
    h_ni_propi_est = Column(Float)
    h_jefe_muj_est = Column(Float)
    h_jefe_lim_est = Column(Float)
    h_jefe_sol_est = Column(Float)
    h_jefe_sec_est = Column(Float)
    h_jefe_ter_est = Column(Float)
    h_jefe_uni_est = Column(Float)
    h_conyuge_est = Column(Float)
    h_estructu_est = Column(Float)
    h_tamanio_est = Column(Float)

    # Personas por sexo y edad (censo2022_indicadores_personas_radio)
    m_0a3_est = Column(Float)
    m_4a5_est = Column(Float)
    m_6a12_est = Column(Float)
    m_13a17_est = Column(Float)
    m_18a29_est = Column(Float)
    m_30a54_est = Column(Float)
    m_55a69_est = Column(Float)
    m_70a_est = Column(Float)
    v_0a3_est = Column(Float)
    v_4a5_est = Column(Float)
    v_6a12_est = Column(Float)
    v_13a17_est = Column(Float)
    v_18a29_est = Column(Float)
    v_30a54_est = Column(Float)
    v_55a69_est = Column(Float)
    v_70a_est = Column(Float)

    # Educacion, asistencia escolar, salud y prevision (personas)
    p18a_sin_i_est = Column(Float)
    p18a_prima_est = Column(Float)
    p18a_solop_est = Column(Float)
    p18a_solos_est = Column(Float)
    p18a_terci_est = Column(Float)
    p0a3_asist_est = Column(Float)
    p4a5_asist_est = Column(Float)
    p6a12_asis_est = Column(Float)
    p1317_asis_est = Column(Float)
    p1317_sin_est = Column(Float)   # codigo 'p1317_sin_' (truncado), ver COLUMNA_OVERRIDE
    p1829_asis_est = Column(Float)
    p1829_sin_est = Column(Float)   # codigo 'p1829_sin_'
    p1425_asis_est = Column(Float)
    p1425_sin_est = Column(Float)   # codigo 'p1425_sin_'
    p1425_est = Column(Float)
    p_cobertur_est = Column(Float)
    p_cobert_1_est = Column(Float)
    p_cobert_2_est = Column(Float)
    p65_jubila_est = Column(Float)
    p65_pensio_est = Column(Float)
    p65_jubi_1_est = Column(Float)
    p_pension_est = Column(Float)   # codigo 'p_pension_'
    p65_total_est = Column(Float)   # variable exacta de INDEC para 65+ (no derivable de los tramos)

    # Estratificacion: solo las 8 variables sin analogo en hogar_indicadores
    h_heladera_est = Column(Float)
    h_telefono_estrat_est = Column(Float)   # posesion del hogar (h_telefono de estratificacion)
    h_jefe_con_est = Column(Float)
    h_jefe_c_1_est = Column(Float)
    h_marginal_est = Column(Float)
    h_margin_1_est = Column(Float)
    h_construc_est = Column(Float)
    h_constr_1_est = Column(Float)

    # Entorno urbano
    h_transpor_est = Column(Float)
    h_paviment_est = Column(Float)
    h_alumbrad_est = Column(Float)
    h_telefono_entorno_est = Column(Float)  # infraestructura del entorno (h_telefono de entorno_urbano)
    h_residuos_est = Column(Float)

    # Transporte (grupo F)
    t_train_est = Column(Float)
    t_bus_est = Column(Float)
    t_subway_est = Column(Float)

    cobertura_estratificacion = Column(Float)
    cobertura_entorno = Column(Float)
    cobertura_transporte = Column(Float)

    def __repr__(self):
        return f"<H3Census(h3_index={self.h3_index}, censo={self.censo})>"


class H3Pois(Base):
    """feat.h3_pois -- POIs de overture.places agregados por celda x categoria.

    Formato LARGO (D5 de ARQUITECTURA_H3.md): el set de categorias es abierto
    y creciente (713 en Mar del Plata), una categoria nueva es una fila, no un
    ALTER TABLE. El pivot ancho por grupo de negocio vive en la vista
    mart.v_h3_poi_features. Snapshot-scoped: PK incluye snapshot_id (de
    'overture'), cada build hace DELETE scoped al snapshot. La puebla
    etl/h3/07_h3_pois.sql.

    category_primary es NOT NULL por construccion: los POIs sin categoria se
    excluyen (no pueden tener fila en dim.poi_category). No hay FK hacia
    dim.poi_category a proposito: un release nuevo de Overture puede traer
    categorias que todavia no esten clasificadas, y eso no debe romper la
    carga (verify.py chequea la cobertura del catalogo aparte).
    """

    __tablename__ = "h3_pois"
    __table_args__ = (
        Index("ix_feat_h3_pois_snapshot", "snapshot_id"),
        Index("ix_feat_h3_pois_category", "category_primary"),
        {"schema": "feat"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    snapshot_id = Column(Integer, ForeignKey("meta.snapshot.id"), primary_key=True)
    category_primary = Column(
        Text, primary_key=True,
        comment="overture.places.category_primary -- NOT NULL por construccion, ver docstring",
    )
    n = Column(Integer, nullable=False, comment="Cantidad de POIs de esta categoria en esta celda")

    def __repr__(self):
        return f"<H3Pois(h3_index={self.h3_index}, category_primary={self.category_primary!r}, n={self.n})>"


class H3Buildings(Base):
    """feat.h3_buildings -- estadisticas del stock edilicio por celda H3 y snapshot.

    Responde "como es el parque edilicio" de cada celda: cuantos edificios
    hay (todos y aptos), que tan grandes, cuantos pisos y de donde salio el
    dato de altura. Snapshot-scoped por 'overture' (PK incluye snapshot_id).
    La puebla etl/h3/09_h3_buildings.sql, que ademas crea el indice
    ix_feat_h3_buildings_n_aptos (por eso no se declara aca).
    """

    __tablename__ = "h3_buildings"
    __table_args__ = (
        Index("ix_feat_h3_buildings_snapshot", "snapshot_id"),
        {"schema": "feat"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    snapshot_id = Column(Integer, ForeignKey("meta.snapshot.id"), primary_key=True)

    n_edificios = Column(
        Integer, nullable=False,
        comment="Cantidad total de edificios con h3_index en esta celda (aptos + no aptos)",
    )
    n_aptos = Column(
        Integer, nullable=False,
        comment="Cantidad de edificios con apto_dasimetrico=true en esta celda",
    )
    area_total_m2 = Column(Float, nullable=False, comment="SUM(area_m2) de todos los edificios de la celda")
    area_media_m2 = Column(Float, nullable=False, comment="AVG(area_m2) de todos los edificios de la celda")
    pisos_medio = Column(
        Float, nullable=False,
        comment="AVG(COALESCE(pisos_estimados,1)) -- mismo default que usa el resto del pipeline (01_area_y_filtro_ruido.sql) cuando no hay match de altura GBA",
    )
    pisos_max = Column(
        Integer, nullable=False,
        comment="MAX(COALESCE(pisos_estimados,1)) de los edificios de la celda",
    )
    pct_con_altura_gba = Column(
        Float, nullable=False,
        comment="100 * fraccion de edificios con altura_gba_m IS NOT NULL (dato de altura real, cruzado por GBA)",
    )
    pct_fuente_gba = Column(
        Float, nullable=False,
        comment="100 * fraccion de edificios cuyo footprint proviene de GBA (fuente='gba'), no de Overture original",
    )

    def __repr__(self):
        return f"<H3Buildings(h3_index={self.h3_index}, n_edificios={self.n_edificios})>"
