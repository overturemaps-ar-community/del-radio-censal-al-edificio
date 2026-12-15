"""Trazabilidad de origen de datos (schema sys).

Cada corrida de ETL crea un registro aca y las filas que inserta lo referencian.
Sirve para saber que script y que fuente produjo cada dato.
"""

from sqlalchemy import Boolean, Column, DateTime, Integer, Text
from sqlalchemy.sql import func, text

from database.models.base import Base


class Trace(Base):
    __tablename__ = "trace"
    __table_args__ = {"schema": "sys"}

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by = Column(Text, nullable=True, comment="Script que genero el dato")
    source_system = Column(Text, nullable=False, comment="Fuente: INDEC, OVERTURE, GBA, etc.")
    is_active = Column(Boolean, nullable=False, server_default=text("true"))

    def __repr__(self):
        return f"<Trace(id={self.id}, source_system='{self.source_system}')>"
