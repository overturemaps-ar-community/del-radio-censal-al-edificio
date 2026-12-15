-- 04 (h3) - Rollups de poblacion a resoluciones mas gruesas (r9, r8).
--
-- Fase 3 del refactor H3 (docs/ROADMAP_H3.md, paso 3.5). Vistas, no tablas:
-- agregar hacia arriba en la jerarquia H3 es un GROUP BY sobre una columna ya
-- indexable (h3.cell.parent_r9/parent_r8, persistidas por D3 de
-- ARQUITECTURA_H3.md), asi que no hace falta materializar nada -- la vista se
-- recalcula sola cada vez que cambia feat.h3_population, sin otro paso de
-- pipeline que la mantenga sincronizada.
--
-- Domino SPARSE, igual que feat.h3_population (D4 de ARQUITECTURA_H3.md: sin
-- fila = sin dato, no fila con 0) -- a diferencia de las vistas de
-- compatibilidad de la Fase 3.4 (overture.v_grilla_hexagonal_poblacion, etc),
-- que rellenan con COALESCE(...,0) sobre TODO h3.cell porque QGIS necesita
-- ver la distribucion completa para la clasificacion Jenks. Estas vistas
-- viven en el schema feat, no son de consumo directo de QGIS todavia -- son
-- la pieza que "resuelve el render a escalas chicas" (ver roadmap) el dia
-- que haga falta una capa nueva a esa resolucion. Si ese dia llega, la capa
-- de QGIS se arma con el mismo patron LEFT JOIN + COALESCE que las vistas de
-- 3.4, no cambiando esto.
--
-- No corre en un paso separado del pipeline con parametros: son CREATE OR
-- REPLACE VIEW simples, sin dependencia de datos (solo de que existan las
-- tablas feat.h3_population y h3.cell, creadas por init_db.py). CREATE OR
-- REPLACE si es seguro aca (a diferencia de 11_vistas_compatibilidad_h3.sql):
-- estas vistas son nuevas, no heredan un orden de columnas de una version
-- anterior con la que puedan chocar.
--
-- h3_cell_to_boundary() necesita el dominio h3index de h3-pg, no bigint puro
-- -- mismo cast ::h3index (para la entrada) y ::geometry (para la salida)
-- que ya usa etl/h3/01_generar_celdas.sql.

CREATE OR REPLACE VIEW feat.v_h3_population_r9 AS
SELECT
    c.parent_r9 AS h3_index_r9,
    hp.metodo,
    hp.snapshot_id,
    SUM(hp.poblacion)  AS poblacion,
    SUM(hp.edificios)  AS edificios,
    h3_cell_to_boundary(c.parent_r9::h3index)::geometry AS geom
FROM feat.h3_population hp
JOIN h3.cell c ON c.h3_index = hp.h3_index
GROUP BY c.parent_r9, hp.metodo, hp.snapshot_id;

CREATE OR REPLACE VIEW feat.v_h3_population_r8 AS
SELECT
    c.parent_r8 AS h3_index_r8,
    hp.metodo,
    hp.snapshot_id,
    SUM(hp.poblacion)  AS poblacion,
    SUM(hp.edificios)  AS edificios,
    h3_cell_to_boundary(c.parent_r8::h3index)::geometry AS geom
FROM feat.h3_population hp
JOIN h3.cell c ON c.h3_index = hp.h3_index
GROUP BY c.parent_r8, hp.metodo, hp.snapshot_id;
