-- 10 (h3) - mart.h3_features: tabla de features unificada por celda H3,
-- vista materializada.
--
-- Ver docs/ARQUITECTURA_H3.md seccion 3 (diagrama del modelo de datos:
-- "consumo | mart.h3_features (matview) -> QGIS / ML"). Une en una sola
-- fila por celda las cuatro familias de features construidas por separado
-- -- poblacion, censo/demografia, POIs y edificios -- para que exista una
-- capa analitica H3 coherente lista para consumo, sin que cada consumidor
-- tenga que rearmar los mismos 5 JOINs.
--
-- POR QUE VISTA MATERIALIZADA (no una vista comun como las demas de
-- etl/h3/*): las demas vistas de este proyecto (feat.v_h3_census_derivado,
-- mart.v_h3_poi_features, los rollups) son baratas de recalcular en cada
-- SELECT porque leen una sola tabla fuente. Esta une CINCO fuentes con
-- ~103+8+10+1 columnas -- materializarla evita repetir ese join costoso en
-- cada consulta de QGIS o de un notebook de analisis.
--
-- DOMINIO -- decision explicita, no la default obvia: SPARSE (union de las
-- celdas que tienen datos en CUALQUIERA de las 4 fuentes 'overture'-
-- dependientes: feat.h3_population metodo='edificios', feat.h3_census,
-- feat.h3_buildings, feat.h3_pois), NO el dominio completo de h3.cell
-- (154.041 celdas, ~83% vacias). Dos motivos:
--   1. El criterio de aceptacion del componente (docs/ROADMAP_H3.md) dice
--      literalmente "una fila por celda CON DATOS" -- no "una fila por
--      celda del departamento".
--   2. El dominio completo con celdas mayormente vacias ya esta servido,
--      con proposito distinto (necesidad de clasificacion Jenks en QGIS),
--      por las vistas de compatibilidad
--      (overture.v_grilla_hexagonal_poblacion*). mart.h3_features es para
--      analisis/ML, donde un dataset denso de 128.000 filas vacias no
--      aporta nada que esas vistas no den ya.
-- En la practica, feat.h3_population(edificios)/feat.h3_census/
-- feat.h3_buildings comparten el mismo dominio casi exacto (~25.083 celdas,
-- identico entre poblacion y censo -- "0 celdas de mas o de menos");
-- feat.h3_pois tiene un dominio mas chico y distinto (5.544 celdas con al
-- menos un POI) que puede o no solaparse. La UNION cubre ambos casos sin
-- asumir que coinciden.
--
-- poblacion_areal_censal SI se trae (LEFT JOIN, fuera del dominio base) como
-- columna de referencia/comparacion metodologica -- no amplia el dominio
-- (esa metodologia no depende de overture.buildings, tiene su propio
-- snapshot de 'censo2022' y cubre un dominio mucho mayor, 153.859 celdas)
-- pero es util tenerla al lado de poblacion_edificios para
-- contrastar ambas estimaciones en la misma fila.
--
-- SNAPSHOT: cada fuente se filtra a su snapshot vigente correspondiente
-- DENTRO de este archivo (mismo criterio que mart.v_h3_poi_features:
-- "revisar explicitamente de que dataset depende cada tabla") --
-- 'overture' para poblacion(edificios)/buildings/pois, 'censo2022' para
-- poblacion(areal_censal). feat.h3_census no se filtra por snapshot (su PK
-- es (h3_index, censo), sin snapshot_id -- mismo criterio que
-- feat.v_h3_census_derivado, que tampoco filtra: con un unico censo
-- cargado (2022) hoy, filtrar por censo no hace falta; si algun dia se
-- carga un segundo censo, hay que revisar este archivo).
--
-- CICLO DE VIDA (distinto al resto de los pasos SQL de este pipeline, que
-- son DELETE+INSERT idempotentes en cada corrida): una vista materializada
-- no se recrea en cada build -- se CREA UNA VEZ (DDL, si no existe todavia)
-- y despues se REFRESCA. El bloque DO de abajo crea la vista + el indice
-- unico (requisito de REFRESH CONCURRENTLY) solo si no existen; el
-- REFRESH MATERIALIZED VIEW CONCURRENTLY final es lo que corre en cada
-- build, sin bloquear lecturas mientras se recalcula (a diferencia de un
-- REFRESH normal, que toma un lock exclusivo).
--
-- RECREACION AUTOMATICA SI CAMBIA LA DEFINICION: etl/run_pipeline.py pasa
-- :definicion_hash = md5 de ESTE archivo. Al crear la vista se guarda como
-- COMMENT; en cada corrida, si el COMMENT no coincide (alguien edito el
-- SELECT, agrego una columna, etc.) la vista se dropea y se recrea con la
-- definicion nueva. Antes habia que hacer DROP MATERIALIZED VIEW a mano y era
-- facil olvidarlo (la vista seguia refrescandose con la definicion vieja).
-- Nada depende de mart.h3_features, asi que el DROP es seguro.
--
-- NULL vs 0 en las columnas de POI: el LEFT JOIN contra
-- mart.v_h3_poi_features (que es sparse, solo tiene fila para celdas con
-- al menos un POI) dejaria poi_count/poi_count_<grupo> en NULL para
-- cualquier celda del dominio de este mart que no tuviera NINGUN POI. Eso
-- violaria D4 (ARQUITECTURA_H3.md): el dominio de Places ya cubre TODO el
-- departamento (no es una fuente de cobertura parcial como
-- estratificacion/entorno/transporte en feat.h3_census), asi que "esta
-- celda no tiene ningun POI" es un dato genuinamente MEDIDO, no informacion
-- faltante -- tiene que ser 0, no NULL. Por eso las 15 columnas de conteo
-- llevan COALESCE(poi.<col>, 0). shannon_diversidad_grupos NO se fuerza a
-- 0: la diversidad de Shannon de un conjunto vacio de POIs no esta definida
-- matematicamente (no hay ningun p_i que calcular), asi que NULL es
-- semanticamente correcto ahi -- distinto del caso de los conteos, donde
-- 0 es un valor valido y calculable.
DO $$
DECLARE
    v_hash text := :definicion_hash;
BEGIN
    -- to_regclass (y no un cast ::regclass) para no fallar si la vista
    -- todavia no existe.
    IF to_regclass('mart.h3_features') IS NOT NULL
       AND COALESCE(obj_description(to_regclass('mart.h3_features'), 'pg_class'), '') <> v_hash THEN
        RAISE NOTICE 'mart.h3_features: la definicion cambio, se recrea la vista materializada.';
        DROP MATERIALIZED VIEW mart.h3_features;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_matviews
        WHERE schemaname = 'mart' AND matviewname = 'h3_features'
    ) THEN
        CREATE MATERIALIZED VIEW mart.h3_features AS
        WITH dominio AS (
            SELECT h3_index FROM feat.h3_population
            WHERE metodo = 'edificios'
              AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
            UNION
            SELECT h3_index FROM feat.h3_census
            UNION
            SELECT h3_index FROM feat.h3_buildings
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
            UNION
            SELECT h3_index FROM feat.h3_pois
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ),
        pop_edificios AS (
            SELECT h3_index, poblacion AS poblacion_edificios, edificios AS edificios_con_poblacion
            FROM feat.h3_population
            WHERE metodo = 'edificios'
              AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ),
        pop_censal AS (
            SELECT h3_index, poblacion AS poblacion_areal_censal
            FROM feat.h3_population
            WHERE metodo = 'areal_censal'
              AND snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'censo2022' AND es_actual)
        ),
        buildings AS (
            SELECT * FROM feat.h3_buildings
            WHERE snapshot_id = (SELECT id FROM meta.snapshot WHERE dataset = 'overture' AND es_actual)
        ),
        census AS (
            SELECT * FROM feat.h3_census
        )
        SELECT
            d.h3_index,
            cell.resolution,
            cell.area_m2 AS celda_area_m2,
            cell.parent_r9,
            cell.parent_r8,
            cell.parent_r7,

            -- poblacion
            -- COALESCE a 0 (cambio respecto a la version original): 0
            -- edificios aptos / 0 poblacion es un dato genuinamente medido
            -- (mismo criterio que ya se aplicaba a poi_count), no "sin
            -- dato" -- ver charla del 21-ago-2026 sobre hexagonos
            -- invisibles en QGIS por NULL en clasificacion Jenks.
            COALESCE(pop_edificios.poblacion_edificios, 0) AS poblacion_edificios,
            COALESCE(pop_edificios.edificios_con_poblacion, 0) AS edificios_con_poblacion,
            -- poblacion_areal_censal NO se coalescea: es la columna de
            -- contraste metodologico (censo puro, independiente de
            -- edificios) -- forzarla a 0 le haria perder su funcion de
            -- deteccion de huecos de mapeo (censo con gente, Overture sin
            -- edificios aptos ahi).
            pop_censal.poblacion_areal_censal,

            -- censo/demografia -- 103 columnas (98 _est + 5 cobertura_*)
            -- Las 98 columnas _est se fuerzan a 0 CONDICIONADAS a que este
            -- hexagono no tenga poblacion de edificios (no via COALESCE
            -- ciego): feat.h3_census tiene su propio dominio de cobertura,
            -- distinto del de poblacion por edificios, asi que "no hay fila
            -- en h3_census" y "no hay poblacion residencial en este
            -- hexagono" son dos razones distintas de ausencia de dato que
            -- no hay que mezclar bajo el mismo 0. El CASE cascadea el 0
            -- de poblacion_edificios (la fuente autoritativa del mart para
            -- este caso de uso) a la desagregacion demografica, sin
            -- inventar un 0 cuando el motivo real es cobertura censal
            -- distinta.
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_total_est END AS p_total_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.employed_est END AS employed_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.unemployed_est END AS unemployed_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.inactive_est END AS inactive_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_total_est END AS h_total_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_nbi_est END AS h_nbi_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_computad_est END AS h_computad_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_domestic_est END AS h_domestic_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_hacinami_est END AS h_hacinami_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_cadena_est END AS h_cadena_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_agua_red_est END AS h_agua_red_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_agua_viv_est END AS h_agua_viv_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_cloaca_est END AS h_cloaca_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_hoyo_est END AS h_hoyo_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_techo_est END AS h_techo_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_cielorra_est END AS h_cielorra_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_piso_est END AS h_piso_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_celular_est END AS h_celular_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_combusti_est END AS h_combusti_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_propieta_est END AS h_propieta_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_inquilin_est END AS h_inquilin_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_ni_propi_est END AS h_ni_propi_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_muj_est END AS h_jefe_muj_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_lim_est END AS h_jefe_lim_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_sol_est END AS h_jefe_sol_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_sec_est END AS h_jefe_sec_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_ter_est END AS h_jefe_ter_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_uni_est END AS h_jefe_uni_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_conyuge_est END AS h_conyuge_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_estructu_est END AS h_estructu_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_tamanio_est END AS h_tamanio_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_total_est END AS m_total_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_total_est END AS v_total_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_0a3_est END AS m_0a3_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_4a5_est END AS m_4a5_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_6a12_est END AS m_6a12_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_13a17_est END AS m_13a17_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_18a29_est END AS m_18a29_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_30a54_est END AS m_30a54_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_55a69_est END AS m_55a69_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.m_70a_est END AS m_70a_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_0a3_est END AS v_0a3_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_4a5_est END AS v_4a5_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_6a12_est END AS v_6a12_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_13a17_est END AS v_13a17_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_18a29_est END AS v_18a29_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_30a54_est END AS v_30a54_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_55a69_est END AS v_55a69_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.v_70a_est END AS v_70a_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_0a3_est END AS p_0a3_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_4a5_est END AS p_4a5_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_6a12_est END AS p_6a12_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_13a17_est END AS p_13a17_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_18a29_est END AS p_18a29_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_30a54_est END AS p_30a54_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_55a69_est END AS p_55a69_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_70a_est END AS p_70a_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_sin_i_est END AS p18a_sin_i_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_prima_est END AS p18a_prima_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_secun_est END AS p18a_secun_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_solop_est END AS p18a_solop_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_solos_est END AS p18a_solos_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_terci_est END AS p18a_terci_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p18a_unive_est END AS p18a_unive_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p0a3_asist_est END AS p0a3_asist_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p4a5_asist_est END AS p4a5_asist_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p6a12_asis_est END AS p6a12_asis_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1317_asis_est END AS p1317_asis_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1317_sin_est END AS p1317_sin_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1829_asis_est END AS p1829_asis_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1829_sin_est END AS p1829_sin_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1425_asis_est END AS p1425_asis_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1425_sin_est END AS p1425_sin_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p1425_est END AS p1425_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_cobertur_est END AS p_cobertur_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_cobert_1_est END AS p_cobert_1_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_cobert_2_est END AS p_cobert_2_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p65_jubila_est END AS p65_jubila_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p65_pensio_est END AS p65_pensio_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p65_jubi_1_est END AS p65_jubi_1_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p_pension_est END AS p_pension_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.p65_total_est END AS p65_total_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_heladera_est END AS h_heladera_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_telefono_estrat_est END AS h_telefono_estrat_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_con_est END AS h_jefe_con_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_jefe_c_1_est END AS h_jefe_c_1_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_marginal_est END AS h_marginal_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_margin_1_est END AS h_margin_1_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_construc_est END AS h_construc_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_constr_1_est END AS h_constr_1_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_transpor_est END AS h_transpor_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_paviment_est END AS h_paviment_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_alumbrad_est END AS h_alumbrad_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_telefono_entorno_est END AS h_telefono_entorno_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.h_residuos_est END AS h_residuos_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.t_train_est END AS t_train_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.t_bus_est END AS t_bus_est,
            CASE WHEN COALESCE(pop_edificios.poblacion_edificios, 0) = 0 THEN 0 ELSE census.t_subway_est END AS t_subway_est,

            -- cobertura_* NO se tocan: son metadata sobre confiabilidad de
            -- la estimacion, no cantidades de poblacion. "0% de cobertura"
            -- tiene una lectura distinta a "sin calculo de cobertura para
            -- esta celda" -- se deja NULL como en la version original.
            census.cobertura_personas,
            census.cobertura_hogares,
            census.cobertura_estratificacion,
            census.cobertura_entorno,
            census.cobertura_transporte,

            -- edificios
            buildings.n_edificios,
            buildings.n_aptos,
            buildings.area_total_m2,
            buildings.area_media_m2,
            buildings.pisos_medio,
            buildings.pisos_max,
            buildings.pct_con_altura_gba,
            buildings.pct_fuente_gba,

            -- POIs -- pivot ancho ya resuelto por mart.v_h3_poi_features.
            -- COALESCE a 0: mart.v_h3_poi_features es sparse (solo celdas
            -- con >=1 POI); una celda del dominio de este mart sin ninguna
            -- fila ahi tiene 0 POIs medidos, no "sin dato" (ver la nota de
            -- NULL vs 0 en el comentario de cabecera de este archivo).
            COALESCE(poi.poi_count, 0) AS poi_count,
            COALESCE(poi.poi_count_alojamiento, 0) AS poi_count_alojamiento,
            COALESCE(poi.poi_count_automotor, 0) AS poi_count_automotor,
            COALESCE(poi.poi_count_belleza_bienestar, 0) AS poi_count_belleza_bienestar,
            COALESCE(poi.poi_count_construccion_hogar, 0) AS poi_count_construccion_hogar,
            COALESCE(poi.poi_count_deporte, 0) AS poi_count_deporte,
            COALESCE(poi.poi_count_educacion, 0) AS poi_count_educacion,
            COALESCE(poi.poi_count_gastronomia, 0) AS poi_count_gastronomia,
            COALESCE(poi.poi_count_institucional, 0) AS poi_count_institucional,
            COALESCE(poi.poi_count_otros, 0) AS poi_count_otros,
            COALESCE(poi.poi_count_recreacion_cultura, 0) AS poi_count_recreacion_cultura,
            COALESCE(poi.poi_count_retail, 0) AS poi_count_retail,
            COALESCE(poi.poi_count_salud, 0) AS poi_count_salud,
            COALESCE(poi.poi_count_servicios_profesionales, 0) AS poi_count_servicios_profesionales,
            COALESCE(poi.poi_count_transporte_logistica, 0) AS poi_count_transporte_logistica,
            -- NO se fuerza a 0: diversidad de Shannon de un conjunto vacio
            -- de POIs no esta definida matematicamente -- NULL es correcto.
            poi.shannon_diversidad_grupos

        FROM dominio d
        JOIN h3.cell cell ON cell.h3_index = d.h3_index
        LEFT JOIN pop_edificios ON pop_edificios.h3_index = d.h3_index
        LEFT JOIN pop_censal ON pop_censal.h3_index = d.h3_index
        LEFT JOIN buildings ON buildings.h3_index = d.h3_index
        LEFT JOIN census ON census.h3_index = d.h3_index
        LEFT JOIN mart.v_h3_poi_features poi ON poi.h3_index = d.h3_index;

        CREATE UNIQUE INDEX ix_mart_h3_features_h3_index ON mart.h3_features (h3_index);
        EXECUTE format('COMMENT ON MATERIALIZED VIEW mart.h3_features IS %L', v_hash);
    END IF;
END $$;

-- Refresh sin bloquear lecturas (requiere el indice unico creado arriba).
-- Corre en cada build, a diferencia de la creacion (una sola vez).
REFRESH MATERIALIZED VIEW CONCURRENTLY mart.h3_features;
