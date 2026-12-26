-- 07 - Marcos de zonas demo: radios censales usados como casos de demo en
-- vivo, para poder hacer zoom/resaltarlos rapido durante la charla sin
-- depender de una capa "memory" dibujada a mano en QGIS (esas no persisten
-- datos en el .qgz -- se pierden al reabrir el proyecto, que es justamente lo
-- que paso).
--
-- Fuente unica de verdad: Area.marcos_zonas_demo (area.py). Se inyecta como dos
-- arrays paralelos (:codigos, :etiquetas) desde run_pipeline.py -- agregar o
-- sacar un caso de demo es solo tocar area.py, no este archivo.
--
-- Nota: el cast se escribe como CAST(nombre_del_bind AS text[]) y no
-- pegando el cast de Postgres directo despues del bind param -- SQLAlchemy
-- no traduce bien esa combinacion (la interpreta como escape y rompe la
-- sintaxis en el driver psycopg2). Ademas: nunca escribir un bind param
-- (el prefijo seguido de un nombre) dentro de un comentario de este archivo
-- -- SQLAlchemy no distingue comentarios SQL al buscar bind params, asi que
-- tambien los toma como parametros reales a resolver.

CREATE OR REPLACE VIEW overture.v_marcos_zonas_demo AS
WITH mapa AS (
    SELECT
        unnest(CAST(:codigos AS text[]))   AS radio_code,
        unnest(CAST(:etiquetas AS text[])) AS demo_label
)
SELECT
    r.id                                              AS radio_geo_entity_id,
    r.code                                            AS radio_code,
    m.demo_label,
    c.p_total                                         AS poblacion,
    ST_Area(ST_Transform(r.geom, :srid_metrico)) / 1000000.0  AS superficie_km2,
    r.geom
FROM geo.geo_entity r
JOIN mapa m ON m.radio_code = r.code
JOIN demo.censo2022_radio c ON c.radio_geo_entity_id = r.id
                            AND c.year = :censo_year
WHERE r.type_id = 5;
