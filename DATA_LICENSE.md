# Licencias de los datos y atribución

El **código** de este repositorio se publica con licencia MIT (ver `LICENSE`).
Los **datos** no: cada fuente conserva su licencia, y las capas derivadas
heredan las condiciones de las fuentes que usan.

## Fuentes

| Fuente | Qué se usa | Licencia | Atribución |
|---|---|---|---|
| Overture Maps — edificios (release `2026-07-22.0`) | Footprints de edificios | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/): incluye datos de OpenStreetMap ([docs](https://docs.overturemaps.org/guides/buildings)) | © OpenStreetMap contributors, Overture Maps Foundation |
| Overture Maps — lugares (release `2026-07-22.0`) | POIs para clasificar el uso de los edificios y features por celda | Una licencia por registro según su fuente: [CDLA Permissive 2.0](https://cdla.dev/permissive-2-0/), o Apache 2.0 para los de Foursquare ([notas](https://docs.overturemaps.org/blog/2025/09/24/release-notes/)) | Overture Maps Foundation; Foursquare donde corresponda |
| GlobalBuildingAtlas (GBA) LoD1 | Alturas de edificios y edificios faltantes en Overture | [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): **sin uso comercial** | Zhu, X. X. et al. (2025). *GlobalBuildingAtlas: an open global and complete dataset of building polygons, heights and LoD1 3D models*. Earth System Science Data, 17, 6647–6668. https://doi.org/10.5194/essd-17-6647-2025 |
| INDEC — Censo 2022 y límites 2010 | Radios censales, población e indicadores | Datos públicos; se cita la fuente | Fuente: INDEC, Censo Nacional de Población, Hogares y Viviendas 2022 |

Ver también la [página de atribución de Overture](https://docs.overturemaps.org/attribution).

## Mapas base del visor web

El visor (`web/`) no redistribuye estos mapas: los pide en vivo a cada servicio
y muestra su atribución en el mapa.

| Mapa base | Servicio | Atribución |
|---|---|---|
| Imagen satelital | Esri World Imagery (`server.arcgisonline.com`), sujeto a los [términos de uso de Esri](https://goto.arcgisonline.com/maps/World_Imagery) | Esri, Vantor, Earthstar Geographics y la comunidad de usuarios GIS |
| Claro | [OpenFreeMap](https://openfreemap.org) (estilo Positron) | OpenFreeMap, © OpenMapTiles, datos © OpenStreetMap contributors |

## Capas derivadas

Las capas que produce este proyecto (población por edificio y por celda H3,
variables del censo por celda, edificios con altura, features de POIs) son una
base de datos derivada de los edificios de Overture, por lo que se rigen por
**ODbL 1.0**. Las que usan alturas o edificios de GBA (es decir, todas las de
la corrida por defecto, `config.USAR_GBA = True`) quedan además sujetas a
**CC BY-NC 4.0: uso no comercial**.

Al reutilizarlas, citar todas las fuentes de la tabla de arriba.

Los autores de GBA advierten que combinarlo con otros datasets puede tener
implicancias de licencia
([README de GBA](https://huggingface.co/datasets/vitrobot/GBA.LoD1/blob/main/README.md)).
Este documento describe cómo se publicaron los datos; no es asesoramiento legal.
