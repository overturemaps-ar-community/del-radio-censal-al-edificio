# data/

Esta carpeta no se versiona. `bash scripts/descargar_datos.sh` (o `make datos`)
baja los datos de entrada del Release v1.0 del repo:

| Carpeta | Contenido | Fuente |
|---|---|---|
| `raw_indec/` | Shapefiles del Censo 2022 y límites 2010, recortados a General Pueyrredón | INDEC, recortados con `scripts/recortar_indec.py` |
| `overture_raw/` | Edificios y lugares, release `2026-07-22.0`, bbox del partido | Overture Maps Foundation |
| `gba_raw/` | Edificios con altura, bbox del partido | GlobalBuildingAtlas |

Licencias y atribución de cada fuente: [`DATA_LICENSE.md`](../DATA_LICENSE.md).
