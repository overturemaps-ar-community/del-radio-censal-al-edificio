"""Modelos SQLAlchemy para las tablas de Overture (schema overture).

Fase 1 del refactor H3 (docs/ROADMAP_H3.md, paso 1.1): hasta ahora
overture.buildings/places no tenian modelo -- el DDL vivia en un diccionario
de texto plano dentro de etl/overture/load_overture.py, y esa misma carga
hacia DROP TABLE ... CASCADE en cada corrida. Con la Fase 2 agregando FKs
hacia h3.cell, eso pasa de "molesto" a destructivo (D9 de
docs/ARQUITECTURA_H3.md). Este modulo mueve el DDL a SQLAlchemy + init_db.py,
para que load_overture.py (paso 1.2) pueda pasar a TRUNCATE + INSERT sin
volver a crear la tabla en cada corrida.

Replica exactamente el DDL que tenia el diccionario DDL de load_overture.py
(mismos tipos, mismos indices) + las dos columnas nuevas que necesita el
refactor H3: h3_index (Fase 2, asignacion edificio/POI -> celda) y
snapshot_id (Fase 1.3/1.4, versionado del release cargado).

Las columnas que agrega el pipeline dasimetrico (area_m2, apto_dasimetrico,
poblacion_estimada, punto_representativo, pisos_estimados, fuente, etc.) NO
se declaran aca: siguen viviendo como ALTER TABLE ... ADD COLUMN IF NOT
EXISTS dentro de los pasos SQL numerados (01_area_y_filtro_ruido.sql,
03_redistribucion_dasimetrica.sql, etc), que son idempotentes y sobreviven a
un TRUNCATE (TRUNCATE vacia filas, no toca el esquema). Separar "columnas
base del modelo de datos" de "columnas que calcula el pipeline" es la misma
distincion que D6 de ARQUITECTURA_H3.md hace para DDL vs. logica de
distribucion.
"""

from geoalchemy2 import Geometry
from sqlalchemy import BigInteger, Column, Float, Index, Integer, Text

from database.models.base import Base


class Building(Base):
    """overture.buildings -- footprints de edificios (Overture + GBA agregados
    por conflation, ver etl/gba/01_conflation_faltantes.sql). id es el GERS id
    de Overture para los edificios que vienen de esa fuente (los agregados por
    GBA tienen su propio esquema de id, ver el paso de conflation)."""

    __tablename__ = "buildings"
    __table_args__ = ({"schema": "overture"},)

    id = Column(Text, primary_key=True)
    name = Column(Text, nullable=True)
    class_ = Column("class", Text, nullable=True)  # "class" es palabra reservada en Python
    subtype = Column(Text, nullable=True)
    height = Column(Float, nullable=True)
    num_floors = Column(Integer, nullable=True)
    # GeoAlchemy2 crea su propio indice GIST sobre columnas Geometry por
    # default -- no se declara un Index explicito para geom en
    # __table_args__ (duplicaba idx_buildings_geom + ix_overture_buildings_geom;
    # bug encontrado y corregido en la Fase 2 del refactor H3, ver
    # docs/ROADMAP_H3.md paso 2.1).
    geom = Column(Geometry("MULTIPOLYGON", srid=4326), nullable=False)

    # H3 (Fase 2 del refactor): indice de la celda que contiene el punto
    # representativo del edificio (05_indexar_punto_representativo.sql). Se
    # declara ya en la Fase 1 para no tener que retocar el modelo mas
    # adelante -- queda NULL hasta que la Fase 2 lo calcule.
    h3_index = Column(BigInteger, nullable=True, index=True)

    # Snapshot del release de Overture con el que se cargo esta fila (Fase
    # 1.3/1.4, meta.snapshot). NULL hasta que 1.4 lo empiece a poblar.
    snapshot_id = Column(Integer, nullable=True, index=True)

    def __repr__(self):
        return f"<Building(id={self.id!r})>"


class Place(Base):
    """overture.places -- POIs de Overture Places."""

    __tablename__ = "places"
    __table_args__ = (
        Index("ix_overture_places_category", "category_primary"),
        {"schema": "overture"},
    )

    id = Column(Text, primary_key=True)
    name = Column(Text, nullable=True)
    category_primary = Column(Text, nullable=True)
    basic_category = Column(Text, nullable=True)
    taxonomy_primary = Column(Text, nullable=True)
    confidence = Column(Float, nullable=True)
    geom = Column(Geometry("POINT", srid=4326), nullable=False)

    h3_index = Column(BigInteger, nullable=True, index=True)
    snapshot_id = Column(Integer, nullable=True, index=True)

    def __repr__(self):
        return f"<Place(id={self.id!r})>"
