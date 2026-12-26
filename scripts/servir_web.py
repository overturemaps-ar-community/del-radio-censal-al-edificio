"""Sirve web/ en http://localhost:8000 con soporte de pedidos por rango (Range).

PMTiles lee cada tesela pidiendo un rango de bytes del archivo; el servidor de
`python -m http.server` ignora el encabezado Range y devuelve el archivo
entero, asi que el visor no funcionaria con el. Este servidor responde 206
Partial Content. Solo para ver el visor en la maquina propia.

Ademas, /results/ sirve la carpeta results/ del repo, para ver un resultado
de process_area.py:
    http://localhost:8000/?datos=/results/<slug>/web/

Uso:
    python scripts/servir_web.py [puerto]
"""

import os
import re
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
WEB = RAIZ / "web"
RESULTADOS = RAIZ / "results"
PREFIJO_RESULTADOS = "/results/"
RANGO = re.compile(r"bytes=(\d*)-(\d*)$")


class ManejadorConRango(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        # /results/... sale de RAIZ/results; el resto, de web/. La ruta
        # resuelta no puede salirse de results/ (con ../ o enlaces).
        if path.startswith(PREFIJO_RESULTADOS):
            en_web = Path(super().translate_path("/" + path[len(PREFIJO_RESULTADOS):]))
            relativa = en_web.relative_to(Path(self.directory))
            destino = (RESULTADOS / relativa).resolve()
            if RESULTADOS.resolve() not in (destino, *destino.parents):
                return str(Path(self.directory) / "__fuera_de_results__")
            return str(destino)
        return super().translate_path(path)

    def send_head(self):
        rango = self.headers.get("Range")
        ruta = Path(self.translate_path(self.path))
        if not rango or not ruta.is_file():
            return super().send_head()
        m = RANGO.match(rango.strip())
        if not m:
            return super().send_head()
        tamanio = ruta.stat().st_size
        inicio, fin = m.group(1), m.group(2)
        if inicio == "":
            inicio, fin = max(tamanio - int(fin), 0), tamanio - 1
        else:
            inicio = int(inicio)
            fin = min(int(fin), tamanio - 1) if fin else tamanio - 1
        if inicio > fin or inicio >= tamanio:
            self.send_error(416, "Rango invalido")
            return None
        archivo = open(ruta, "rb")
        archivo.seek(inicio)
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(ruta)))
        self.send_header("Content-Range", f"bytes {inicio}-{fin}/{tamanio}")
        self.send_header("Content-Length", str(fin - inicio + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        self._restante = fin - inicio + 1
        return archivo

    def copyfile(self, source, outputfile):
        restante = getattr(self, "_restante", None)
        if restante is None:
            return super().copyfile(source, outputfile)
        while restante > 0:
            bloque = source.read(min(65536, restante))
            if not bloque:
                break
            outputfile.write(bloque)
            restante -= len(bloque)
        self._restante = None

    def end_headers(self):
        self.send_header("Accept-Ranges", "bytes")
        super().end_headers()


def main():
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    if not (WEB / "data" / "celdas.pmtiles").exists():
        print("Aviso: falta web/data/celdas.pmtiles. Correr antes: make web")
    os.chdir(WEB)
    servidor = ThreadingHTTPServer(("127.0.0.1", puerto), partial(ManejadorConRango, directory=str(WEB)))
    print(f"Visor en http://localhost:{puerto}  (Ctrl+C para cortar)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
