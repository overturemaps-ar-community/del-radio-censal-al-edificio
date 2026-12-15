-- 12 (h3) - Purga de filas de snapshots que ya no son los vigentes.
--
-- Las tablas de features snapshot-scoped (PK con snapshot_id) hacen DELETE
-- scoped al snapshot que recalculan, nunca DROP (seccion 4 de
-- docs/ARQUITECTURA_H3.md). Eso es correcto para no pisar otros metodos o
-- fuentes, pero tenia un efecto lateral: cada build registra snapshots
-- nuevos (load_overture.py / load_gba.py / load_censo2022_radios.py) y las
-- filas del snapshot ANTERIOR quedaban para siempre. Con dos builds,
-- feat.h3_population ya tenia el doble de filas (357.884 en vez de 178.942).
-- Todas las vistas y verify.py filtran al snapshot vigente, asi que los
-- resultados no cambiaban, pero la base crecia en cada corrida.
--
-- Criterio: se conserva SOLO el snapshot vigente (meta.snapshot.es_actual)
-- de la fuente de la que depende cada tabla. El historial de que release se
-- cargo y cuando sigue en meta.snapshot, que NO se purga (es chica, y otras
-- tablas -- demo.censo2022_radio, overture.buildings, gba.buildings,
-- feat.h3_census -- guardan snapshot_id como trazabilidad).
--
-- Dependencias (mismas que usa run_pipeline.py al insertar):
--   feat.h3_population metodo='edificios'     -> 'overture'
--   feat.h3_population metodo='areal_censal'  -> 'censo2022'
--   h3.cell_radio_share, feat.h3_pois,
--   feat.h3_buildings                         -> 'overture'
-- feat.h3_census no se purga: su PK es (h3_index, censo), sin snapshot_id,
-- y features_censo.py ya hace DELETE + INSERT completo en cada build.
--
-- Corre al final del pipeline, despues de que todas las tablas se
-- recalcularon con el snapshot vigente. Si no hubiera snapshot vigente de
-- alguna fuente, la subconsulta da NULL y "snapshot_id <> NULL" no matchea
-- ninguna fila: no borra nada (falla segura).

DELETE FROM feat.h3_population
WHERE (metodo = 'edificios'
       AND snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual))
   OR (metodo = 'areal_censal'
       AND snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual));

DELETE FROM h3.cell_radio_share
WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual);

DELETE FROM feat.h3_pois
WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual);

DELETE FROM feat.h3_buildings
WHERE snapshot_id <> (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual);

ANALYZE feat.h3_population;
ANALYZE h3.cell_radio_share;
ANALYZE feat.h3_pois;
ANALYZE feat.h3_buildings;
