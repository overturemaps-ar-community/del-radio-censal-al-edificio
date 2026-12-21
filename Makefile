# Atajos del proyecto. `make` sin argumentos lista los comandos.
# Usa el Python del entorno virtual (venv/) si existe, aunque no este activado;
# si no, python3. Se puede forzar otro: make test PY=/ruta/a/python

PY ?= $(if $(wildcard venv/bin/python),venv/bin/python,python3)

.PHONY: help up down datos indec-nacional pipeline build verify metricas web web-serve test lint clean

help:
	@echo "make up        levanta Postgres + PostGIS + H3 (docker compose)"
	@echo "make down      apaga la base (conserva los datos)"
	@echo "make datos     baja los datos de entrada del Release si faltan"
	@echo "make indec-nacional SRC=<carpeta>  shapefiles nacionales del INDEC -> data/indec/*.parquet"
	@echo "make build     build completo desde cero: base, datos, ETL, pipeline, verificacion"
	@echo "make pipeline  re-corre solo el pipeline sobre la base ya cargada"
	@echo "make verify    chequea la base (scripts/verify.py)"
	@echo "make metricas  regenera docs/METRICAS.md desde la base"
	@echo "make web       exporta las capas del visor a web/data/ (necesita tippecanoe)"
	@echo "make web-serve sirve el visor en http://localhost:8000"
	@echo "make test      tests (los que usan la base se saltean si no esta levantada)"
	@echo "make lint      lint con ruff"
	@echo "make clean     apaga la base y BORRA su volumen"

up:
	docker compose up -d --build --wait

down:
	docker compose down

datos:
	bash scripts/descargar_datos.sh

indec-nacional:
	@test -n "$(SRC)" || (echo "Falta SRC: make indec-nacional SRC=/ruta/a/los/shapefiles/nacionales"; exit 1)
	$(PY) scripts/preparar_indec_nacional.py "$(SRC)"

build:
	PY=$(PY) bash scripts/build_all.sh

pipeline:
	$(PY) etl/run_pipeline.py

verify:
	$(PY) scripts/verify.py
	$(PY) database/seeds/verificar_dim.py
	$(PY) scripts/metricas.py --check

metricas:
	$(PY) scripts/metricas.py

web:
	$(PY) scripts/export_web.py

web-serve:
	$(PY) scripts/servir_web.py

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .

clean:
	docker compose down -v
