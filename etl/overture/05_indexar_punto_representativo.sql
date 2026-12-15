-- 05 - Punto representativo de cada edificio: el ancla geometrica UNICA de
-- cada edificio, persistida con indice GIST propio.
--
-- Es el ancla geometrica UNICA de cada edificio (D10 de docs/ARQUITECTURA_H3.md):
-- es el MISMO punto que usan dos asignaciones distintas del proyecto --
-- 03_redistribucion_dasimetrica.sql lo usa para decidir en que radio censal
-- cae el edificio, y etl/h3/03_asignar_h3_index.sql lo usa para calcular su
-- h3_index. Que ambas asignaciones partan del mismo punto es una garantia
-- de coherencia: un edificio no puede terminar en el radio X pero en una
-- celda H3 de un radio distinto por haber usado un punto diferente para
-- cada calculo.
--
-- ST_PointOnSurface(geom) es el criterio elegido (en vez de, por ejemplo, el
-- centroide) porque garantiza que el punto caiga DENTRO del footprint incluso
-- en geometrias no convexas -- un centroide puede caer afuera de un edificio
-- con forma de L o de U.
--
-- Paso deliberadamente separado y liviano (una sola tabla, sin joins
-- pesados) para que corra en su propia transaccion corta: si algo falla o se
-- corta la conexion en un paso siguiente (la redistribucion dasimetrica o la
-- asignacion H3, que dependen de este punto), el ALTER TABLE de aca ya quedo
-- commiteado y no deja un lock colgado sobre overture.buildings.
--
-- Orden en etl/run_pipeline.py: despues de la conflation de GBA y de los
-- filtros, y ANTES de 03_redistribucion_dasimetrica.sql (que asigna el radio
-- con esta columna). Incremental (WHERE punto_representativo IS NULL): los
-- edificios recargados o re-agregados por la conflation llegan con NULL y
-- se calculan; los que ya lo tenian no cambian (la geometria no cambia sin
-- recargar overture.buildings).

ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS punto_representativo geometry(Point, 4326);

UPDATE overture.buildings
SET punto_representativo = ST_PointOnSurface(geom)
WHERE punto_representativo IS NULL;

CREATE INDEX IF NOT EXISTS ix_overture_buildings_punto_representativo
    ON overture.buildings USING GIST (punto_representativo);

ANALYZE overture.buildings;
