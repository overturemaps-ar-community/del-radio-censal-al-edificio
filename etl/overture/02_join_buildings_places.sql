-- 02 - Join Buildings x Places: excluir edificios institucionales, turisticos
-- e industriales usando la clasificacion de Places (100% de cobertura en
-- category_primary, a diferencia de Buildings).
--
-- Join en dos etapas para no perder el indice GIST:
--   1) Pre-filtro en geometry/grados (ST_DWithin(b.geom, p.geom, :poi_prefiltro_grados)) --
--      usa el indice GIST existente sobre geom, acota rapido a un puñado de candidatos
--      cercanos. El radio en grados es deliberadamente MAS GENEROSO que la tolerancia real
--      en metros (ver calculo en etl/run_pipeline.py), asi que nunca descarta de mas --
--      solo reduce el universo antes del chequeo exacto.
--   2) Filtro exacto en geography (ST_DWithin(b.geom::geography, p.geom::geography,
--      :poi_tolerancia_m)) -- metros reales, isotropico (no depende de la latitud). Barato
--      porque ya corre sobre el puñado de candidatos que dejo pasar el paso 1, no sobre
--      toda la tabla.
--
-- IMPORTANTE: castear a ::geography SIN el pre-filtro de geometry tira el uso del
-- indice GIST -- Postgres no puede usar un indice construido sobre geometry para
-- una condicion sobre geometry::geography, y termina comparando cada uno de los
-- ~474.000 edificios contra cada POI candidato sin indice. Eso hace que este paso
-- pase de correr en segundos a no terminar nunca. Los dos pasos combinados evitan
-- ese problema y mantienen la precision en metros.
--
-- Los POI de Overture no siempre caen exactamente dentro del footprint del edificio; el
-- buffer compensa el desfasaje de geocodificacion. :poi_tolerancia_m
-- (config.POI_MATCH_TOLERANCE_M, calibrado en 8 m con la distribucion real de distancias
-- medida en la base -- ver docs/IMPLEMENTACION.md) y :poi_prefiltro_grados los inyecta
-- etl/run_pipeline.py.
--
-- LAS CATEGORIAS SE LEEN DESDE dim.poi_category, NO ESTAN HARDCODEADAS EN ESTE
-- ARCHIVO: las dos listas de categorias (uso_dasimetrico = 'institucional_duro' /
-- 'comercio_completo') viven en dim.poi_category, poblada por
-- database/seeds/poi_category_seed.py. Reclasificar una categoria es un UPDATE a
-- una fila de esa tabla + volver a correr init_db.py, no editar este SQL (D6 de
-- ARQUITECTURA_H3.md).
--
-- Dos grupos de categorias, con tratamiento distinto (ver auditoria completa
-- en docs/IMPLEMENTACION.md, seccion "Auditoria del filtrado (falsos
-- negativos)"):
--
-- 1) "Institucional duro" (poi_institucional_duro, dim.poi_category.uso_dasimetrico
--    = 'institucional_duro'): gobierno, seguridad, salud, educacion,
--    hospedaje de dias/campamento (beach_resort/campground), religioso, e
--    industria/logistica/transporte. Son usos de edificio completo sin
--    importar la altura -- un hospital de 8 pisos sigue siendo un hospital,
--    no vivienda. Excluyen siempre.
--
--    'hotel'/'hostel'/'resort' NO estan en este grupo: en zonas como Mar
--    del Plata alojan poblacion de temporada que efectivamente vive ahi
--    durante el verano, asi que cuentan como edificios (sujetos al resto de
--    los filtros -- area, y comercio generico por pisos si tienen algun
--    otro POI). 'beach_resort'/'campground' si se mantienen excluidos
--    incondicionalmente: alojamiento de dias, no de temporada, y de un uso
--    demasiado distinto al edificio residencial que el pipeline modela.
--
-- 2) "Comercio de planta baja" (poi_comercio_completo,
--    dim.poi_category.uso_dasimetrico = 'comercio_completo'): shopping,
--    supermarket, car_dealer, holiday_rental_home, beach, beach_bar. A
--    diferencia del grupo 1, estas categorias suelen marcar solo el
--    local/uso de planta baja de un edificio que puede tener vivienda
--    arriba (torres con local comercial abajo, comunes en el centro y en la
--    costa). Por eso solo excluyen el edificio si tiene
--    POI_COMERCIO_PISOS_MIN pisos o menos; edificios mas altos con este
--    tipo de POI se conservan como aptos.
--
--    'beach'/'beach_bar' estan aca (no en el grupo 1): marcan la
--    playa/costa en si, no necesariamente el edificio completo -- tratarlas
--    como grupo 2 permite seguir excluyendo el caso tipico (parador/quiosco
--    de playa bajo) sin descartar torres residenciales reales de la costa
--    por estar cerca de un POI de playa. `beach_resort` (categoria de
--    alojamiento, no de playa en si) esta en el grupo 1 -- exclusion
--    incondicional, igual que `campground`. Ver medicion de impacto en
--    docs/IMPLEMENTACION.md, seccion 5.1.1.

ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS tiene_poi_institucional boolean DEFAULT false;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS tiene_poi_comercio_completo boolean DEFAULT false;

-- Grupo 1: excluye siempre, independientemente de la altura del edificio.
-- DROP + CREATE (no solo CREATE) por seguridad ante reconexiones dentro de
-- la misma sesion (las TEMP TABLE de Postgres viven por sesion, no por
-- transaccion, y el pool de SQLAlchemy puede reutilizar la misma conexion
-- fisica entre statements). Este archivo corre una unica vez por build en
-- el pipeline (etl/run_pipeline.py), pero se mantiene el DROP+CREATE para
-- que siga siendo seguro re-ejecutarlo manualmente.
DROP TABLE IF EXISTS poi_institucional_duro;

CREATE TEMP TABLE poi_institucional_duro AS
SELECT id, geom
FROM overture.places
WHERE category_primary IN (
    SELECT category_primary FROM dim.poi_category
    WHERE uso_dasimetrico = 'institucional_duro'
);

CREATE INDEX ix_poi_institucional_duro_geom ON poi_institucional_duro USING GIST (geom);

-- Grupo 2: excluye solo si el edificio es bajo (ver UPDATE de apto_dasimetrico).
DROP TABLE IF EXISTS poi_comercio_completo;

CREATE TEMP TABLE poi_comercio_completo AS
SELECT id, geom
FROM overture.places
WHERE category_primary IN (
    SELECT category_primary FROM dim.poi_category
    WHERE uso_dasimetrico = 'comercio_completo'
);

CREATE INDEX ix_poi_comercio_completo_geom ON poi_comercio_completo USING GIST (geom);

-- Asignacion incondicional (recalcula siempre las columnas enteras, no solo
-- las filas que matchean) para que sea idempotente sin importar el estado previo.
UPDATE overture.buildings b
SET tiene_poi_institucional = EXISTS (
    SELECT 1 FROM poi_institucional_duro p
    WHERE ST_DWithin(b.geom, p.geom, :poi_prefiltro_grados)
      AND ST_DWithin(b.geom::geography, p.geom::geography, :poi_tolerancia_m)
);

UPDATE overture.buildings b
SET tiene_poi_comercio_completo = EXISTS (
    SELECT 1 FROM poi_comercio_completo p
    WHERE ST_DWithin(b.geom, p.geom, :poi_prefiltro_grados)
      AND ST_DWithin(b.geom::geography, p.geom::geography, :poi_tolerancia_m)
);

-- Comercio generico (cualquier POI fuera de las dos listas duras de arriba):
-- no descarta el edificio por si solo. Cuando hay datos de altura (GBA), se
-- usa para refinar segun pisos en etl/gba/03_refinar_apto_por_pisos.sql.
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS tiene_poi_generico boolean DEFAULT false;

UPDATE overture.buildings b
SET tiene_poi_generico = EXISTS (
    SELECT 1 FROM overture.places p
    WHERE ST_DWithin(b.geom, p.geom, :poi_prefiltro_grados)
      AND ST_DWithin(b.geom::geography, p.geom::geography, :poi_tolerancia_m)
      AND NOT EXISTS (SELECT 1 FROM poi_institucional_duro pi WHERE pi.id = p.id)
      AND NOT EXISTS (SELECT 1 FROM poi_comercio_completo pc WHERE pc.id = p.id)
);

-- Marcador base que usa el paso 03: residencial presunto (area, con la
-- excepcion de galpon alto -- ver 01_area_y_filtro_ruido.sql), sin POI
-- institucional duro, y sin POI de comercio-de-planta-baja en un edificio
-- bajo (POI_COMERCIO_PISOS_MIN pisos o menos). pisos_estimados vale 1
-- (default) si config.USAR_GBA=False, o el valor real si USAR_GBA=True (ya
-- cruzado antes por etl/gba/02_cruzar_altura_gba.sql). Si USAR_GBA=True,
-- etl/gba/03_refinar_apto_por_pisos.sql corre justo despues de este archivo
-- y agrega una restriccion adicional (comercio generico de 1 piso ->
-- excluido) sobre el apto_dasimetrico calculado aca.
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS apto_dasimetrico boolean;

UPDATE overture.buildings
SET apto_dasimetrico = (
    es_residencial_presunto
    AND NOT tiene_poi_institucional
    AND NOT (tiene_poi_comercio_completo AND COALESCE(pisos_estimados, 1) <= :poi_comercio_pisos_min)
);

CREATE INDEX IF NOT EXISTS ix_overture_buildings_apto
    ON overture.buildings (apto_dasimetrico);

ANALYZE overture.buildings;
