Primera versión pública de **Del radio censal al edificio**: población de Mar del Plata
(General Pueyrredón) estimada por edificio y por celda H3 con Overture Maps,
GlobalBuildingAtlas y el Censo 2022 del INDEC. Presentado en el Overture Maps
Argentina Community Meetup 2026 (Tandil, 11 de septiembre de 2026).

Mapa interactivo: https://overturemaps-ar-community.github.io/del-radio-censal-al-edificio/

## Archivos adjuntos

| Archivo | Contenido | SHA-256 |
|---|---|---|
| `datos_entrada_v1.0.zip` | Datos de entrada del pipeline: shapefiles del INDEC recortados al partido, edificios y lugares de Overture (release `2026-07-22.0`, que ya no se puede descargar de la fuente) y edificios con altura de GlobalBuildingAtlas. Lo baja `scripts/descargar_datos.sh`. | `9d27e3e99b38a73e3d8137ccc9446f91f50f2addd9e60c155c1e69b26b08c234` |
| `visor_datos_v1.0.zip` | Capas del mapa interactivo (PMTiles y JSON), generadas con `make web`. Las usa el workflow de GitHub Pages. | `623083c0687dc6272da1e834827a675d345faf425ba99a738e12192ca2f7bb8b` |

## Resultados del build

- 660.569 habitantes del Censo 2022 repartidos en 427.603 edificios residenciales.
- 474.521 edificios: 424.199 de Overture y 50.322 agregados desde GBA.
- 25.083 celdas H3 de resolución 10 con población; conservación de masa del 99,96 %.
- 98 variables del censo estimadas por celda.

Todas las cifras: `docs/METRICAS.md`. Límites del método: `docs/LIMITACIONES.md`.

## Licencias

Código: MIT. Datos: ODbL 1.0 (edificios de Overture) y **CC BY-NC 4.0, uso no
comercial** (alturas y edificios de GlobalBuildingAtlas). Detalle y atribución:
`DATA_LICENSE.md`.
