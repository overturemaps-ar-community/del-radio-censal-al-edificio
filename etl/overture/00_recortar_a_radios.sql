-- 00 (overture) - Recorte de un area de bbox a sus radios.
--
-- Solo corre con un area pedida por bbox (Area.radios no vacio, ver
-- etl/run_pipeline.py). Overture y GBA se descargan con un rectangulo que
-- cubre los radios elegidos, pero esos radios no llenan el rectangulo: en el
-- centro de Mar del Plata, solo el 53 % de los edificios descargados cae
-- adentro. Los de afuera no reciben poblacion (no estan en ningun radio
-- cargado) pero inflarian los conteos y se exportarian al visor.
--
-- Se borran los edificios de Overture, los lugares y los edificios de GBA que
-- no tocan ningun radio cargado ensanchado :margen_m, que es la tolerancia de
-- cruce lugar-edificio (config.POI_MATCH_TOLERANCE_M): un lugar a esa
-- distancia de un edificio del area todavia lo puede marcar. Un edificio
-- partido por el borde de un radio queda, porque lo toca. Con un margen
-- mayor (100 m) quedaba un anillo de edificios fuera de todo radio: aptos,
-- pero sin poblacion. GBA se recorta antes de la conflation (gba/01), para
-- que no agregue edificios de afuera.
--
-- Corre antes de cualquier otro paso y se puede repetir: un segundo recorte no
-- borra nada.

DROP TABLE IF EXISTS overture.area_recorte;

-- Union de los radios ensanchada, partida en pedazos chicos con indice: el
-- cruce de cientos de miles de edificios contra un solo poligono gigante
-- seria lento.
CREATE TABLE overture.area_recorte AS
SELECT ST_Subdivide(
           ST_Transform(
               ST_Buffer(ST_Transform(ST_Union(geom), :srid_metrico), :margen_m),
               4326),
           255) AS geom
FROM geo.geo_entity
WHERE type_id = 5;

CREATE INDEX ix_area_recorte_geom ON overture.area_recorte USING GIST (geom);
ANALYZE overture.area_recorte;

DO $$
DECLARE
    v_edificios integer;
    v_lugares   integer;
    v_gba       integer := 0;
BEGIN
    DELETE FROM overture.buildings b
    WHERE NOT EXISTS (
        SELECT 1 FROM overture.area_recorte a WHERE ST_Intersects(a.geom, b.geom)
    );
    GET DIAGNOSTICS v_edificios = ROW_COUNT;

    DELETE FROM overture.places p
    WHERE NOT EXISTS (
        SELECT 1 FROM overture.area_recorte a WHERE ST_Intersects(a.geom, p.geom)
    );
    GET DIAGNOSTICS v_lugares = ROW_COUNT;

    IF to_regclass('gba.buildings') IS NOT NULL THEN
        DELETE FROM gba.buildings g
        WHERE NOT EXISTS (
            SELECT 1 FROM overture.area_recorte a WHERE ST_Intersects(a.geom, g.geom)
        );
        GET DIAGNOSTICS v_gba = ROW_COUNT;
        EXECUTE 'ANALYZE gba.buildings';
    END IF;

    RAISE NOTICE 'Recorte a los radios: % edificios de Overture, % lugares y % edificios de GBA fuera del area.',
        v_edificios, v_lugares, v_gba;
END $$;

DROP TABLE overture.area_recorte;

ANALYZE overture.buildings;
ANALYZE overture.places;
