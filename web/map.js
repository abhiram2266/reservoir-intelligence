// Real-world 3D map: aerial imagery, terrain with hill shading, OpenStreetMap roads/places, our layers on top.
const IMAGERY = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}';
const TERRAIN = 'https://tiles.mapterhorn.com/{z}/{x}/{y}.webp';
const ATTRIBUTION = 'Imagery © Esri, Maxar, Earthstar Geographics · Terrain © Mapterhorn (Copernicus DEM) · Map data © OpenStreetMap contributors, OpenMapTiles, OpenFreeMap';

function style() {
  const dem = { type: 'raster-dem', tiles: [TERRAIN], encoding: 'terrarium', tileSize: 512, maxzoom: 12 };
  const road = ['match', ['get', 'class'], ['motorway', 'trunk'], '#ffd27a', ['primary', 'secondary'], '#ffe9b0', '#f4f4f4'];
  return {
    version: 8, glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    sources: { imagery: { type: 'raster', tiles: [IMAGERY], tileSize: 256, maxzoom: 19 }, dem, shade: { ...dem },
      osm: { type: 'vector', url: 'https://tiles.openfreemap.org/planet' } },
    layers: [
      { id: 'imagery', type: 'raster', source: 'imagery', paint: { 'raster-saturation': -0.15, 'raster-brightness-max': 0.9 } },
      { id: 'hillshade', type: 'hillshade', source: 'shade', paint: { 'hillshade-exaggeration': 0.35, 'hillshade-shadow-color': '#000000' } },
      { id: 'waterway', type: 'line', source: 'osm', 'source-layer': 'waterway', minzoom: 9, paint: { 'line-color': '#7ec3ef', 'line-opacity': 0.5, 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 0.4, 14, 2] } },
      { id: 'roads', type: 'line', source: 'osm', 'source-layer': 'transportation', minzoom: 9,
        filter: ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'minor']]],
        paint: { 'line-color': road, 'line-opacity': 0.7, 'line-width': ['interpolate', ['linear'], ['zoom'], 9, 0.5, 13, 1.4, 16, 4] } },
      { id: 'buildings', type: 'fill', source: 'osm', 'source-layer': 'building', minzoom: 13, paint: { 'fill-color': '#f2e6d0', 'fill-opacity': 0.5 } },
      { id: 'places', type: 'symbol', source: 'osm', 'source-layer': 'place', filter: ['in', ['get', 'class'], ['literal', ['city', 'town', 'village']]],
        layout: { 'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name']], 'text-font': ['Noto Sans Regular'], 'text-size': 12 },
        paint: { 'text-color': '#ffffff', 'text-halo-color': '#000000', 'text-halo-width': 1.2 } },
    ],
    sky: { 'sky-color': '#050505', 'horizon-color': '#2a2a2a', 'fog-color': '#121212', 'sky-horizon-blend': 0.5, 'horizon-fog-blend': 0.6, 'fog-ground-blend': 0.3 },
  };
}

export const attribution = ATTRIBUTION;

// Maps of the page on screen. A browser allows about 16 at once, so those of the page before are closed on every page change.
const open = new Set();
export function disposeMaps() { for (const m of open) { m._closed = true; try { m.remove(); } catch { /* already gone */ } } open.clear(); }

export function map3d(el, { bounds, exaggeration = 1.5, pitch = 60, bearing = -20, buttons = [] }) {
  el.style.position = 'relative';
  const map = new maplibregl.Map({ container: el, style: style(), bounds, fitBoundsOptions: { padding: 30 },
    pitch, bearing, maxPitch: 80, attributionControl: false, cooperativeGestures: true });
  open.add(map);
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: ATTRIBUTION }));
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }));
  map.on('style.load', () => map.setTerrain({ source: 'dem', exaggeration }));
  if (buttons.length) {
    const box = document.createElement('div'); box.className = 'mapbtns';
    for (const [label, b] of buttons) {
      const btn = document.createElement('button'); btn.textContent = label;
      btn.onclick = () => map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: 40, pitch, bearing, duration: 2200 });
      box.appendChild(btn);
    }
    el.appendChild(box);
  }
  // our own layers can go on as soon as the style is in: waiting for 'load' waits for every background tile
  return new Promise((resolve) => map.once('style.load', () => resolve(map)));
}

// add or replace a layer group: sources {id: src}, layers [...] (placed below the place labels)
export function setLayers(map, group, sources, layers) {
  if (map._closed) return;                       // the visitor has moved on to another page
  for (const l of map.getStyle().layers) if (l.id.startsWith(group + ':')) map.removeLayer(l.id);
  for (const s of Object.keys(map.getStyle().sources)) if (s.startsWith(group + ':')) map.removeSource(s);
  for (const [id, s] of Object.entries(sources)) map.addSource(`${group}:${id}`, s);
  for (const l of layers) map.addLayer({ ...l, id: `${group}:${l.id}`, ...(l.source ? { source: `${group}:${l.source}` } : {}) }, 'places');
}

export function popups(map, layerId, html) {
  if (map._closed) return;
  map._pops = map._pops || new Set();
  if (map._pops.has(layerId)) return;
  map._pops.add(layerId);
  map.on('click', layerId, (e) => new maplibregl.Popup().setLngLat(e.lngLat).setHTML(html(e.features[0].properties)).addTo(map));
  map.on('mouseenter', layerId, () => { map.getCanvas().style.cursor = 'pointer'; });
  map.on('mouseleave', layerId, () => { map.getCanvas().style.cursor = ''; });
}

/** A card that follows the mouse while it is over a layer (hover, not click). */
export function hovers(map, layerId, html) {
  if (map._closed) return;
  map._hov = map._hov || new Set();
  if (map._hov.has(layerId)) return;
  map._hov.add(layerId);
  const pop = new maplibregl.Popup({ closeButton: false, closeOnClick: false, className: 'hovercard', maxWidth: '300px', offset: 12 });
  map.on('mousemove', layerId, (e) => {
    map.getCanvas().style.cursor = 'pointer';
    pop.setLngLat(e.lngLat).setHTML(html(e.features[0].properties)).addTo(map);
  });
  map.on('mouseleave', layerId, () => { map.getCanvas().style.cursor = ''; pop.remove(); });
}
