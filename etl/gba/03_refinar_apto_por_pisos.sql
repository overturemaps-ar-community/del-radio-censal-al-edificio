-- 03 (gba) - Refina apto_dasimetrico usando la altura de GBA.
--
-- Regla: un edificio con un comercio generico (no institucional/turismo/
-- industria, esos se excluyen siempre) se mantiene apto solo si tiene mas de
-- 1 piso estimado. Un local de 1 piso es casi seguro 100% comercial; uno de
-- 2+ pisos plausiblemente tiene vivienda arriba.
--
-- Edificios sin match de GBA (pisos_estimados NULL) se tratan como 1 piso
-- por defecto.
--
-- Esta regla SOLO se aplica cuando config.USAR_GBA=True (es decir, cuando
-- este archivo corre). Sin GBA, apto_dasimetrico queda tal cual lo calculo
-- etl/overture/02_join_buildings_places.sql, sin este refinamiento --
-- comportamiento identico al pipeline original sin GBA.
--
-- Orden de ejecucion (pipeline unico, etl/run_pipeline.py): corre despues de
-- etl/overture/02_join_buildings_places.sql (que ya calculo tiene_poi_generico
-- y un apto_dasimetrico base) y ANTES de
-- etl/overture/03_redistribucion_dasimetrica.sql, que corre una sola vez, ya
-- con el apto_dasimetrico final.

UPDATE overture.buildings
SET apto_dasimetrico = apto_dasimetrico
    AND NOT (tiene_poi_generico AND COALESCE(pisos_estimados, 1) = 1);

ANALYZE overture.buildings;
