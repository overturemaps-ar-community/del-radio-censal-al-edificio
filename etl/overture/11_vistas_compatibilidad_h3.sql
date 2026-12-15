-- 11 - Vistas de compatibilidad H3 para QGIS.
--
-- Fase 3 del refactor H3 (docs/ROADMAP_H3.md, paso 3.4; D11 de
-- docs/ARQUITECTURA_H3.md). Recrea, con EXACTAMENTE los mismos nombres de
-- vista y de columna que consume qgis/proyecto.qgz, las tres vistas que hasta
-- la Fase 2 leian de overture.grilla_hexagonal_poblacion /
-- ..._censal / la comparacion entre ambas:
--
--   - overture.v_grilla_hexagonal_poblacion         (capa "3. Heatmap Poblacional")
--   - overture.v_grilla_hexagonal_poblacion_censal
--   - overture.v_grilla_hexagonal_comparacion
--
-- hex_id se expone como alias de h3_index (ademas del h3_index real, que se
-- suma como columna nueva) -- una linea por vista evita reconfigurar
-- simbologias, clasificaciones Jenks y filtros a mano en QGIS.
--
-- DOMINIO COMPLETO, no solo las celdas con dato -- decision explicita
-- confirmada con el usuario antes de escribir este archivo. Las vistas
-- viejas tenian una fila por cada uno de los 67.146 hexagonos, incluidas las
-- que daban poblacion 0 (necesario para que la clasificacion Jenks de QGIS
-- vea la distribucion completa, celdas vacias incluidas). feat.h3_population
-- es sparse A PROPOSITO (D4 de ARQUITECTURA_H3.md: sin fila = sin dato, no
-- fila con 0) -- el metodo 'edificios' solo tiene filas para las celdas con
-- al menos un edificio apto. Un JOIN directo contra feat.h3_population
-- mostraria en QGIS solo esas celdas, dejando sin geometria (en vez de en la
-- clase mas baja de Jenks) a las ~129.000 celdas restantes -- cambiaria el
-- look de la capa, no solo el nombre de las columnas. Por eso estas vistas
-- (y SOLO estas vistas, de consumo/presentacion) hacen LEFT JOIN desde
-- h3.cell (dominio completo de la cobertura configurada,
-- config.H3_COBERTURA) hacia feat.h3_population, con COALESCE(..., 0) --
-- reproduce el comportamiento visual/estadistico viejo sin tocar el modelo
-- sparse de la tabla de features, que se queda como esta (correcto segun D4
-- para cualquier consumo que no sea esta vista de compatibilidad).
--
-- Snapshot vigente: cada metodo depende de un dataset distinto (D7 de
-- ARQUITECTURA_H3.md) -- 'edificios' del snapshot vigente de 'overture',
-- 'areal_censal' del snapshot vigente de 'censo2022'. Se resuelve con un
-- scalar subquery contra meta.snapshot (WHERE dataset = ... AND es_actual =
-- true) en el JOIN, en vez de parametro -- estas vistas no reciben
-- parametros de etl/run_pipeline.py (a diferencia de los pasos SQL
-- numerados, que corren con execute(text(...), params)), asi que tienen que
-- resolver el snapshot vigente ellas mismas en cada consulta.
--
-- radios_intersectados (columna que si tenia la tabla censal vieja, pero no
-- se persistio en feat.h3_population -- ver database/models/feat.py) se
-- deriva aca con un COUNT sobre h3.cell_geo_entity WHERE type_id = 5, tal
-- como se dejo anotado en el paso 3.1.
--
-- DROP VIEW ... CASCADE en vez de CREATE OR REPLACE: bug encontrado al
-- correr este paso por primera vez -- Postgres rechaza CREATE OR REPLACE
-- VIEW si el nuevo SELECT no preserva el orden/posicion EXACTO de las
-- columnas existentes ("cannot change name of view column
-- 'poblacion_estimada' to 'h3_index'"). La vista vieja tenia
-- (hex_id, poblacion_estimada, edificios, geom); insertar h3_index en la
-- posicion 2 corre poblacion_estimada a la posicion 3 y rompe. Mas simple y
-- mas a prueba de esto en el futuro (nuevas columnas en cualquier orden) es
-- dropear y recrear -- mismo criterio DROP...CASCADE que ya usan los pasos
-- de tablas del pipeline viejo. Orden de DROP: la vista de comparacion
-- primero (depende de las otras dos), o CASCADE se encarga si se dropea una
-- de las que ella usa.

DROP VIEW IF EXISTS overture.v_grilla_hexagonal_comparacion CASCADE;
DROP VIEW IF EXISTS overture.v_grilla_hexagonal_poblacion_censal CASCADE;
DROP VIEW IF EXISTS overture.v_grilla_hexagonal_poblacion CASCADE;

CREATE VIEW overture.v_grilla_hexagonal_poblacion AS
SELECT
    c.h3_index                        AS hex_id,
    c.h3_index,
    COALESCE(hp.poblacion, 0)         AS poblacion_estimada,
    COALESCE(hp.edificios, 0)         AS edificios,
    c.geom
FROM h3.cell c
LEFT JOIN feat.h3_population hp
    ON hp.h3_index = c.h3_index
   AND hp.metodo = 'edificios'
   AND hp.snapshot_id = (
        SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual = true
   );

CREATE VIEW overture.v_grilla_hexagonal_poblacion_censal AS
SELECT
    c.h3_index                                AS hex_id,
    c.h3_index,
    COALESCE(hp.poblacion, 0)                 AS poblacion_estimada_censal,
    COALESCE(radios.radios_intersectados, 0)  AS radios_intersectados,
    c.geom
FROM h3.cell c
LEFT JOIN feat.h3_population hp
    ON hp.h3_index = c.h3_index
   AND hp.metodo = 'areal_censal'
   AND hp.snapshot_id = (
        SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual = true
   )
LEFT JOIN (
    SELECT h3_index, count(*) AS radios_intersectados
    FROM h3.cell_geo_entity
    WHERE type_id = 5
    GROUP BY h3_index
) radios ON radios.h3_index = c.h3_index;

-- Comparacion lado a lado: ahora que ambas vistas fuente comparten el mismo
-- dominio completo (h3.cell), el join entre ellas es un INNER JOIN directo
-- por h3_index/hex_id -- nunca va a perder filas, a diferencia de un join
-- directo entre dos recortes sparse de feat.h3_population.
CREATE VIEW overture.v_grilla_hexagonal_comparacion AS
SELECT
    ge.hex_id,
    ge.h3_index,
    ge.poblacion_estimada        AS poblacion_edificios,
    ge.edificios,
    gc.poblacion_estimada_censal AS poblacion_censal,
    gc.radios_intersectados,
    ge.poblacion_estimada - gc.poblacion_estimada_censal AS diferencia_abs,
    CASE
        WHEN gc.poblacion_estimada_censal > 0
            THEN 100.0 * (ge.poblacion_estimada - gc.poblacion_estimada_censal)
                 / gc.poblacion_estimada_censal
        ELSE NULL
    END AS diferencia_pct,
    ge.geom
FROM overture.v_grilla_hexagonal_poblacion ge
JOIN overture.v_grilla_hexagonal_poblacion_censal gc ON gc.hex_id = ge.hex_id;
