# Desarrollo

## Estructura

```
config.py            Parametros del metodo: release de Overture, umbrales, USAR_GBA, H3
area.py              Zona procesada: bbox, departamento, proyeccion UTM, archivos, radios demo
Makefile             Comandos (make sin argumentos los lista)
docker/              Imagen de Postgres 18 + PostGIS 3.6 + h3-pg
database/            Modelos SQLAlchemy, init_db.py y catalogos dim.* (seeds/data/*.json)
etl/
  indec/             Carga de geografia y censo (run_all.py)
  overture/, gba/    Carga de Overture y GBA, y los SQL del pipeline
  h3/                SQL de la grilla H3 y las features por celda
  */exploracion/     Scripts de calibracion (no son parte del pipeline)
  run_pipeline.py    Corre todos los SQL en orden
scripts/             build_all.sh, verify.py, metricas.py, export_web.py, servir_web.py,
                     descargar_datos.sh, preparar_indec_nacional.py, recortar_indec.py
tests/               pytest (los marcados db usan la base)
web/                 Visor estatico (MapLibre y PMTiles en vendor/)
qgis/                Proyecto QGIS
```

## Comandos

| Comando | Qué hace |
|---|---|
| `make build` | Desde cero: levanta la base, baja los datos, carga todo, corre el pipeline y verifica (~15 min) |
| `make pipeline` | Re-corre solo el pipeline sobre la base ya cargada |
| `make verify` | Controles de la base, catálogos y `docs/METRICAS.md` |
| `make metricas` | Regenera `docs/METRICAS.md` |
| `make test` / `make lint` | Tests y ruff (la CI corre los que no usan la base) |
| `make web` / `make web-serve` | Exporta el visor a `web/data/` y lo sirve en `localhost:8000` |
| `make up` / `make down` / `make clean` | Levanta, apaga o borra la base |

## Procesar un bbox (en construcción, etapa 4)

```bash
make up
venv/bin/python process_area.py --bbox="-57.56,-38.01,-57.53,-37.99"
venv/bin/python process_area.py --bbox="-57.56,-38.01,-57.53,-37.99" --solo-area
```

El bbox va con `=` y entre comillas: si no, el signo menos se confunde con una
opción.

1. **Área efectiva** (`seleccion_area.py`). Valida el bbox: dentro de la
   Argentina y hasta `config.MAX_AREA_PEDIDA_KM2`. Elige los radios censales
   que tocan el bbox ensanchado en `config.MARGEN_RADIOS_M` (200 m, más que una
   celda H3). El área efectiva son esos radios completos, hasta
   `config.MAX_AREA_EFECTIVA_KM2`. El bbox de descarga los cubre con
   `config.MARGEN_DESCARGA_M` de margen. Con `--solo-area` termina acá.
2. **Base propia**, `radio_bbox_<slug>`, en el mismo Postgres del `.env`. Si
   ya existe se corta; `--rehacer` la borra y empieza de cero. Nunca toca otra
   base.
3. **Los mismos scripts que `build_all.sh`**, con `AREA_ARCHIVO` y
   `POSTGRES_DB` apuntando a la corrida: INDEC (solo los radios elegidos),
   Overture (con el tope `config.MAX_EDIFICIOS`), GBA, el pipeline y
   `verify.py`.

   Antes del primer paso SQL, `etl/overture/00_recortar_a_radios.sql`
   descarta los edificios y lugares descargados que no tocan los radios
   elegidos más `config.POI_MATCH_TOLERANCE_M` (8 m): el rectángulo de
   descarga es más grande que los radios.
4. **Visor** (`scripts/export_web.py --salida results/<slug>/web`): celdas,
   edificios y lugares que tocan el bbox pedido, y los radios completos que lo
   tocan. Una capa vacía no genera PMTiles. Hace falta tippecanoe; sin él,
   `--sin-web`.

Deja en `results/<slug>/`: `area.json`, `seleccion.json`, `corrida.log`,
`tiempos.json` (duración de cada paso, aunque falle), `resumen.json`, `web/`
y, al final de todo, `manifest.json` con cada archivo, su tamaño y su
SHA-256: si existe, el resultado está completo. Los parquet descargados llevan
el slug en el nombre y se reutilizan si se pide el mismo bbox.

Para verlo: `make web-serve` y abrir
`http://localhost:8000/?datos=/results/<slug>/web/`. Con `?datos=` el visor
lee de esa carpeta y abre en el bbox.

Con un área de bbox, la grilla H3 sale de los radios elegidos (modo `radios`
de `etl/h3/01_generar_celdas.sql`), ensanchados `config.H3_MARGEN_RADIOS_M`
para que entren las celdas del borde. `verify.py` exige que departamentos y
radios coincidan con el área, y que cada radio reparta exactamente su
población del censo.

Si falta el censo nacional en `data/indec/`, se baja del Release
`indec-censo2022-v2` y se verifica cada archivo con el SHA-256 fijado en
`etl/indec/fuente.py`.

Para borrar la base de una corrida:
`docker compose exec db dropdb -U postgres radio_bbox_<slug>`.

## Procesar un bbox en GitHub Actions (etapa 5)

`.github/workflows/process-area.yml` corre lo mismo en la nube. Se lanza desde
**Actions > Process area > Run workflow**, eligiendo la rama, o con:

```bash
gh workflow run process-area.yml --ref feature/procesar-bbox \
  -f bbox="-57.56,-38.01,-57.53,-37.99" -f use_gba=true -f job_id=prueba-1
```

GitHub solo muestra el botón si el workflow ya existe en `main`; después usa
la versión de la rama elegida.

Entradas: `bbox` (obligatorio), `use_gba` (por defecto sí) y `job_id`
(opcional, letras, números, `-` y `_`: nombra el artifact). Se pasan por
variables de entorno y se validan antes de usarlas.

La corrida:

1. Compila tippecanoe (versión fija en el workflow) y la imagen de
   `docker/Dockerfile`. Las dos quedan en la caché de Actions: la primera vez
   tardan unos minutos, después segundos. La imagen no se publica.
2. Levanta Postgres con una contraseña descartable y corre
   `process_area.py`. El censo nacional se baja del Release.
3. Sube `results/` como artifact `resultado-<job_id o número de corrida>`,
   aunque falle, por 7 días. Tiempo máximo: 90 minutos.

`USAR_GBA=false` en el entorno apaga GBA sin tocar `config.py` (es lo que hace
`use_gba=false`); esa corrida usa su propia carpeta y base
(`<slug>_sin_gba`).

## Orden del pipeline (`etl/run_pipeline.py`)

| # | Archivo | Qué hace |
|---|---|---|
| 1 | `gba/01_conflation_faltantes.sql` | Agrega los edificios de GBA que faltan en Overture |
| 2 | `gba/02_cruzar_altura_gba.sql` | Altura y pisos de cada edificio |
| 3 | `overture/01_area_y_filtro_ruido.sql` | Área y regla de 12–500 m² |
| 4 | `overture/02_join_buildings_places.sql` | Excluye por lugares cercanos |
| 5 | `gba/03_refinar_apto_por_pisos.sql` | Excluye edificios de 1 piso con comercio |
| 6 | `overture/05_indexar_punto_representativo.sql` | Punto representativo de cada edificio |
| 7 | `overture/03_redistribucion_dasimetrica.sql` | Reparte la población de cada radio |
| 8 | `overture/04_capas_finales.sql` | Vistas de radios y control de totales |
| 9–13 | `h3/01` a `h3/04`, `h3/11` | Celdas, relación con radios, `h3_index`, rollups y vecinos |
| 14–17 | `h3/05`, `h3/07`, `h3/09`, `features_censo.py` | Pesos del reparto y features por celda |
| 18–24 | `h3/06`, `h3/08`, `overture/06` a `overture/11` | Vistas derivadas, grillas de población y vistas de QGIS |
| 25 | `h3/12_purgar_snapshots_no_vigentes.sql` | Deja solo el snapshot vigente |
| 26 | `h3/10_mart_h3_features.sql` | `mart.h3_features` (se recrea si cambia su definición) |

Los pasos 1, 2 y 5 solo corren con `config.USAR_GBA = True` (el valor por defecto).

## Tareas habituales

**Cambiar un umbral o el release de Overture.** Editar `config.py`, correr
`make pipeline` (o `make build` si cambia una fuente), después `make metricas`
y revisar el diff de `docs/METRICAS.md`. Overture conserva cada release unos
60 días: uno nuevo cambia todas las cifras.

**Reclasificar una variable o un lugar.** Editar `database/seeds/data/*.json` y
correr `python database/init_db.py` (hace UPSERT). Si se cambió algo directo en
la base, exportarlo antes con `python database/seeds/export_dim.py`;
`verificar_dim.py` compara JSON y base.

**Actualizar el visor publicado.** `make web`, subir el zip nuevo al Release y
publicar:

```bash
gh release upload v1.0 data/release/visor_datos_v1.0.zip --clobber
gh workflow run pages.yml --ref main
```

**Datos nacionales del INDEC.** Bajar los shapefiles nacionales de
[INDEC](https://www.indec.gob.ar/indec/web/Institucional-Indec-Codgeo) y correr
`make indec-nacional SRC=<carpeta_nacional>`: escribe el GeoParquet en
`data/indec/`, que el ETL usa en lugar de `data/raw_indec/` (ver
[`DATOS.md`](DATOS.md)). Para rehacer los shapefiles recortados del Release
v1.0: `python scripts/recortar_indec.py <carpeta_nacional> data/raw_indec`.
