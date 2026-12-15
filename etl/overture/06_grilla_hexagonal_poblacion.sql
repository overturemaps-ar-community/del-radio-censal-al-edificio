-- 06 - Grilla de poblacion estimada, metodologia por edificios -- migrado a H3.
--
-- Fase 3 del refactor H3 (docs/ROADMAP_H3.md, paso 3.2). Reemplaza la vieja
-- implementacion basada en ST_HexagonGrid + tabla temp + LEFT JOIN LATERAL
-- (ver historial del archivo / docs/IMPLEMENTACION.md seccion 6 para la
-- version anterior): con h3_index ya asignado a cada edificio por
-- etl/h3/03_asignar_h3_index.sql (Fase 2, corre antes en el pipeline -- ver
-- PASOS en etl/run_pipeline.py), agregar poblacion por celda deja de ser un
-- join espacial (ST_Contains contra ~67.000 hexagonos, el motivo original
-- del LATERAL + indice GIST dedicado) y pasa a ser un GROUP BY sobre una
-- columna ya calculada. Sin temp tables, sin ST_HexagonGrid, sin indice GIST
-- nuevo.
--
-- Input: EXCLUSIVAMENTE overture.buildings con apto_dasimetrico = true, igual
-- que la version anterior -- los mismos edificios que ya pasaron el filtro de
-- Places (02_join_buildings_places.sql) y el filtro de area
-- (01_area_y_filtro_ruido.sql). poblacion_estimada ya viene persistida por
-- 03_redistribucion_dasimetrica.sql.
--
-- h3_index IS NOT NULL: filtra los edificios cuyo punto_representativo cae
-- fuera de la cobertura real de h3.cell (~19.484 casos, ver la nota "Decision
-- de diseno: integridad sobre asignacion total" en docs/ROADMAP_H3.md, Fase
-- 2). Sin este filtro, el GROUP BY generaria una fila con h3_index = NULL que
-- violaria el NOT NULL de la PK de feat.h3_population. Es el mismo recorte
-- que la vieja grilla ya hacia implicitamente: esos edificios caen fuera del
-- bbox real del departamento y la vieja grilla tampoco los contaba (el
-- ST_Contains contra los hexagonos, recortados a la forma real del
-- departamento via ST_Intersects, tampoco los alcanzaba).
--
-- Destino: feat.h3_population (metodo='edificios'), NO una tabla propia --
-- ver database/models/feat.py y la Fase 3 (3.1) del roadmap. Discriminada de
-- la metodologia censal (paso 09, metodo='areal_censal') por columna, no por
-- tabla.
--
-- DELETE scoped por (metodo, snapshot_id) en vez de DROP TABLE: es el
-- equivalente de "recompute limpio" de la version vieja, pero sin violar el
-- invariante "ningun ETL de features hace DROP" (ver seccion 5 de
-- ARQUITECTURA_H3.md) -- no toca filas de otro metodo (areal_censal) ni de
-- otro snapshot.
--
-- :snapshot_id lo inyecta etl/run_pipeline.py: el snapshot vigente del
-- dataset 'overture' en meta.snapshot (WHERE dataset='overture' AND
-- es_actual=true), resuelto una vez en main() antes de armar los pasos.
--
-- BUG ENCONTRADO Y DOCUMENTADO EN LA VERIFICACION DE 3.2 (no corregido aca a
-- proposito, se corrige en 3.3): al sacar el DROP TABLE ... CASCADE sobre
-- overture.grilla_hexagonal_poblacion, esa tabla deja de recrearse en cada
-- corrida, pero SIGUE EXISTIENDO con los datos de la ultima corrida previa a
-- este cambio -- queda congelada, no se borra ni se actualiza. El paso 09
-- (etl/overture/09_grilla_hexagonal_poblacion_censal.sql) todavia lee de
-- ahi (CREATE TEMP TABLE hex_utm AS SELECT ... FROM
-- overture.grilla_hexagonal_poblacion), asi que sigue corriendo sin error
-- pero contra datos stale -- confirmado en la verificacion real: 67.146
-- filas, identico a la vieja grilla, sin relacion con esta corrida. Es un
-- riesgo real de reportar numeros viejos como si fueran frescos. Se corrige
-- en 3.3 haciendo que 09 lea de h3.cell (para geometria/vecindad) y deje de
-- depender de esta tabla.

DELETE FROM feat.h3_population
WHERE metodo = 'edificios'
  AND snapshot_id = :snapshot_id;

INSERT INTO feat.h3_population (h3_index, snapshot_id, metodo, poblacion, edificios)
SELECT
    b.h3_index,
    :snapshot_id,
    'edificios',
    SUM(b.poblacion_estimada),
    COUNT(*)
FROM overture.buildings b
WHERE b.apto_dasimetrico
  AND b.poblacion_estimada IS NOT NULL
  AND b.h3_index IS NOT NULL
GROUP BY b.h3_index;

ANALYZE feat.h3_population;
