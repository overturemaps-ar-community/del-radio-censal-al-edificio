"""Utilidades geoespaciales."""

from typing import Optional

from shapely.geometry import MultiPolygon, Polygon


def to_multipolygon_wkt(geom) -> Optional[str]:
    """Convierte una geometria de Shapely a WKT MULTIPOLYGON.

    La columna geom del modelo es MULTIPOLYGON, asi que un Polygon simple hay
    que envolverlo antes de insertarlo o PostGIS rechaza la fila.
    """
    if geom is None or geom.is_empty:
        return None

    if isinstance(geom, Polygon):
        return MultiPolygon([geom]).wkt

    return geom.wkt
