# Del radio censal al edificio

Población de Mar del Plata (partido de General Pueyrredón) estimada **por edificio**
y agregada en una **grilla H3**. En vez de pintar cada radio censal de un color
uniforme, la población del Censo 2022 se redistribuye según dónde hay edificios de
verdad, usando footprints de **Overture Maps**, alturas de **GlobalBuildingAtlas** y
los radios censales del **INDEC**.

**[Ver el mapa interactivo →](https://joaquindilorenzo.github.io/del-radio-censal-al-edificio/)**

| Lo que publica el censo: un color por radio | El mismo dato repartido por edificios, en celdas H3 |
|---|---|
| ![Densidad por radio censal](docs/img/visor_radios.jpg) | ![Densidad por celda H3, reparto por edificios](docs/img/visor_celdas.jpg) |

![Edificios en 3D coloreados por habitantes estimados](docs/img/visor_3d.jpg)

Proyecto presentado en el **Overture Maps Argentina Community Meetup 2026**, el
primer encuentro de la comunidad, realizado el 11 de septiembre de 2026 en Tandil.
Novedades de la comunidad en
[LinkedIn](https://www.linkedin.com/company/overturemaps-argentina-community/).

## Resultados

| | |
|---|---:|
| Población censada redistribuida | 660.569 hab (100 %) |
| Edificios (Overture + faltantes de GBA) | 474.521 |
| Edificios residenciales con población asignada | 427.603 |
| Celdas H3 res 10 con población | 25.083 |
| Variables censales estimadas por celda | 98 |

Todas las cifras del build, generadas desde la base con `make metricas`, están en
`docs/METRICAS.md`. Los límites del método y de cada fuente, en `docs/LIMITACIONES.md`.

## Cómo reproducirlo

Requisitos: Docker, Python 3.12+, `make`, `curl` y `unzip`.

```bash
cp .env.example .env              # elegir POSTGRES_PASSWORD
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

make build                        # base, datos, ETL, pipeline y verificación
```

`make build` levanta Postgres 18 + PostGIS 3.6 + H3 en Docker (puerto `5435`), baja
los datos de entrada del Release v1.0 si faltan (`scripts/descargar_datos.sh`),
carga INDEC, Overture y GBA, corre el pipeline y termina con `scripts/verify.py`.
Tarda unos 15–20 minutos. La primera vez compila la extensión H3 dentro de la
imagen de Docker, así que el arranque demora unos minutos más.

Otros comandos: `make verify` (también controla que `docs/METRICAS.md` coincida con la
base), `make metricas`, `make pipeline` (re-corre el pipeline sobre la base
ya cargada), `make down`, `make clean` (borra la base). `make` solo los lista.

Para desarrollar: `pip install -r requirements-dev.txt`, después `make test` y
`make lint`. Los tests marcados `db` comparan los modelos y los catálogos contra la
base levantada; la integración continua (`.github/workflows/ci.yml`) corre el resto.

Para un build sin alturas (solo Overture), poner `config.USAR_GBA = False` antes de
`make build`.

### Ver las capas en QGIS

Abrir `qgis/proyecto.qgz` con la base levantada. Conecta a `localhost:5435`, base
`overture_mdp`, usuario `postgres`; QGIS pide la contraseña de `.env` al abrir.

### Visor web

`web/` es un visor estático (MapLibre + PMTiles, sin servidor de base de datos) con
las capas finales: densidad por radio censal, las dos grillas H3, las 98 variables
del censo por celda, los edificios en 3D y los lugares de Overture.

```bash
brew install tippecanoe     # una vez; en Linux, compilarlo desde github.com/felt/tippecanoe
make web                    # base -> web/data/ (PMTiles + JSON) y data/release/visor_datos_v1.0.zip
make web-serve              # http://localhost:8000
```

`make web-serve` usa `scripts/servir_web.py` y no `python -m http.server`, porque
PMTiles necesita pedidos por rango de bytes. La versión publicada se arma con
`.github/workflows/pages.yml`, que baja `visor_datos_v1.0.zip` del Release v1.0.

## Estructura

```
config.py            Parametros: geografia, release de Overture, umbrales, USAR_GBA, H3
Makefile             Atajos: build, verify, pipeline, datos, up/down/clean
docker/              Dockerfile (PostGIS + extensiones H3 compiladas)
docker-compose.yml   Postgres 18 + PostGIS 3.6 + H3
data/                No se versiona: datos de entrada (ver data/README.md)
database/            Modelos SQLAlchemy (geo, demo, overture, meta, h3, feat, dim) y setup de la base
  seeds/               Catalogos dim.* (JSON en seeds/data/, cargados por init_db.py)
docs/                IMPLEMENTACION.md, DATOS_DEMOGRAFICOS.md, ARQUITECTURA_H3.md, ROADMAP_H3.md,
                       LIMITACIONES.md, METRICAS.md (generado con make metricas)
etl/
  run_pipeline.py      Pipeline unico: filtro, Places, redistribucion, H3, censo, POIs, altura
  indec/               Geografia + censo + indicadores demograficos (run_all.py)
  overture/            Descarga/carga de Overture + los SQL numerados del pipeline
  gba/                 Descarga/carga de GBA + los SQL de altura (USAR_GBA)
  h3/                  Grilla H3: celdas, relacion con radios, asignacion, features
  */exploracion/       Scripts de calibracion y validacion (no son pasos del pipeline)
scripts/             build_all.sh, verify.py, metricas.py, export_web.py, servir_web.py,
                     descargar_datos.sh, recortar_indec.py
qgis/                Proyecto QGIS
web/                 Visor web estatico (index.html, app.js; vendor/ con MapLibre y PMTiles)
tests/               pytest: catalogos, SQL generado, modelos (y contra la base, marca db)
.github/workflows/   Integracion continua: ruff + tests sin base
```

## Índice espacial: H3

La capa espacial del proyecto es una grilla **H3** real (`h3.cell`, resolución base
10), calculada con la extensión `h3-pg` de Postgres. Cada edificio y cada POI de
Overture tiene un `h3_index` propio (columna calculada, sin join espacial); la
relación celda↔radio censal/departamento vive precalculada en `h3.cell_geo_entity`.
El diseño completo del modelo de datos y el porqué de cada decisión están en
`docs/ARQUITECTURA_H3.md`; el estado de cada componente (implementado, pendiente,
fuera de alcance), en `docs/ROADMAP_H3.md`.

Sobre esta grilla se calculan cuatro familias de features por celda:
población (`feat.h3_population`), censo completo (`feat.h3_census`), edificios
(`feat.h3_buildings`) y POIs (`feat.h3_pois`), unificadas en la vista materializada
`mart.h3_features`. Para QGIS, tres vistas de compatibilidad
(`overture.v_grilla_hexagonal_poblacion*`) exponen los mismos nombres de capa que
usaba la simbología existente del proyecto, leyendo por debajo de `feat.h3_population`.

## El pipeline (`etl/run_pipeline.py`)

Un unico entry point, con los pasos de GBA activados o no segun `config.USAR_GBA`:

1. *(si USAR_GBA)* Conflation: agrega a Overture los edificios que GBA ve y Overture
   no tiene mapeados.
2. *(si USAR_GBA)* Cruza altura real de GBA → `pisos_estimados`.
3. Area de footprint + filtro de ruido rural.
4. Excluir edificios no residenciales (institucional, turismo, industria) via Places.
5. *(si USAR_GBA)* Refina el filtro con altura (comercio de 1 piso → excluido).
6. Indice del punto representativo de cada edificio (ancla geometrica: radio censal
   y celda H3 parten de la misma columna).
7. Redistribuir poblacion proporcional al peso elegido (`config.PESO_REDISTRIBUCION`).
8. Capas finales para QGIS (coropleta antes/despues, control de totales).
9. Genera/actualiza `h3.cell` -- nunca dropea, solo agrega celdas nuevas.
10. Relacion celda↔radio/departamento con fraccion de area (`h3.cell_geo_entity`).
11. Asigna `h3_index` a edificios y POIs.
12. Topologia de vecindad entre celdas (`h3.cell_neighbor`, k=0/1/2).
13. `h3.cell_radio_share`: peso dasimetrico agregado por celda x radio (insumo para
    derivar cualquier variable censal por celda).
14. `feat.h3_pois`: POIs agregados por celda x categoria.
15. `feat.h3_buildings`: estadisticas del stock edilicio por celda.
16. `feat.h3_census`: censo completo (98 variables aditivas) agregado por celda,
    generado dinamicamente desde `dim.census_variable`.
17. Vistas derivadas (rollups de poblacion a res 9/8, porcentajes de censo, pivot
    ancho de POIs por grupo de negocio).
18. Grilla H3 de poblacion, metodologia por edificios (`feat.h3_population`,
    metodo='edificios').
19. Marcos de zonas demo (radios marcados para la demo en vivo).
20. Capas de altura para auditoria (`v_altura_todos_los_edificios`,
    `v_altura_filtrado_places`).
21. Grilla H3 de poblacion, metodologia baseline solo-censo (metodo='areal_censal').
22. Vistas de compatibilidad para QGIS (`overture.v_grilla_hexagonal_poblacion*`).
23. Purga de filas de snapshots no vigentes (`etl/h3/12_purgar_snapshots_no_vigentes.sql`).
24. `mart.h3_features`: vista materializada que une las cuatro familias de features
    por celda (se recrea sola si cambia su definicion).

Cada paso corre **una sola vez** por build, haya o no altura de GBA disponible.

Detalle de como se calibro cada filtro y los numeros medidos: `docs/IMPLEMENTACION.md`.

## Datos demográficos (schema `demo`)

Además de la población que redistribuye el pipeline (`demo.censo2022_radio`), el
ETL de INDEC carga los cinco datasets de indicadores del Censo 2022 por radio
censal: hogares, personas, uso de transporte, estratificación socioeconómica y
entorno urbano. Todas las variables aditivas de estos seis datasets (98 en total)
están además agregadas por celda H3 en `feat.h3_census` —ver
`docs/DATOS_DEMOGRAFICOS.md`.

Están integrados a `etl/indec/run_all.py`, que corre dentro de
`scripts/build_all.sh`: no hay ningún script de demografía que haya que recordar
correr aparte. Inventario completo de qué dato está en qué tabla y cómo
consultarlo: **`docs/DATOS_DEMOGRAFICOS.md`**. Detalle de implementación
(loaders, decisiones de diseño): `docs/IMPLEMENTACION.md`, sección 9.

## Catálogos `dim.*`

`dim.census_variable` (174 variables censales) y `dim.poi_category` (713
categorías de POI) se cargan desde `database/seeds/data/*.json` en
`init_db.py`, con UPSERT.

```bash
python database/seeds/verificar_dim.py   # solo lectura: JSON vs base, lista diferencias
python database/seeds/export_dim.py      # base -> JSON (despues de reclasificar en la base)
```

Si se reclasifica algo directamente en la base, exportarlo con `export_dim.py`
antes de re-correr `init_db.py`, o la próxima corrida lo pisa.

## Datos de entrada

`scripts/descargar_datos.sh` baja un zip del Release v1.0 con los datos de entrada
y verifica su SHA-256. Detalle en `data/README.md`.

- **INDEC**: los shapefiles nacionales, recortados a General Pueyrredón con
  `scripts/recortar_indec.py`. El recorte copia los registros byte a byte, así que
  los loaders leen lo mismo que del archivo nacional.
- **Overture** (release `2026-07-22.0`): Overture mantiene cada release en su bucket
  público unos 60 días, así que este release ya no se puede volver a bajar de la
  fuente; por eso se guarda en el Release del repo. Pasar a un release vigente
  (`config.OVERTURE_RELEASE`, ver el
  [calendario de releases](https://docs.overturemaps.org/release-calendar/))
  cambia los edificios y POIs y, por lo tanto, todos los números del proyecto.
- **GBA**: recorte al bbox del partido de la conversión a Parquet publicada en
  Source Cooperative.

## Licencias

Código: MIT (`LICENSE`). Datos: cada fuente conserva su licencia y las capas
derivadas quedan bajo **ODbL 1.0** y **CC BY-NC 4.0 (uso no comercial)**, por usar
alturas de GBA. Detalle y atribución en `DATA_LICENSE.md`.

© OpenStreetMap contributors, Overture Maps Foundation · GlobalBuildingAtlas
(Zhu et al., 2025) · Fuente: INDEC, Censo 2022.

## Cómo citarlo

Ver `CITATION.cff`.
