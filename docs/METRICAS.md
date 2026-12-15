# Métricas del build

Generado por `scripts/metricas.py` (`make metricas`) a partir de la base. No editar a mano.

Snapshots vigentes: `censo2022` censo2022; `gba` GlobalBuildingAtlas LoD1 (Taylor Geospatial / Source Cooperative), descarga ago-2026; `overture` 2026-07-22.0.

## Censo 2022

| Métrica | Valor |
|---|---:|
| Radios censales del partido | 1.084 |
| Población censada | 660.569 |
| Hogares | 259.623 |

## Edificios

| Métrica | Valor |
|---|---:|
| Edificios totales (Overture + faltantes de GBA) | 474.521 |
| Edificios de Overture | 424.199 |
| Edificios agregados desde GBA | 50.322 |
| Edificios con altura de GBA | 464.267 |
| Edificios aptos (residenciales presuntos) | 444.647 |
| Edificios con población asignada | 427.603 |
| Población redistribuida en edificios | 660.569,00 |

## Auditoría del filtro

| Métrica | Valor |
|---|---:|
| Edificios con área < 12 m² | 17.075 |
| Edificios con área > 500 m² | 6.429 |
| Galpones recuperados por altura (> 500 m², 3+ pisos) | 1.117 |
| Galpones recuperados que terminan aptos | 1.008 |
| Edificios con POI institucional duro | 2.191 |
| Edificios con POI de comercio de planta baja | 1.434 |
| … de esos, con más de 2 pisos (se conservan) | 350 |
| Aptos antes de la regla de comercio genérico de 1 piso | 449.058 |
| Excluidos por la regla de comercio genérico de 1 piso | 4.411 |

## Grilla H3 (res 10)

| Métrica | Valor |
|---|---:|
| Celdas H3 del partido | 154.041 |
| Área media de celda (m²) | 9.475 |
| Área mínima de celda (m²) | 9.380 |
| Área máxima de celda (m²) | 9.562 |
| Pares de vecinos (k = 0, 1, 2) | 2.908.213 |
| Celdas con población (método por edificios) | 25.083 |
| Población en la grilla (método por edificios) | 660.324,94 |
| Conservación de masa, método por edificios (%) | 99,96 % |
| Celdas con población (método censal) | 153.859 |
| Población en la grilla (método censal) | 659.076,03 |
| Conservación de masa, método censal (%) | 99,77 % |

## Features por celda

| Métrica | Valor |
|---|---:|
| Variables censales estimadas por celda | 98 |
| Celdas en feat.h3_census | 25.083 |
| POIs agregados en feat.h3_pois | 18.617 |
| Celdas en mart.h3_features | 26.924 |

## Cobertura de indicadores (radios con dato)

| Métrica | Valor |
|---|---:|
| Hogares | 1.084 |
| Personas | 1.084 |
| Uso de transporte | 766 |
| Estratificación socioeconómica | 823 |
| Entorno urbano | 823 |
