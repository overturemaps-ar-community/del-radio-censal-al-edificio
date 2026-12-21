-- 04 - Vistas finales que consume QGIS: antes (coropleta uniforme), despues
-- (mapa dasimetrico) y el control de conservacion de masa poblacional.

CREATE OR REPLACE VIEW overture.v_coropleta_radios AS
SELECT
    r.id                                                  AS radio_geo_entity_id,
    r.code                                                AS radio_code,
    c.p_total                                             AS poblacion,
    ST_Area(ST_Transform(r.geom, :srid_metrico)) / 1000000.0      AS superficie_km2,
    c.p_total / NULLIF(ST_Area(ST_Transform(r.geom, :srid_metrico)) / 1000000.0, 0)
                                                          AS densidad_hab_km2,
    r.geom
FROM geo.geo_entity r
JOIN demo.censo2022_radio c ON c.radio_geo_entity_id = r.id
                            AND c.year = :censo_year
WHERE r.type_id = 5;

CREATE OR REPLACE VIEW overture.v_dasimetrico AS
SELECT
    building_id,
    radio_code,
    area_m2,
    pisos_estimados,
    peso,
    poblacion_estimada,
    poblacion_radio,
    edificios_en_radio,
    geom
FROM overture.poblacion_dasimetrica;

-- Verificacion de conservacion de masa: poblacion redistribuida vs. censo.
CREATE OR REPLACE VIEW overture.v_control_totales AS
SELECT
    (SELECT SUM(p_total) FROM demo.censo2022_radio c
      JOIN geo.geo_entity r ON r.id = c.radio_geo_entity_id
     WHERE r.type_id = 5
       AND c.year = :censo_year)                        AS poblacion_censo,
    (SELECT SUM(poblacion_estimada)
       FROM overture.poblacion_dasimetrica)            AS poblacion_redistribuida,
    (SELECT COALESCE(SUM(poblacion_no_asignada), 0)
       FROM overture.radios_sin_edificios)             AS poblacion_no_asignada,
    (SELECT COUNT(*) FROM overture.radios_sin_edificios) AS radios_sin_edificios,
    (SELECT COUNT(*) FROM overture.poblacion_dasimetrica) AS edificios_con_poblacion;
