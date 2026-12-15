-- 03 (h3) - Asignar h3_index a edificios y POIs.
--
-- Ver docs/ARQUITECTURA_H3.md seccion 1.1.b. Con esto, "en que celda cae un
-- edificio/POI" es una columna calculada:
-- h3_lat_lng_to_cell(punto, resolucion) sin geometria de la celda de por
-- medio.
--
-- overture.buildings: usa punto_representativo (ST_PointOnSurface, persistido
-- por 05_indexar_punto_representativo.sql -- ver D10 de ARQUITECTURA_H3.md:
-- es el ancla geometrica unica del edificio, usada tanto para el radio
-- censal (paso 03 del pipeline) como para este h3_index. Que ambas
-- asignaciones partan del mismo punto es una garantia de coherencia -- un
-- edificio no puede caer en el radio X pero en una celda H3 de otro radio
-- por usar un punto distinto para cada asignacion.
--
-- overture.places: no tiene un "punto representativo" separado -- ya es
-- Point de por si (geom), asi que se usa directo.
--
-- h3_lat_lng_to_cell() devuelve el dominio h3index de h3-pg, no bigint puro
-- -- mismo cast ::bigint que en 01_generar_celdas.sql (Postgres tira
-- "column h3_index is of type bigint but expression is of type h3index" sin
-- el cast).
--
-- IMPORTANTE -- por que es un JOIN contra h3.cell y no un UPDATE directo con
-- la funcion sola: h3_polygon_to_cells() (01_generar_celdas.sql) solo genera
-- una celda si su CENTRO cae dentro del poligono del departamento -- no hay
-- parametro para cambiar ese modo de contencion en esta version de h3-pg
-- (ver pg_proc: h3_polygon_to_cells(geometry, integer), sin argumento de
-- modo). Eso deja dos fuentes de edificios/POIs cuyo h3_index calculado NO
-- tiene fila en h3.cell:
--   1. Edificios con punto_representativo FUERA del poligono real del
--      departamento -- existen en overture.buildings porque la descarga de
--      Overture usa config.BBOX, un rectangulo estrictamente mas grande que
--      la forma real e irregular del partido (verificado: 19.328 casos).
--   2. Edificios DENTRO del departamento pero en una celda cuyo centro cae
--      justo afuera del poligono por el efecto de borde de la contencion
--      por centro (verificado: 156 casos).
-- La forma correcta y mas barata de resolver ambos a la vez -- sin un chequeo
-- geometrico ST_Contains aparte, que ademas no alcanzaria para el caso 2 --
-- es hacer que la asignacion dependa de que la celda YA exista en h3.cell:
-- un UPDATE ... FROM h3.cell con join por h3_index (la PK de h3.cell, lookup
-- O(1) por fila). Un edificio fuera de alcance simplemente queda con
-- h3_index NULL, que es semanticamente correcto -- nunca formo parte del
-- analisis (el pipeline dasimetrico ya lo excluye aguas abajo por no caer
-- dentro de ningun radio censal).
--
-- Idempotencia: WHERE h3_index IS NULL -- mismo patron incremental que ya usa
-- 05_indexar_punto_representativo.sql para punto_representativo. Si se
-- necesita recalcular todo (por ejemplo, si cambia config.H3_RESOLUCION_BASE
-- o crece la cobertura de h3.cell), hay que resetear la columna a NULL antes
-- de correr este paso de nuevo.
--
-- :resolucion lo inyecta etl/run_pipeline.py desde config.H3_RESOLUCION_BASE.

UPDATE overture.buildings b
SET h3_index = c.h3_index
FROM h3.cell c
WHERE b.punto_representativo IS NOT NULL
  AND b.h3_index IS NULL
  AND c.h3_index = h3_lat_lng_to_cell(b.punto_representativo, :resolucion)::bigint;

UPDATE overture.places p
SET h3_index = c.h3_index
FROM h3.cell c
WHERE p.h3_index IS NULL
  AND c.h3_index = h3_lat_lng_to_cell(p.geom, :resolucion)::bigint;

ANALYZE overture.buildings;
ANALYZE overture.places;
