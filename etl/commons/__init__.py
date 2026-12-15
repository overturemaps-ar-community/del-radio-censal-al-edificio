"""Utilidades compartidas por los ETL.

Incluye solo lo que usan los ETL de este proyecto: limpieza de texto, helpers
de base (trazabilidad y snapshots) y utilidades geograficas.
"""

from etl.commons.common_cleaning import fix_spanish_encoding, normalize_text
from etl.commons.common_db import create_trace_entry, registrar_snapshot, safe_float, safe_int
from etl.commons.common_geo import to_multipolygon_wkt

__all__ = [
    "normalize_text",
    "fix_spanish_encoding",
    "create_trace_entry",
    "registrar_snapshot",
    "safe_int",
    "safe_float",
    "to_multipolygon_wkt",
]
