#!/usr/bin/env bash
#
# Descarga los datos de entrada del proyecto desde el Release v1.0 del repo y
# los deja en data/:
#
#   data/raw_indec/     shapefiles del INDEC recortados a General Pueyrredon
#                       (ver scripts/recortar_indec.py)
#   data/overture_raw/  edificios y lugares de Overture, release 2026-07-22.0
#   data/gba_raw/       edificios con altura de GlobalBuildingAtlas
#
# Los parquet de Overture se guardan en el Release porque Overture mantiene
# cada release en su bucket publico solo unos 60 dias: el 2026-07-22.0 ya no
# se puede volver a descargar de la fuente. Licencias de cada fuente en
# DATA_LICENSE.md.
#
# Si los archivos ya estan, no descarga nada. Verifica el SHA-256 del zip.
#
# Uso:
#   bash scripts/descargar_datos.sh
#   DATOS_URL=https://otro/lugar/datos_entrada_v1.0.zip bash scripts/descargar_datos.sh

set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

ZIP="datos_entrada_v1.0.zip"
SHA256="9d27e3e99b38a73e3d8137ccc9446f91f50f2addd9e60c155c1e69b26b08c234"
DATOS_URL="${DATOS_URL:-https://github.com/JoaquinDiLorenzo/del-radio-censal-al-edificio/releases/download/v1.0/$ZIP}"

ESPERADOS=(
  data/raw_indec/Provincias_2010/Provincias_2010.shp
  data/raw_indec/Departamentos_2010/Departamentos_2010.shp
  data/raw_indec/Censo2022/Censo2022.shp
  data/raw_indec/IndicadoresHogares_2022/IndicadoresHogares_2022.shp
  data/raw_indec/IndicadoresPersonas_2022/IndicadoresPersonas_2022.shp
  data/raw_indec/UsoTransporte_2022/UsoTransporte_2022.shp
  data/raw_indec/EstratificacionRadios_2022/EstratificacionRadios_2022.shp
  data/raw_indec/EntornoUrbano_2022/EntornoUrbano_2022.shp
  data/overture_raw/overture_buildings_mardelplata.parquet
  data/overture_raw/overture_places_mardelplata.parquet
  data/gba_raw/gba_buildings_mardelplata.parquet
)

FALTAN=0
for f in "${ESPERADOS[@]}"; do
  [ -f "$f" ] || FALTAN=$((FALTAN + 1))
done
if [ "$FALTAN" -eq 0 ]; then
  echo "  los datos de entrada ya estan en data/, no se descarga nada."
  exit 0
fi

echo "  faltan $FALTAN archivos de entrada; descargando $ZIP..."
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fL --retry 3 -o "$TMP/$ZIP" "$DATOS_URL"

if command -v sha256sum >/dev/null 2>&1; then
  OBTENIDO="$(sha256sum "$TMP/$ZIP" | cut -d' ' -f1)"
else
  OBTENIDO="$(shasum -a 256 "$TMP/$ZIP" | cut -d' ' -f1)"
fi
if [ "$OBTENIDO" != "$SHA256" ]; then
  echo "ERROR: el SHA-256 del zip no coincide."
  echo "  esperado: $SHA256"
  echo "  obtenido: $OBTENIDO"
  exit 1
fi

unzip -q -o "$TMP/$ZIP" -d "$RAIZ"
echo "  datos de entrada listos en data/."
