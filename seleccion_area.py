"""Del bbox pedido al area efectiva de una corrida.

1. Se valida el bbox pedido: dentro de la Argentina y no mas grande que
   config.MAX_AREA_PEDIDA_KM2.
2. Se eligen los radios censales que tocan el bbox ensanchado en
   config.MARGEN_RADIOS_M. El margen es mayor que una celda H3 de resolucion
   10, asi que entran todos los radios que tocan alguna celda del borde: la
   poblacion de esas celdas queda completa.
3. El area efectiva es la union de esos radios completos (la poblacion se
   reparte sobre radios enteros, nunca sobre pedazos). No puede pasar de
   config.MAX_AREA_EFECTIVA_KM2: un bbox chico puede tocar un radio rural
   enorme.
4. El bbox de descarga (edificios, lugares, GBA) cubre esos radios mas
   config.MARGEN_DESCARGA_M.

Lee solo el GeoParquet nacional del censo (data/indec/Censo2022.parquet): con
la columna bbox, levanta unicamente los radios de la zona.

Uso:
    from seleccion_area import seleccionar
    sel = seleccionar(BBox(-57.56, -38.01, -57.53, -37.99))
    print(sel.resumen())
    sel.area.guardar("results/<slug>/area.json")
"""

import hashlib
import math
from dataclasses import dataclass

import geopandas as gpd
from shapely.geometry import box

import config
from area import Area, BBox, epsg_utm
from etl.indec import fuente

ARGENTINA = BBox(*config.ARGENTINA_BBOX)


class AreaInvalida(ValueError):
    """El bbox pedido no se puede procesar; el mensaje dice por que."""


@dataclass(frozen=True)
class Seleccion:
    area: Area
    area_pedida_km2: float
    area_efectiva_km2: float
    poblacion: int
    # (codigo, nombre, provincia, radios elegidos de ese departamento)
    departamentos: tuple[tuple[str, str, str, int], ...]
    radio_mayor: tuple[str, float]  # (REDCODE, km2) del radio mas grande

    def resumen(self) -> str:
        a = self.area
        lineas = [
            f"Area: {a.nombre}",
            f"  bbox pedido:     {a.bbox_pedido.como_texto()}  ({self.area_pedida_km2:,.1f} km2)",
            f"  radios:          {len(a.radios):,}  ({self.poblacion:,} habitantes)",
            f"  area efectiva:   {self.area_efectiva_km2:,.1f} km2 "
            f"(radio mas grande: {self.radio_mayor[0]}, {self.radio_mayor[1]:,.1f} km2)",
            f"  bbox de descarga: {a.bbox.como_texto()}",
            f"  proyeccion:      {a.crs_metrico}",
            "  departamentos:",
        ]
        for codigo, nombre, provincia, n in self.departamentos:
            lineas.append(f"    {codigo} {nombre} ({provincia}): {n:,} radios")
        return "\n".join(lineas)

    def como_dict(self) -> dict:
        return {
            "slug": self.area.slug,
            "bbox_pedido": self.area.bbox_pedido.como_dict(),
            "bbox_descarga": self.area.bbox.como_dict(),
            "area_pedida_km2": round(self.area_pedida_km2, 3),
            "area_efectiva_km2": round(self.area_efectiva_km2, 3),
            "radios": len(self.area.radios),
            "poblacion": self.poblacion,
            "departamentos": [
                {"codigo": c, "nombre": n, "provincia": p, "radios": r}
                for c, n, p, r in self.departamentos
            ],
            "radio_mayor": {"redcode": self.radio_mayor[0], "km2": round(self.radio_mayor[1], 3)},
            "epsg_metrico": self.area.epsg_metrico,
        }


def redondear(bbox: BBox, decimales: int = 5) -> BBox:
    """Bbox redondeado a ~1 m: dos pedidos casi iguales dan el mismo slug."""
    return BBox(*(round(v, decimales) for v in (bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax)))


def slug_de(bbox: BBox) -> str:
    """Identificador estable del area: el mismo bbox (redondeado) da el mismo slug."""
    texto = redondear(bbox).como_texto()
    return "bbox_" + hashlib.sha256(texto.encode()).hexdigest()[:10]


def area_km2(bbox: BBox) -> float:
    crs = f"EPSG:{epsg_utm(*bbox.centro)}"
    return gpd.GeoSeries([box(bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax)], crs="EPSG:4326").to_crs(crs).area.iloc[0] / 1e6


def validar_pedido(bbox: BBox, max_km2: float | None = None) -> float:
    """Controla el bbox pedido y devuelve su superficie en km2."""
    max_km2 = config.MAX_AREA_PEDIDA_KM2 if max_km2 is None else max_km2
    if not ARGENTINA.contiene(bbox):
        raise AreaInvalida(
            f"El bbox {bbox.como_texto()} se sale de la Argentina "
            f"({ARGENTINA.como_texto()}). Solo hay datos del censo para el pais."
        )
    km2 = area_km2(bbox)
    if km2 > max_km2:
        raise AreaInvalida(
            f"El bbox pedido tiene {km2:,.1f} km2 y el maximo es {max_km2:,.0f} km2. "
            f"Achicarlo o partirlo en varios."
        )
    return km2


def _ensanchar_grados(bbox: BBox, metros: float) -> BBox:
    """Bbox agrandado en `metros` (por exceso), para el filtro grueso del parquet."""
    dlat = metros / 111_000
    dlon = metros / (111_000 * math.cos(math.radians(min(bbox.lat_abs_max, 89))))
    return BBox(bbox.xmin - dlon, bbox.ymin - dlat, bbox.xmax + dlon, bbox.ymax + dlat)


def seleccionar(bbox: BBox, *, max_pedida_km2: float | None = None,
                max_efectiva_km2: float | None = None) -> Seleccion:
    """Calcula el area efectiva de un bbox. Levanta AreaInvalida si no se puede."""
    max_efectiva_km2 = config.MAX_AREA_EFECTIVA_KM2 if max_efectiva_km2 is None else max_efectiva_km2
    pedida_km2 = validar_pedido(bbox, max_pedida_km2)

    parquet = fuente.ruta_parquet("censo")
    if not parquet.exists():
        raise FileNotFoundError(
            f"Falta {parquet}. Para elegir radios por bbox hace falta el censo nacional: "
            f"fuente.descargar_release() o make indec-nacional SRC=..."
        )

    grueso = _ensanchar_grados(bbox, config.MARGEN_RADIOS_M * 2)
    candidatos = gpd.read_parquet(
        parquet,
        columns=["REDCODE", "dpto", "DPTO_1", "CODPROV", "PROV_1", "P_TOTAL", "geometry"],
        bbox=(grueso.xmin, grueso.ymin, grueso.xmax, grueso.ymax),
    )
    crs = f"EPSG:{epsg_utm(*bbox.centro)}"
    zona = gpd.GeoSeries([box(bbox.xmin, bbox.ymin, bbox.xmax, bbox.ymax)], crs="EPSG:4326").to_crs(crs)
    zona = zona.buffer(config.MARGEN_RADIOS_M).iloc[0]
    metricos = candidatos.to_crs(crs)
    elegidos = metricos[metricos.intersects(zona)].copy()
    if elegidos.empty:
        raise AreaInvalida(
            f"El bbox {bbox.como_texto()} no toca ningun radio censal: "
            f"puede estar en el mar o fuera del territorio con datos."
        )

    elegidos["km2"] = elegidos.area / 1e6
    union = elegidos.geometry.union_all()
    efectiva_km2 = union.area / 1e6
    mayor = elegidos.sort_values("km2", ascending=False).iloc[0]
    if efectiva_km2 > max_efectiva_km2:
        raise AreaInvalida(
            f"El area efectiva (los radios completos que toca el bbox) tiene "
            f"{efectiva_km2:,.0f} km2 y el maximo es {max_efectiva_km2:,.0f} km2. "
            f"El radio mas grande es {mayor['REDCODE']} ({mayor['km2']:,.0f} km2): "
            f"mover o achicar el bbox para no tocarlo."
        )

    xmin, ymin, xmax, ymax = (
        gpd.GeoSeries([union.buffer(config.MARGEN_DESCARGA_M)], crs=crs).to_crs("EPSG:4326").total_bounds
    )
    descarga = BBox(float(xmin), float(ymin), float(xmax), float(ymax))

    por_dpto = (
        elegidos.groupby("dpto")
        .agg(nombre=("DPTO_1", "first"), provincia=("PROV_1", "first"),
             codprov=("CODPROV", "first"), radios=("REDCODE", "size"), poblacion=("P_TOTAL", "sum"))
        .sort_values(["poblacion", "radios"], ascending=False)
    )
    principal = por_dpto.index[0]
    fila = por_dpto.loc[principal]
    nombres = ", ".join(por_dpto["nombre"])

    area = Area(
        slug=slug_de(bbox),
        nombre=f"bbox {redondear(bbox).como_texto()} ({nombres})",
        bbox=descarga,
        bbox_pedido=bbox,
        provincia_codigo=str(fila["codprov"]).zfill(2),
        provincia_nombre=str(fila["provincia"]),
        departamento_codigo=principal,
        departamento_nombre=str(fila["nombre"]),
        otros_departamentos=tuple(d for d in por_dpto.index if d != principal),
        radios=tuple(sorted(elegidos["REDCODE"])),
    )
    departamentos = tuple(
        (codigo, str(r["nombre"]), str(r["provincia"]), int(r["radios"]))
        for codigo, r in por_dpto.sort_index().iterrows()
    )
    return Seleccion(
        area=area,
        area_pedida_km2=pedida_km2,
        area_efectiva_km2=efectiva_km2,
        poblacion=int(elegidos["P_TOTAL"].sum()),
        departamentos=departamentos,
        radio_mayor=(str(mayor["REDCODE"]), float(mayor["km2"])),
    )
