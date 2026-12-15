-- 11 (h3) - h3.cell_neighbor: topologia de vecindad entre celdas, dentro del
-- dominio materializado de h3.cell.
--
-- Infraestructura GENERICA -- ningun feature de vecindad especifico
-- (poblacion de vecinos, POIs de vecinos, competencia) se calcula aca. Ver
-- el docstring completo de CellNeighbor en database/models/h3.py para la
-- justificacion detallada de cada decision (k soportados, dominio, ausencia
-- de snapshot_id). Este comentario cubre solo la mecanica del paso SQL en
-- si.
--
-- FUNCION H3 USADA: h3_grid_disk_distances(origin, k) -- confirmada
-- disponible en esta instalacion de h3-pg (via pg_proc) antes de escribir
-- este archivo. Devuelve, en una sola llamada, TODAS las celdas dentro de
-- distancia k del origen junto con su distancia exacta (0, 1, ..., k) --
-- evita tener que llamar por separado a h3_grid_ring_unsafe() por cada nivel
-- y despues unir los resultados. Requiere castear h3_index (almacenado como
-- bigint en h3.cell, ver D3 de ARQUITECTURA_H3.md) a el tipo `h3index` de la
-- extension -- no hay cast implicito, confirmado con una query real antes de
-- escribir este INSERT.
--
-- K_MAXIMO = 2 (ver el docstring de CellNeighbor para la justificacion
-- completa de por que 2 y no otro numero). Si en el futuro hace falta un
-- nivel mas, es UN NUMERO que cambiar aca (y en el CHECK CONSTRAINT del
-- modelo, database/models/h3.py) -- no un rediseno de la tabla ni del paso.
--
-- DOMINIO: el JOIN final contra h3.cell descarta cualquier vecino candidato
-- que h3_grid_disk_distances() devuelve pero que NO esta materializado en
-- h3.cell (celdas de borde del departamento) -- mismo criterio de integridad
-- ya aplicado en toda la asignacion de h3_index ("Decision de diseno:
-- integridad sobre asignacion total", docs/ARQUITECTURA_H3.md). No se
-- inserta ninguna celda nueva en h3.cell desde este archivo.
--
-- RECOMPUTE COMPLETO EN CADA CORRIDA (no incremental por "WHERE NOT EXISTS"):
-- decision deliberada, distinta del patron incremental de
-- 03_asignar_h3_index.sql. Motivo: si el dominio de h3.cell creciera en el
-- futuro (mas departamentos cargados), una celda YA procesada en una corrida
-- anterior podria ganar vecinos nuevos que antes quedaban fuera del dominio
-- -- un filtro incremental que solo mira "celdas sin ninguna fila todavia en
-- cell_neighbor" nunca volveria a esas celdas viejas para completarlas. El
-- recompute completo evita ese gap de correctitud a cambio de repetir
-- trabajo cuando el dominio no cambio -- mismo trade-off que ya acepta
-- 02_cell_geo_entity.sql (tambien recomputa las 154.041 celdas completas en
-- cada corrida, por el mismo motivo: la fuente de la que depende podria
-- cambiar). `ON CONFLICT DO NOTHING` hace que ese recompute sea barato en el
-- caso comun (nada cambio -> 0 filas nuevas insertadas).
--
-- IDEMPOTENCIA: la relacion (h3_index, k, neighbor_h3_index) es una funcion
-- PURA de la topologia H3 -- para un mismo par de indices a una resolucion
-- fija, "estan a distancia k" no puede cambiar de valor (a diferencia de
-- h3.cell_geo_entity.fraccion_area, que SI podria cambiar si se recarga la
-- geometria de un radio -- por eso ese archivo usa DO UPDATE y este usa DO
-- NOTHING). Nunca DROP TABLE.

INSERT INTO h3.cell_neighbor (h3_index, k, neighbor_h3_index)
SELECT
    c.h3_index,
    nd.distance,
    nd.index::bigint AS neighbor_h3_index
FROM h3.cell c
CROSS JOIN LATERAL h3_grid_disk_distances(c.h3_index::h3index, 2) AS nd
JOIN h3.cell cn ON cn.h3_index = nd.index::bigint
ON CONFLICT (h3_index, k, neighbor_h3_index) DO NOTHING;

ANALYZE h3.cell_neighbor;
