"""Procesa un bbox: de las coordenadas a una carpeta de resultados.

    python process_area.py --bbox="-59.16,-37.35,-59.08,-37.29" --output=results/ --solo-area

Bloque 1 de la etapa 4 (hoy): con --solo-area calcula el area efectiva (los
radios censales completos que toca el bbox), controla los topes y escribe
<output>/<slug>/area.json y seleccion.json, sin tocar la base. El pipeline
completo (base, carga, calculo, controles y exportacion) llega en el bloque 2.

El area.json es el que leen los scripts del pipeline con la variable de
entorno AREA_ARCHIVO (ver area.py).
"""

import argparse
import json
import sys
from pathlib import Path

import config
from area import BBox
from etl.indec import fuente
from seleccion_area import AreaInvalida, seleccionar


def argumentos(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bbox", required=True,
                   help='"xmin,ymin,xmax,ymax" en grados (EPSG:4326), ej. "-59.16,-37.35,-59.08,-37.29"')
    p.add_argument("--output", default="results", help="carpeta de resultados (por defecto results/)")
    p.add_argument("--solo-area", action="store_true",
                   help="solo calcula el area efectiva y escribe area.json, sin correr el pipeline")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = argumentos(argv)
    try:
        bbox = BBox.desde_texto(args.bbox)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if not fuente.censo_nacional_disponible():
        print(f"Bajando el censo nacional de {config.INDEC_RELEASE_URL} ...")
        fuente.descargar_release()

    try:
        sel = seleccionar(bbox)
    except AreaInvalida as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    print(sel.resumen())
    carpeta = Path(args.output) / sel.area.slug
    sel.area.guardar(carpeta / "area.json")
    (carpeta / "seleccion.json").write_text(
        json.dumps(sel.como_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nEscrito {carpeta / 'area.json'}")

    if not args.solo_area:
        print("\nEl pipeline completo todavia no esta conectado (bloque 2 de la etapa 4): "
              "por ahora usar --solo-area.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
