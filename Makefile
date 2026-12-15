# Atajos del proyecto. Correr con el entorno virtual activado
# (source venv/bin/activate). `make` sin argumentos lista los comandos.

PY ?= python

.PHONY: help up down datos pipeline build verify test lint clean

help:
	@echo "make up        levanta Postgres + PostGIS + H3 (docker compose)"
	@echo "make down      apaga la base (conserva los datos)"
	@echo "make datos     baja los datos de entrada del Release si faltan"
	@echo "make build     build completo desde cero: base, datos, ETL, pipeline, verificacion"
	@echo "make pipeline  re-corre solo el pipeline sobre la base ya cargada"
	@echo "make verify    chequea la base (scripts/verify.py)"
	@echo "make test      tests (los que usan la base se saltean si no esta levantada)"
	@echo "make lint      lint con ruff"
	@echo "make clean     apaga la base y BORRA su volumen"

up:
	docker compose up -d --build --wait

down:
	docker compose down

datos:
	bash scripts/descargar_datos.sh

build:
	bash scripts/build_all.sh

pipeline:
	$(PY) etl/run_pipeline.py

verify:
	$(PY) scripts/verify.py
	$(PY) database/seeds/verificar_dim.py

test:
	$(PY) -m pytest

lint:
	ruff check .

clean:
	docker compose down -v
