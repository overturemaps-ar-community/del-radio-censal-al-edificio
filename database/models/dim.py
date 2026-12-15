"""Dimensiones / catalogos del modelo H3 (schema dim).

Dos tablas, ambas pobladas por database/init_db.py desde los JSON de
database/seeds/data/ (fuente de verdad versionada en git):

- dim.census_variable: clasifica las 174 columnas de las 6 tablas
  demo.censo2022_* segun su tratamiento en el modelo de celdas (D6 y seccion
  3.4 de docs/ARQUITECTURA_H3.md). etl/h3/features_censo.py lee
  incluida_h3_census=true para generar dinamicamente el INSERT de
  feat.h3_census -- reclasificar una variable es editar el JSON, no el SQL.

- dim.poi_category: clasifica las 713 categorias reales de
  overture.places.category_primary en grupo/subgrupo de negocio (pivot de
  mart.v_h3_poi_features) y en uso_dasimetrico, que define que POIs excluyen
  un edificio del analisis en etl/overture/02_join_buildings_places.sql.
"""

from sqlalchemy import Boolean, CheckConstraint, Column, Integer, Numeric, Text

from database.models.base import Base


class CensusVariable(Base):
    """dim.census_variable -- una fila por variable de las tablas demo.censo2022_*.

    PK compuesta (tabla_origen, codigo): el mismo codigo puede existir en dos
    tablas con significados distintos (caso real: h_telefono en
    estratificacion = posesion del hogar, y en entorno_urbano = infraestructura
    del entorno). etl/h3/features_censo.py desambigua el nombre de columna
    destino con COLUMNA_OVERRIDE.

    Grupos (seccion 3.4 de ARQUITECTURA_H3.md):
        A aditiva de personas  B aditiva de hogares  C no aditiva (heredada)
        D derivable            E excluida            F secundaria (aditiva, cobertura parcial)
    """

    __tablename__ = "census_variable"
    __table_args__ = (
        CheckConstraint(
            "grupo IN ('A', 'B', 'C', 'D', 'E', 'F')",
            name="ck_census_variable_grupo",
        ),
        CheckConstraint(
            "universo IN ('personas', 'hogares', 'otro')",
            name="ck_census_variable_universo",
        ),
        {"schema": "dim"},
    )

    tabla_origen = Column(
        Text, primary_key=True,
        comment="Tabla demo.* de origen, ej. 'censo2022_hogar_indicadores_radio'",
    )
    codigo = Column(Text, primary_key=True, comment="Nombre de la columna en la tabla de origen")
    universo = Column(
        Text, nullable=False,
        comment="'personas' | 'hogares' | 'otro' -- que total normaliza esta variable",
    )
    grupo = Column(Text, nullable=False, comment="'A'..'F', ver ARQUITECTURA_H3.md 4.4")
    aditiva = Column(
        Boolean, nullable=False,
        comment="True solo para grupo A/B/F -- si se distribuye con share_sum",
    )
    descripcion = Column(Text, nullable=False, comment="Que mide la variable")
    notas = Column(
        Text, nullable=True,
        comment="Anomalias, supuestos o verificaciones hechas contra la base real",
    )
    cobertura_pct = Column(
        Numeric, nullable=True,
        comment="Cobertura aproximada sobre los 1.084 radios (informativo, ver verify.py)",
    )
    incluida_h3_census = Column(Boolean, nullable=False, server_default="false")

    def __repr__(self):
        return f"<CensusVariable({self.tabla_origen}.{self.codigo}, grupo={self.grupo})>"


class PoiCategory(Base):
    """dim.poi_category -- una fila por categoria real de overture.places.

    category_primary es NOT NULL por construccion: los POIs sin categoria
    (~3,9% en Mar del Plata) no pueden tener fila aca (NULL no es una PK
    valida) y quedan excluidos de feat.h3_pois (etl/h3/07_h3_pois.sql).

    uso_dasimetrico:
        'institucional_duro' -- excluye el edificio siempre (hospital, escuela, ...)
        'comercio_completo'  -- excluye solo si el edificio tiene
                                config.POI_COMERCIO_PISOS_MIN pisos o menos
        NULL                 -- no participa del filtro dasimetrico
    """

    __tablename__ = "poi_category"
    __table_args__ = (
        CheckConstraint(
            "uso_dasimetrico IS NULL OR uso_dasimetrico IN ('institucional_duro', 'comercio_completo')",
            name="ck_poi_category_uso_dasimetrico",
        ),
        {"schema": "dim"},
    )

    category_primary = Column(
        Text, primary_key=True,
        comment="Categoria real de overture.places.category_primary (NOT NULL por construccion -- ver docstring)",
    )
    grupo = Column(
        Text, nullable=False,
        comment="Grupo de negocio para el pivot de mart.v_h3_poi_features (5.3), ej. 'retail', 'gastronomia', 'salud', 'automotor'",
    )
    subgrupo = Column(
        Text, nullable=True,
        comment="Subgrupo opcional dentro del grupo, ej. grupo='automotor' subgrupo='motos'",
    )
    uso_dasimetrico = Column(
        Text, nullable=True,
        comment="'institucional_duro' | 'comercio_completo' | NULL -- ver etl/overture/02_join_buildings_places.sql (5.4)",
    )
    descripcion = Column(
        Text, nullable=False,
        comment="Nombre legible de la categoria (category_primary con guiones bajos reemplazados por espacios)",
    )
    notas = Column(Text, nullable=True, comment="Aclaraciones sobre la clasificacion, si hacen falta")
    poi_count_referencia = Column(
        Integer, nullable=True,
        comment="Cantidad de POIs con esta categoria al momento de armar el seed (Mar del Plata, snapshot 'overture' id=5) -- informativo, no se actualiza en cada build",
    )

    def __repr__(self):
        return f"<PoiCategory({self.category_primary!r}, grupo={self.grupo!r})>"
