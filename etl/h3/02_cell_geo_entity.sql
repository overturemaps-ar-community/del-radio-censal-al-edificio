-- 02 (h3) - Relacion celda <-> entidad administrativa (radio censal,
-- departamento), con la fraccion de area de cada celda que cae en cada
-- entidad.
--
-- Ver docs/METODOLOGIA.md. H3 no respeta limites
-- administrativos: una celda de borde puede caer parcialmente en dos radios
-- censales distintos. Esta tabla resuelve ese problema de una vez, con una
-- relacion precalculada, en vez de que cada consulta downstream tenga que
-- hacer su propio ST_Intersection ad-hoc contra geo.geo_entity.
--
-- Dos granularidades en la misma tabla, discriminadas por type_id:
--   type_id = 3  -- departamento (geo.geo_entity_type). Practicamente todas
--                    las celdas caen 100% dentro de uno solo (la grilla se
--                    genero a partir de esa misma geometria en 01_generar_celdas.sql),
--                    salvo distorsion de borde del propio h3_polygon_to_cells.
--   type_id = 5  -- radio censal. Aca es donde el borde importa de verdad:
--                    una celda de ~9.500 m2 puede quedar partida entre 2 o
--                    mas radios chicos.
--
-- es_dominante se calcula POR (h3_index, type_id) -- una celda tiene un radio
-- dominante Y un departamento dominante, son granularidades distintas que no
-- se comparan entre si (el departamento dominante de una celda no compite
-- con su radio dominante por el mismo flag).
--
-- Idempotencia: INSERT ... ON CONFLICT (h3_index, geo_entity_id) DO UPDATE.
-- A diferencia de 01_generar_celdas.sql (donde DO NOTHING alcanza porque la
-- grilla, una vez generada, no cambia), aca se usa DO UPDATE: si algun dia
-- cambia la geometria de un radio (nueva carga de INDEC), correr este paso
-- de nuevo debe refrescar fraccion_area/es_dominante, no dejarlos
-- desactualizados. Nunca DROP TABLE.

-- UTM del area (area.Area.epsg_metrico, inyectado por run_pipeline.py) para area exacta en m2. Ambos lados
-- se materializan en temp tables CON SU PROPIO indice GIST antes del join,
-- para no repetir ST_Transform() por cada par candidato.
CREATE TEMP TABLE cell_utm AS
SELECT
    h3_index,
    ST_Transform(geom, :srid_metrico)               AS geom_utm,
    ST_Area(ST_Transform(geom, :srid_metrico))      AS area_celda_m2
FROM h3.cell;

CREATE INDEX ix_cell_utm_geom ON cell_utm USING GIST (geom_utm);
ANALYZE cell_utm;

-- ST_MakeValid despues de proyectar: hay radios validos en grados que al
-- pasar a UTM quedan con una auto-interseccion (2 en todo el pais, en Chaco
-- y Buenos Aires) y harian fallar ST_Intersection. Sobre una geometria
-- valida no cambia nada; CollectionExtract(..., 3) se queda con los
-- poligonos si make_valid devuelve una coleccion.
CREATE TEMP TABLE entidad_utm AS
SELECT
    id AS geo_entity_id,
    type_id,
    CASE WHEN ST_IsValid(ST_Transform(geom, :srid_metrico))
         THEN ST_Transform(geom, :srid_metrico)
         ELSE ST_CollectionExtract(ST_MakeValid(ST_Transform(geom, :srid_metrico)), 3)
    END AS geom_utm
FROM geo.geo_entity
WHERE type_id IN (3, 5);   -- 3=departamento, 5=radio censal

CREATE INDEX ix_entidad_utm_geom ON entidad_utm USING GIST (geom_utm);
ANALYZE entidad_utm;

-- Interseccion real, solo entre pares que efectivamente se tocan (filtrado
-- por el indice GIST de ambos lados -- Postgres elige que tabla recorrer por
-- afuera). fraccion_area se clampea a 1.0 por las dudas: errores de
-- precision de punto flotante en el borde pueden dar 1.0000000003, que
-- rompe el criterio de aceptacion "SUM(fraccion_area) por radio ~= 1".
DROP TABLE IF EXISTS tmp_cell_geo_pairs;
CREATE TEMP TABLE tmp_cell_geo_pairs AS
SELECT
    c.h3_index,
    e.geo_entity_id,
    e.type_id,
    LEAST(
        ST_Area(ST_Intersection(c.geom_utm, e.geom_utm)) / NULLIF(c.area_celda_m2, 0),
        1.0
    ) AS fraccion_area
FROM cell_utm c
JOIN entidad_utm e ON ST_Intersects(c.geom_utm, e.geom_utm);

-- es_dominante: la entidad con mayor fraccion_area, por celda y por type_id
-- (ver comentario de cabecera).
DROP TABLE IF EXISTS tmp_cell_geo_final;
CREATE TEMP TABLE tmp_cell_geo_final AS
SELECT
    h3_index,
    geo_entity_id,
    type_id,
    fraccion_area,
    ROW_NUMBER() OVER (PARTITION BY h3_index, type_id ORDER BY fraccion_area DESC) = 1 AS es_dominante
FROM tmp_cell_geo_pairs;

INSERT INTO h3.cell_geo_entity (h3_index, geo_entity_id, type_id, fraccion_area, es_dominante)
SELECT h3_index, geo_entity_id, type_id, fraccion_area, es_dominante
FROM tmp_cell_geo_final
ON CONFLICT (h3_index, geo_entity_id) DO UPDATE
SET type_id       = EXCLUDED.type_id,
    fraccion_area = EXCLUDED.fraccion_area,
    es_dominante  = EXCLUDED.es_dominante;

ANALYZE h3.cell_geo_entity;
