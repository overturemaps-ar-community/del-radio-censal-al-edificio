-- 03 - Redistribucion dasimetrica de la poblacion.
--
-- Reparte el p_total de cada radio entre los edificios aptos que caen dentro,
-- proporcional al peso elegido en config.PESO_REDISTRIBUCION (bind param
-- :peso_modo, inyectado por run_pipeline.py):
--   - "area"         -> area_m2
--   - "conteo"       -> 1 (todos los edificios del radio pesan igual)
--   - "area_x_pisos" -> area_m2 * pisos_estimados (default del proyecto)
--
-- pisos_estimados vale 1 para todo edificio si config.USAR_GBA=False, o el
-- valor real (cruzado por etl/gba/02_cruzar_altura_gba.sql) si
-- config.USAR_GBA=True. Este archivo corre una sola vez por build, siempre
-- despues del filtro/join (y, si aplica, del refinamiento de GBA), asi que
-- ya usa el pisos_estimados y apto_dasimetrico finales.
--
-- poblacion_estimada se guarda en esta tabla Y se persiste como columna en
-- overture.buildings, para que quede disponible como atributo directo en las
-- capas que consume QGIS (ej. "Edificios filtrados por Places").
--
-- share = peso / peso_total_radio: la fraccion del radio que le corresponde
-- a cada edificio, independiente de cualquier variable censal puntual.
-- h3.cell_radio_share (ver docs/METODOLOGIA.md) la necesita
-- sola, sin el p_total multiplicando, para poder derivar CUALQUIER variable
-- censal por celda (no solo poblacion) con un join de una pasada.
-- poblacion_estimada se calcula como c.p_total * share (una sola fuente de
-- calculo para el cociente peso/peso_total_radio, ver la CTE
-- edificios_con_share abajo).
--
-- Radios con poblacion pero sin edificios aptos quedan registrados en
-- overture.radios_sin_edificios para no perderlos en silencio.
--
-- Asignacion edificio -> radio: por la columna punto_representativo
-- (ST_PointOnSurface persistido por 05_indexar_punto_representativo.sql, que
-- corre ANTES que este archivo). Es la misma columna que usa
-- etl/h3/03_asignar_h3_index.sql para el h3_index: D10 de
-- docs/METODOLOGIA.md (ancla geometrica unica del edificio).
--
-- Un edificio va a UN solo radio. El censo trae radios que se superponen en
-- tiras de hasta ~40 m2 (1.118 pares en CABA, 252 en Mar del Plata): si el
-- punto representativo cae en una, ST_Contains lo daria en los dos radios y
-- el edificio quedaria con una sola de sus dos partes de poblacion (la
-- grilla por edificios perderia la otra). DISTINCT ON se queda con el radio
-- de menor id, siempre el mismo. En Mar del Plata ningun punto cae en una
-- superposicion: no cambia nada.

DROP TABLE IF EXISTS overture.poblacion_dasimetrica CASCADE;

CREATE TABLE overture.poblacion_dasimetrica AS
WITH edificios_en_radio AS (
    SELECT
        b.id                AS building_id,
        b.area_m2,
        COALESCE(b.pisos_estimados, 1) AS pisos_estimados,
        CASE :peso_modo
            WHEN 'area_x_pisos' THEN b.area_m2 * COALESCE(b.pisos_estimados, 1)
            WHEN 'conteo'       THEN 1
            ELSE                     b.area_m2
        END                 AS peso,
        r.id                AS radio_geo_entity_id,
        r.code              AS radio_code,
        b.geom
    FROM overture.buildings b
    JOIN geo.geo_entity r
      ON r.type_id = 5
     AND ST_Contains(r.geom, b.punto_representativo)
    WHERE b.apto_dasimetrico
),
edificios_en_radio_unico AS (
    SELECT DISTINCT ON (building_id) *
    FROM edificios_en_radio
    ORDER BY building_id, radio_geo_entity_id
),
peso_por_radio AS (
    SELECT
        radio_geo_entity_id,
        SUM(peso) AS peso_total_radio,
        COUNT(*)  AS edificios
    FROM edificios_en_radio_unico
    GROUP BY radio_geo_entity_id
),
edificios_con_share AS (
    -- share calculado una sola vez aca; poblacion_estimada mas abajo lo
    -- reutiliza en vez de recalcular el cociente peso/peso_total_radio
    -- (Postgres no permite referenciar un alias del propio SELECT dentro
    -- de otra columna del mismo SELECT, de ahi la CTE intermedia).
    SELECT
        e.*,
        p.peso_total_radio,
        p.edificios AS edificios_en_radio,
        e.peso / p.peso_total_radio AS share
    FROM edificios_en_radio_unico e
    JOIN peso_por_radio p ON p.radio_geo_entity_id = e.radio_geo_entity_id
)
SELECT
    e.building_id,
    e.radio_geo_entity_id,
    e.radio_code,
    e.area_m2,
    e.pisos_estimados,
    e.peso,
    e.peso_total_radio,
    e.edificios_en_radio,
    c.p_total          AS poblacion_radio,
    e.share,
    c.p_total * e.share AS poblacion_estimada,
    e.geom
FROM edificios_con_share e
JOIN demo.censo2022_radio c ON c.radio_geo_entity_id = e.radio_geo_entity_id
                            AND c.year = :censo_year
WHERE c.p_total > 0;

CREATE INDEX ix_poblacion_dasimetrica_geom ON overture.poblacion_dasimetrica USING GIST (geom);
CREATE INDEX ix_poblacion_dasimetrica_radio ON overture.poblacion_dasimetrica (radio_geo_entity_id);

-- Persistir poblacion_estimada como atributo directo de cada edificio (no
-- solo en esta tabla auxiliar). Se resetea primero para que quede en NULL
-- cualquier edificio que haya dejado de calificar en una corrida anterior
-- (idempotente sin importar el estado previo).
UPDATE overture.buildings SET poblacion_estimada = NULL;

UPDATE overture.buildings b
SET poblacion_estimada = d.poblacion_estimada
FROM overture.poblacion_dasimetrica d
WHERE d.building_id = b.id;

-- Control de calidad: radios con poblacion sin ningun edificio apto.
DROP TABLE IF EXISTS overture.radios_sin_edificios CASCADE;

CREATE TABLE overture.radios_sin_edificios AS
SELECT
    r.id   AS radio_geo_entity_id,
    r.code AS radio_code,
    c.p_total AS poblacion_no_asignada,
    ST_Area(ST_Transform(r.geom, :srid_metrico)) / 1000000.0 AS superficie_km2
FROM geo.geo_entity r
JOIN demo.censo2022_radio c ON c.radio_geo_entity_id = r.id
                            AND c.year = :censo_year
WHERE r.type_id = 5
  AND c.p_total > 0
  AND NOT EXISTS (
      SELECT 1 FROM overture.poblacion_dasimetrica p
      WHERE p.radio_geo_entity_id = r.id
  );
