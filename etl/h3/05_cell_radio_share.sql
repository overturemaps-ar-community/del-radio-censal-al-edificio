-- 05 (h3) - h3.cell_radio_share: peso dasimetrico agregado por celda x radio.
--
-- Ver docs/ARQUITECTURA_H3.md seccion 3.1 y 3.3. Es la pieza que hace barata
-- toda la demografia: como el peso de redistribucion (area_m2 x
-- pisos_estimados) es unico, la fraccion de cada edificio dentro de su radio
-- (share, persistida en overture.poblacion_dasimetrica por
-- 03_redistribucion_dasimetrica.sql) tambien lo es, y sumarla por celda
-- alcanza para derivar CUALQUIER variable censal aditiva con un join de una
-- pasada:
--
--   valor_celda(V) = SUM_radios [ V_radio * SUM_{edificios de ese radio en
--                                                  la celda} share ]
--
-- share_sum de esta tabla es exactamente la suma interna de esa formula.
-- Multiplicar por una variable censal en particular (poblacion, hogares,
-- cualquier columna de dim.census_variable con tratamiento aditivo) queda
-- para etl/h3/features_censo.py -- este paso no conoce ninguna variable
-- censal en particular, solo agrega geometria de edificios (share) por
-- celda.
--
-- Fuente: overture.poblacion_dasimetrica (share, radio_geo_entity_id) JOIN
-- overture.buildings (h3_index) por building_id. Los edificios sin h3_index
-- (fuera de la cobertura real de h3.cell -- ver "Decision de diseno:
-- integridad sobre asignacion total" en docs/ARQUITECTURA_H3.md) se excluyen
-- del JOIN, igual que hace 06_grilla_hexagonal_poblacion.sql con el mismo
-- filtro implicito.
--
-- snapshot_id: el snapshot VIGENTE DE 'OVERTURE', no el de 'censo2022' --
-- esta tabla depende de overture.buildings/overture.poblacion_dasimetrica,
-- no del censo (el valor censal se suma recien en features_censo.py, sobre
-- esta tabla ya calculada). Mismo criterio que feat.h3_population.metodo=
-- 'edificios' en 06_grilla_hexagonal_poblacion.sql -- cada tabla de esta
-- rama depende de un dataset de snapshot distinto, no todas comparten el
-- mismo.
--
-- DELETE scoped a snapshot_id (no DROP): mismo invariante de no-DROP que el
-- resto del pipeline de features (seccion 4 de ARQUITECTURA_H3.md).
--
-- :snapshot_id lo inyecta etl/run_pipeline.py -- mismo snapshot_id_overture
-- que ya recibe 06_grilla_hexagonal_poblacion.sql.

DELETE FROM h3.cell_radio_share
WHERE snapshot_id = :snapshot_id;

INSERT INTO h3.cell_radio_share (h3_index, radio_geo_entity_id, snapshot_id, share_sum, edificios)
SELECT
    b.h3_index,
    d.radio_geo_entity_id,
    :snapshot_id,
    SUM(d.share) AS share_sum,
    COUNT(*)     AS edificios
FROM overture.poblacion_dasimetrica d
JOIN overture.buildings b ON b.id = d.building_id
WHERE b.h3_index IS NOT NULL
GROUP BY b.h3_index, d.radio_geo_entity_id;

ANALYZE h3.cell_radio_share;
