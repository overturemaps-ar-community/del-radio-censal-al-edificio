"""Corridas de medicion de la etapa 6: tiempo, memoria y tamano segun la zona.

Tres zonas (densa, intermedia, rural) por tres tamanos (25, 50 y 100 km2):
nueve bbox cuadrados alrededor de un centro fijo. Se corren en GitHub
Actions (process-area.yml) y despues se juntan en una tabla.

    python scripts/medicion.py plan      # area efectiva de cada bbox (local, sin Actions)
    python scripts/medicion.py lanzar    # dispara las 9 corridas (gh workflow run)
    python scripts/medicion.py lanzar --zonas densa   # solo las de esa zona
    python scripts/medicion.py juntar    # baja los artifacts y escribe docs/MEDICION.md

`lanzar` y `juntar` usan la CLI de GitHub (gh) con la sesion de quien lo
corre. `juntar` se puede repetir: baja solo los artifacts nuevos, y si una
medicion se volvio a lanzar, reemplaza la anterior por la mas reciente.
"""

import argparse
import csv
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from area import BBox  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent
RAMA = "feature/procesar-bbox"
WORKFLOW = "process-area.yml"
DESTINO = RAIZ / "data" / "medicion"
INFORME = RAIZ / "docs" / "MEDICION.md"

# (clave, nombre, lon, lat). Elegidas con el censo: CABA prueba la cantidad
# de edificios; Azul, el area efectiva (un bbox de 100 km2 toca 1.235 km2 de
# radios rurales).
ZONAS = (
    ("densa", "Centro de CABA", -58.40, -34.61),
    ("intermedia", "Bahia Blanca", -62.27, -38.72),
    ("rural", "Campo de Azul", -59.75, -36.95),
)
TAMANOS_KM2 = (25, 50, 100)

PASOS = ("overture_descarga", "gba_descarga", "pipeline", "web")


def cuadrado(lon: float, lat: float, km2: float) -> BBox:
    """Bbox cuadrado de `km2` centrado en (lon, lat), redondeado a 5 decimales."""
    medio = math.sqrt(km2) / 2
    dlat = medio / 111.32
    dlon = medio / (111.32 * math.cos(math.radians(lat)))
    return BBox(round(lon - dlon, 5), round(lat - dlat, 5), round(lon + dlon, 5), round(lat + dlat, 5))


def corridas():
    """(job_id, clave de zona, nombre, km2, bbox) de las nueve corridas."""
    for clave, nombre, lon, lat in ZONAS:
        for km2 in TAMANOS_KM2:
            yield f"medicion-{clave}-{km2}", clave, nombre, km2, cuadrado(lon, lat, km2)


def plan() -> None:
    from seleccion_area import AreaInvalida, seleccionar
    for job_id, _, nombre, km2, bbox in corridas():
        try:
            s = seleccionar(bbox)
            print(f"{job_id:<24} {nombre:<16} {bbox.como_texto():<40} "
                  f"{len(s.area.radios):>5} radios {s.poblacion:>10,} hab  efectiva {s.area_efectiva_km2:>7,.0f} km2")
        except AreaInvalida as e:
            print(f"{job_id:<24} {nombre:<16} NO PASA: {e}")


def lanzar(zonas=None, espera_s: float = 3.0, intentos: int = 3) -> None:
    for job_id, clave, _, _, bbox in corridas():
        if zonas and clave not in zonas:
            continue
        comando = ["gh", "workflow", "run", WORKFLOW, "--ref", RAMA,
                   "-f", f"bbox={bbox.como_texto()}", "-f", "use_gba=true", "-f", f"job_id={job_id}"]
        # Un corte de red con la API de GitHub no deberia frenar el resto.
        for intento in range(1, intentos + 1):
            if subprocess.run(comando).returncode == 0:
                print(f"  lanzada {job_id}")
                break
            if intento < intentos:
                print(f"  {job_id}: fallo el pedido, reintento en {10 * intento} s...")
                time.sleep(10 * intento)
        else:
            sys.exit(f"No se pudo lanzar {job_id} despues de {intentos} intentos: "
                     f"revisar la conexion y volver a correr (repite las ya lanzadas).")
        time.sleep(espera_s)  # sin rafagas contra la API
    print(f"\nSeguirlas con: gh run list --workflow={WORKFLOW} --limit 9")


def ultimo_artifact(job_id: str) -> tuple[int, int] | None:
    """(id del artifact, id de la corrida) del artifact mas nuevo de esa medicion."""
    r = subprocess.run(
        ["gh", "api", f"repos/{{owner}}/{{repo}}/actions/artifacts?name=resultado-{job_id}&per_page=20",
         "--jq", "[.artifacts[] | select(.expired | not)] | sort_by(.created_at) | last "
                 "| if . == null then empty else \"\\(.id) \\(.workflow_run.id)\" end"],
        capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return None
    artifact, corrida = r.stdout.split()
    return int(artifact), int(corrida)


def bajar(job_id: str) -> Path | None:
    """Baja el artifact mas nuevo de la medicion; si ya estaba ese mismo, no hace nada.

    Volver a lanzar una medicion (por ejemplo despues de corregir algo) deja
    un artifact nuevo con el mismo nombre: se reemplaza el anterior.
    """
    carpeta = DESTINO / job_id
    ultimo = ultimo_artifact(job_id)
    if ultimo is None:
        print(f"  {job_id}: sin artifact todavia")
        return carpeta if (carpeta / "recursos.json").exists() else None
    artifact, corrida = ultimo
    marca = carpeta / ".artifact"
    if marca.exists() and marca.read_text().strip() == str(artifact):
        return carpeta
    if carpeta.exists():
        shutil.rmtree(carpeta)
    carpeta.mkdir(parents=True)
    r = subprocess.run(["gh", "run", "download", str(corrida), "-n", f"resultado-{job_id}", "-D", str(carpeta)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(f"  {job_id}: no se pudo bajar ({r.stderr.strip()[:80]})")
        return None
    marca.write_text(f"{artifact}\n")
    print(f"  {job_id}: bajado el artifact {artifact} (corrida {corrida})")
    return carpeta


def _json(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else None


def fila_de(carpeta: Path, job_id: str, zona: str, km2: int) -> dict:
    """Una fila de la tabla a partir de lo que dejo la corrida en el artifact."""
    corridas_dir = [d for d in carpeta.iterdir() if d.is_dir() and d.name.startswith("bbox_")]
    sub = corridas_dir[0] if corridas_dir else carpeta
    seleccion = _json(sub / "seleccion.json") or {}
    resumen = _json(sub / "resumen.json") or {}
    tiempos = _json(sub / "tiempos.json") or []
    recursos = _json(carpeta / "recursos.json") or {}
    manifest = _json(sub / "manifest.json")

    por_paso = {t["paso"]: t["segundos"] for t in tiempos}
    fallido = next((t["paso"] for t in tiempos if t["estado"] != "ok"), None)
    estado = "ok" if manifest else (f"fallo en {fallido}" if fallido else "incompleta")
    web_mb = (sum(a["bytes"] for a in manifest["archivos"] if a["ruta"].startswith("web/")) / 1e6
              if manifest else None)

    def mb(clave):
        v = recursos.get(clave)
        return round(v / 1e6) if v is not None else None

    return {
        "corrida": job_id,
        "zona": zona,
        "km2_pedidos": km2,
        "km2_efectivos": seleccion.get("area_efectiva_km2"),
        "radios": seleccion.get("radios"),
        "habitantes": seleccion.get("poblacion"),
        "edificios": resumen.get("edificios"),
        "lugares": resumen.get("lugares"),
        "celdas": resumen.get("celdas"),
        "estado": estado,
        "minutos_total": round(sum(por_paso.values()) / 60, 1) if por_paso else None,
        **{f"s_{p}": por_paso.get(p) for p in PASOS},
        "web_mb": round(web_mb, 1) if web_mb is not None else None,
        "bases_mb": mb("tamano_bases_bytes"),
        "postgres_mem_mb": mb("memoria_max_postgres_bytes"),
        "python_mem_mb": mb("memoria_max_python_bytes"),
        "disco_mb": mb("disco_usado_por_la_corrida_bytes"),
    }


def _celda(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if isinstance(v, int):
        return f"{v:,}".replace(",", ".")
    return str(v)


def escribir_informe(filas: list[dict], categorias: dict) -> None:
    columnas = [
        ("Corrida", "corrida"), ("km² pedidos", "km2_pedidos"), ("km² efectivos", "km2_efectivos"),
        ("Radios", "radios"), ("Habitantes", "habitantes"), ("Edificios", "edificios"),
        ("Estado", "estado"), ("Total (min)", "minutos_total"), ("Overture (s)", "s_overture_descarga"),
        ("GBA (s)", "s_gba_descarga"), ("Pipeline (s)", "s_pipeline"), ("Visor (s)", "s_web"),
        ("Visor (MB)", "web_mb"), ("Bases (MB)", "bases_mb"), ("Mem. Postgres (MB)", "postgres_mem_mb"),
        ("Mem. Python (MB)", "python_mem_mb"), ("Disco (MB)", "disco_mb"),
    ]
    lineas = [
        "# Medición del procesamiento por bbox (etapa 6)",
        "",
        "Generado por `python scripts/medicion.py juntar` a partir de las corridas de",
        "`process-area.yml` en GitHub Actions (runner de 4 CPU y 16 GB).",
        "",
        "| " + " | ".join(t for t, _ in columnas) + " |",
        "|" + "|".join("---" if c in ("corrida", "estado") else "---:" for _, c in columnas) + "|",
    ]
    for f in filas:
        lineas.append("| " + " | ".join(_celda(f[c]) for _, c in columnas) + " |")
    lineas += ["", f"Categorías de lugares sin clasificar en las {len(filas)} corridas: "
               f"{len(categorias)} (detalle en `data/medicion/categorias_sin_clasificar.csv`).", ""]
    INFORME.write_text("\n".join(lineas), encoding="utf-8")


def juntar() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)
    filas, categorias = [], {}
    for job_id, clave, nombre, km2, _ in corridas():
        carpeta = bajar(job_id)
        if carpeta is None:
            continue
        filas.append(fila_de(carpeta, job_id, nombre, km2))
        for archivo in carpeta.glob("bbox_*/categorias_sin_clasificar.json"):
            for c in _json(archivo) or []:
                actual = categorias.setdefault(c["categoria"], {"basic_category": c["basic_category"],
                                                                "lugares": 0, "corridas": 0})
                actual["lugares"] += c["lugares"]
                actual["corridas"] += 1
    if not filas:
        sys.exit("Ninguna corrida tiene artifact todavia.")

    with open(DESTINO / "medicion.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0]))
        w.writeheader()
        w.writerows(filas)
    with open(DESTINO / "categorias_sin_clasificar.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["categoria", "basic_category", "lugares", "corridas"])
        for nombre, c in sorted(categorias.items(), key=lambda kv: (-kv[1]["lugares"], kv[0])):
            w.writerow([nombre, c["basic_category"], c["lugares"], c["corridas"]])
    escribir_informe(filas, categorias)
    print(f"{len(filas)} de 9 corridas. Escritos {INFORME.relative_to(RAIZ)} y data/medicion/*.csv")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("accion", choices=("plan", "lanzar", "juntar"))
    p.add_argument("--zonas", nargs="+", choices=[z[0] for z in ZONAS],
                   help="con lanzar: solo esas zonas (ej. --zonas densa)")
    args = p.parse_args(argv)
    if args.accion == "lanzar":
        lanzar(args.zonas)
    else:
        {"plan": plan, "juntar": juntar}[args.accion]()


if __name__ == "__main__":
    main()
