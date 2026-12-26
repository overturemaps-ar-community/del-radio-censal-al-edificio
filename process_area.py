"""Procesa un bbox: de las coordenadas a una carpeta de resultados.

    python process_area.py --bbox="-57.56,-38.01,-57.53,-37.99"
    python process_area.py --bbox="-57.56,-38.01,-57.53,-37.99" --solo-area

El bbox va con "=" y entre comillas: si no, el signo menos se confunde con una
opcion.

Pasos:
 1. Area efectiva: los radios censales completos que toca el bbox, con sus
    topes (seleccion_area.py). Con --solo-area termina aca.
 2. Base propia de la corrida, radio_<slug>, en el mismo Postgres del .env.
    Si ya existe, se corta: --rehacer la borra y la crea de nuevo (solo bases
    radio_bbox_*; la de desarrollo nunca se toca).
 3. Los mismos scripts que build_all.sh, con AREA_ARCHIVO y POSTGRES_DB
    apuntando a esta corrida: INDEC (solo los radios elegidos), descarga y
    carga de Overture (con el tope de edificios en el medio) y de GBA, el
    pipeline y verify.py.

    Despues exporta el visor a <output>/<slug>/web/ (scripts/export_web.py,
    recortado al bbox pedido), salvo con --sin-web.

Deja en <output>/<slug>/: area.json, seleccion.json, corrida.log,
tiempos.json (duracion de cada paso, se escribe aunque falle),
resumen.json (totales de la base al terminar), web/ y, al final de todo,
manifest.json: la lista de archivos con su tamano y SHA-256. Si existe
manifest.json, el resultado esta completo.

Para verlo en el visor local: make web-serve y abrir
http://localhost:8000/?datos=/results/<slug>/web/

Los archivos descargados (data/overture_raw, data/gba_raw) llevan el slug en
el nombre y se reutilizan si se vuelve a pedir el mismo bbox.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import config
from area import BBox
from etl.indec import fuente
from seleccion_area import AreaInvalida, seleccionar

RAIZ = Path(__file__).resolve().parent
PREFIJO_BASE = "radio_"


class FalloPaso(RuntimeError):
    pass


def argumentos(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bbox", required=True,
                   help='"xmin,ymin,xmax,ymax" en grados (EPSG:4326), ej. "-59.16,-37.35,-59.08,-37.29"')
    p.add_argument("--output", default="results", help="carpeta de resultados (por defecto results/)")
    p.add_argument("--solo-area", action="store_true",
                   help="solo calcula el area efectiva y escribe area.json, sin correr el pipeline")
    p.add_argument("--rehacer", action="store_true",
                   help="si la base de esta corrida ya existe, borrarla y empezar de cero")
    p.add_argument("--sin-web", action="store_true",
                   help="no exportar el visor (no hace falta tippecanoe)")
    return p.parse_args(argv)


def nombre_base(slug: str) -> str:
    return f"{PREFIJO_BASE}{slug}".lower()


def _engine_mantenimiento():
    """Engine contra la base 'postgres' del mismo servidor, para crear y borrar bases."""
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from database.connection.database import get_database_url
    url = make_url(get_database_url()).set(database="postgres")
    return create_engine(url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)


def preparar_base(nombre: str, rehacer: bool) -> None:
    from sqlalchemy import text

    if not nombre.startswith(f"{PREFIJO_BASE}bbox_"):
        raise ValueError(f"nombre de base inesperado {nombre!r}: solo se manejan bases {PREFIJO_BASE}bbox_*")
    engine = _engine_mantenimiento()
    try:
        with engine.connect() as conn:
            existe = conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": nombre}).scalar()
            if existe and not rehacer:
                raise FalloPaso(
                    f"La base {nombre} ya existe (de una corrida anterior de este bbox). "
                    f"Para borrarla y empezar de cero: --rehacer."
                )
            if existe:
                print(f"  borrando la base {nombre} (--rehacer)...")
                conn.execute(text(f'DROP DATABASE "{nombre}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{nombre}"'))
            print(f"  base {nombre} creada.")
    finally:
        engine.dispose()


def contar_edificios(parquet: Path) -> int:
    import duckdb
    con = duckdb.connect()
    try:
        return con.execute("SELECT count(*) FROM read_parquet(?)", [str(parquet)]).fetchone()[0]
    finally:
        con.close()


class Corrida:
    """Ejecuta los pasos, los registra en corrida.log y mide cada uno en tiempos.json."""

    def __init__(self, carpeta: Path, entorno: dict):
        self.carpeta = carpeta
        self.entorno = entorno
        self.tiempos = []
        self.log = open(carpeta / "corrida.log", "a", encoding="utf-8")

    def escribir(self, texto: str) -> None:
        print(texto, flush=True)
        self.log.write(texto + "\n")
        self.log.flush()

    def _registrar(self, paso: str, inicio: float, estado: str) -> None:
        self.tiempos.append({"paso": paso, "segundos": round(time.time() - inicio, 1), "estado": estado})
        (self.carpeta / "tiempos.json").write_text(
            json.dumps(self.tiempos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def funcion(self, paso: str, fn, *args) -> None:
        self.escribir(f"\n=== {paso}")
        inicio = time.time()
        try:
            fn(*args)
        except Exception as e:
            self._registrar(paso, inicio, "fallo")
            raise FalloPaso(f"{paso}: {e}") from e
        self._registrar(paso, inicio, "ok")

    def script(self, paso: str, ruta: str, *args: str) -> None:
        self.escribir(f"\n=== {paso} ({ruta})")
        inicio = time.time()
        proceso = subprocess.Popen(
            [sys.executable, str(RAIZ / ruta), *args], cwd=RAIZ, env=self.entorno,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        for linea in proceso.stdout:
            self.escribir(linea.rstrip("\n"))
        codigo = proceso.wait()
        if codigo != 0:
            self._registrar(paso, inicio, "fallo")
            raise FalloPaso(f"{paso}: {ruta} termino con codigo {codigo}")
        self._registrar(paso, inicio, "ok")

    def cerrar(self) -> None:
        self.log.close()


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def escribir_manifest(carpeta: Path, datos: dict) -> Path:
    """manifest.json con todos los archivos del resultado. Se escribe ultimo:
    si existe, la corrida termino y los archivos estan completos."""
    archivos = []
    for ruta in sorted(carpeta.rglob("*")):
        if ruta.is_file() and ruta.name != "manifest.json":
            archivos.append({
                "ruta": ruta.relative_to(carpeta).as_posix(),
                "bytes": ruta.stat().st_size,
                "sha256": sha256(ruta),
            })
    destino = carpeta / "manifest.json"
    parcial = carpeta / "manifest.json.part"
    parcial.write_text(json.dumps({**datos, "archivos": archivos}, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    parcial.replace(destino)
    return destino


def categorias_sin_clasificar() -> list[dict]:
    """Categorias de los lugares del area que no estan en dim.poi_category, con
    su basic_category de Overture (ayuda a clasificarlas) y la cantidad."""
    from sqlalchemy import text

    from database.connection.database import get_engine
    engine = get_engine()
    try:
        with engine.connect() as conn:
            filas = conn.execute(text("""
                SELECT p.category_primary AS categoria,
                       mode() WITHIN GROUP (ORDER BY p.basic_category) AS basic_category,
                       count(*) AS lugares
                FROM overture.places p
                LEFT JOIN dim.poi_category c ON c.category_primary = p.category_primary
                WHERE p.category_primary IS NOT NULL AND c.category_primary IS NULL
                GROUP BY 1
                ORDER BY 3 DESC, 1
            """)).mappings().all()
    finally:
        engine.dispose()
    return [dict(f) for f in filas]


def resumen_base() -> dict:
    """Totales de la base de la corrida (POSTGRES_DB ya apunta a ella)."""
    from sqlalchemy import text

    from database.connection.database import get_engine
    engine = get_engine()
    try:
        with engine.connect() as conn:
            fila = conn.execute(text("SELECT * FROM overture.v_control_totales")).mappings().one()
            extra = conn.execute(text("""
                SELECT (SELECT count(*) FROM overture.buildings) AS edificios,
                       (SELECT count(*) FROM overture.buildings WHERE apto_dasimetrico) AS edificios_aptos,
                       (SELECT count(*) FROM overture.places) AS lugares,
                       (SELECT count(*) FROM h3.cell) AS celdas,
                       (SELECT count(*) FROM mart.h3_features) AS celdas_con_datos
            """)).mappings().one()
    finally:
        engine.dispose()
    def limpio(v):
        # Sumas de float8 (94173.00000000004) y Decimal de Postgres -> 2 decimales.
        if isinstance(v, Decimal):
            v = float(v)
        return round(v, 2) if isinstance(v, float) else v
    return {k: limpio(v) for k, v in {**fila, **extra}.items()}


def main(argv=None) -> int:
    args = argumentos(argv)
    try:
        bbox = BBox.desde_texto(args.bbox)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if not fuente.censo_nacional_disponible():
        print(f"Bajando el censo nacional de {config.INDEC_RELEASE_URL} ...")
        try:
            fuente.descargar_release()
        except Exception as e:
            print(f"ERROR: no se pudo bajar el censo nacional: {e}\n"
                  f"Revisar la conexion, o generarlo con make indec-nacional SRC=...", file=sys.stderr)
            return 2

    inicio = time.time()
    try:
        sel = seleccionar(bbox)
    except AreaInvalida as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    print(sel.resumen())
    # Sin GBA el resultado es otro: carpeta y base propias, para no pisar la
    # corrida con GBA del mismo bbox. Las descargas de Overture se comparten.
    corrida_id = sel.area.slug if config.USAR_GBA else f"{sel.area.slug}_sin_gba"
    if not config.USAR_GBA:
        print("  GBA:             desactivado (USAR_GBA=false)")
    carpeta = (Path(args.output) / corrida_id).resolve()
    archivo_area = carpeta / "area.json"
    sel.area.guardar(archivo_area)
    (carpeta / "seleccion.json").write_text(
        json.dumps(sel.como_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nEscrito {archivo_area}")
    if args.solo_area:
        return 0
    if not args.sin_web and shutil.which("tippecanoe") is None:
        print("ERROR: falta tippecanoe para exportar el visor (macOS: brew install tippecanoe). "
              "Para correr sin visor: --sin-web.", file=sys.stderr)
        return 2
    # Un manifest viejo diria que el resultado esta completo mientras se rehace.
    (carpeta / "manifest.json").unlink(missing_ok=True)

    base = nombre_base(corrida_id)
    entorno = {**os.environ, "AREA_ARCHIVO": str(archivo_area), "POSTGRES_DB": base,
               "PYTHONUNBUFFERED": "1"}
    # El resumen final y preparar_base() leen la conexion de este proceso.
    os.environ["AREA_ARCHIVO"] = str(archivo_area)

    corrida = Corrida(carpeta, entorno)
    corrida.escribir(f"\n##### Corrida {corrida_id} -- {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    corrida.escribir(f"##### Base: {base}   bbox: {bbox.como_texto()}")
    try:
        corrida.funcion("base", preparar_base, base, args.rehacer)
        os.environ["POSTGRES_DB"] = base
        corrida.script("init_db", "database/init_db.py")
        corrida.script("indec", "etl/indec/run_all.py")
        corrida.script("overture_descarga", "etl/overture/download_overture.py")

        def tope_edificios():
            n = contar_edificios(sel.area.buildings_parquet)
            corrida.escribir(f"  {n:,} edificios de Overture (tope {config.MAX_EDIFICIOS:,})")
            if n > config.MAX_EDIFICIOS:
                raise AreaInvalida(
                    f"el area tiene {n:,} edificios de Overture y el maximo es {config.MAX_EDIFICIOS:,}. "
                    f"Achicar el bbox.")
        corrida.funcion("tope_edificios", tope_edificios)

        corrida.script("overture_carga", "etl/overture/load_overture.py")
        if config.USAR_GBA:
            corrida.script("gba_descarga", "etl/gba/download_gba.py")
            corrida.script("gba_carga", "etl/gba/load_gba.py")
        corrida.script("pipeline", "etl/run_pipeline.py")
        corrida.script("verify", "scripts/verify.py")

        def resumen():
            datos = {
                "slug": sel.area.slug,
                "corrida": corrida_id,
                "base": base,
                "bbox_pedido": bbox.como_dict(),
                "overture_release": config.OVERTURE_RELEASE,
                "usar_gba": config.USAR_GBA,
                "terminado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "segundos_total": round(time.time() - inicio, 1),
                **resumen_base(),
            }
            (carpeta / "resumen.json").write_text(
                json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (carpeta / "categorias_sin_clasificar.json").write_text(
                json.dumps(categorias_sin_clasificar(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        corrida.funcion("resumen", resumen)
        if not args.sin_web:
            corrida.script("web", "scripts/export_web.py", "--salida", str(carpeta / "web"), "--sin-zip")
    except FalloPaso as e:
        corrida.escribir(f"\nERROR en {e}")
        corrida.escribir(f"Detalle en {carpeta / 'corrida.log'}")
        corrida.cerrar()
        return 1

    total = sum(t["segundos"] for t in corrida.tiempos)
    corrida.escribir(f"\nListo en {total / 60:.1f} min. Resultados en {carpeta}")
    corrida.escribir(f"Base: {base} (QGIS / pgAdmin, mismo puerto del .env)")
    if not args.sin_web:
        corrida.escribir(f"Visor: make web-serve y abrir http://localhost:8000/?datos=/results/{corrida_id}/web/")
    corrida.cerrar()
    escribir_manifest(carpeta, {
        "version": 1,
        "slug": sel.area.slug,
        "corrida": corrida_id,
        "bbox_pedido": bbox.como_dict(),
        "overture_release": config.OVERTURE_RELEASE,
        "usar_gba": config.USAR_GBA,
        "web": not args.sin_web,
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
