-- 02 (gba) - Cruza altura de GBA contra todos los edificios de
-- overture.buildings (originales + conflacionados) y deriva pisos_estimados.
--
-- Solo toca altura_gba_m / pisos_estimados (no area_m2 ni area_x_pisos): este
-- paso corre ANTES que etl/overture/01_area_y_filtro_ruido.sql (que es quien
-- calcula area_m2 y, con eso ya disponible, tambien area_x_pisos) -- ver el
-- orden completo en etl/run_pipeline.py. pisos_estimados si tiene que estar
-- listo antes de 01, porque ese paso lo usa para la excepcion de "galpon
-- alto".
--
-- Clamp de altura: alturas por debajo de config.GBA_HEIGHT_MIN_M se pisan a
-- ese minimo antes de convertir a pisos (ruido del modelo ML en el tramo bajo).
--
-- :altura_min_m y :metros_por_piso los inyecta etl/run_pipeline.py desde
-- config (GBA_HEIGHT_MIN_M / GBA_METERS_PER_FLOOR).

ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS altura_gba_m double precision;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS pisos_estimados integer;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS area_x_pisos double precision;

-- Reset antes de cruzar: sin esto, correr etl/run_pipeline.py de nuevo SIN
-- recargar overture.buildings (load_overture.py hace TRUNCATE, que ya deja
-- todo en NULL) conservaba la altura vieja de un edificio que dejo de tener
-- match con GBA (por ejemplo, despues de recargar gba.buildings). Se deja en
-- NULL -- el mismo estado que tiene un edificio sin match en un build desde
-- cero; todo el pipeline lo trata como 1 piso con COALESCE(pisos_estimados, 1).
UPDATE overture.buildings
SET altura_gba_m = NULL,
    pisos_estimados = NULL
WHERE altura_gba_m IS NOT NULL OR pisos_estimados IS NOT NULL;

WITH match AS (
    -- Un edificio de Overture puede solapar con mas de un footprint de GBA;
    -- se toma el promedio de altura de los que caen adentro.
    SELECT
        b.id AS overture_id,
        avg(g.height) AS altura_promedio
    FROM overture.buildings b
    JOIN gba.buildings g
      ON ST_Contains(b.geom, ST_Centroid(g.geom))
    GROUP BY b.id
)
UPDATE overture.buildings b
SET
    altura_gba_m = m.altura_promedio,
    pisos_estimados = GREATEST(
        1,
        ROUND(GREATEST(m.altura_promedio, :altura_min_m) / :metros_por_piso)
    )::integer
FROM match m
WHERE b.id = m.overture_id;

ANALYZE overture.buildings;
