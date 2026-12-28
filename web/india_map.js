// Minimalist dark-instrument map of India's dams & reservoirs (MapLibre GL JS v5).
// Uses DataMeet/SOI state boundaries, Natural Earth major rivers, and a 4-degree lat/lon graticule.
import { C, fmt, pct, esc, post } from './lib.js';

const INDIA_BOUNDS = [[67.6, 6.4], [97.8, 37.2]];
const BASINS = [
  ['INDUS', 74.8, 32.6],
  ['GANGA', 81.8, 26.2],
  ['BRAHMAPUTRA', 92.6, 26.6],
  ['NARMADA', 76.2, 22.1],
  ['MAHANADI', 83.4, 21.1],
  ['GODAVARI', 78.6, 19.1],
  ['KRISHNA', 77.2, 16.2],
  ['CAUVERY', 77.9, 11.4],
];

// 4-degree graticule grid + edge coordinate labels for survey-plate markings
function buildGraticule() {
  const lines = [], labels = [];
  for (let lon = 68; lon <= 96; lon += 4) {
    lines.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: [[lon, 6], [lon, 38]] },
      properties: {},
    });
    labels.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [lon, 6.9] },
      properties: { txt: `${lon}°E` },
    });
  }
  for (let lat = 8; lat <= 36; lat += 4) {
    lines.push({
      type: 'Feature',
      geometry: { type: 'LineString', coordinates: [[66, lat], [98, lat]] },
      properties: {},
    });
    labels.push({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [68.2, lat] },
      properties: { txt: `${lat}°N` },
    });
  }
  return {
    lines: { type: 'FeatureCollection', features: lines },
    labels: { type: 'FeatureCollection', features: labels },
  };
}

function buildBasinLabels() {
  return {
    type: 'FeatureCollection',
    features: BASINS.map(([txt, lon, lat]) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [lon, lat] },
      properties: { txt },
    })),
  };
}

function damColorExpr(mode) {
  if (mode === 'live') {
    return [
      'case',
      ['==', ['typeof', ['get', 'dy']], 'null'], '#6b6b6b',
      ['<', ['coalesce', ['get', 'dy'], 0], -3], [
        'interpolate', ['linear'], ['coalesce', ['get', 'dy'], 0],
        -30, '#f0862e',
        -3, '#a88363',
      ],
      ['>', ['coalesce', ['get', 'dy'], 0], 3], [
        'interpolate', ['linear'], ['coalesce', ['get', 'dy'], 0],
        3, '#6c9cb8',
        30, '#3fb6ff',
      ],
      '#8a8a8a',
    ];
  }
  if (mode === 'silt') {
    return [
      'case',
      ['==', ['typeof', ['get', 'sl']], 'null'], '#6b6b6b',
      ['interpolate', ['linear'], ['coalesce', ['get', 'sl'], 0],
        0, '#4cc2ff',
        10, '#a6b7c2',
        25, '#f2a93b',
      ],
    ];
  }
  if (mode === 'accuracy') {
    return [
      'case',
      ['==', ['typeof', ['get', 'df']], 'null'], '#5f6770',
      ['<=', ['abs', ['coalesce', ['get', 'df'], 0]], 5], '#4cc2ff',
      ['<=', ['abs', ['coalesce', ['get', 'df'], 0]], 12], '#ededed',
      '#f2a93b',
    ];
  }
  return '#4cc2ff';
}

export function createIndiaMap(container, { damsGeo, onSelect, onStateFilter }) {
  const grat = buildGraticule();
  const basins = buildBasinLabels();

  container.innerHTML = `
    <div class="imap-canvas" id="imap-gl"></div>
    <div class="imap-hud imap-tl">
      <div class="imap-filters" role="group" aria-label="Dam size filter">
        <button data-cap="0" class="on">All 7,097</button>
        <button data-cap="50">&ge; 50 MCM</button>
        <button data-cap="500">&ge; 500 MCM</button>
        <button data-cap="-1">Analysed</button>
      </div>
      <span class="imap-state-pill" id="imap-state" hidden></span>
    </div>
    <div class="imap-hud imap-tr" id="imap-inspector">
      <div class="imap-idle">Hover or click any dam marker.<br>Scroll to zoom into river cascades.</div>
    </div>
    <div class="imap-hud imap-bl">
      <span class="imap-coords" id="imap-coords">21.1°N · 79.1°E</span>
      <button class="imap-reset" id="imap-reset" title="Reset view to all of India">Reset view</button>
    </div>
  `;

  const glEl = container.querySelector('#imap-gl');
  const inspector = container.querySelector('#imap-inspector');
  const coordsEl = container.querySelector('#imap-coords');
  const stateChip = container.querySelector('#imap-state');

  const map = new maplibregl.Map({
    container: glEl,
    bounds: INDIA_BOUNDS,
    fitBoundsOptions: { padding: { top: 28, bottom: 32, left: 20, right: 20 } },
    minZoom: 3.4,
    maxZoom: 12.5,
    dragRotate: false,
    pitchWithRotate: false,
    attributionControl: false,
    cooperativeGestures: false,
    style: {
      version: 8,
      glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
      sources: {
        gratLines: { type: 'geojson', data: grat.lines },
        gratLabels: { type: 'geojson', data: grat.labels },
        outline: { type: 'geojson', data: '/static/geo/india_outline.geojson' },
        states: { type: 'geojson', data: '/static/geo/india_states.geojson' },
        rivers: { type: 'geojson', data: '/static/geo/india_rivers.geojson' },
        basins: { type: 'geojson', data: basins },
        dams: { type: 'geojson', data: damsGeo, promoteId: 'gid' },
      },
      layers: [
        { id: 'bg', type: 'background', paint: { 'background-color': '#000000' } },
        {
          id: 'grat-lines', type: 'line', source: 'gratLines',
          paint: { 'line-color': '#121214', 'line-width': 0.7 },
        },
        {
          id: 'india-fill', type: 'fill', source: 'outline',
          paint: { 'fill-color': '#0a0a0c' },
        },
        {
          id: 'state-hover', type: 'fill', source: 'states',
          paint: {
            'fill-color': '#141418',
            'fill-opacity': ['case', ['boolean', ['feature-state', 'active'], false], 0.85, 0],
          },
        },
        {
          id: 'india-rivers', type: 'line', source: 'rivers',
          layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: {
            'line-color': '#183446',
            'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.75, 8, 2.0],
            'line-opacity': ['interpolate', ['linear'], ['zoom'], 4, 0.78, 8, 0.95],
          },
        },
        {
          id: 'state-borders', type: 'line', source: 'states',
          paint: {
            'line-color': '#1e1e24',
            'line-width': ['interpolate', ['linear'], ['zoom'], 4, 0.55, 8, 1.0],
          },
        },
        {
          id: 'india-border', type: 'line', source: 'outline',
          paint: { 'line-color': '#36363c', 'line-width': 1.05 },
        },
        {
          id: 'grat-labels', type: 'symbol', source: 'gratLabels', maxzoom: 6.2,
          layout: {
            'text-field': ['get', 'txt'],
            'text-font': ['Noto Sans Regular'],
            'text-size': 9.5,
            'text-allow-overlap': true,
          },
          paint: { 'text-color': '#424248' },
        },
        {
          id: 'basin-labels', type: 'symbol', source: 'basins', maxzoom: 6.0,
          layout: {
            'text-field': ['get', 'txt'],
            'text-font': ['Noto Sans Regular'],
            'text-size': 10,
            'text-letter-spacing': 0.22,
            'text-allow-overlap': true,
          },
          paint: {
            'text-color': '#343a40',
            'text-opacity': ['interpolate', ['linear'], ['zoom'], 4.2, 0.9, 5.8, 0],
          },
        },
        // Tier 1: Unanalysed GDW dams (dense micro-matrix)
        {
          id: 'dams-catalog', type: 'circle', source: 'dams',
          filter: ['==', ['get', 'an'], 0],
          paint: {
            'circle-radius': [
              'interpolate', ['linear'], ['zoom'],
              4, ['case', ['==', ['typeof', ['get', 'cap']], 'null'], 1.2, ['>=', ['coalesce', ['get', 'cap'], 0], 500], 2.8, ['>=', ['coalesce', ['get', 'cap'], 0], 50], 1.8, 1.2],
              8, ['case', ['==', ['typeof', ['get', 'cap']], 'null'], 2.5, ['>=', ['coalesce', ['get', 'cap'], 0], 500], 5.6, ['>=', ['coalesce', ['get', 'cap'], 0], 50], 3.8, 2.5],
            ],
            'circle-color': [
              'case',
              ['>=', ['coalesce', ['get', 'cap'], 0], 500], '#8b8b92',
              ['>=', ['coalesce', ['get', 'cap'], 0], 50], '#64646b',
              '#45454b',
            ],
            'circle-opacity': ['interpolate', ['linear'], ['zoom'], 4, 0.42, 7.5, 0.78],
            'circle-stroke-color': '#000000',
            'circle-stroke-width': 0.4,
          },
        },
        // Tier 2: Crisp outer survey halo for benchmarked reservoirs
        {
          id: 'dams-bench-ring', type: 'circle', source: 'dams',
          filter: ['!=', ['typeof', ['get', 'df']], 'null'],
          paint: {
            'circle-radius': [
              'interpolate', ['linear'], ['zoom'],
              4, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'cap'], 500]], 15, 6.5, 110, 13.5],
              8, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'cap'], 500]], 15, 9, 110, 18],
            ],
            'circle-color': 'transparent',
            'circle-stroke-color': '#ededed',
            'circle-stroke-width': 0.9,
            'circle-stroke-opacity': 0.38,
          },
        },
        // Tier 3: Analysed & Live dams
        {
          id: 'dams-analysed', type: 'circle', source: 'dams',
          filter: ['==', ['get', 'an'], 1],
          paint: {
            'circle-radius': [
              'interpolate', ['linear'], ['zoom'],
              4, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'cap'], 500]], 15, 3.8, 110, 9.5],
              8, ['interpolate', ['linear'], ['sqrt', ['coalesce', ['get', 'cap'], 500]], 15, 6, 110, 14],
            ],
            'circle-color': damColorExpr('live'),
            'circle-stroke-color': '#000000',
            'circle-stroke-width': 1.4,
            'circle-opacity': 0.95,
          },
        },
        // Active / Hovered Crosshair Ring
        {
          id: 'dams-focus', type: 'circle', source: 'dams',
          filter: ['==', ['get', 'gid'], -1],
          paint: {
            'circle-radius': 12,
            'circle-color': 'transparent',
            'circle-stroke-color': '#ffffff',
            'circle-stroke-width': 1.4,
          },
        },
        // Landmark & zoom-revealed labels
        {
          id: 'dams-labels', type: 'symbol', source: 'dams',
          filter: ['any', ['==', ['get', 'rk'], 1], ['==', ['get', 'an'], 1]],
          layout: {
            'text-field': ['get', 'n'],
            'text-font': ['Noto Sans Regular'],
            'text-size': ['interpolate', ['linear'], ['zoom'], 4, 10.5, 8, 12],
            'text-offset': [0, 1.15],
            'text-anchor': 'top',
            'symbol-sort-key': ['-', 0, ['+', ['*', ['get', 'rk'], 100000], ['*', ['get', 'an'], 10000], ['coalesce', ['get', 'cap'], 0]]],
            'text-optional': true,
          },
          paint: {
            'text-color': ['case', ['==', ['get', 'an'], 1], '#d8d8dc', '#7e7e86'],
            'text-halo-color': '#0a0a0c',
            'text-halo-width': 1.8,
            'text-opacity': [
              'step', ['zoom'],
              ['case', ['==', ['get', 'rk'], 1], 0.92, 0],
              5.3, 0.95,
            ],
          },
        },
      ],
    },
  });

  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right');
  map.addControl(new maplibregl.ScaleControl({ maxWidth: 90, unit: 'metric' }), 'bottom-left');
  map.addControl(new maplibregl.AttributionControl({
    compact: true,
    customAttribution: 'Boundaries: DataMeet (SOI) · Rivers: Natural Earth · Dams: GDW v1.0',
  }), 'bottom-right');

  let mode = 'live';
  let minCap = 0; // -1 means analysed only
  let stateFilter = '';
  let pinnedGid = null;
  let hoveredGid = null;

  function applyFilters() {
    const capCond = minCap === -1
      ? ['==', ['get', 'an'], 1]
      : (minCap > 0 ? ['>=', ['coalesce', ['get', 'cap'], 0], minCap] : ['literal', true]);
    const stCond = stateFilter ? ['==', ['get', 'st'], stateFilter] : ['literal', true];

    map.setFilter('dams-catalog', ['all', ['==', ['get', 'an'], 0], capCond, stCond]);
    map.setFilter('dams-analysed', ['all', ['==', ['get', 'an'], 1], ...(minCap > 0 ? [capCond] : []), stCond]);
    map.setFilter('dams-bench-ring', ['all', ['!=', ['typeof', ['get', 'df']], 'null'], ...(minCap > 0 ? [capCond] : []), stCond]);
    map.setFilter('dams-labels', [
      'all',
      ['any', ['==', ['get', 'rk'], 1], ['==', ['get', 'an'], 1]],
      ...(minCap > 0 ? [capCond] : []),
      stCond,
    ]);
  }

  function renderInspector(p, pinned = false) {
    if (!p) {
      inspector.innerHTML = `<div class="imap-idle">Hover or click any dam marker.<br>Scroll to zoom into river cascades.</div>`;
      return;
    }
    const meta = [p.rv, p.st, p.yr ? `Built ${p.yr}` : ''].filter(Boolean).join(' · ');
    const stats = [];
    if (p.orig || p.cap) stats.push(`<span><small>Capacity</small><b>${fmt(p.orig || p.cap, 0, 'MCM')}</b></span>`);
    if (p.lv != null) {
      const dTxt = p.dy != null ? ` (${p.dy >= 0 ? '+' : ''}${fmt(p.dy, 0)} pts YoY)` : '';
      stats.push(`<span><small>Live today</small><b style="color:${p.dy < -3 ? '#f0862e' : p.dy > 3 ? '#3fb6ff' : C.ink}">${fmt(p.lv, 0)}%</b><small>${dTxt}</small></span>`);
    }
    if (p.sl != null) {
      stats.push(`<span><small>Lost to silt</small><b style="color:${C.silt}">${fmt(p.sl, 1)}%</b><small> (${fmt(p.lm, 0)} MCM)</small></span>`);
    }
    if (p.df != null) {
      stats.push(`<span><small>vs CWC ${p.sy || ''}</small><b>${pct(p.df)}</b></span>`);
    }

    // plain sentences: water, rivers, rain, mud
    const tn = (x) => (x >= 1e6 ? `${fmt(x / 1e6, 1)} million tonnes` : x >= 1e3 ? `${fmt(x / 1e3, 0)} thousand tonnes` : `${fmt(x, 0)} tonnes`);
    const lines = [];
    if (p.wl != null) lines.push(`<b>Water level</b> ${fmt(p.wl, 2)} m on ${new Date(p.wd).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })} <small>(${esc(p.ws || '')})</small>`);
    if (p.rvs) lines.push(`<b>Rivers in</b> ${esc(p.rvs)}`);
    if (p.r7 != null) lines.push(`<b>Rain, last 7 days</b> ${fmt(p.r7, 0)} mm${p.r7 < 1 ? ' (dry)' : p.r7 > 100 ? ' (very wet)' : ''}`);
    if (p.mud != null) lines.push(`<b>Mud in this year</b> ${tn(p.mud)}${p.mudt ? ` <small>(normal year ${tn(p.mudt)})</small>` : ''}`);
    const story = lines.length ? `<div class="imap-lines">${lines.map((l) => `<div>${l}</div>`).join('')}</div>` : '';

    const action = p.an
      ? `<a class="imap-go" href="#/r/${p.rid}">Open analysis &rarr;</a>`
      : `<button class="imap-go" data-open="${p.gid}">Analyse this dam &rarr;</button>`;

    inspector.innerHTML = `
      <div class="imap-card">
        <div class="imap-head">
          <div>
            <div class="imap-name">${esc(p.n)}</div>
            <div class="imap-meta">${esc(meta || 'India · GDW catalogue')}</div>
          </div>
          ${pinned ? '<button class="imap-close" title="Clear selection" aria-label="Clear selection">&times;</button>' : ''}
        </div>
        ${stats.length ? `<div class="imap-stats">${stats.join('')}</div>` : '<div class="imap-meta" style="margin-top:6px">Not yet analysed by satellite.</div>'}
        ${story}
        ${pinned ? `<div class="imap-act">${action}</div>` : '<div class="imap-hint">Click marker to inspect &amp; open</div>'}
      </div>
    `;

    const closeBtn = inspector.querySelector('.imap-close');
    if (closeBtn) {
      closeBtn.onclick = () => {
        pinnedGid = null;
        map.setFilter('dams-focus', ['==', ['get', 'gid'], -1]);
        renderInspector(null, false);
        if (onSelect) onSelect(null);
      };
    }
    const openBtn = inspector.querySelector('button[data-open]');
    if (openBtn) {
      openBtn.onclick = async () => {
        openBtn.disabled = true;
        openBtn.textContent = 'Preparing…';
        await post(`/api/open/${p.gid}`);
        location.hash = `#/r/${p.rid}`;
      };
    }
  }

  function focusDam(gid, p, pinned = false) {
    if (gid == null) {
      if (pinnedGid == null) {
        map.setFilter('dams-focus', ['==', ['get', 'gid'], -1]);
        renderInspector(null, false);
      }
      return;
    }
    map.setFilter('dams-focus', ['==', ['get', 'gid'], gid]);
    renderInspector(p, pinned);
  }

  map.on('mousemove', (e) => {
    coordsEl.textContent = `${e.lngLat.lat.toFixed(2)}°N · ${e.lngLat.lng.toFixed(2)}°E`;
    const hits = map.queryRenderedFeatures(e.point, { layers: ['dams-analysed', 'dams-catalog'] });
    if (hits.length) {
      map.getCanvas().style.cursor = 'pointer';
      const f = hits[0];
      if (pinnedGid == null && hoveredGid !== f.properties.gid) {
        hoveredGid = f.properties.gid;
        focusDam(hoveredGid, f.properties, false);
      }
    } else {
      map.getCanvas().style.cursor = '';
      if (hoveredGid != null) {
        hoveredGid = null;
        if (pinnedGid == null) focusDam(null);
      }
    }
  });

  map.on('click', (e) => {
    const hits = map.queryRenderedFeatures(e.point, { layers: ['dams-analysed', 'dams-catalog'] });
    if (hits.length) {
      const f = hits[0];
      pinnedGid = f.properties.gid;
      focusDam(pinnedGid, f.properties, true);
      if (onSelect) onSelect(f.properties);
    } else if (pinnedGid != null) {
      pinnedGid = null;
      focusDam(null);
      if (onSelect) onSelect(null);
    }
  });

  // Filter buttons
  container.querySelector('.imap-filters').addEventListener('click', (e) => {
    const b = e.target.closest('button[data-cap]');
    if (!b) return;
    container.querySelectorAll('.imap-filters button').forEach((x) => x.classList.toggle('on', x === b));
    minCap = Number(b.dataset.cap);
    applyFilters();
  });

  container.querySelector('#imap-reset').addEventListener('click', () => {
    stateFilter = '';
    stateChip.hidden = true;
    pinnedGid = null;
    focusDam(null);
    map.fitBounds(INDIA_BOUNDS, { padding: { top: 28, bottom: 32, left: 20, right: 20 }, duration: 900 });
    if (onStateFilter) onStateFilter('');
  });

  return {
    setMode(next) {
      mode = next;
      if (map.getLayer('dams-analysed')) {
        map.setPaintProperty('dams-analysed', 'circle-color', damColorExpr(mode));
      }
    },
    previewDam(gid) {
      if (pinnedGid != null) return;
      const feat = damsGeo.features.find((f) => f.properties.gid === gid);
      if (feat) focusDam(gid, feat.properties, false);
    },
    highlightDam(gid, fly = false) {
      const feat = damsGeo.features.find((f) => f.properties.gid === gid);
      if (!feat) return;
      pinnedGid = gid;
      focusDam(gid, feat.properties, true);
      if (fly) {
        map.flyTo({ center: feat.geometry.coordinates, zoom: Math.max(map.getZoom(), 6.8), duration: 900 });
      }
    },
    clearHighlight() {
      if (pinnedGid == null) focusDam(null);
    },
  };
}
