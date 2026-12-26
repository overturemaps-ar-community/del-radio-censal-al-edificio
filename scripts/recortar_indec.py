"""Recorta los shapefiles nacionales de INDEC al partido configurado.

INDEC publica los shapefiles del Censo 2022 a nivel nacional (cientos de MB).
Este proyecto solo usa General Pueyrredon, asi que el Release del repo trae
una version recortada. Este script es como se genero ese recorte, a partir de
las descargas oficiales:
https://www.indec.gob.ar/indec/web/Institucional-Indec-Codgeo

El recorte copia los registros BYTE A BYTE (DBF y SHP): no reescribe valores ni
geometrias, asi que los loaders de etl/indec/ leen exactamente lo mismo que
leerian del shapefile nacional, filtrado por las mismas reglas que ellos usan:

- Provincias_2010        CODIGO == area.actual().provincia_codigo
- Departamentos_2010     CODIGO == area.actual().departamento_codigo
- Censo2022              CODDPTO (o DPTO) con ceros a la izquierda == DEPARTAMENTO_CODIGO
- Indicadores 2022       REDCODE (o REDCODE_1) con ceros a 9 digitos empieza
                         con DEPARTAMENTO_CODIGO

Solo usa la biblioteca estandar de Python.

Uso:
    python scripts/recortar_indec.py /ruta/a/shapefiles/nacionales data/raw_indec
"""

import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import area  # noqa: E402

DATASETS = {
    "Provincias_2010": ("CODIGO",),
    "Departamentos_2010": ("CODIGO",),
    "Censo2022": ("CODDPTO", "DPTO"),
    "IndicadoresHogares_2022": ("REDCODE", "REDCODE_1"),
    "IndicadoresPersonas_2022": ("REDCODE", "REDCODE_1"),
    "UsoTransporte_2022": ("REDCODE", "REDCODE_1"),
    "EstratificacionRadios_2022": ("REDCODE", "REDCODE_1"),
    "EntornoUrbano_2022": ("REDCODE", "REDCODE_1"),
}


def normalizar_codigo(valor: str, largo: int) -> str:
    v = valor.strip()
    if not v:
        return ""
    try:
        v = str(int(float(v)))
    except ValueError:
        pass
    return v.zfill(largo)


def conservar(dataset: str, campo: str, valor: str) -> bool:
    if dataset == "Provincias_2010":
        return valor.strip() == area.actual().provincia_codigo
    if dataset == "Departamentos_2010":
        return valor.strip() == area.actual().departamento_codigo
    if dataset == "Censo2022":
        return normalizar_codigo(valor, 5) == area.actual().departamento_codigo
    return normalizar_codigo(valor, 9).startswith(area.actual().departamento_codigo)


def leer_dbf(path: Path):
    data = path.read_bytes()
    n_registros, largo_header, largo_registro = struct.unpack("<IHH", data[4:12])
    campos, pos, inicio = [], 32, 1
    while data[pos] != 0x0D:
        nombre = data[pos:pos + 11].split(b"\x00")[0].decode("ascii")
        largo = data[pos + 16]
        campos.append((nombre, inicio, largo))
        inicio += largo
        pos += 32
    return data, n_registros, largo_header, largo_registro, campos


def recortar(dataset: str, origen: Path, destino: Path) -> tuple[int, int]:
    src, dst = origen / dataset, destino / dataset
    dst.mkdir(parents=True, exist_ok=True)

    data, n, hl, rl, campos = leer_dbf(src / f"{dataset}.dbf")
    nombres = {c[0]: c for c in campos}
    campo = next((c for c in DATASETS[dataset] if c in nombres), None)
    if campo is None:
        raise SystemExit(f"{dataset}: no tiene ninguno de {DATASETS[dataset]}")
    _, ini, largo = nombres[campo]

    indices = []
    for i in range(n):
        reg = data[hl + i * rl: hl + (i + 1) * rl]
        if reg[:1] == b"*":
            continue
        valor = reg[ini:ini + largo].decode("latin-1")
        if conservar(dataset, campo, valor):
            indices.append(i)
    if not indices:
        raise SystemExit(f"{dataset}: el filtro no dejo ninguna fila")

    # DBF: mismo header (con el nuevo conteo) + registros elegidos tal cual.
    header = bytearray(data[:hl])
    header[4:8] = struct.pack("<I", len(indices))
    cuerpo = b"".join(data[hl + i * rl: hl + (i + 1) * rl] for i in indices)
    (dst / f"{dataset}.dbf").write_bytes(bytes(header) + cuerpo + b"\x1a")

    # SHP/SHX: registros elegidos tal cual, renumerados; bbox del header recalculado.
    shp = (src / f"{dataset}.shp").read_bytes()
    registros, pos = [], 100
    while pos < len(shp):
        _, largo_palabras = struct.unpack(">ii", shp[pos:pos + 8])
        contenido = shp[pos + 8: pos + 8 + largo_palabras * 2]
        registros.append(contenido)
        pos += 8 + largo_palabras * 2
    if len(registros) != n:
        raise SystemExit(f"{dataset}: {len(registros)} geometrias vs {n} filas en el DBF")

    xs_min, ys_min, xs_max, ys_max = [], [], [], []
    shp_out, shx_out, offset = bytearray(), bytearray(), 50
    for numero, i in enumerate(indices, start=1):
        contenido = registros[i]
        tipo = struct.unpack("<i", contenido[:4])[0]
        if tipo != 0:
            xmin, ymin, xmax, ymax = struct.unpack("<4d", contenido[4:36])
            xs_min.append(xmin)
            ys_min.append(ymin)
            xs_max.append(xmax)
            ys_max.append(ymax)
        palabras = len(contenido) // 2
        shp_out += struct.pack(">ii", numero, palabras) + contenido
        shx_out += struct.pack(">ii", offset, palabras)
        offset += 4 + palabras

    def header_shp(largo_bytes: int) -> bytes:
        h = bytearray(shp[:100])
        h[24:28] = struct.pack(">i", largo_bytes // 2)
        h[36:68] = struct.pack("<4d", min(xs_min), min(ys_min), max(xs_max), max(ys_max))
        return bytes(h)

    (dst / f"{dataset}.shp").write_bytes(header_shp(100 + len(shp_out)) + shp_out)
    (dst / f"{dataset}.shx").write_bytes(header_shp(100 + len(shx_out)) + shx_out)

    for ext in ("cpg", "prj"):
        if (src / f"{dataset}.{ext}").exists():
            shutil.copyfile(src / f"{dataset}.{ext}", dst / f"{dataset}.{ext}")
    return n, len(indices)


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    origen, destino = Path(sys.argv[1]), Path(sys.argv[2])
    if origen.resolve() == destino.resolve():
        sys.exit("El destino tiene que ser distinto del origen.")
    for dataset in DATASETS:
        total, quedan = recortar(dataset, origen, destino)
        print(f"  {dataset:28s} {total:>7,} filas -> {quedan:>5,}")


if __name__ == "__main__":
    main()
