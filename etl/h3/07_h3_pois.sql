-- 07 (h3) - feat.h3_pois: POIs de overture.places agregados por celda H3 x
-- categoria, formato LARGO.
--
-- Ver docs/ARQUITECTURA_H3.md D5 y seccion 3.5. Formato largo (una fila por
-- (h3_index, categoria)), no ancho: el set de categorias de Places es
-- abierto y creciente (713 categorias distintas en Mar del Plata, y cada
-- release de Overture puede traer mas) -- una categoria nueva tiene que ser
-- una FILA en esta tabla, no un ALTER TABLE. El pivot ancho por grupo de
-- negocio (poi_count_retail, poi_count_gastronomia, poi_count_salud,
-- diversidad de Shannon) se genera en mart.v_h3_poi_features
-- (etl/h3/08_mart_poi_features.sql), leyendo dim.poi_category.grupo -- este
-- paso no conoce grupos de negocio, solo agrega geometria de POIs por
-- categoria real.
--
-- Dos filtros en el WHERE, cada uno con su propio motivo (no confundir):
--
-- 1) h3_index IS NOT NULL: excluye los POIs cuyo punto cae fuera de la
--    cobertura real de h3.cell -- mismo criterio de integridad-sobre-
--    asignacion-total ya aplicado a los edificios (ver "Decision de diseno:
--    integridad sobre asignacion total", docs/ARQUITECTURA_H3.md) y
--    replicado por h3.cell_radio_share y 06_grilla_hexagonal_poblacion.sql.
--    De los 19.639 POIs de overture.places en Mar del Plata, 19.369 tienen
--    h3_index asignado.
--
-- 2) category_primary IS NOT NULL: excluye los POIs sin categoria (765 de
--    19.639, ~3,9%). No pueden tener fila en dim.poi_category (NULL no es
--    una PK valida, ver el docstring de PoiCategory en
--    database/models/dim.py) y por lo tanto tampoco aportan informacion de
--    categoria aca.
--
-- snapshot_id: el snapshot VIGENTE DE 'OVERTURE', no el de 'censo2022' --
-- esta tabla depende exclusivamente de overture.places (h3_index,
-- category_primary), no del censo. Mismo criterio que h3.cell_radio_share --
-- cada tabla de features depende de un dataset de snapshot distinto, no
-- asumir que comparten uno solo.
--
-- DELETE scoped a snapshot_id (no DROP): mismo invariante de no-DROP que el
-- resto del pipeline de features (seccion 4 de ARQUITECTURA_H3.md) -- esta
-- tabla tiene snapshot_id en la PK igual que feat.h3_population/
-- h3.cell_radio_share. Las filas de snapshots que dejan de ser vigentes las
-- borra etl/h3/12_purgar_snapshots_no_vigentes.sql al final del pipeline.
--
-- :snapshot_id lo inyecta etl/run_pipeline.py -- mismo snapshot_id_overture
-- que ya reciben 06_grilla_hexagonal_poblacion.sql y 05_cell_radio_share.sql.

DELETE FROM feat.h3_pois
WHERE snapshot_id = :snapshot_id;

INSERT INTO feat.h3_pois (h3_index, snapshot_id, category_primary, n)
SELECT
    p.h3_index,
    :snapshot_id,
    p.category_primary,
    COUNT(*) AS n
FROM overture.places p
WHERE p.h3_index IS NOT NULL
  AND p.category_primary IS NOT NULL
GROUP BY p.h3_index, p.category_primary;

ANALYZE feat.h3_pois;
