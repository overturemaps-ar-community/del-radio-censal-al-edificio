#!/usr/bin/env bash
#
# Build completo: de repo recien clonado a base lista para la charla.
#
# GBA (altura de edificios) esta integrado al pipeline unico (etl/run_pipeline.py):
# si config.USAR_GBA=True (default), este script tambien descarga y carga GBA
# antes de correr el pipeline. Para build solo con Overture, poner
# config.USAR_GBA = False en config.py antes de correr esto.
#
# Uso:
#   bash scripts/build_all.sh

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

echo "=================================================================="
echo "Build completo de Del radio censal al edificio"
echo "=================================================================="

if [ ! -f .env ]; then
  echo "ERROR: falta .env. Correr: cp .env.example .env y completarlo."
  exit 1
fi

USAR_GBA=$(python -c "import config; print(config.USAR_GBA)")

echo
echo "[1/6] Levantando Postgres + PostGIS..."
docker compose up -d
echo "  esperando a que la base este lista..."
until docker compose exec -T db pg_isready -U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-overture_mdp}" -q 2>/dev/null; do sleep 2; done
echo "  base lista."
# Nota: en la PRIMERA inicializacion de un volumen vacio, el entrypoint
# oficial de Postgres hace initdb, levanta un servidor TEMPORAL para correr
# los scripts de setup, lo apaga, y recien ahi arranca el definitivo.
# pg_isready puede dar OK contra ese servidor temporal un instante antes de
# que se caiga, así que el primer script que conecta (init_db.py) puede
# toparse con "server closed the connection unexpectedly". Por eso
# get_engine() en database/connection/database.py reintenta la conexion con
# backoff antes de fallar -- no hace falta nada mas de este lado.

echo
echo "[2/6] Creando schemas y tablas..."
python database/init_db.py

echo
echo "[3/6] Datos de entrada (INDEC, Overture, GBA)..."
# Si falta algo en data/, lo baja del Release v1.0 del repo (ver el script).
bash scripts/descargar_datos.sh

echo
echo "[4/6] ETL INDEC (geografia + censo 2022 + indicadores demograficos)..."
python etl/indec/run_all.py

echo
echo "[5/6] Descargando y cargando Overture (y GBA si config.USAR_GBA=True)..."
python etl/overture/download_overture.py
python etl/overture/load_overture.py
if [ "$USAR_GBA" = "True" ]; then
  echo "  config.USAR_GBA=True -> descargando y cargando GlobalBuildingAtlas..."
  python etl/gba/download_gba.py
  python etl/gba/load_gba.py
else
  echo "  config.USAR_GBA=False -> se omite GBA (pisos_estimados quedara en 1 para todos)."
fi

echo
echo "[6/6] Corriendo pipeline dasimetrico..."
python etl/run_pipeline.py

echo
echo "=================================================================="
echo "Verificacion final:"
echo "=================================================================="
python scripts/verify.py

echo
echo "Build completo."
