"""Modelos geograficos (schema geo).

Jerarquia de tipos:
    0 WORLD -> 1 COUNTRY -> 2 PROVINCE -> 3 DEPARTMENT -> 4 LOCALITY
                                                       -> 5 RADIO_CENSAL
"""

from geoalchemy2 import Geometry
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, Text
from sqlalchemy.orm import relationship

from database.models.base import Base
from database.models.trace import Trace  # noqa: F401  (necesario para que relationship("Trace") resuelva)


class GeoEntityType(Base):
    """Nivel jerarquico de una entidad geografica."""

    __tablename__ = "geo_entity_type"
    __table_args__ = (
        CheckConstraint(
            "(id = 0 AND parent_id IS NULL) OR (id <> 0 AND parent_id IS NOT NULL)",
            name="ck_geo_entity_type_world_null_parent",
        ),
        {"schema": "geo"},
    )

    id = Column(Integer, primary_key=True, comment="0=world, 1=country, 2=province, 3=department, 4=locality, 5=radio censal")
    name = Column(Text, nullable=False, unique=True)
    parent_id = Column(Integer, ForeignKey("geo.geo_entity_type.id"), nullable=True, index=True)
    description = Column(Text, nullable=True)

    parent = relationship("GeoEntityType", remote_side="GeoEntityType.id", backref="children")

    def __repr__(self):
        return f"<GeoEntityType(id={self.id}, name='{self.name}')>"


class GeoEntity(Base):
    """Entidad geografica concreta: un pais, una provincia, un radio censal, etc.

    normalized_name permite matchear por nombre durante el ETL cuando los codigos
    no coinciden entre shapefiles.
    """

    __tablename__ = "geo_entity"
    __table_args__ = (
        CheckConstraint(
            "(type_id = 0 AND parent_id IS NULL) OR (type_id <> 0 AND parent_id IS NOT NULL)",
            name="ck_geo_entity_world_null_parent",
        ),
        {"schema": "geo"},
    )

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False)
    normalized_name = Column(Text, nullable=False, index=True, comment="Mayusculas, sin acentos, para matching en ETL")
    type_id = Column(Integer, ForeignKey("geo.geo_entity_type.id"), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("geo.geo_entity.id"), nullable=True, index=True)
    code = Column(Text, nullable=True, index=True, comment="Codigo INDEC/ISO")
    source = Column(Text, nullable=True, comment="Dataset de origen")
    # GeoAlchemy2 crea su propio indice GIST sobre columnas Geometry por
    # default (spatial_index=True) -- no se declara un Index explicito para
    # geom en __table_args__, porque duplicaria ese indice automatico
    # (bug encontrado y corregido en la Fase 2 del refactor H3, ver
    # docs/ROADMAP_H3.md paso 2.1: geo.geo_entity tenia idx_geo_entity_geom +
    # ix_geo_entity_geom, dos GIST identicos sobre la misma columna).
    geom = Column(Geometry("MULTIPOLYGON", srid=4326), nullable=True)
    trace_id = Column(Integer, ForeignKey("sys.trace.id"), nullable=False, index=True)

    type = relationship("GeoEntityType", backref="entities")
    parent = relationship("GeoEntity", remote_side="GeoEntity.id", backref="children")
    trace = relationship("Trace")

    def __repr__(self):
        return f"<GeoEntity(id={self.id}, name='{self.name}', type_id={self.type_id})>"
