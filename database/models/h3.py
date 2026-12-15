"""Indice espacial H3 (schema h3) -- Fase 2 del refactor H3.

Ver docs/ARQUITECTURA_H3.md, seccion 4.1, y docs/ROADMAP_H3.md, paso 2.1.

Dos tablas, con roles distintos:

- h3.cell: la grilla misma, como entidad propia con identidad. A diferencia
  de la vieja grilla de 92 m (ST_HexagonGrid + row_number(), sin significado
  fuera de la tabla que la genera), h3_index es un identificador global y
  determinista -- calculable desde lat/lon sin base de datos, igual en
  Postgres, Python o DuckDB. La grilla deja de necesitar ser generada para
  existir; solo se persiste (materializa) lo que hace falta.

- h3.cell_geo_entity: resuelve de una vez el problema de los limites
  administrativos, que H3 no respeta -- una celda puede caer parcialmente en
  mas de un radio censal o mas de un departamento. Reemplaza los joins
  espaciales ad-hoc contra geo.geo_entity que hoy estan repetidos en varios
  archivos SQL del pipeline (03, 04, 07, 09, 10) con una relacion
  precalculada.

D3 de ARQUITECTURA_H3.md: se persisten los padres (parent_r9/r8/r7) aunque
h3_cell_to_parent() sea deterministico y se pueda recalcular -- el costo de
guardarlos es minimo (~2,4 MB para las celdas de Mar del Plata) y a cambio
los rollups de la Fase 3 pasan a ser un GROUP BY sobre columna indexable, no
una llamada a funcion por fila. Tambien desacopla el analisis downstream de
que la extension h3-pg siga disponible.
"""

from geoalchemy2 import Geometry
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
)
from sqlalchemy.dialects.postgresql import BIGINT
from sqlalchemy.sql import func

from database.models.base import Base


class Cell(Base):
    """h3.cell -- la grilla H3, persistida solo donde hace falta
    (config.H3_COBERTURA decide cuanto: ver ARQUITECTURA_H3.md D4).

    h3_index es la PK: no hay una columna serial aparte, el propio indice H3
    (calculado por h3_lat_lng_to_cell / h3_polygon_to_cells) identifica la
    fila de forma unica y estable entre corridas -- a diferencia del viejo
    hex_id (row_number() sin ORDER BY garantizado).
    """

    __tablename__ = "cell"
    __table_args__ = (
        Index("ix_h3_cell_parent_r9", "parent_r9"),
        Index("ix_h3_cell_parent_r8", "parent_r8"),
        {"schema": "h3"},
    )

    h3_index = Column(BIGINT, primary_key=True, comment="Indice H3 (resolucion config.H3_RESOLUCION_BASE)")
    resolution = Column(SmallInteger, nullable=False)
    # GeoAlchemy2 crea su propio indice GIST sobre cada columna Geometry por
    # default (spatial_index=True) -- no se declara un Index explicito acá
    # para geom/centroid en __table_args__, porque duplicaria ese indice
    # automatico (ver hallazgo en la verificacion de la Fase 2: geo.geo_entity
    # ya tenia este mismo patron duplicado desde antes de este refactor).
    geom = Column(Geometry("POLYGON", srid=4326), nullable=False, comment="h3_cell_to_boundary")
    centroid = Column(Geometry("POINT", srid=4326), nullable=False)

    # double precision, no un valor constante: H3 no es equiarea (variacion
    # de hasta +-30/40% segun latitud, ver validacion de la Fase 0). El area
    # real se calcula una vez con h3_cell_area() y se persiste.
    area_m2 = Column(Float, nullable=False)

    parent_r9 = Column(BIGINT, nullable=True, comment="h3_cell_to_parent(h3_index, 9)")
    parent_r8 = Column(BIGINT, nullable=True, comment="h3_cell_to_parent(h3_index, 8)")
    parent_r7 = Column(BIGINT, nullable=True, comment="h3_cell_to_parent(h3_index, 7)")

    tipo_celda = Column(
        Text,
        nullable=False,
        comment="'departamento' | 'con_datos' | 'corona' -- ver config.H3_COBERTURA",
    )
    creada_en = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    def __repr__(self):
        return f"<Cell(h3_index={self.h3_index}, resolution={self.resolution})>"


class CellGeoEntity(Base):
    """h3.cell_geo_entity -- relacion celda <-> entidad administrativa
    (radio censal, departamento, etc), con la fraccion de area de la celda
    que cae dentro de cada una.

    PK compuesta (h3_index, geo_entity_id): una celda puede tener mas de una
    fila si esta partida entre dos radios -- es lo esperado en los bordes.
    es_dominante marca la entidad con mayor fraccion, para poder etiquetar
    "esta celda es del radio X" con un solo valor cuando hace falta.
    """

    __tablename__ = "cell_geo_entity"
    __table_args__ = (
        Index("ix_h3_cell_geo_entity_geo_entity_id", "geo_entity_id"),
        Index("ix_h3_cell_geo_entity_dominante", "h3_index", "es_dominante"),
        {"schema": "h3"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    geo_entity_id = Column(Integer, ForeignKey("geo.geo_entity.id"), primary_key=True)
    type_id = Column(SmallInteger, nullable=False, comment="5=radio censal, 3=departamento, etc (geo.geo_entity_type)")
    fraccion_area = Column(Float, nullable=False, comment="Fraccion del area de la celda que cae en esta entidad")
    es_dominante = Column(Boolean, nullable=False, comment="True si esta es la entidad con mayor fraccion_area para esta celda")

    def __repr__(self):
        return f"<CellGeoEntity(h3_index={self.h3_index}, geo_entity_id={self.geo_entity_id}, fraccion_area={self.fraccion_area})>"


class CellRadioShare(Base):
    """h3.cell_radio_share -- peso dasimetrico agregado por celda x radio x snapshot.

    share_sum = SUM(share) de los edificios aptos de un radio que caen en la
    celda, donde share = peso_edificio / peso_total_radio
    (03_redistribucion_dasimetrica.sql). Es la pieza que hace barata toda la
    demografia por celda (seccion 3.3 de ARQUITECTURA_H3.md):

        valor_celda(V) = SUM_radios( V_radio * share_sum )

    Snapshot-scoped por 'overture' (depende de overture.buildings, no del
    censo): PK incluye snapshot_id y cada build hace DELETE scoped al
    snapshot vigente. La puebla etl/h3/05_cell_radio_share.sql.
    """

    __tablename__ = "cell_radio_share"
    __table_args__ = (
        Index("ix_h3_cell_radio_share_snapshot", "snapshot_id"),
        Index("ix_h3_cell_radio_share_radio", "radio_geo_entity_id"),
        {"schema": "h3"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True)
    radio_geo_entity_id = Column(Integer, ForeignKey("geo.geo_entity.id"), primary_key=True)
    snapshot_id = Column(Integer, ForeignKey("meta.snapshot.id"), primary_key=True)
    share_sum = Column(
        Float, nullable=False,
        comment="SUM(share) de los edificios aptos de ese radio que caen en esta celda",
    )
    edificios = Column(
        Integer, nullable=False,
        comment="Cantidad de edificios aptos agregados en esta celda x radio",
    )

    def __repr__(self):
        return f"<CellRadioShare(h3_index={self.h3_index}, radio={self.radio_geo_entity_id}, share_sum={self.share_sum})>"


class CellNeighbor(Base):
    """h3.cell_neighbor -- topologia de vecindad entre celdas, k = 0, 1, 2.

    "neighbor_h3_index esta a k pasos de grilla de h3_index", calculado con
    h3_grid_disk_distances() (etl/h3/11_cell_neighbor.sql). k=0 es la propia
    celda, materializada a proposito para poder sumar "celda + vecindad" con
    k <= N sin un UNION aparte.

    Infraestructura generica: no calcula ninguna feature de vecindad. Ambas
    puntas tienen FK a h3.cell, asi que solo relaciona celdas materializadas
    (las de borde tienen menos vecinos, es esperado). Sin snapshot_id: la
    topologia es funcion pura de (h3_index, resolucion), como h3.cell.

    K maximo = 2. Ampliarlo es cambiar el CHECK de aca (y en la base) y el
    parametro de 11_cell_neighbor.sql, no redisenar la tabla.
    """

    __tablename__ = "cell_neighbor"
    __table_args__ = (
        CheckConstraint("k IN (0, 1, 2)", name="ck_h3_cell_neighbor_k"),
        Index("ix_h3_cell_neighbor_k", "k"),
        Index("ix_h3_cell_neighbor_neighbor", "neighbor_h3_index"),
        {"schema": "h3"},
    )

    h3_index = Column(BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True, comment="Celda origen")
    k = Column(
        SmallInteger, primary_key=True,
        comment="Distancia de grilla H3 (0=propia celda, 1=anillo inmediato, 2=segundo anillo) -- topologica, no en metros",
    )
    neighbor_h3_index = Column(
        BIGINT, ForeignKey("h3.cell.h3_index"), primary_key=True,
        comment="Celda vecina, a distancia k de h3_index. Para k=0, neighbor_h3_index = h3_index",
    )

    def __repr__(self):
        return f"<CellNeighbor(h3_index={self.h3_index}, k={self.k}, neighbor={self.neighbor_h3_index})>"
