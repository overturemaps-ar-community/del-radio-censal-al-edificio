-- 09 (h3) - feat.h3_buildings: estadisticas del stock edilicio por celda H3
-- y snapshot.
--
-- Ver docs/ARQUITECTURA_H3.md, seccion 3 (modelo de datos). Tercera pata de
-- la capa de features por celda (junto a feat.h3_population/h3_census y
-- feat.h3_pois): responde "como es el parque edilicio" -- cuantos edificios
-- hay, que tan grandes, cuantos pisos, de donde salio el dato de altura.
-- Ninguna tabla existente responde esto por celda; solo existe a nivel de
-- fila individual en overture.buildings. Ver el docstring de H3Buildings en
-- database/models/feat.py para el detalle completo de cada decision.
--
-- Columnas fuente/altura_gba_m/pisos_estimados solo existen si
-- config.USAR_GBA=True corrio alguna vez (las crean
-- etl/gba/01_conflation_faltantes.sql / 02_cruzar_altura_gba.sql, pasos
-- condicionados a ese flag). Se declaran aca con ALTER TABLE ... ADD COLUMN
-- IF NOT EXISTS -- mismo patron defensivo que usa 01_area_y_filtro_ruido.sql
-- para pisos_estimados -- para que este paso no rompa si algun dia corriera
-- con USAR_GBA=False (en ese caso los tres quedan en su default: fuente
-- inexistente para todos los edificios = 'overture' implicito no aplica
-- porque la columna ni se crea con conflation, asi que se agrega aca con
-- DEFAULT 'overture' explicito; altura_gba_m/pisos_estimados quedan NULL,
-- que es exactamente "sin dato" en ese escenario).
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS fuente text DEFAULT 'overture';
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS altura_gba_m double precision;
ALTER TABLE overture.buildings ADD COLUMN IF NOT EXISTS pisos_estimados integer;

DELETE FROM feat.h3_buildings
WHERE snapshot_id = :snapshot_id;

INSERT INTO feat.h3_buildings (
    h3_index, snapshot_id, n_edificios, n_aptos,
    area_total_m2, area_media_m2, pisos_medio, pisos_max,
    pct_con_altura_gba, pct_fuente_gba
)
SELECT
    b.h3_index,
    :snapshot_id,
    COUNT(*)                                                    AS n_edificios,
    COUNT(*) FILTER (WHERE b.apto_dasimetrico)                  AS n_aptos,
    SUM(b.area_m2)                                               AS area_total_m2,
    AVG(b.area_m2)                                               AS area_media_m2,
    AVG(COALESCE(b.pisos_estimados, 1))                          AS pisos_medio,
    MAX(COALESCE(b.pisos_estimados, 1))                          AS pisos_max,
    100.0 * COUNT(*) FILTER (WHERE b.altura_gba_m IS NOT NULL)
        / COUNT(*)                                               AS pct_con_altura_gba,
    100.0 * COUNT(*) FILTER (WHERE b.fuente = 'gba')
        / COUNT(*)                                               AS pct_fuente_gba
FROM overture.buildings b
WHERE b.h3_index IS NOT NULL
GROUP BY b.h3_index;

CREATE INDEX IF NOT EXISTS ix_feat_h3_buildings_n_aptos
    ON feat.h3_buildings (n_aptos);

ANALYZE feat.h3_buildings;
