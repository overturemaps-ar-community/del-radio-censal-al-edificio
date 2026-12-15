# Imagen de Postgres del proyecto "Del radio censal al edificio", con la extension H3 (h3-pg)
# sumada sobre la imagen oficial de PostGIS.
#
# Por que un Dockerfile propio en vez de "image: postgis/postgis:18-3.6" directo
# (docs/ARQUITECTURA_H3.md, decision D1):
#
#   El pipeline de este repo es SQL-first: son archivos .sql numerados corridos
#   por un driver Python delgado (etl/run_pipeline.py). H3 tiene que poder
#   llamarse desde ese SQL (asignacion edificio/POI -> celda, padres, vecindad)
#   sin round-trips a Python. Eso solo lo da h3-pg -- las extensiones "h3" y
#   "h3_postgis" instaladas dentro del propio Postgres.
#
#   Alternativa descartada: calcular los indices H3 con el paquete "h3" de
#   Python al cargar los datos. Mas simple de buildear, pero rompe la propiedad
#   central del pipeline (todo en SQL) y deja fuera funciones que solo tienen
#   sentido corridas en la base (h3_grid_disk para vecindad, rollups via
#   h3_cell_to_parent, etc).
#
#   Alternativa descartada: extension H3 de DuckDB. DuckDB en este repo solo se
#   usa para la carga inicial desde los Parquet de Overture (etl/overture/
#   download_overture.py); el 90% de la logica H3 (asignacion, jerarquia,
#   vecindad) vive despues, en SQL de Postgres.
#
# Mitigacion del riesgo de depender de una extension de terceros compilada a
# mano (ver D1 y D3 de docs/ARQUITECTURA_H3.md): h3.cell persiste geom,
# centroid, area_m2 y las columnas de padre (parent_r9/r8/r7) calculadas una
# sola vez. Si el dia de manana esta imagen no se puede rebuildear, todo el
# analisis downstream (rollups, agregaciones, capas de QGIS) sigue funcionando
# igual: la dependencia dura de la extension queda acotada a los pasos del ETL
# que calculan h3_index por primera vez.
#
# Imagen oficial postgis/postgis:18-3.6, fijada por digest para que el build
# sea reproducible aunque el tag se actualice. Para actualizar: cambiar el
# digest (docker pull postgis/postgis:18-3.6 y copiar el que informa).
FROM postgis/postgis:18-3.6@sha256:f248a10d133f63d01aefab324f3462d7e1002e9cc1b65c6585626f6cb7a3d85c

# Tag de postgis/h3-pg a compilar. Pineado a un release estable (no a la rama
# main) para que el build sea reproducible entre maquinas y en el tiempo.
# v4.5.0 es el primer release de h3-pg bajo el paraguas de PostGIS (h3-pg paso
# de zachasme/h3-pg a postgis/h3-pg), con H3 core 4.5.0 bundleado y CI que
# corre contra PostgreSQL 14-18. Para actualizar: cambiar solo este ARG.
ARG H3_PG_VERSION=v4.5.0

USER root

# Todo en una sola capa RUN: instala las deps de build, compila h3-pg, instala
# las extensiones, y purga las deps de build -- para no dejar ~600 MB de
# toolchain de compilacion en la imagen final que despues sirve produccion.
#
# h3-pg no necesita que instalemos la libreria H3 (C core) aparte: su propio
# CMakeLists la trae via FetchContent durante el build (queda bundleada
# estaticamente). Por eso alcanza con build-essential + cmake + git +
# postgresql-server-dev-18 -- no hay un paquete "libh3-dev" en esta receta.
RUN set -ex \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        cmake \
        git \
        ca-certificates \
        postgresql-server-dev-18 \
    && git clone --branch "${H3_PG_VERSION}" --depth 1 \
        https://github.com/postgis/h3-pg.git /tmp/h3-pg \
    && cd /tmp/h3-pg \
    && cmake -B build -DCMAKE_BUILD_TYPE=Release \
    && cmake --build build -j"$(nproc)" \
    && cmake --install build --component h3-pg \
    && cd / \
    && rm -rf /tmp/h3-pg \
    && apt-get purge -y --auto-remove \
        build-essential \
        cmake \
        git \
        postgresql-server-dev-18 \
    && rm -rf /var/lib/apt/lists/*

# Se vuelve al USER que trae la imagen base de postgis/postgis (no se fuerza
# ninguno explicitamente: el entrypoint oficial de postgres ya maneja el
# cambio a UID no-root donde corresponde).
