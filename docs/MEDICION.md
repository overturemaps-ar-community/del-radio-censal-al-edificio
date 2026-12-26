# Medición del procesamiento por bbox (etapa 6)

Generado por `python scripts/medicion.py juntar` a partir de las corridas de
`process-area.yml` en GitHub Actions (runner de 4 CPU y 16 GB).

| Corrida | km² pedidos | km² efectivos | Radios | Habitantes | Edificios | Estado | Total (min) | Overture (s) | GBA (s) | Pipeline (s) | Visor (s) | Visor (MB) | Bases (MB) | Mem. Postgres (MB) | Mem. Python (MB) | Disco (MB) |
|---|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| medicion-densa-25 | 25 | 34,4 | 1.134 | 855.385 | — | fallo en verify | 5,5 | 108,8 | 126,6 | 75,4 | — | — | 694 | 2.075 | 456 | 1.971 |
| medicion-densa-50 | 50 | 68,1 | 1.679 | 1.286.899 | — | fallo en verify | 4,4 | 45,5 | 63,1 | 135,0 | — | — | 1.087 | 2.520 | 439 | 2.401 |
| medicion-densa-100 | 100 | 110,4 | 2.321 | 1.797.358 | — | fallo en pipeline | 8,6 | 141,9 | 173,3 | 178,9 | — | — | 1.510 | 2.957 | 454 | 2.848 |
| medicion-intermedia-25 | 25 | 49,9 | 280 | 176.186 | 141.155 | ok | 3,9 | 55,4 | 64,9 | 86,7 | 8,8 | 11,6 | 924 | 2.339 | 417 | 2.218 |
| medicion-intermedia-50 | 50 | 112,6 | 369 | 255.317 | 213.569 | ok | 5,9 | 83,8 | 106,0 | 130,6 | 15,6 | 17,2 | 1.327 | 2.764 | 517 | 2.632 |
| medicion-intermedia-100 | 100 | 295,5 | 423 | 296.606 | 256.514 | ok | 8,8 | 138,1 | 174,3 | 176,0 | 20,1 | 24,4 | 1.625 | 3.085 | 616 | 2.944 |
| medicion-rural-25 | 25 | 371,9 | 2 | 172 | 1.808 | ok | 4,0 | 98,2 | 121,3 | 14,3 | 1,2 | 0,4 | 207 | 999 | 447 | 771 |
| medicion-rural-50 | 50 | 371,9 | 2 | 172 | 1.808 | ok | 5,6 | 135,1 | 169,9 | 21,2 | 2,0 | 0,7 | 206 | 1.000 | 446 | 784 |
| medicion-rural-100 | 100 | 1.234,6 | 5 | 678 | 3.756 | ok | 6,7 | 140,4 | 175,4 | 69,2 | 2,0 | 1,3 | 507 | 2.546 | 435 | 1.755 |

Categorías de lugares sin clasificar en las 9 corridas: 44 (detalle en `data/medicion/categorias_sin_clasificar.csv`).
