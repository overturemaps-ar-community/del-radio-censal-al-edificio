# web/vendor

Bibliotecas de terceros copiadas tal cual desde npm, con versión fija, para que
el visor no dependa de un CDN y funcione también sin conexión.

| Archivo | Paquete | Versión | Licencia |
|---|---|---|---|
| `maplibre-gl.mjs`, `maplibre-gl-worker.mjs`, `maplibre-gl.css` | [maplibre-gl](https://github.com/maplibre/maplibre-gl-js) | 6.22.0 | BSD-3-Clause (`LICENSE-maplibre-gl.txt`) |
| `pmtiles.js` | [pmtiles](https://github.com/protomaps/PMTiles) | 4.5.0 | BSD-3-Clause (`LICENSE-pmtiles.txt`) |

Para actualizar: `npm pack maplibre-gl@<versión> pmtiles@<versión>`, copiar los
mismos archivos de `package/dist/` y cambiar las versiones de esta tabla.
