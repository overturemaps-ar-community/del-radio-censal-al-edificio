-- 01 (h3) - Generar celdas H3 y persistirlas en h3.cell.
--
-- Ver docs/ARQUITECTURA_H3.md D4. Esta tabla NUNCA se dropea. Este paso solo
-- AGREGA celdas que todavia no existen (INSERT ... ON CONFLICT DO NOTHING):
-- correrlo de nuevo sobre una base ya poblada no hace nada si la cobertura
-- no cambio.
--
-- :cobertura (config.H3_COBERTURA) decide la estrategia:
--
--   'departamento'     -- todas las celdas que intersectan la geometria
--                          administrativa cargada (geo.geo_entity type_id=3).
--                          Modo activo, el unico implementado hoy -- cubre el
--                          alcance actual del proyecto (Mar del Plata).
--   'con_datos'        -- solo celdas con edificios o POIs. Declarado para
--                          cuando el alcance escale a nivel nacional, pero no
--                          implementado todavia: no tiene sentido filtrar por
--                          "donde hay datos" hasta que haya mas de un
--                          departamento cargado y la materializacion
--                          completa del departamento deje de ser viable.
--   'con_datos+corona' -- lo anterior + h3_grid_disk(k) alrededor (negativos
--                          para ML). Mismo motivo: declarado, no implementado.
--
-- Sobre el modo 'departamento': se usa DISTINCT en la subconsulta de
-- h3_polygon_to_cells, no solo el WHERE type_id = 3 a secas -- si algun dia
-- se carga mas de un departamento, dos poligonos que comparten borde podrian
-- generar el mismo h3_index desde dos filas distintas de geo.geo_entity, y
-- sin DISTINCT el INSERT fallaria contra su propia PK dentro de la misma
-- sentencia (el ON CONFLICT protege contra celdas ya existentes de una
-- corrida ANTERIOR, no contra duplicados generados en la misma consulta).
--
-- Columnas persistidas (D3 de ARQUITECTURA_H3.md: se guardan los padres aunque
-- sean deterministicos, para que los rollups sean un GROUP BY sobre columna
-- indexable y no una llamada a funcion por fila):
--   geom       -- h3_cell_to_boundary(). Devuelve tipo "polygon" nativo, no
--                 "geometry" de PostGIS -- requiere el cast explicito ::geometry.
--   centroid   -- h3_cell_to_lat_lng(), mismo motivo de cast.
--   area_m2    -- h3_cell_area(h3index, 'm^2') -- OJO con la unidad: es 'm^2',
--                 no 'm2'.
--   parent_r9/r8/r7 -- h3_cell_to_parent(h3index, resolucion).
--
-- h3-pg usa un dominio propio "h3index" (no bigint puro) para representar
-- indices H3 en sus funciones. Se castea explicito a ::bigint al insertar en
-- h3.cell.h3_index / parent_r9/r8/r7 (columnas bigint del modelo, ver
-- database/models/h3.py) -- sin el cast, Postgres tira
-- "column ... is of type bigint but expression is of type h3index".

DO $$
DECLARE
    v_cobertura  text     := :cobertura;
    v_resolucion smallint := :resolucion;
    v_insertadas integer;
BEGIN
    IF v_cobertura = 'departamento' THEN
        INSERT INTO h3.cell (h3_index, resolution, geom, centroid, area_m2,
                              parent_r9, parent_r8, parent_r7, tipo_celda)
        SELECT
            c.h3index::bigint,
            v_resolucion,
            h3_cell_to_boundary(c.h3index)::geometry,
            h3_cell_to_lat_lng(c.h3index)::geometry,
            h3_cell_area(c.h3index, 'm^2'),
            h3_cell_to_parent(c.h3index, 9)::bigint,
            h3_cell_to_parent(c.h3index, 8)::bigint,
            h3_cell_to_parent(c.h3index, 7)::bigint,
            'departamento'
        FROM (
            SELECT DISTINCT h3_polygon_to_cells(e.geom, v_resolucion) AS h3index
            FROM geo.geo_entity e
            WHERE e.type_id = 3
        ) c
        ON CONFLICT (h3_index) DO NOTHING;

        GET DIAGNOSTICS v_insertadas = ROW_COUNT;
        RAISE NOTICE 'h3.cell (modo departamento): % celdas nuevas insertadas.', v_insertadas;

    ELSIF v_cobertura = 'con_datos' THEN
        RAISE NOTICE 'H3_COBERTURA=con_datos: no implementado todavia (ver docs/ROADMAP_H3.md). No se genero ninguna celda por este modo.';

    ELSIF v_cobertura = 'con_datos+corona' THEN
        RAISE NOTICE 'H3_COBERTURA=con_datos+corona: no implementado todavia (ver docs/ROADMAP_H3.md). No se genero ninguna celda por este modo.';

    ELSE
        RAISE EXCEPTION 'config.H3_COBERTURA invalido: "%". Valores validos: departamento | con_datos | con_datos+corona', v_cobertura;
    END IF;
END $$;

ANALYZE h3.cell;
