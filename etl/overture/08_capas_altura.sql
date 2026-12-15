-- 08 - Capa de altura SIN el filtro dasimetrico: todos los edificios.
--
-- Esta vista muestra cualquier edificio con area_m2 calculada, independientemente
-- de apto_dasimetrico / tiene_poi_institucional / fuente, para no perder
-- geometrias reales del mapa de altura (ej. centro comercial, donde muchos
-- edificios quedan afuera de las vistas de redistribucion por tener POI).
--
-- Incluye galpon_recuperado_por_altura y tiene_poi_comercio_completo para
-- poder auditar en QGIS (simbologia por categoria/regla) que la excepcion de
-- galpon alto y el recall de comercio de planta baja se aplicaron donde
-- correspondia -- ver docs/IMPLEMENTACION.md, seccion "Auditoria del
-- filtrado (falsos negativos)".
--
-- Corre SIEMPRE, haya corrido GBA o no: sin GBA, pisos_estimados vale 1
-- para todo edificio y galpon_recuperado_por_altura/altura_gba_m quedan en
-- su default (false/NULL), pero la vista sigue siendo valida y consumible
-- por QGIS.

CREATE OR REPLACE VIEW overture.v_altura_todos_los_edificios AS
SELECT
    id                                  AS building_id,
    fuente,
    area_m2,
    COALESCE(pisos_estimados, 1)        AS pisos_estimados,
    CASE
        WHEN COALESCE(pisos_estimados, 1) = 1        THEN '1 piso'
        WHEN COALESCE(pisos_estimados, 1) = 2        THEN '2 pisos'
        WHEN COALESCE(pisos_estimados, 1) BETWEEN 3 AND 4 THEN '3-4 pisos'
        ELSE                                               '5+ pisos (torre)'
    END                                  AS categoria_pisos,
    apto_dasimetrico,
    tiene_poi_institucional,
    tiene_poi_comercio_completo,
    tiene_poi_generico,
    galpon_recuperado_por_altura,
    geom,
    poblacion_estimada
FROM overture.buildings
WHERE area_m2 IS NOT NULL;

-- Misma capa, solo los edificios aptos (filtrados por el join con Places de
-- 02_join_buildings_places.sql). Sirve para comparar contra la vista de
-- arriba prendiendo/apagando cada una en QGIS.
CREATE OR REPLACE VIEW overture.v_altura_filtrado_places AS
SELECT
    id                                  AS building_id,
    fuente,
    area_m2,
    COALESCE(pisos_estimados, 1)        AS pisos_estimados,
    CASE
        WHEN COALESCE(pisos_estimados, 1) = 1        THEN '1 piso'
        WHEN COALESCE(pisos_estimados, 1) = 2        THEN '2 pisos'
        WHEN COALESCE(pisos_estimados, 1) BETWEEN 3 AND 4 THEN '3-4 pisos'
        ELSE                                               '5+ pisos (torre)'
    END                                  AS categoria_pisos,
    apto_dasimetrico,
    tiene_poi_institucional,
    tiene_poi_comercio_completo,
    tiene_poi_generico,
    galpon_recuperado_por_altura,
    geom,
    poblacion_estimada
FROM overture.buildings
WHERE area_m2 IS NOT NULL
  AND apto_dasimetrico = true;
