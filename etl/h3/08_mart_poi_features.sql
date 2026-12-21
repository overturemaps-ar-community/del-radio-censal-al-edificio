-- 08 (h3) - mart.v_h3_poi_features: vista ancha de POIs por celda, pivot por
-- grupo de negocio de dim.poi_category.
--
-- Ver docs/METODOLOGIA.md D5. feat.h3_pois es formato
-- LARGO por categoria real (713 categorias) -- esta vista pivotea a ANCHO
-- por `grupo` (14 grupos de negocio, ver dim.poi_category), que es el
-- formato que necesita QGIS para simbologia y el que tiene sentido explorar
-- visualmente. Es una VISTA, no una tabla materializada -- no hay drift que
-- gestionar (D6/D5): grupos nuevos en dim.poi_category aparecen solos en la
-- proxima consulta, sin ALTER TABLE. Si mas adelante el volumen lo
-- justifica, se puede convertir a vista materializada sin cambiar el
-- contrato de columnas.
--
-- Vista pura (CREATE OR REPLACE, sin parametros): no depende de que haya
-- datos cargados, solo del esquema -- mismo criterio que
-- feat.v_h3_population_r9/_r8 y feat.v_h3_census_derivado.
--
-- Snapshot: filtrada EXPLICITAMENTE al snapshot vigente de 'overture' dentro
-- de la vista (no expone snapshot_id como columna para que el consumidor
-- filtre). Mismo criterio que las vistas de compatibilidad
-- (overture.v_grilla_hexagonal_poblacion*): son de consumo directo en QGIS,
-- tienen que ser plug-and-play sin que el usuario tenga que saber que existe
-- meta.snapshot.
--
-- Dominio: SPARSE -- solo celdas con al menos un POI (las que ya estan en
-- feat.h3_pois para el snapshot vigente). A diferencia de las vistas de
-- compatibilidad, que rellenan el dominio completo de h3.cell con
-- COALESCE(...,0) por una necesidad puntual de QGIS (clasificacion Jenks
-- necesita ver la distribucion completa, celdas vacias incluidas), esta
-- vista no tiene ese requisito -- mismo criterio sparse que
-- feat.h3_population/feat.h3_census.
--
-- NULL vs 0 en los poi_count_<grupo>: a diferencia de feat.h3_census (donde
-- NULL significa "variable no aplica o sin dato", D4 de docs/METODOLOGIA.md),
-- aca CADA poi_count_<grupo> se COALESCE a 0 -- el dominio de esta vista ya
-- filtra a celdas con al menos un POI, asi que "0 POIs de subgrupo retail en
-- esta celda" es un dato genuinamente medido (no ausente), igual que
-- cualquier otro grupo con cero ocurrencias en esa celda especifica.
--
-- Diversidad de Shannon sobre grupos (shannon_diversidad_grupos): mide que
-- tan mezclada esta la oferta de POIs de una celda entre los 14 grupos de
-- negocio (0 = toda la oferta es de un solo grupo; mayor valor = mas
-- repartida entre grupos distintos). Formula estandar:
--   H = -SUM_grupos( p_i * ln(p_i) )   con p_i = poi_count_grupo_i / poi_count
-- Calculada sobre la distribucion real de grupos presentes en cada celda
-- (feat_por_grupo mas abajo), no sobre los 14 grupos siempre -- una celda
-- con POIs de un solo grupo tiene H=0 exacto (ln(1)=0), sin terminos
-- artificiales de p_i=0 que romperian ln(0).

CREATE OR REPLACE VIEW mart.v_h3_poi_features AS
WITH base AS (
    -- Une feat.h3_pois (largo, por categoria real) con dim.poi_category
    -- (grupo/subgrupo), filtrado al snapshot vigente de 'overture' una
    -- unica vez -- todo lo que sigue parte de esta misma base, para no
    -- correr el riesgo de que dos sub-consultas resuelvan el snapshot
    -- vigente en instantes distintos si meta.snapshot cambiara entre medio.
    --
    -- LEFT JOIN + 'otros': una categoria que todavia no esta en
    -- dim.poi_category (un release nuevo de Overture puede traer
    -- taxonomias nuevas) se cuenta en poi_count_otros en lugar de perderse.
    -- scripts/verify.py lista esas categorias para clasificarlas.
    SELECT hp.h3_index, hp.n, COALESCE(c.grupo, 'otros') AS grupo, c.subgrupo
    FROM feat.h3_pois hp
    LEFT JOIN dim.poi_category c ON c.category_primary = hp.category_primary
    WHERE hp.snapshot_id = (
        SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual
    )
),
por_grupo AS (
    -- Un renglon por (celda, grupo) -- insumo tanto del pivot ancho como
    -- del calculo de diversidad de Shannon.
    SELECT h3_index, grupo, SUM(n) AS n_grupo
    FROM base
    GROUP BY h3_index, grupo
),
totales AS (
    SELECT h3_index, SUM(n_grupo) AS poi_count
    FROM por_grupo
    GROUP BY h3_index
),
diversidad AS (
    SELECT pg.h3_index,
           -SUM(
               (pg.n_grupo::double precision / t.poi_count)
               * ln(pg.n_grupo::double precision / t.poi_count)
           ) AS shannon_diversidad_grupos
    FROM por_grupo pg
    JOIN totales t ON t.h3_index = pg.h3_index
    GROUP BY pg.h3_index
),
pivot AS (
    SELECT
        h3_index,
        SUM(n_grupo)                                            AS poi_count,
        SUM(n_grupo) FILTER (WHERE grupo = 'alojamiento')        AS poi_count_alojamiento,
        SUM(n_grupo) FILTER (WHERE grupo = 'automotor')          AS poi_count_automotor,
        SUM(n_grupo) FILTER (WHERE grupo = 'belleza_bienestar')  AS poi_count_belleza_bienestar,
        SUM(n_grupo) FILTER (WHERE grupo = 'construccion_hogar') AS poi_count_construccion_hogar,
        SUM(n_grupo) FILTER (WHERE grupo = 'deporte')            AS poi_count_deporte,
        SUM(n_grupo) FILTER (WHERE grupo = 'educacion')          AS poi_count_educacion,
        SUM(n_grupo) FILTER (WHERE grupo = 'gastronomia')        AS poi_count_gastronomia,
        SUM(n_grupo) FILTER (WHERE grupo = 'institucional')      AS poi_count_institucional,
        SUM(n_grupo) FILTER (WHERE grupo = 'otros')              AS poi_count_otros,
        SUM(n_grupo) FILTER (WHERE grupo = 'recreacion_cultura') AS poi_count_recreacion_cultura,
        SUM(n_grupo) FILTER (WHERE grupo = 'retail')             AS poi_count_retail,
        SUM(n_grupo) FILTER (WHERE grupo = 'salud')              AS poi_count_salud,
        SUM(n_grupo) FILTER (WHERE grupo = 'servicios_profesionales') AS poi_count_servicios_profesionales,
        SUM(n_grupo) FILTER (WHERE grupo = 'transporte_logistica')    AS poi_count_transporte_logistica
    FROM por_grupo
    GROUP BY h3_index
)
SELECT
    p.h3_index,
    p.poi_count,
    COALESCE(p.poi_count_alojamiento, 0)            AS poi_count_alojamiento,
    COALESCE(p.poi_count_automotor, 0)              AS poi_count_automotor,
    COALESCE(p.poi_count_belleza_bienestar, 0)      AS poi_count_belleza_bienestar,
    COALESCE(p.poi_count_construccion_hogar, 0)     AS poi_count_construccion_hogar,
    COALESCE(p.poi_count_deporte, 0)                AS poi_count_deporte,
    COALESCE(p.poi_count_educacion, 0)              AS poi_count_educacion,
    COALESCE(p.poi_count_gastronomia, 0)            AS poi_count_gastronomia,
    COALESCE(p.poi_count_institucional, 0)          AS poi_count_institucional,
    COALESCE(p.poi_count_otros, 0)                  AS poi_count_otros,
    COALESCE(p.poi_count_recreacion_cultura, 0)     AS poi_count_recreacion_cultura,
    COALESCE(p.poi_count_retail, 0)                 AS poi_count_retail,
    COALESCE(p.poi_count_salud, 0)                  AS poi_count_salud,
    COALESCE(p.poi_count_servicios_profesionales, 0) AS poi_count_servicios_profesionales,
    COALESCE(p.poi_count_transporte_logistica, 0)   AS poi_count_transporte_logistica,
    d.shannon_diversidad_grupos
FROM pivot p
LEFT JOIN diversidad d ON d.h3_index = p.h3_index;
