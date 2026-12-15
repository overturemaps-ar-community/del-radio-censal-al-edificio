-- 09 - Grilla de poblacion: metodologia baseline "solo radios censales"
-- (sin edificios, sin altura) -- migrado a H3.
--
-- Fase 3 del refactor H3 (docs/ROADMAP_H3.md, paso 3.3). Reemplaza la vieja
-- implementacion que reproyectaba a UTM y calculaba ST_Intersection al vuelo
-- contra los hexagonos persistidos por el paso 06 (ver historial del archivo
-- / docs/IMPLEMENTACION.md seccion 8 para la version anterior).
--
-- Diferencia clave con la version anterior: ya NO depende de
-- overture.grilla_hexagonal_poblacion para "los mismos hexagonos que la
-- metodologia por edificios" -- esa garantia ahora la da la identidad de H3
-- (h3_index es el mismo identificador global en cualquier tabla, no hace
-- falta compartir una tabla de geometrias para compararse). En su lugar usa
-- directamente h3.cell_geo_entity.fraccion_area (Fase 2,
-- etl/h3/02_cell_geo_entity.sql), que ya tiene precalculada, por celda y por
-- radio censal, que fraccion del AREA de la celda cae en cada radio -- exactamente
-- la interpolacion areal que este paso necesita, sin volver a calcular
-- ST_Intersection.
--
-- BUG RESUELTO DE PASO: la version anterior de este archivo leia
-- overture.grilla_hexagonal_poblacion, que en la Fase 3 (paso 3.2) dejo de
-- recrearse en cada corrida (se saco su DROP TABLE) y quedaba congelada --
-- ver la nota de "Bug encontrado" en el header de
-- 06_grilla_hexagonal_poblacion.sql y en ROADMAP_H3.md, paso 3.2. Esta
-- reescritura elimina la dependencia por completo: no se lee ni se escribe
-- overture.grilla_hexagonal_poblacion en ningun punto.
--
-- Metodologia (sin cambios respecto de la version anterior, solo cambia la
-- fuente de la interseccion): a cada radio censal se le asume densidad de
-- poblacion UNIFORME dentro de su poligono. La poblacion de una celda es la
-- suma, sobre todos los radios que la intersectan, de:
--
--   p_total_radio * fraccion_area(celda, radio)
--
-- No usa overture.buildings en ningun punto -- ni geometria de edificios, ni
-- conteo, ni apto_dasimetrico. Es la estimacion "base" contra la que se mide
-- la ganancia de usar edificios y altura (metodo='edificios', paso 06).
--
-- edificios queda NULL a proposito (no NULL::integer con valor 0): esta
-- metodologia no cuenta edificios en ningun punto, "no aplica" es distinto
-- de "se contaron cero" -- mismo criterio documentado en
-- database/models/feat.py.
--
-- BUG ENCONTRADO Y CORREGIDO DURANTE LA VERIFICACION DE 3.3: la primera
-- version de este paso uso h3.cell_geo_entity.fraccion_area directo como si
-- fuera area_interseccion/area_RADIO (la fraccion que necesita la
-- interpolacion areal). No lo es -- 02_cell_geo_entity.sql la define como
-- area_interseccion/area_CELDA (ver su comentario de cabecera). Con el
-- denominador equivocado, cada celda devolvia casi toda la p_total de su
-- radio (fraccion_area de una celda interior es ~1), multiplicada una vez
-- por cada una de las decenas de celdas de ese radio -- resultado medido:
-- 41.215.985 hab en la grilla (~62x los 660.569 reales), confirmado corriendo
-- el pipeline completo. Corregido reconstruyendo area_interseccion =
-- fraccion_area * area_celda (h3.cell.area_m2, ya persistida) y dividiendo
-- por el area real del radio -- que no esta precalculada en ningun lado, asi
-- que se trae con un ST_Area(ST_Transform(...)) liviano sobre el CTE
-- `radios` (~1.084 filas), no sobre las 154.041 celdas. Sigue siendo mucho
-- mas barato que la version vieja (que hacia ST_Intersection real celda x
-- radio en tiempo de ejecucion): aca el ST_Intersection ya esta resuelto de
-- una vez en h3.cell_geo_entity (Fase 2), solo falta el area del radio para
-- normalizar con el denominador correcto.
--
-- :censo_year lo inyecta etl/run_pipeline.py (config.CENSO_YEAR), mismo
-- patron que ya usan 03_redistribucion_dasimetrica.sql / 04_capas_finales.sql
-- / 07_marcos_zonas_demo.sql (arreglo suelto
-- de la Fase 1, paso 1.5).
-- :snapshot_id es el snapshot vigente del dataset 'censo2022' en
-- meta.snapshot, resuelto por run_pipeline.py -- distinto del snapshot de
-- 'overture' que usa el paso 06 (cada metodo depende de una fuente propia,
-- ver database/models/feat.py).

DELETE FROM feat.h3_population
WHERE metodo = 'areal_censal'
  AND snapshot_id = :snapshot_id;

WITH radios AS (
    SELECT
        r.id      AS radio_geo_entity_id,
        c.p_total AS poblacion_radio,
        ST_Area(ST_Transform(r.geom, 32721)) AS area_radio_m2
    FROM geo.geo_entity r
    JOIN demo.censo2022_radio c
        ON c.radio_geo_entity_id = r.id
       AND c.year = :censo_year
    WHERE r.type_id = 5
)
INSERT INTO feat.h3_population (h3_index, snapshot_id, metodo, poblacion, edificios)
SELECT
    cge.h3_index,
    :snapshot_id,
    'areal_censal',
    SUM(
        radios.poblacion_radio
        * (cge.fraccion_area * cell.area_m2)          -- area_interseccion(celda, radio)
        / NULLIF(radios.area_radio_m2, 0)              -- normalizado por area del RADIO, no de la celda
    ),
    NULL
FROM h3.cell_geo_entity cge
JOIN h3.cell cell ON cell.h3_index = cge.h3_index
JOIN radios ON radios.radio_geo_entity_id = cge.geo_entity_id
WHERE cge.type_id = 5   -- radio censal (ver etl/h3/02_cell_geo_entity.sql)
GROUP BY cge.h3_index;

ANALYZE feat.h3_population;
