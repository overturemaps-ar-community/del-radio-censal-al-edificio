"""Metadatos de versionado de las fuentes cargadas (schema meta).

Fase 1 del refactor H3 (docs/ROADMAP_H3.md, paso 1.3; docs/ARQUITECTURA_H3.md,
D7): hoy config.OVERTURE_RELEASE esta pineado pero se descarta al cargar -- no
queda ningun registro de que version de que fuente produjo los datos que hay
en la base. meta.snapshot es la pieza minima para dejar de perder esa
informacion, sin caer en bitemporalidad completa (valid_from/valid_to -- D7 la
descarta explicitamente como overengineering: resuelve consultas historicas
que este proyecto no tiene).

es_actual: por dataset, un unico snapshot vigente a la vez (lo mantiene
etl.commons.registrar_snapshot, no una constraint de base). Pensado para que
mas adelante (Fase 3) las vistas de consumo puedan filtrar "el snapshot
vigente de X" con WHERE dataset = 'X' AND es_actual, sin conocer el id
numerico.
"""

from sqlalchemy import Boolean, Column, DateTime, Integer, Text
from sqlalchemy.sql import func, text

from database.models.base import Base


class Snapshot(Base):
    __tablename__ = "snapshot"
    __table_args__ = {"schema": "meta"}

    id = Column(Integer, primary_key=True)
    dataset = Column(Text, nullable=False, index=True, comment="'overture' | 'gba' | 'censo2022', etc.")
    source_version = Column(Text, nullable=False, comment="Release/version de la fuente, ej. '2026-07-22.0'")
    fecha_referencia = Column(DateTime(timezone=True), nullable=True, comment="Fecha a la que corresponde el dato, si aplica")
    cargado_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    es_actual = Column(Boolean, nullable=False, server_default=text("true"))
    notas = Column(Text, nullable=True)

    def __repr__(self):
        return f"<Snapshot(id={self.id}, dataset='{self.dataset}', source_version='{self.source_version}')>"
