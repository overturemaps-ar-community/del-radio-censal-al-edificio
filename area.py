"""Area geografica de una corrida del pipeline.

Reune todo lo que depende de DONDE se procesa (bbox, provincia y
departamento, proyeccion metrica, nombres de los archivos descargados, radios
de la demo), separado de config.py, que queda solo con los parametros del
metodo (umbrales, pesos, resolucion H3, releases de las fuentes).

Hay un area fija, MAR_DEL_PLATA, con los valores que antes vivian en
config.py. Un area pedida por bbox la arma seleccion_area.py y se guarda en un
area.json: como el pipeline corre en varios procesos (build_all.sh), cada uno
la lee de la variable de entorno AREA_ARCHIVO. Sin esa variable, el area es
MAR_DEL_PLATA.

Uso desde cualquier script:

    import area
    a = area.actual()
    a.bbox.xmin, a.epsg_metrico, a.buildings_parquet
"""

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import config

# Factor de seguridad para convertir metros a grados de longitud: el
# prefiltro en grados tiene que ser SIEMPRE mas grande que la tolerancia real
# en metros (ver metros_por_grado_lon). 1,25 deja un 25% de margen.
MARGEN_PREFILTRO = 1.25

# Metros por grado de latitud / longitud en el ecuador (WGS84, aproximado).
METROS_POR_GRADO_ECUADOR = 111_320.0


@dataclass(frozen=True)
class BBox:
    """Rectangulo en EPSG:4326 (grados), con xmin < xmax e ymin < ymax."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float

    def __post_init__(self):
        valores = (self.xmin, self.ymin, self.xmax, self.ymax)
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in valores):
            raise ValueError(f"bbox con valores no numericos o infinitos: {valores}")
        if not (-180 <= self.xmin < self.xmax <= 180):
            raise ValueError(f"bbox invalido: hace falta -180 <= xmin < xmax <= 180 ({self.xmin}, {self.xmax})")
        if not (-90 <= self.ymin < self.ymax <= 90):
            raise ValueError(f"bbox invalido: hace falta -90 <= ymin < ymax <= 90 ({self.ymin}, {self.ymax})")

    @classmethod
    def desde_texto(cls, texto: str) -> "BBox":
        """Lee "xmin,ymin,xmax,ymax" (el formato de la linea de comandos)."""
        partes = [p.strip() for p in texto.split(",")]
        if len(partes) != 4:
            raise ValueError(f'bbox tiene que ser "xmin,ymin,xmax,ymax", llego: {texto!r}')
        try:
            return cls(*(float(p) for p in partes))
        except ValueError as e:
            raise ValueError(f"bbox invalido {texto!r}: {e}") from e

    @property
    def centro(self) -> tuple[float, float]:
        return ((self.xmin + self.xmax) / 2, (self.ymin + self.ymax) / 2)

    @property
    def lat_abs_max(self) -> float:
        """Latitud (en valor absoluto) mas alejada del ecuador dentro del bbox."""
        return max(abs(self.ymin), abs(self.ymax))

    def como_dict(self) -> dict:
        return {"xmin": self.xmin, "ymin": self.ymin, "xmax": self.xmax, "ymax": self.ymax}

    def como_texto(self) -> str:
        return f"{self.xmin},{self.ymin},{self.xmax},{self.ymax}"

    def contiene(self, otro: "BBox") -> bool:
        return (self.xmin <= otro.xmin and self.ymin <= otro.ymin
                and otro.xmax <= self.xmax and otro.ymax <= self.ymax)


def epsg_utm(lon: float, lat: float) -> int:
    """Codigo EPSG de la zona UTM (WGS84) que contiene el punto.

    32601-32660 hemisferio norte, 32701-32760 sur. Se usa el centro del area:
    un area chica (decenas de km) que cruce el limite entre dos zonas tiene
    un error de area despreciable usando cualquiera de las dos.
    """
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError(f"coordenadas fuera de rango: ({lon}, {lat})")
    zona = min(int((lon + 180) // 6) + 1, 60)
    return (32700 if lat < 0 else 32600) + zona


def metros_por_grado_lon(lat_abs_max: float) -> float:
    """Metros por grado de longitud, con margen, para el prefiltro de POIs.

    Un grado de longitud mide 111.320 m * cos(latitud): se achica hacia los
    polos. Se calcula con la latitud mas alejada del ecuador del area (el peor
    caso, menos metros por grado) y se divide por MARGEN_PREFILTRO, para que
    el radio en grados que sale de aca nunca sea mas chico que la tolerancia
    real en metros. Reemplaza la constante fija de 70.000 m/grado, que solo
    era segura hasta unos 51 grados de latitud.
    """
    if not 0 <= lat_abs_max < 89:
        raise ValueError(f"latitud fuera de rango para el prefiltro: {lat_abs_max}")
    return METROS_POR_GRADO_ECUADOR * math.cos(math.radians(lat_abs_max)) / MARGEN_PREFILTRO


@dataclass(frozen=True)
class Area:
    """Una zona de procesamiento.

    slug: identificador corto, sin espacios; se usa en los nombres de los
    archivos descargados (overture_buildings_<slug>.parquet, etc.).
    """

    slug: str
    nombre: str
    bbox: BBox
    provincia_codigo: str
    provincia_nombre: str
    departamento_codigo: str
    departamento_nombre: str
    # Radios censales resaltados en QGIS para la demo en vivo
    # (overture.v_marcos_zonas_demo). Lista de (etiqueta, codigo de radio).
    marcos_zonas_demo: tuple[tuple[str, str], ...] = field(default=())
    # Departamentos adicionales cuando el area cruza mas de uno (codigos de 5
    # digitos). Los va a completar process_area.py (etapa 4) a partir de los
    # radios que toca el bbox.
    otros_departamentos: tuple[str, ...] = field(default=())
    # Solo para un area pedida por bbox: el bbox tal como se pidio (`bbox` es
    # el de descarga, que cubre los radios completos) y los radios elegidos.
    # Con `radios` vacio se cargan todos los radios de los departamentos.
    bbox_pedido: BBox | None = None
    radios: tuple[str, ...] = field(default=())

    def __post_init__(self):
        if not self.slug or not all(c.isalnum() or c in "-_" for c in self.slug):
            raise ValueError(f"slug invalido {self.slug!r}: solo letras, numeros, - y _")
        for codigo in (self.departamento_codigo, *self.otros_departamentos):
            if len(codigo) != 5 or not codigo.isdigit():
                raise ValueError(f"codigo de departamento invalido {codigo!r}: deben ser 5 digitos")
        for codigo in self.radios:
            if len(codigo) != 9 or not codigo.isdigit():
                raise ValueError(f"codigo de radio invalido {codigo!r}: deben ser 9 digitos")

    @property
    def departamentos(self) -> tuple[str, ...]:
        """Codigos de todos los departamentos del area, sin repetir."""
        return tuple(sorted({self.departamento_codigo, *self.otros_departamentos}))

    @property
    def provincias(self) -> tuple[str, ...]:
        """Codigos de las provincias de esos departamentos (2 primeros digitos)."""
        return tuple(sorted({d[:2] for d in self.departamentos}))

    @property
    def cobertura_h3(self) -> str:
        """Modo de 01_generar_celdas.sql: las celdas de los radios elegidos, o
        las del departamento entero si se carga completo."""
        return "radios" if self.radios else config.H3_COBERTURA

    def como_dict(self) -> dict:
        return {
            "slug": self.slug,
            "nombre": self.nombre,
            "bbox": self.bbox.como_dict(),
            "bbox_pedido": self.bbox_pedido.como_dict() if self.bbox_pedido else None,
            "provincia_codigo": self.provincia_codigo,
            "provincia_nombre": self.provincia_nombre,
            "departamento_codigo": self.departamento_codigo,
            "departamento_nombre": self.departamento_nombre,
            "otros_departamentos": list(self.otros_departamentos),
            "marcos_zonas_demo": [list(m) for m in self.marcos_zonas_demo],
            "radios": list(self.radios),
        }

    @classmethod
    def desde_dict(cls, d: dict) -> "Area":
        return cls(
            slug=d["slug"],
            nombre=d["nombre"],
            bbox=BBox(**d["bbox"]),
            bbox_pedido=BBox(**d["bbox_pedido"]) if d.get("bbox_pedido") else None,
            provincia_codigo=d["provincia_codigo"],
            provincia_nombre=d["provincia_nombre"],
            departamento_codigo=d["departamento_codigo"],
            departamento_nombre=d["departamento_nombre"],
            otros_departamentos=tuple(d.get("otros_departamentos", ())),
            marcos_zonas_demo=tuple(tuple(m) for m in d.get("marcos_zonas_demo", ())),
            radios=tuple(d.get("radios", ())),
        )

    def guardar(self, ruta: Path) -> None:
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(self.como_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    @classmethod
    def cargar(cls, ruta: Path) -> "Area":
        return cls.desde_dict(json.loads(Path(ruta).read_text(encoding="utf-8")))

    @property
    def epsg_metrico(self) -> int:
        """Proyeccion UTM para calcular areas en m2 (reemplaza el 32721 fijo)."""
        return epsg_utm(*self.bbox.centro)

    @property
    def crs_metrico(self) -> str:
        return f"EPSG:{self.epsg_metrico}"

    # Los parquet de Overture llevan el release en el nombre: si cambia
    # config.OVERTURE_RELEASE, la descarga baja archivos nuevos en lugar de
    # reutilizar en silencio los de otro release.
    @property
    def buildings_parquet(self) -> Path:
        return config.OVERTURE_DIR / f"overture_buildings_{self.slug}_{config.OVERTURE_RELEASE}.parquet"

    @property
    def places_parquet(self) -> Path:
        return config.OVERTURE_DIR / f"overture_places_{self.slug}_{config.OVERTURE_RELEASE}.parquet"

    @property
    def gba_parquet(self) -> Path:
        return config.GBA_DIR / f"gba_buildings_{self.slug}.parquet"

    def poi_prefiltro_grados(self, tolerancia_m: float) -> float:
        """Radio en grados del prefiltro indexado de 02_join_buildings_places.sql."""
        return tolerancia_m / metros_por_grado_lon(self.bbox.lat_abs_max)


# Unica area definida hoy: el partido completo de General Pueyrredon, con los
# mismos valores que tenia config.py hasta la v1.0.
MAR_DEL_PLATA = Area(
    slug="mardelplata",
    nombre="Mar del Plata (General Pueyrredon)",
    bbox=BBox(
        xmin=-58.04637869376885,
        ymin=-38.244060972932175,
        xmax=-57.51739899926547,
        ymax=-37.70039941258891,
    ),
    provincia_codigo="06",
    provincia_nombre="Buenos Aires",
    departamento_codigo="06357",
    departamento_nombre="General Pueyrredon",
    marcos_zonas_demo=(
        ("Demo 1", "063579203"),
        ("Demo 2", "063574603"),  # centro: mezcla de torres y casas en el mismo radio
    ),
)

# Variable de entorno con la ruta del area.json de la corrida.
VARIABLE_AREA = "AREA_ARCHIVO"

_actual: Area | None = None


def actual() -> Area:
    """Area activa de esta corrida.

    La de establecer(), si se llamo; si no, la del archivo de AREA_ARCHIVO; si
    no, MAR_DEL_PLATA.
    """
    global _actual
    if _actual is None:
        ruta = os.environ.get(VARIABLE_AREA)
        _actual = Area.cargar(ruta) if ruta else MAR_DEL_PLATA
    return _actual


def establecer(nueva: Area) -> None:
    """Cambia el area activa de este proceso."""
    global _actual
    if not isinstance(nueva, Area):
        raise TypeError(f"se esperaba un Area, llego {type(nueva).__name__}")
    _actual = nueva
