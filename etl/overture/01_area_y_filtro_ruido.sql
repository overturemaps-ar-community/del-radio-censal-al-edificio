-- 01 - Area de footprint (en m2, proyectando a UTM 21S) y filtro de ruido no
-- residencial. Overture Buildings no permite distinguir residencial de
-- no-residencial por atributos (class/subtype), asi que el area del
-- footprint es el proxy usado: area muy chica => fragmento/ruido; area muy
-- grande => probable galpon/silo.
--
-- Excepcion "galpon alto": un edificio con area_m2 > area_max NO se descarta
-- si tiene :galpon_pisos_min pisos estimados o mas (GBA,
-- etl/gba/02_cruzar_altura_gba.sql, corre antes que este archivo). Un
-- footprint grande de pocas plantas es compatible con un galpon/silo real;
-- uno de varios pisos es casi siempre un edificio (torre, complejo de
-- vivienda, edificio institucional grande), no una nave industrial. Ver
-- docs/IMPLEMENTACION.md, seccion 5.1 "Auditoria del filtrado (falsos
-- negativos)".
--
-- pisos_estimados vale 1 (default) si config.USAR_GBA=False, o el valor real
-- ya cruzado por etl/gba/02_cruzar_altura_gba.sql si USAR_GBA=True -- ese
-- paso corre ANTES que este (ver etl/run_pipeline.py), asi que este archivo
-- se ejecuta una unica vez por build, siempre con el pisos_estimados que
-- corresponda (real o default). No hay una segunda pasada: a diferencia del
-- viejo run_gba_pipeline.py, este filtro no se recalcula.
--
-- Umbrales en config.py (AREA_MIN_M2 / AREA_MAX_M2 / GALPON_PISOS_MIN),
-- inyectados como :area_min / :area_max / :galpon_pisos_min por
-- etl/run_pipeline.py. Ver etl/overture/exploracion/explore_areas.py para
-- calibrar AREA_MIN_M2/AREA_MAX_M2.

ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS area_m2 double precision;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS es_residencial_presunto boolean;

-- Marca auditable: edificios que el filtro de area viejo hubiera descartado
-- (area > area_max) pero que se conservan por la excepcion de altura. Sirve
-- para validar en QGIS/Postgres que la excepcion se aplico donde correspondia
-- (columna visible en overture.v_altura_todos_los_edificios).
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS galpon_recuperado_por_altura boolean DEFAULT false;

-- pisos_estimados: 1 por default (sin datos de altura). etl/gba/02_cruzar_altura_gba.sql
-- (opcional, corre ANTES que este archivo si config.USAR_GBA=True) lo deja con altura
-- real. poblacion_estimada la llena 03_redistribucion_dasimetrica.sql; se declara aca
-- para que la columna exista siempre, se haya corrido GBA o no.
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS pisos_estimados integer DEFAULT 1;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS poblacion_estimada double precision;

-- area_x_pisos: derivada de area_m2 (recien calculada aca) * pisos_estimados (ya
-- disponible, real o default 1). Se computa siempre, GBA o no -- sin GBA equivale a
-- area_m2 (pisos_estimados=1), sin efecto en el filtro ni en la redistribucion (que
-- usa area_m2 y pisos_estimados por separado, no esta columna). Existe como atributo
-- de conveniencia/auditoria para QGIS. IMPORTANTE: este calculo tiene que ir DESPUES
-- del UPDATE de area_m2 de mas abajo (por eso la columna se declara aca pero se llena
-- al final del archivo, no en este bloque de ALTER TABLE).
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS area_x_pisos double precision;

UPDATE overture.buildings
SET area_m2 = ST_Area(ST_Transform(geom, 32721));

UPDATE overture.buildings
SET area_x_pisos = area_m2 * COALESCE(pisos_estimados, 1)
WHERE area_m2 IS NOT NULL;

UPDATE overture.buildings
SET galpon_recuperado_por_altura = (
        area_m2 > :area_max
        AND COALESCE(pisos_estimados, 1) >= :galpon_pisos_min
    ),
    es_residencial_presunto = (
        area_m2 >= :area_min
        AND (
            area_m2 <= :area_max
            OR COALESCE(pisos_estimados, 1) >= :galpon_pisos_min
        )
    );

CREATE INDEX IF NOT EXISTS ix_overture_buildings_residencial
    ON overture.buildings (es_residencial_presunto);

ANALYZE overture.buildings;
