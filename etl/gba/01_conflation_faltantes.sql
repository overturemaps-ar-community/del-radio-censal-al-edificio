-- 01 (gba) - Conflation: agrega a overture.buildings los edificios de GBA que
-- Overture no tiene mapeados.
--
-- Criterio (cobertura agregada): para cada edificio de GBA, si la union de
-- todos los overture.buildings originales que lo tocan cubre menos que
-- config.GBA_COBERTURA_THRESHOLD de su propia area (o no lo toca ninguno),
-- se inserta como faltante.
--
-- Orden de ejecucion (pipeline unico, ver etl/run_pipeline.py): corre, si
-- config.USAR_GBA=True, despues de cargar overture.buildings/places y
-- gba.buildings (download_overture.py+load_overture.py,
-- etl/gba/download_gba.py+load_gba.py) y ANTES de
-- etl/overture/01_area_y_filtro_ruido.sql y 02_join_buildings_places.sql --
-- que corren una sola vez, ya con los edificios conflacionados y (despues de
-- 02_cruzar_altura_gba.sql) con pisos_estimados real.
--
-- :cobertura_threshold lo inyecta etl/run_pipeline.py desde config.GBA_COBERTURA_THRESHOLD.

-- Columna de trazabilidad: de que fuente vino cada edificio.
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS fuente text NOT NULL DEFAULT 'overture';

-- Idempotencia: se borran los edificios conflacionados de una corrida
-- anterior antes de re-insertar (gba.buildings se recrea entero en cada
-- corrida de etl/gba/load_gba.py, sus id pueden no coincidir con los previos).
DELETE FROM overture.buildings WHERE fuente = 'gba';

-- Cobertura agregada: por cada edificio de GBA, cuanto de su propia area
-- queda explicada por la union de todos los overture.buildings originales
-- que lo tocan.
DROP TABLE IF EXISTS tmp_gba_cobertura;

CREATE TEMP TABLE tmp_gba_cobertura AS
WITH candidatos AS (
    SELECT
        g.gba_id,
        b.geom AS geom_overture
    FROM gba.buildings g
    JOIN overture.buildings b
      ON b.fuente = 'overture'
     AND ST_Intersects(g.geom, b.geom)
),
agregado AS (
    SELECT
        gba_id,
        ST_Union(geom_overture) AS union_overture
    FROM candidatos
    GROUP BY gba_id
)
SELECT
    g.gba_id,
    (a.union_overture IS NOT NULL) AS tiene_overlap,
    ST_Area(ST_Transform(ST_Intersection(g.geom, a.union_overture), :srid_metrico))
        / NULLIF(ST_Area(ST_Transform(g.geom, :srid_metrico)), 0) AS cobertura
FROM gba.buildings g
LEFT JOIN agregado a ON a.gba_id = g.gba_id;

CREATE INDEX ON tmp_gba_cobertura (gba_id);
ANALYZE tmp_gba_cobertura;

-- Insercion de los edificios GBA sin equivalente en Overture. id se prefija
-- 'gba:' para no chocar con los id de Overture. class/subtype/num_floors
-- quedan NULL, igual que la mayoria de Overture. snapshot_id se copia
-- directo de gba.buildings (poblado por etl/gba/load_gba.py): ata cada fila
-- conflacionada al snapshot exacto de GBA del que salio, en vez de buscar
-- "el vigente" en meta.snapshot en el momento de correr este paso (que
-- podria ya no coincidir si hubo una carga de GBA mas nueva entremedio).
INSERT INTO overture.buildings (id, name, class, subtype, height, num_floors, geom, fuente, snapshot_id)
SELECT
    'gba:' || g.gba_id::text,
    NULL,
    NULL,
    NULL,
    g.height,
    NULL,
    ST_Multi(ST_Force2D(g.geom)),
    'gba',
    g.snapshot_id
FROM gba.buildings g
JOIN tmp_gba_cobertura c ON c.gba_id = g.gba_id
WHERE NOT c.tiene_overlap
   OR c.cobertura < :cobertura_threshold;

CREATE OR REPLACE VIEW overture.v_conflation_resumen AS
SELECT
    (SELECT count(*) FROM gba.buildings)                                   AS total_gba,
    (SELECT count(*) FROM overture.buildings WHERE fuente = 'overture')    AS total_overture_original,
    (SELECT count(*) FROM overture.buildings WHERE fuente = 'gba')         AS total_agregados_desde_gba,
    (SELECT count(*) FROM overture.buildings)                              AS total_final;

ANALYZE overture.buildings;
