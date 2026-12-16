-- 06 (h3) - feat.v_h3_census_derivado: porcentajes y agregados derivados
-- sobre feat.h3_census, para no repetir estas cuentas en cada consumidor
-- (QGIS, reportes, notebooks).
--
-- Vista pura (CREATE OR REPLACE, sin parametros): no depende de que
-- feat.h3_census ya tenga datos, solo de que exista el esquema -- mismo
-- criterio que feat.v_h3_population_r9/_r8 (etl/h3/04_rollups.sql).
--
-- SELECT c.* (no columna por columna): con 98 columnas _est activas, listar
-- cada una a mano en este SELECT solo para pasarla sin tocar no aporta nada
-- -- agrega mantenimiento (hay que volver a esta vista cada vez que se
-- activa una variable nueva en feat.h3_census) sin ningun beneficio real (no
-- hay renombre ni transformacion en el passthrough). c.* la mantiene
-- automaticamente sincronizada con el DDL de feat.h3_census.
--
-- Grupo D calculado aca, no en feat.h3_census (D6, docs/METODOLOGIA.md):
--   p_a17_est = suma de los 4 tramos finos 0-17 ya presentes en la tabla.
--   p_18a_est = suma de los 4 tramos finos 18+ ya presentes.
--   personas_por_hogar = p_total_est / h_total_est -- la derivacion de
--               h_totpers (h_totpers NO es un conteo, es tamanio medio de
--               hogar; no se distribuye como aditiva, se deriva aca).
--
-- Porcentajes: todos con NULLIF en el denominador (division por cero ->
-- NULL, nunca error ni 0 enganoso). Cada uno documenta explicitamente
-- contra que universo normaliza -- normalizar mal (ej. tasa de desempleo
-- contra poblacion total en vez de poblacion activa) da un numero que
-- "corre" pero esta conceptualmente mal.
--
-- pct_65mas: usa p65_total_est, la variable exacta de INDEC para 65+ (no una
-- aproximacion con los tramos 55-69/70+ de esta misma tabla, que no cortan
-- en 65 -- ver la nota de p65_total_est en database/models/feat.py).
CREATE OR REPLACE VIEW feat.v_h3_census_derivado AS
SELECT
    c.*,

    -- agregados de edad (grupo D, derivados de los tramos finos)
    (c.p_0a3_est + c.p_4a5_est + c.p_6a12_est + c.p_13a17_est)      AS p_a17_est,
    (c.p_18a29_est + c.p_30a54_est + c.p_55a69_est + c.p_70a_est)  AS p_18a_est,

    -- tamanio medio de hogar (derivacion de h_totpers)
    c.p_total_est / NULLIF(c.h_total_est, 0)                       AS personas_por_hogar,

    -- porcentajes sobre hogares (universo: h_total_est)
    100.0 * c.h_nbi_est      / NULLIF(c.h_total_est, 0)  AS pct_nbi,
    100.0 * c.h_hacinami_est / NULLIF(c.h_total_est, 0)  AS pct_hacinamiento,
    100.0 * c.h_inquilin_est / NULLIF(c.h_total_est, 0)  AS pct_inquilinos,
    100.0 * c.h_propieta_est / NULLIF(c.h_total_est, 0)  AS pct_propietarios,
    100.0 * c.h_computad_est / NULLIF(c.h_total_est, 0)  AS pct_computadora,

    -- porcentajes de educacion sobre poblacion 18+ (universo correcto para
    -- "nivel educativo alcanzado" -- normalizar contra p_total_est
    -- subestimaria el porcentaje, mezclando menores en el denominador)
    100.0 * c.p18a_secun_est / NULLIF(c.p_18a29_est + c.p_30a54_est + c.p_55a69_est + c.p_70a_est, 0) AS pct_secundario_18a,
    100.0 * c.p18a_unive_est / NULLIF(c.p_18a29_est + c.p_30a54_est + c.p_55a69_est + c.p_70a_est, 0) AS pct_universitario_18a,

    -- tasa de desempleo: universo correcto es poblacion economicamente
    -- activa (employed + unemployed), NO poblacion total -- es la
    -- definicion estandar de la tasa (ver censo2022_radio.active, grupo D,
    -- derivable = employed + unemployed)
    100.0 * c.unemployed_est / NULLIF(c.employed_est + c.unemployed_est, 0) AS pct_desempleo,

    -- poblacion 65+ -- EXACTA con p65_total_est, no aproximada
    100.0 * c.p65_total_est / NULLIF(c.p_total_est, 0) AS pct_65mas

FROM feat.h3_census c;
