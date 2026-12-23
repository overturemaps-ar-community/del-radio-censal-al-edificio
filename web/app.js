// Visor de "Del radio censal al edificio".
// Lee las capas en PMTiles de data/ (generadas con `make web`) y las dibuja con
// MapLibre. No usa ningun servidor propio: es un sitio estatico.
//
// ?datos=<carpeta> lee los datos de otra carpeta o URL (por ejemplo el
// resultado de process_area.py: ?datos=/results/<slug>/web/, con
// scripts/servir_web.py). Si resumen.json trae un bbox, el mapa abre ahi.

import {
  Map, Popup, NavigationControl, ScaleControl, AttributionControl, addProtocol,
} from './vendor/maplibre-gl.mjs';

const REPO = 'https://github.com/JoaquinDiLorenzo/del-radio-censal-al-edificio';

// Mapas base. La imagen satelital es World Imagery de Esri (teselas raster);
// el mapa claro es de OpenFreeMap (datos de OpenStreetMap). Ninguno pide clave.
const ATRIBUCION_ESRI = 'Imágenes: Esri, Vantor, Earthstar Geographics y la comunidad de usuarios GIS';
const MAPAS_BASE = {
  satelite: {
    version: 8,
    sources: {
      esri: {
        type: 'raster',
        tiles: ['https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'],
        tileSize: 256,
        maxzoom: 19,
        attribution: ATRIBUCION_ESRI,
      },
    },
    layers: [{ id: 'satelite', type: 'raster', source: 'esri' }],
  },
  claro: 'https://tiles.openfreemap.org/styles/positron',
};

// Rampa secuencial de un solo tono (claro = poco, oscuro = mucho).
const RAMPA = ['#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e'];
const SIN_DATO = '#d9d9d9';
const POCOS_HAB = '#efefef';
const NO_RESIDENCIAL = '#c8c8c8';
const COLOR_POI = '#f47230';
const COLOR_LIMITE_RADIO = '#e24d8b';

const nf = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat('es-AR', { maximumFractionDigits: 1 });
const $ = (id) => document.getElementById(id);

$('link-repo').href = REPO;
$('link-limites').href = `${REPO}/blob/main/docs/LIMITACIONES.md`;
$('link-licencias').href = `${REPO}/blob/main/DATA_LICENSE.md`;

const protocolo = new pmtiles.Protocol();
addProtocol('pmtiles', protocolo.tile);
const DATOS = new URL(new URLSearchParams(location.search).get('datos') ?? 'data/', location.href);
if (!DATOS.pathname.endsWith('/')) DATOS.pathname += '/';
const datos = (ruta) => new URL(ruta, DATOS).href;
const fuente = (nombre) => `pmtiles://${datos(`${nombre}.pmtiles`)}`;

// ---------------------------------------------------------------- datos
let catalogo, resumen;
try {
  [catalogo, resumen] = await Promise.all([
    fetch(datos('variables.json')).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }),
    fetch(datos('resumen.json')).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }),
  ]);
} catch (err) {
  // La ruta sale de la URL (?datos=): va como texto, nunca como HTML.
  const aviso = document.createElement('p');
  aviso.className = 'aviso';
  aviso.textContent = `No se encontraron los datos del visor en ${DATOS.href}. Generarlos con make web o process_area.py.`;
  $('leyendas').replaceChildren(aviso);
  throw err;
}

// Un resultado de process_area.py trae el lugar: reemplaza el texto de Mar del
// Plata de index.html (los datos de la v1.0 no lo traen y queda como esta).
if (resumen.lugar) {
  $('subtitulo').textContent = `Población de ${resumen.lugar} estimada por edificio y por celda H3, en el área elegida.`;
  document.title = `Del radio censal al edificio — ${resumen.lugar}`;
}

$('resumen').textContent =
  (resumen.bbox
    ? `${nf.format(resumen.poblacion)} habitantes estimados dentro del área elegida, repartidos en `
    : `${nf.format(resumen.poblacion)} habitantes del Censo 2022 repartidos en `) +
  `${nf.format(resumen.edificios_con_pob)} edificios y ${nf.format(resumen.celdas_con_pob)} celdas H3 de resolución 10. ` +
  `Edificios y lugares: Overture ${resumen.overture}.`;

// Capas que trae este resultado: un area sin lugares (o sin edificios) no
// tiene ese PMTiles. Los datos de la v1.0 no traen la lista: estan todas.
const CAPAS_DATOS = resumen.capas ?? ['radios', 'celdas', 'celdas_censal', 'edificios', 'pois'];
const hayCapa = (nombre) => CAPAS_DATOS.includes(nombre);
if (!hayCapa('pois')) $('ver-pois').disabled = true;
if (!hayCapa('edificios')) $('ver-edificios').disabled = true;

const variables = new globalThis.Map();
for (const v of catalogo.porcentajes) variables.set(v.col, { ...v, tipo: 'pct' });
for (const v of catalogo.conteos) variables.set(v.col, { ...v, tipo: 'conteo' });

// Selector de variables: porcentajes primero, despues los conteos por tabla.
{
  const sel = $('variable');
  const grupoPct = document.createElement('optgroup');
  grupoPct.label = 'Porcentajes por celda';
  for (const v of catalogo.porcentajes) grupoPct.append(new Option(v.label, v.col));
  sel.append(grupoPct);
  const grupos = new globalThis.Map();
  for (const v of catalogo.conteos) {
    if (!grupos.has(v.grupo)) {
      const og = document.createElement('optgroup');
      og.label = `${v.grupo} (estimados por celda)`;
      grupos.set(v.grupo, og);
      sel.append(og);
    }
    grupos.get(v.grupo).append(new Option(v.label, v.col));
  }
  for (const g of catalogo.grupos_poi) $('grupo-poi').append(new Option(g.replaceAll('_', ' '), g));
}

// ---------------------------------------------------------------- expresiones de color
function colores(n) {
  // n clases -> n colores repartidos sobre la rampa, del mas claro al mas oscuro.
  if (n >= RAMPA.length) return RAMPA;
  return Array.from({ length: n }, (_, i) => RAMPA[Math.round((i * (RAMPA.length - 1)) / Math.max(n - 1, 1))]);
}

function escalon(prop, cortes, valor = ['get', prop]) {
  const cs = colores(cortes.length + 1);
  const expr = ['step', ['to-number', valor], cs[0]];
  cortes.forEach((c, i) => expr.push(c, cs[i + 1]));
  return expr;
}

function colorDensidad() {
  return ['case', ['!', ['has', 'dens']], SIN_DATO, escalon('dens', catalogo.densidad.breaks)];
}

// Las variables del censo no viajan en las teselas: su valor por celda se baja
// aparte (data/valores/<variable>.json) y se asigna como feature-state 'v'.
function colorVariable(v) {
  const valor = ['feature-state', 'v'];
  const base = ['case', ['==', valor, null], SIN_DATO, escalon(v.col, v.breaks, valor)];
  if (v.tipo !== 'pct') return base;
  return ['case', ['<', ['coalesce', ['get', 'p_total_est'], 0], catalogo.pob_min_porcentajes], POCOS_HAB, base];
}

function colorEdificios() {
  return ['case', ['==', ['to-number', ['get', 'apto']], 1], escalon('pob', catalogo.edificios.breaks), NO_RESIDENCIAL];
}

let indiceCeldas = null; // lista de h3, en el orden de los archivos de valores
const posicionCelda = new globalThis.Map();
const valoresCache = new globalThis.Map();

async function cargarVariable(col) {
  if (!indiceCeldas) {
    indiceCeldas = await fetch(datos('celdas_indice.json')).then((r) => r.json());
    indiceCeldas.forEach((h3, i) => posicionCelda.set(h3, i));
  }
  if (!valoresCache.has(col)) {
    valoresCache.set(col, await fetch(datos(`valores/${col}.json`)).then((r) => r.json()));
  }
  const vals = valoresCache.get(col);
  for (let i = 0; i < indiceCeldas.length; i += 1) {
    map.setFeatureState({ source: 'celdas', sourceLayer: 'celdas', id: indiceCeldas[i] }, { v: vals[i] });
  }
}

function valorCelda(col, h3) {
  const vals = valoresCache.get(col);
  const i = posicionCelda.get(h3);
  return vals && i !== undefined ? vals[i] : undefined;
}

// ---------------------------------------------------------------- mapa
const FONDO_LISO = { version: 8, sources: {}, layers: [{ id: 'fondo', type: 'background', paint: { 'background-color': '#f2f2ef' } }] };

function avisoMapaBase(texto) {
  $('estado-mapa').textContent = texto;
  $('estado-mapa').classList.toggle('oculto', !texto);
}

async function cargarEstilo(clave) {
  const base = MAPAS_BASE[clave];
  if (typeof base !== 'string') { avisoMapaBase(''); return structuredClone(base); }
  try {
    const r = await fetch(base, { signal: AbortSignal.timeout(15000) });
    if (!r.ok) throw new Error(`el servidor respondió ${r.status}`);
    avisoMapaBase('');
    return await r.json();
  } catch (err) {
    // Sin mapa base (sin conexion o el servicio no responde): fondo liso, con aviso.
    avisoMapaBase(`No se pudo cargar este mapa base (${err.name === 'TimeoutError' ? 'no respondió a tiempo' : err.message}). Probá con otro.`);
    return FONDO_LISO;
  }
}

const map = new Map({
  container: 'map',
  style: await cargarEstilo($('mapa-base').value),
  center: [-57.58, -38.0],
  zoom: 11.3,
  ...(resumen.bbox && !location.hash ? { bounds: resumen.bbox, fitBoundsOptions: { padding: 30 } } : {}),
  hash: true,
  attributionControl: false,
});
map.addControl(new NavigationControl({ visualizePitch: true }), 'top-right');
map.addControl(new ScaleControl({ unit: 'metric' }), 'bottom-right');
map.addControl(new AttributionControl({
  compact: true,
  customAttribution: [
    '© OpenStreetMap contributors, Overture Maps Foundation',
    'GlobalBuildingAtlas (CC BY-NC 4.0)',
    'INDEC, Censo 2022',
    '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a>',
  ],
}), 'bottom-right');

// Teselas del mapa base que no llegan: se avisa en el panel (una vez por mapa base).
let errorBaseAvisado = false;
map.on('error', (e) => {
  const propia = ['radios', 'celdas', 'celdas_censal', 'edificios', 'pois'].includes(e.sourceId);
  if (propia || errorBaseAvisado) return;
  errorBaseAvisado = true;
  avisoMapaBase(`El mapa base no terminó de cargar (${e.error?.message ?? 'error de red'}).`);
});

// Capas propias. Se vuelven a agregar cada vez que cambia el mapa base, porque
// setStyle reemplaza el estilo entero.
let capasBase3d = [];

function agregarCapas() {
  const capas = map.getStyle().layers;
  const primeraEtiqueta = capas.find((l) => l.type === 'symbol')?.id;
  capasBase3d = capas.filter((l) => l.type === 'fill-extrusion').map((l) => l.id);

  map.addSource('radios', { type: 'vector', url: fuente('radios') });
  map.addSource('celdas', { type: 'vector', url: fuente('celdas'), promoteId: 'h3' });
  map.addSource('celdas_censal', { type: 'vector', url: fuente('celdas_censal'), promoteId: 'h3' });
  if (hayCapa('edificios')) map.addSource('edificios', { type: 'vector', url: fuente('edificios') });
  if (hayCapa('pois')) map.addSource('pois', { type: 'vector', url: fuente('pois') });

  const relleno = (id, source) => map.addLayer({ id, type: 'fill', source, 'source-layer': source,
    paint: { 'fill-color': colorDensidad(), 'fill-opacity': opacidadDatos() } }, primeraEtiqueta);
  relleno('radios-fill', 'radios');
  relleno('celdas-fill', 'celdas');
  relleno('censal-fill', 'celdas_censal');
  map.addLayer({ id: 'radios-line', type: 'line', source: 'radios', 'source-layer': 'radios',
    paint: { 'line-color': '#4a4a4a', 'line-width': 0.8, 'line-opacity': 0.6 } }, primeraEtiqueta);
  const resaltado = (id, source) => map.addLayer({ id, type: 'line', source, 'source-layer': source,
    paint: { 'line-color': '#191919', 'line-width': ['case', ['boolean', ['feature-state', 'activa'], false], 3, 0] } });
  resaltado('celda-activa', 'celdas');
  resaltado('censal-activa', 'celdas_censal');
  map.addLayer({ id: 'radio-activo', type: 'line', source: 'radios', 'source-layer': 'radios',
    paint: { 'line-color': '#191919', 'line-width': 3 }, filter: ['==', ['get', 'radio'], ''] });
  if (hayCapa('edificios')) map.addLayer({ id: 'edificios-3d', type: 'fill-extrusion', source: 'edificios', 'source-layer': 'edificios', minzoom: 13,
    layout: { visibility: 'none' },
    paint: {
      'fill-extrusion-color': colorEdificios(),
      // Altura de GBA si la hay; si no, pisos x 3 m.
      'fill-extrusion-height': ['case', ['has', 'altura'], ['to-number', ['get', 'altura']],
        ['*', ['to-number', ['get', 'pisos'], 1], 3]],
      'fill-extrusion-opacity': 0.9,
    } });
  if (hayCapa('pois')) map.addLayer({ id: 'pois', type: 'circle', source: 'pois', 'source-layer': 'pois', minzoom: 12,
    layout: { visibility: 'none' },
    paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 12, 2.5, 16, 5], 'circle-color': COLOR_POI,
      'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1.5 } });
}

// ---------------------------------------------------------------- estado
const estado = { modo: 'celdas', variable: catalogo.porcentajes[0].col };

function opacidadDatos() {
  return Number($('opacidad').value) / 100;
}

function capaActiva() {
  return { radios: 'radios-fill', celdas: 'celdas-fill', censal: 'censal-fill', variable: 'celdas-fill' }[estado.modo];
}

async function aplicar() {
  const vis = (id, on) => map.getLayer(id) && map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
  const enCeldas = estado.modo === 'celdas' || estado.modo === 'variable';
  const edificios = $('ver-edificios').checked;
  vis('radios-fill', estado.modo === 'radios');
  vis('celdas-fill', enCeldas);
  vis('celda-activa', enCeldas);
  vis('censal-fill', estado.modo === 'censal');
  vis('censal-activa', estado.modo === 'censal');
  vis('radio-activo', estado.modo === 'radios');
  vis('edificios-3d', edificios);
  vis('pois', $('ver-pois').checked);
  // Los edificios 3D del mapa base se apagan cuando se muestran los del proyecto.
  for (const id of capasBase3d) vis(id, !edificios);

  // Limites de radios: en el modo "Radios censales" siempre visibles y de otro
  // color, para separar radios vecinos de la misma clase de densidad.
  const modoRadios = estado.modo === 'radios';
  vis('radios-line', modoRadios || $('ver-limites').checked);
  map.setPaintProperty('radios-line', 'line-color', modoRadios ? COLOR_LIMITE_RADIO : '#4a4a4a');
  map.setPaintProperty('radios-line', 'line-width', modoRadios
    ? ['interpolate', ['linear'], ['zoom'], 10, 0.8, 15, 2.2]
    : ['interpolate', ['linear'], ['zoom'], 10, 0.3, 15, 1.2]);
  map.setPaintProperty('radios-line', 'line-opacity', modoRadios ? 0.95 : 0.55);

  $('caja-variable').classList.toggle('oculto', estado.modo !== 'variable');
  $('caja-grupo').classList.toggle('oculto', !$('ver-pois').checked);
  $('caja-limites').classList.toggle('oculto', modoRadios);

  const v = variables.get(estado.variable);
  if (estado.modo === 'variable') {
    $('leyendas').setAttribute('aria-busy', 'true');
    await cargarVariable(v.col);
    $('leyendas').removeAttribute('aria-busy');
  }
  map.setPaintProperty('celdas-fill', 'fill-color', estado.modo === 'variable' ? colorVariable(v) : colorDensidad());
  // La opacidad de la capa de datos la decide siempre el control del panel,
  // tambien con los edificios en 3D.
  for (const id of ['radios-fill', 'celdas-fill', 'censal-fill']) map.setPaintProperty(id, 'fill-opacity', opacidadDatos());
  const grupo = $('grupo-poi').value;
  if (map.getLayer('pois')) map.setFilter('pois', grupo ? ['==', ['get', 'grupo'], grupo] : null);
  dibujarLeyendas();
}

// ---------------------------------------------------------------- leyendas
function rangos(cortes, fmt) {
  const cs = colores(cortes.length + 1);
  const filas = [[cs[0], `menos de ${fmt(cortes[0])}`]];
  for (let i = 0; i < cortes.length - 1; i += 1) filas.push([cs[i + 1], `${fmt(cortes[i])} a ${fmt(cortes[i + 1])}`]);
  filas.push([cs[cortes.length], `${fmt(cortes[cortes.length - 1])} o más`]);
  return filas;
}

function bloque(titulo, filas, nota) {
  const div = document.createElement('div');
  div.className = 'leyenda';
  const t = document.createElement('div');
  t.className = 'leyenda-titulo';
  t.textContent = titulo;
  div.append(t);
  for (const [color, texto, clase] of filas) {
    const fila = document.createElement('div');
    fila.className = 'leyenda-fila';
    const muestra = document.createElement('span');
    muestra.className = `muestra ${clase ?? ''}`;
    if (clase === 'linea') muestra.style.borderColor = color; else muestra.style.background = color;
    const etiqueta = document.createElement('span');
    etiqueta.textContent = texto;
    fila.append(muestra, etiqueta);
    div.append(fila);
  }
  if (nota) {
    const p = document.createElement('p');
    p.className = 'nota';
    p.textContent = nota;
    div.append(p);
  }
  return div;
}

function dibujarLeyendas() {
  const cont = $('leyendas');
  cont.replaceChildren();
  if (estado.modo === 'variable') {
    const v = variables.get(estado.variable);
    const filas = v.breaks.length ? rangos(v.breaks, nf1.format) : [];
    filas.push([SIN_DATO, 'Sin dato']);
    let nota = 'Estimado por celda repartiendo el dato de cada radio con el mismo peso que la población.';
    if (v.tipo === 'pct') {
      filas.push([POCOS_HAB, `Menos de ${catalogo.pob_min_porcentajes} habitantes (porcentaje inestable)`]);
    } else {
      nota += ' Valores por celda, no por km².';
    }
    cont.append(bloque(v.label, filas, nota));
  } else {
    const notas = {
      radios: 'Cada radio pintado con una densidad uniforme: así publica el censo.',
      celdas: 'La población de cada radio repartida según el área por pisos de sus edificios residenciales.',
      censal: 'La población de cada radio repartida según el área: sin mirar los edificios.',
    };
    const filas = rangos(catalogo.densidad.breaks, nf.format);
    filas.push([SIN_DATO, 'Sin dato']);
    if (estado.modo === 'radios') filas.push([COLOR_LIMITE_RADIO, 'Límite de radio censal', 'linea']);
    cont.append(bloque('Habitantes por km²', filas, notas[estado.modo]));
  }
  if ($('ver-edificios').checked) {
    const filas = rangos(catalogo.edificios.breaks, nf1.format);
    filas.push([NO_RESIDENCIAL, 'No residencial (sin población)']);
    cont.append(bloque('Edificios: habitantes estimados', filas, 'Altura de GlobalBuildingAtlas; sin altura, 1 piso.'));
  }
  if ($('ver-pois').checked) {
    cont.append(bloque('Lugares de Overture', [[COLOR_POI, $('grupo-poi').selectedOptions[0].text, 'punto']]));
  }
}

// ---------------------------------------------------------------- detalle al hacer clic
const fmtVal = (x, f = nf) => (x === undefined || x === null ? 'sin dato' : f.format(x));
const popup = new Popup({ maxWidth: '320px' });
let seleccion = null; // { source, sourceLayer, id } de la celda marcada

function marcar(nueva) {
  if (seleccion) map.setFeatureState(seleccion, { activa: false });
  seleccion = nueva;
  if (seleccion) map.setFeatureState(seleccion, { activa: true });
}

popup.on('close', () => {
  marcar(null);
  if (map.getLayer('radio-activo')) map.setFilter('radio-activo', ['==', ['get', 'radio'], '']);
});

function contenido(titulo, filas, pie) {
  const div = document.createElement('div');
  div.className = 'detalle';
  const t = document.createElement('div');
  t.className = 'titulo-detalle';
  t.textContent = titulo;
  const tb = document.createElement('table');
  for (const [k, val] of filas) {
    const tr = tb.insertRow();
    tr.insertCell().textContent = k;
    tr.insertCell().textContent = val;
  }
  div.append(t, tb);
  if (pie) {
    const p = document.createElement('p');
    p.className = 'nota';
    p.textContent = pie;
    div.append(p);
  }
  return div;
}

function abrir(lngLat, nodo) {
  popup.setLngLat(lngLat).setDOMContent(nodo).addTo(map);
}

map.on('click', (e) => {
  const prioridad = ['pois', 'edificios-3d', capaActiva()];
  const capas = prioridad.filter((id) => map.getLayer(id) && map.getLayoutProperty(id, 'visibility') !== 'none');
  const f = map.queryRenderedFeatures(e.point, { layers: capas })
    .sort((a, b) => prioridad.indexOf(a.layer.id) - prioridad.indexOf(b.layer.id))[0];
  if (!f) { popup.remove(); return; }
  const p = f.properties;
  marcar(null);

  if (f.layer.id === 'pois') {
    abrir(e.lngLat, contenido(p.nombre ?? '(sin nombre)', [
      ['Categoría', (p.categoria ?? '').replaceAll('_', ' ')],
      ['Grupo', (p.grupo ?? '').replaceAll('_', ' ')],
    ], 'Lugar de Overture Maps.'));
    return;
  }
  if (f.layer.id === 'edificios-3d') {
    const filas = Number(p.apto) === 1
      ? [['Habitantes estimados', fmtVal(p.pob, nf1)], ['Pisos', fmtVal(p.pisos)]]
      : [['Uso', 'No residencial según el filtro'], ['Pisos', fmtVal(p.pisos)]];
    if (p.altura) filas.push(['Altura (GBA)', `${nf1.format(p.altura)} m`]);
    filas.push(['Fuente del polígono', p.fuente === 'gba' ? 'GlobalBuildingAtlas' : 'Overture Maps']);
    abrir(e.lngLat, contenido('Edificio', filas));
    return;
  }
  if (f.layer.id === 'radios-fill') {
    map.setFilter('radio-activo', ['==', ['get', 'radio'], p.radio]);
    abrir(e.lngLat, contenido(`Radio censal ${p.radio}`, [
      ['Población (Censo 2022)', fmtVal(p.pob)],
      ['Superficie', `${fmtVal(p.area_km2, nf1)} km²`],
      ['Densidad', `${fmtVal(p.dens)} hab/km²`],
    ]));
    return;
  }
  const source = f.layer.id === 'censal-fill' ? 'celdas_censal' : 'celdas';
  marcar({ source, sourceLayer: source, id: f.id });
  const filas = [
    ['Población estimada', fmtVal(p.pob, nf1)],
    ['Densidad', `${fmtVal(p.dens)} hab/km²`],
  ];
  if (source === 'celdas') {
    filas.push(['Edificios residenciales', fmtVal(p.aptos)], ['Pisos promedio', fmtVal(p.pisos_medio, nf1)], ['Lugares de Overture', fmtVal(p.pois)]);
    if (estado.modo === 'variable') {
      const v = variables.get(estado.variable);
      filas.unshift([v.label, fmtVal(valorCelda(v.col, p.h3), nf1)]);
    }
  }
  abrir(e.lngLat, contenido(`Celda H3 ${p.h3}`, filas,
    source === 'celdas_censal' ? 'Reparto solo por área.' : 'Estimación modelada: ver los límites del método.'));
});

map.on('mousemove', (e) => {
  const capas = ['pois', 'edificios-3d', capaActiva()].filter((id) => map.getLayer(id) && map.getLayoutProperty(id, 'visibility') !== 'none');
  map.getCanvas().style.cursor = map.queryRenderedFeatures(e.point, { layers: capas }).length ? 'pointer' : '';
});

// ---------------------------------------------------------------- controles
for (const r of document.querySelectorAll('input[name="modo"]')) {
  r.addEventListener('change', () => { estado.modo = r.value; popup.remove(); aplicar(); });
}
$('variable').addEventListener('change', (e) => { estado.variable = e.target.value; popup.remove(); aplicar(); });
$('ver-limites').addEventListener('change', aplicar);
$('ver-pois').addEventListener('change', aplicar);
$('grupo-poi').addEventListener('change', aplicar);
$('opacidad').addEventListener('input', () => { $('valor-opacidad').textContent = `${$('opacidad').value} %`; aplicar(); });
$('ver-edificios').addEventListener('change', () => {
  aplicar();
  if ($('ver-edificios').checked) {
    if (map.getZoom() < 14.5) map.easeTo({ zoom: 15.5, pitch: 55 });
    else map.easeTo({ pitch: 55 });
  } else {
    // Al apagar los edificios, la vista vuelve a ser plana y con el norte arriba.
    map.easeTo({ pitch: 0, bearing: 0 });
  }
});
$('mapa-base').addEventListener('change', async (e) => {
  popup.remove();
  errorBaseAvisado = false;
  const estilo = await cargarEstilo(e.target.value);
  map.once('style.load', () => { agregarCapas(); aplicar(); });
  map.setStyle(estilo);
});
$('abrir-panel').addEventListener('click', () => {
  const cerrado = $('panel').classList.toggle('cerrado');
  $('abrir-panel').setAttribute('aria-expanded', String(!cerrado));
});

await new Promise((resolve) => (map.loaded() ? resolve() : map.once('load', resolve)));
agregarCapas();
aplicar();
window.visor = { map, estado, aplicar }; // para depurar desde la consola
