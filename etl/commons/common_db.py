"""Utilidades de base de datos para los ETL."""

from typing import Optional

from sqlalchemy.orm import Session


def create_trace_entry(session: Session, source_system: str, created_by: Optional[str] = None):
    """Crea el registro de trazabilidad de una corrida de ETL.

    No commitea: el caller decide cuando. Hace flush para que el id quede
    disponible y las filas que se inserten despues puedan referenciarlo.
    """
    from database.models.trace import Trace

    trace = Trace(source_system=source_system, created_by=created_by)
    session.add(trace)
    session.flush()
    return trace


def registrar_snapshot(
    session: Session,
    dataset: str,
    source_version: str,
    fecha_referencia=None,
    notas: Optional[str] = None,
):
    """Registra un nuevo snapshot vigente para un dataset (meta.snapshot).

    Desmarca es_actual en cualquier snapshot previo del mismo dataset ANTES de
    insertar el nuevo, para que "el snapshot vigente de X" sea siempre una
    unica fila consultable (WHERE dataset = X AND es_actual) -- nunca cero,
    nunca dos.

    No commitea (mismo criterio que create_trace_entry): el caller decide
    cuando. Hace flush para que el id quede disponible de inmediato.
    """
    from database.models.meta import Snapshot

    session.query(Snapshot).filter_by(dataset=dataset, es_actual=True).update({"es_actual": False})

    snapshot = Snapshot(
        dataset=dataset,
        source_version=source_version,
        fecha_referencia=fecha_referencia,
        notas=notas,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def safe_int(value):
    """Convierte a int; devuelve None si el valor es invalido o NaN."""
    try:
        if value is None or (isinstance(value, float) and value != value):
            return None
        return int(value)
    except (ValueError, TypeError):
        return None


def safe_float(value):
    """Convierte a float; devuelve None si el valor es invalido o NaN."""
    try:
        if value is None or (isinstance(value, float) and value != value):
            return None
        return float(value)
    except (ValueError, TypeError):
        return None
