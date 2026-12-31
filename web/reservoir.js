// One reservoir: a quiet hero (name, how full, silt), then one section at a time.
import { api, post, forget, chart, base, C, SERIES, fmt, pct, esc, tag, grade, fade, h, num, seg, legendBar } from './lib.js';
import { map3d, setLayers, popups, hovers, attribution } from './map.js';

const SECTIONS = [['overview', 'Overview'], ['water', 'Water'], ['storage', 'Storage'], ['3d', '3D'],
  ['sediment', 'Sediment'], ['future', 'Future'], ['methods', 'Methods & data']];
const SENSOR = { L5: 'Landsat 5/7', L7: 'Landsat 5/7', L8: 'Landsat 8/9', L9: 'Landsat 8/9', S2: 'Sentinel-2' };
const dstr = (d) => (d ? new Date(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '');
const CALM = matchMedia('(prefers-reduced-motion: reduce)').matches;

// numbers roll up to their value once, in step with the vessel filling
function countUp(el, to, d = 0, delay = 0, dur = 1500) {
  if (to == null || Number.isNaN(to)) { el.textContent = '–'; return; }
  if (CALM) { el.textContent = fmt(to, d); return; }
  el.textContent = fmt(0, d);
  const t0 = performance.now() + delay;
  const step = (t) => {
    const k = Math.min(1, Math.max(0, (t - t0) / dur)), e = 1 - Math.pow(2, -10 * k);
    el.textContent = fmt(to * (k >= 1 ? 1 : e), d);
    if (k < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

export async function reservoirPage(app, rid, section) {
  const R = await api(`/api/r/${rid}`);
  let L = null;
  if (R.analysed) { try { L = await api(`/api/r/${rid}/live`); } catch { L = null; } }
  R.live = L && L.available ? L : null;
  app.append(hero(R));
  if (!R.analysed) return notAnalysed(app, rid);
  app.append(h(`<nav class="sections">${SECTIONS.filter(([k]) => k !== '3d' || R.has.depth_info).map(([k, t]) => `<a href="#/r/${rid}/${k}" class="${k === section ? 'on' : ''}">${t}</a>`).join('')}</nav>`));
  const body = h('<div class="sec enter"></div>'); app.append(body);
  const fn = { overview, water, storage, three: threeD, sediment, future, methods }[section === '3d' ? 'three' : section] || overview;
  await fn(body, rid, R);
}

// ------------------------------------------------------------------------------------------ hero
// The reservoir's own satellite photo, edge to edge, with today's shoreline drawn on it; the name over it and
// the few numbers that matter in a strip along the bottom.
function hero(R) {
  const hd = R.head, L = R.live;
  const built = [hd.state, hd.year_built ? `built ${Math.round(hd.year_built)}` : '', hd.dam_height_m ? `dam ${fmt(hd.dam_height_m)} m high` : ''].filter(Boolean).join(', ');
  const V = hd.original_mcm, lost = V && hd.lost_mcm != null ? Math.max(0, Math.min(hd.lost_mcm, V)) : null;
  const figs = [];
  if (L && L.share_full != null) figs.push(['full', 100 * L.share_full, 0, '%', 'Full', `${fmt(L.live_mcm)} of ${fmt(L.live_cap_mcm)} MCM usable`]);
  if (L) figs.push(['level', L.level_m, 2, 'm', 'Water level', L.frl_m != null && L.frl_m - L.level_m > 0.05 ? `${fmt(L.frl_m - L.level_m, 2)} m below full` : dstr(L.date)]);
  else if (hd.latest_level) figs.push(['level', hd.latest_level.m, 2, 'm', 'Water level', dstr(hd.latest_level.date)]);
  if (hd.latest_area) figs.push(['area', hd.latest_area.km2, 1, 'km²', 'Under water', `${SENSOR[hd.latest_area.sensor] || hd.latest_area.sensor || 'satellite'}, ${dstr(hd.latest_area.date)}`]);
  if (lost != null && V) figs.push(['silt', 100 * lost / V, 1, '%', 'Lost to silt', `${fmt(lost)} of ${fmt(V)} MCM${hd.lost_kind === 'Modelled' ? ', estimated' : ''}`]);
  const el = h(`<section class="rh2">
    <div class="rh2-map" aria-hidden="true"><div class="rh2-gl"></div></div><div class="rh2-shade"></div>
    <div class="rh2-in">
      <p class="rh2-where">${esc([hd.river, built].filter(Boolean).join(', '))}</p>
      <h1 class="rh2-name"><span>${esc(hd.name)}</span></h1>
    </div>
    <dl class="rh2-figs">${figs.map(([k, , , u, label, sub], i) => `<div class="fig" style="--i:${i}">
      <dt>${label}</dt><dd><b data-k="${k}">–</b><small>${u}</small></dd><dd class="sub">${sub}</dd></div>`).join('')}</dl></section>`);
  figs.forEach(([k, v, d], i) => countUp(el.querySelector(`[data-k="${k}"]`), v, d, 500 + 120 * i));
  if (R.analysed) heroMap(el.querySelector('.rh2-map'), R.rid);
  else el.classList.add('plain');
  return el;
}

async function heroMap(box, rid) {
  let G; try { G = await api(`/api/r/${rid}/geo`); } catch { return; }
  const wn = G.water_now && G.water_now.geojson;
  const view = G.view || (G.photo && G.photo.bounds);
  if (!view) return;
  const m = await map3d(box.firstElementChild, { bounds: view, pitch: 0, bearing: 0, exaggeration: 1 });
  ['scrollZoom', 'boxZoom', 'dragRotate', 'dragPan', 'keyboard', 'doubleClickZoom', 'touchZoomRotate'].forEach((k) => m[k] && m[k].disable());
  for (const l of m.getStyle().layers) {
    if (l.type === 'symbol' || l.type === 'line') m.setLayoutProperty(l.id, 'visibility', 'none');
    if (l.type === 'raster') m.setPaintProperty(l.id, 'raster-brightness-max', 0.6);   // the surroundings step back
  }
  if (G.photo) {      // the photo fills the width; the lake sits right of the name, never past the photo's edge
    const [w, so, e, n] = G.photo.bounds;
    const cam = m.cameraForBounds([[w, (so + n) / 2 - 1e-4], [e, (so + n) / 2 + 1e-4]], { padding: 0 });
    let cx = (w + e) / 2, cy = (so + n) / 2;
    if (wn) { let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
      const walk = (q) => (typeof q[0] === 'number' ? (x0 = Math.min(x0, q[0]), y0 = Math.min(y0, q[1]), x1 = Math.max(x1, q[0]), y1 = Math.max(y1, q[1])) : q.forEach(walk));
      walk(wn.coordinates); cx = (x0 + x1) / 2; cy = (y0 + y1) / 2; }
    m.jumpTo({ zoom: cam.zoom + 0.08, center: [cx, cy] });
    const vb = m.getBounds(), vw = vb.getEast() - vb.getWest(), vh = vb.getNorth() - vb.getSouth();
    cx -= vw * 0.16; cy -= vh * 0.12;                       // lake to the right and up, away from the text
    cx = Math.min(Math.max(cx, w + vw / 2), e - vw / 2);
    cy = Math.min(Math.max(cy, so + vh / 2), n - vh / 2);
    m.jumpTo({ center: [cx, cy] });
  }
  const S = {}, Ls = [];
  if (G.photo) { const [w, s, e, n] = G.photo.bounds;
    S.ph = { type: 'image', url: G.photo.url, coordinates: [[w, n], [e, n], [e, s], [w, s]] };
    Ls.push({ id: 'ph', type: 'raster', source: 'ph', paint: { 'raster-fade-duration': 0, 'raster-saturation': 0.1, 'raster-contrast': 0.08, 'raster-brightness-max': 0.9 } }); }
  if (wn) { S.wn = { type: 'geojson', data: wn };
    Ls.push({ id: 'glow', type: 'line', source: 'wn', paint: { 'line-color': C.water, 'line-width': 7, 'line-blur': 6, 'line-opacity': 0.55 } },
      { id: 'edge', type: 'line', source: 'wn', paint: { 'line-color': '#e8f8ff', 'line-width': 1.3, 'line-opacity': 0.95 } }); }
  setLayers(m, 'hero', S, Ls);
  box.classList.add('on');
  if (!CALM) { const z = m.getZoom(); m.jumpTo({ zoom: z + 0.25 }); m.easeTo({ zoom: z, duration: 4200, easing: (t) => 1 - Math.pow(1 - t, 3) }); }
}

// The reservoir as a vessel, to scale by volume: silt at the bottom, today's water above it, empty space up
// to the full level. A V-shaped basin holds little at the bottom and much at the top, so heights come from
// volume through the vessel's own shape (area of a trapezoid slice), not from a straight percentage.
function vessel(el, hd, L) {
  const V = hd.original_mcm; if (!V) { el.remove(); return; }
  const lost = Math.max(0, Math.min(hd.lost_mcm || 0, V));
  const water = hd.water_now ? Math.min(hd.water_now.mcm, V - lost) : null;
  const W = 440, H = 230, top = 14, bot = H - 6, bw = 110, tw = W - 24;
  const yOf = (f) => { const c = bw, a = (tw - bw) / 2, t = f * (c + a); return a === 0 ? f : (-c + Math.sqrt(c * c + 4 * a * t)) / (2 * a); };
  const xAt = (y) => (W - (bw + (tw - bw) * y)) / 2;
  const Y = (y) => bot - y * (bot - top);
  const band = (y0, y1) => `${xAt(y0)},${Y(y0)} ${W - xAt(y0)},${Y(y0)} ${W - xAt(y1)},${Y(y1)} ${xAt(y1)},${Y(y1)}`;
  const ys = yOf(lost / V), yw = water != null ? yOf((lost + water) / V) : null;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Capacity as built: ${fmt(100 * lost / V, 0)}% silt${hd.lost_mcm == null ? ' (not known)' : ''}${water != null ? `, ${fmt(100 * water / V, 0)}% water today` : ''}">
    <defs><pattern id="silt" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width="6" height="6" fill="#5e4828"/><line x1="0" y1="0" x2="0" y2="6" stroke="${C.silt}" stroke-width="2.2"/></pattern>
      <linearGradient id="wat" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${C.water}" stop-opacity=".9"/><stop offset="1" stop-color="#123f5e"/></linearGradient>
      <clipPath id="vclip"><polygon points="${band(0, 1)}"/></clipPath></defs>
    <polygon points="${band(0, 1)}" fill="#070707" stroke="${C.rule2}" stroke-width="1"/>
    <g clip-path="url(#vclip)">
      ${yw != null ? `<g class="v-water"><polygon points="${band(ys, yw)}" fill="url(#wat)"/>
        <line x1="0" x2="${W}" y1="${Y(yw)}" y2="${Y(yw)}" stroke="#bfe9f4" stroke-width="1.4"/></g>` : ''}
      <g class="v-silt"><polygon points="${band(0, ys)}" fill="url(#silt)"/></g>
    </g>
    <line x1="${xAt(1) - 6}" y1="${Y(1)}" x2="${W - xAt(1) + 6}" y2="${Y(1)}" stroke="${C.mist}" stroke-dasharray="3 4" stroke-width="1"/>
  </svg>
  <figcaption><span><i style="background:${C.water}"></i>Water${water != null ? ` ${fmt(water)} MCM` : ' (no daily reading)'}</span>
    <span><i class="hatch"></i>Silt ${hd.lost_mcm == null ? 'not known' : `${fmt(lost)} MCM`}</span><span><i class="dash"></i>Full: ${fmt(V)} MCM as built</span></figcaption>`;
  // the water settles from below: silt first, then the water rises to today's line (CSS: .v-silt, .v-water)
  el.style.setProperty('--rise', `${bot - top}px`);
}

function notAnalysed(app, rid) {
  const box = h(`<section class="empty"><h2>Not analysed yet</h2>
    <p>This reservoir has no results. Analysing it reads 40 years of satellite images and every water level we can find.
    It takes 10–30 minutes and needs Earth Engine.</p>
    <button class="btn" id="go">Analyse this reservoir</button><div class="progress" hidden><div style="width:0"></div></div><p class="small muted" id="msg"></p></section>`);
  app.append(box);
  const go = box.querySelector('#go'), bar = box.querySelector('.progress'), msg = box.querySelector('#msg');
  const poll = async () => {
    const j = await api(`/api/r/${rid}/job`, { fresh: true });
    bar.hidden = false; bar.firstElementChild.style.width = `${Math.round(100 * (j.progress || 0))}%`; msg.textContent = j.message || '';
    if (j.state === 'running') setTimeout(poll, 2500);
    else if (j.state === 'done') { forget(`/api/r/${rid}`); location.reload(); }
    else if (j.state === 'failed') { msg.textContent = `Stopped: ${j.message}`; go.disabled = false; }
  };
  go.onclick = async () => { go.disabled = true; await post(`/api/r/${rid}/jobs/analyse`); poll(); };
  api(`/api/r/${rid}/job`, { fresh: true }).then((j) => { if (j.state === 'running') { go.disabled = true; poll(); } });
}

// ------------------------------------------------------------------------------------------ overview
const block = (title, lede = '') => h(`<section class="blk"><header><h2>${title}</h2>${lede ? `<p class="lede">${lede}</p>` : ''}</header></section>`);

// "In short": the dam's state in a few plain sentences, each saying how it is known.
async function inShort(el, rid, R) {
  const [F, RV] = await Promise.all([api(`/api/r/${rid}/inflow`).catch(() => null), api(`/api/r/${rid}/rivers`).catch(() => null)]);
  const L = R.live, H = R.head, out = [];
  const tn = (x) => (x >= 1e6 ? `${fmt(x / 1e6, 1)} million tonnes` : x >= 1e3 ? `${fmt(x / 1e3, 0)} thousand tonnes` : `${fmt(x, 0)} tonnes`);
  const day = (d) => new Date(d).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
  if (L) {
    const S = L.satellite, lvl = S ? S.level_m : L.level_m, when = S ? S.date : L.date, share = S ? S.share_full : L.share_full;
    const how = S ? 'satellite photo' : /Satellite/.test(L.source) ? 'satellite photos' : 'dam gauge';
    let t = `${share != null ? `The dam is <b>${fmt(100 * Math.min(share, 1.2), 0)}% full</b>` : `The water level is <b>${fmt(lvl, 2)} m</b>`}${share != null ? ` (${fmt(lvl, 2)} m)` : ''} on ${day(when)}, from the ${how}.`;
    if (L.week_change_m != null) t += ` ${Math.abs(L.week_change_m) < 0.05 ? 'Steady this week.' : `${L.week_change_m > 0 ? 'Up' : 'Down'} ${fmt(Math.abs(L.week_change_m), 2)} m in a week.`}`;
    if (L.last_year_share != null) t += ` A year ago: ${fmt(100 * L.last_year_share, 0)}% full.`;
    out.push(['Water', t]);
  }
  const rv = (RV && RV.features || []).filter((f) => !f.properties.inlet && !f.properties.branch);
  if (rv.length) {
    const r = rv[0].properties, more = rv.length > 1 ? ` and ${rv.length - 1} smaller stream${rv.length > 2 ? 's' : ''}` : '';
    const vs = r.flow_now != null && r.flow_typical ? (r.flow_now > 1.5 * r.flow_typical ? 'much more than usual' : r.flow_now < 0.5 * r.flow_typical ? 'much less than usual' : r.flow_now < 0.9 * r.flow_typical ? 'less than usual' : r.flow_now > 1.1 * r.flow_typical ? 'more than usual' : 'about usual') : '';
    let t = `<b>${esc(r.name)}</b>${more} ${more ? 'bring' : 'brings'} water in`;
    if (r.flow_now != null) t += ` — about ${fmt(r.flow_now, 0)} m³ a second now${vs ? `, ${vs}` : ''}`;
    t += '.';
    if (RV.rain_7d_mm != null) t += ` Rain on the land around it in the last 7 days: ${fmt(RV.rain_7d_mm, 0)} mm${RV.rain_7d_mm < 1 ? ' (dry)' : ''}.`;
    out.push(['Rivers and rain', t]);
  }
  if (F && F.available) {
    const yr = F.days.length ? new Date(F.days[F.days.length - 1].date).getFullYear() : null;
    const Y = (F.years || []).find((y) => y.year === yr) || {};
    const full = (F.years || []).filter((y) => y.days >= 360).map((y) => y.mud_t).sort((a, b) => a - b);
    const typ = full.length ? full[Math.floor(full.length / 2)] : null;
    const kind = typ && Y.mud_t != null ? (Y.mud_t > 1.3 * typ ? 'a heavy year so far' : Y.mud_t < 0.6 * typ ? 'a light year so far' : 'a normal year so far') : '';
    if (Y.mud_t == null) out.push(['Mud coming in', mudWhy(F)]);
    else out.push(['Mud coming in', `About <b>${tn(Y.mud_t || 0)}</b> of mud has come in this year${kind ? ` — ${kind}` : ''}${typ ? ` (a normal year brings ${tn(typ)})` : ''}. Estimate from river flow; the yearly amount matches the dam's real silt loss.`]);
  }
  if (H.original_mcm && H.lost_mcm) {
    const pct = 100 * H.lost_mcm / H.original_mcm, yrs = H.year_built ? new Date().getFullYear() - H.year_built : null;
    out.push(['Space lost to silt', `Since it was built${H.year_built ? ` in ${H.year_built}` : ''}, the dam has lost about <b>${fmt(pct, 0)}%</b> of its space to mud (${fmt(H.lost_mcm, 0)} of ${fmt(H.original_mcm, 0)} million m³)${yrs ? `, about ${fmt(pct / yrs, 2)}% a year` : ''}. Estimated by our model, without using any boat survey.${H.survey_check ? ` (Check: the CWC sonar survey of ${H.survey_check.year} found ${fmt(H.survey_check.survey_mcm, 0)} million m³ lost; our model said ${fmt(H.survey_check.ours_mcm, 0)} for that year.)` : ''}${H.lost_model_mcm ? ` Carrying the old rate forward would say ${fmt(100 * H.lost_model_mcm / H.original_mcm, 0)}%, but satellites measure more space still in the dam today, so it is held to that.` : ''}`]);
  }
  if (!out.length) return;
  const b = block('In short');
  b.append(h(`<dl class="inshort">${out.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`));
  el.append(b);
}

async function overview(el, rid, R) {
  await inShort(el, rid, R);
  if (R.live) levelBlock(el, R.live, R.head);
  else if (R.head.original_mcm && R.head.lost_mcm != null) { const b = block('How full it is', 'No daily gauge reading is published for this reservoir; the drawing shows the silt against the capacity as built.'); const f = h('<figure class="rh-vessel solo"></figure>'); b.append(f); el.append(b); vessel(f, R.head, null); }
  const ch = block('What changed', 'The lake’s edge today next to an earlier date, both measured on satellite photos.');
  el.append(ch); await changeBlock(ch, rid);
  const mp = block('On the map'); el.append(mp); await mapBlock(mp, rid, R);
  if (R.trust.length) trustBlock(el, R.trust);
}

function levelBlock(el, L, hd) {
  const wk = L.week_change_m;
  const bits = [];
  if (wk != null) bits.push(Math.abs(wk) < 0.05 ? 'Steady this week.' : `${wk > 0 ? 'Up' : 'Down'} ${fmt(Math.abs(wk), 2)} m this week.`);
  if (L.last_year_m != null) bits.push(`A year ago it was ${L.last_year_share != null ? `${fmt(100 * L.last_year_share, 0)}% full (${fmt(L.last_year_m, 2)} m)` : `at ${fmt(L.last_year_m, 2)} m`}.`);
  const b = block('How full it is', bits.join(' '));
  const grid = h(`<div class="lvlgrid"><figure class="rh-vessel" id="vessel"></figure><div><div class="chart lvl" id="lspark"></div></div></div>`);
  const S = L.satellite;
  if (S) {
    const d = S.change_since_gauge_m;
    b.append(h(`<p class="satnow"><span class="pulse on" aria-hidden="true"></span><b>${fmt(S.level_m, 2)} m</b> on ${dstr(S.date)}`
      + `${S.level_pm_m != null ? ` <span class="muted">±${fmt(S.level_pm_m, 2)} m</span>` : ''}`
      + `${S.share_full != null ? ` · about ${fmt(100 * Math.min(S.share_full, 1.2), 0)}% full` : ''}`
      + ` · ${Math.abs(d) < 0.05 ? 'no change' : `${d > 0 ? 'up' : 'down'} ${fmt(Math.abs(d), 2)} m`} since the gauge reading`
      + `<br><span class="small muted">From the ${S.sensor === 'S2' ? 'Sentinel-2' : 'Landsat'} photo of that day: the measured water area (${fmt(S.area_km2, 1)} km²) read off this reservoir's own area-level curve. Newer than the last gauge reading.</span></p>`));
  }
  b.append(grid, h(`<p class="srcline"><span class="pulse ${L.age_days <= 3 ? 'on' : ''}" aria-hidden="true"></span>${esc(L.source)}, last reading ${dstr(L.date)}. Checked every 6 hours.</p>`));
  vessel(grid.querySelector('#vessel'), hd, L);
  el.append(b);
  stockChart(b.querySelector('#lspark'), L);
}

// Water level like a share-price chart: pick a range, the line takes the colour of the change over it,
// one dot on the reading under the cursor, and the readout above follows the cursor.
const RANGES = [['1M', 31], ['3M', 92], ['6M', 183], ['1Y', 366], ['3Y', 1096], ['5Y', 1827], ['All', Infinity]];
const UP = '#3ddc97', DOWN = '#ff6b6b';
function stockChart(box, L) {
  const all = L.series.filter((r) => r.level_m != null).map((r) => ({ t: new Date(r.date).getTime(), v: r.level_m, s: r.live_storage_mcm }));
  if (all.length < 2) return;
  const last = all[all.length - 1], span = (last.t - all[0].t) / 864e5;
  const ranges = RANGES.filter(([, d], k) => d === Infinity || d < span || RANGES[k - 1]?.[1] < span);
  const pick = ranges.find(([n]) => n === '1Y') ? '1Y' : ranges[ranges.length - 1][0];
  box.classList.add('stock');
  box.innerHTML = `<div class="stk-top"><div class="stk-read" aria-live="polite"><b class="stk-v"></b><span class="stk-d"></span><span class="stk-when"></span></div>
    <div class="seg stk-rng" role="group" aria-label="Time range">${ranges.map(([n]) => `<button data-r="${n}" aria-pressed="${n === pick}" class="${n === pick ? 'on' : ''}">${n}</button>`).join('')}</div></div>
    <div class="stk-plot"></div>`;
  const plot = box.querySelector('.stk-plot'), vEl = box.querySelector('.stk-v'), dEl = box.querySelector('.stk-d'), wEl = box.querySelector('.stk-when');
  const cap = L.live_cap_mcm;
  const fullTxt = (p) => (cap && p.s != null && p.s >= 0 ? ` · ${fmt(100 * Math.min(p.s / cap, 1.5), 0)}% full` : '');
  const dfmt = (t) => new Date(t).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  let pts = all, ref = all[0], label = '';
  const show = (p, live) => {
    const d = p.v - ref.v, c = d >= 0 ? UP : DOWN;
    vEl.textContent = `${fmt(p.v, 2)} m`;
    dEl.textContent = `${d >= 0 ? '+' : '−'}${fmt(Math.abs(d), 2)} m${ref.v ? ` (${d >= 0 ? '+' : '−'}${fmt(Math.abs(100 * d / ref.v), 2)}%)` : ''}`;
    dEl.style.color = c;
    wEl.textContent = live ? `${label} · last reading ${dfmt(p.t)}${fullTxt(p)}` : `${dfmt(p.t)}${fullTxt(p)} · since ${dfmt(ref.t)}`;
  };
  let c = null;
  const draw = (name) => {
    const days = RANGES.find(([n]) => n === name)[1];
    pts = days === Infinity ? all : all.filter((p) => p.t >= last.t - days * 864e5);
    if (pts.length < 2) pts = all.slice(-2);
    ref = pts[0]; label = name === 'All' ? 'since records began' : `past ${{ '1M': 'month', '3M': '3 months', '6M': '6 months', '1Y': 'year', '3Y': '3 years', '5Y': '5 years' }[name]}`;
    const col = last.v >= ref.v ? UP : DOWN;
    const lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v)), pad = Math.max((hi - lo) * 0.12, 0.2);
    const mark = [{ yAxis: ref.v, lineStyle: { color: '#4a4a4a', type: [3, 4] }, label: { formatter: `${fmt(ref.v, 2)} m at start`, color: C.faint, position: 'insideStartTop' } }];
    if (L.frl_m && L.frl_m <= hi + pad * 3) mark.push({ yAxis: L.frl_m, label: { formatter: 'full', color: C.faint, position: 'insideEndTop' } });
    if (L.mddl_m && L.mddl_m >= lo - pad * 3) mark.push({ yAxis: L.mddl_m, label: { formatter: 'lowest usable', color: C.faint, position: 'insideEndTop' } });
    const short = (last.t - ref.t) / 864e5 <= 100;
    const opt = {
      grid: { left: 8, right: 12, top: 14, bottom: 28, containLabel: true },
      tooltip: { trigger: 'axis', showContent: false, axisPointer: { type: 'cross', snap: true, lineStyle: { color: '#6a6a6a', type: 'dashed' },
        crossStyle: { color: '#6a6a6a', type: 'dashed' }, label: { backgroundColor: '#2a2a2a', color: C.ink, fontSize: 11, padding: [3, 6],
          formatter: (a) => (a.axisDimension === 'x' ? dfmt(a.value) : `${fmt(a.value, 2)} m`) } } },
      legend: { show: false },
      xAxis: { type: 'time', min: ref.t, max: last.t, splitLine: { show: false }, boundaryGap: false,
        ...(short ? { axisLabel: { formatter: (v) => new Date(v).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) } } : {}) },
      yAxis: { type: 'value', position: 'right', scale: true, min: Math.floor((lo - pad) * 10) / 10, max: Math.ceil((hi + pad) * 10) / 10,
        axisLabel: { formatter: (v) => fmt(v, hi - lo < 3 ? 1 : 0), showMinLabel: false, showMaxLabel: false } },
      series: [{ name: 'Water level', type: 'line', data: pts.map((p) => [p.t, p.v]), showSymbol: false,
        symbol: 'circle', symbolSize: 9, itemStyle: { color: col, borderColor: C.abyss, borderWidth: 2 },
        lineStyle: { width: 2, color: col }, areaStyle: fade(col, 0.2), emphasis: { scale: 1.2, focus: 'none' },
        animationDuration: CALM ? 0 : 700, animationEasing: 'cubicOut',
        markLine: { symbol: 'none', silent: true, lineStyle: { type: 'dashed', color: '#3a3a3a', width: 1 }, label: { fontSize: 11 }, data: mark },
        markPoint: { symbol: 'circle', symbolSize: 9, itemStyle: { color: col, borderColor: C.abyss, borderWidth: 2 }, data: [{ coord: [last.t, last.v] }], label: { show: false } } }],
    };
    if (c) c.setOption(base(opt), { replaceMerge: ['series'] });
    else {
      c = chart(plot, opt);
      c.on('updateAxisPointer', (e) => {
        const ax = (e.axesInfo || []).find((q) => q.axisDim === 'x');
        if (!ax) return;
        let k = 0, best = Infinity;
        pts.forEach((p, i) => { const g = Math.abs(p.t - ax.value); if (g < best) { best = g; k = i; } });
        show(pts[k], false);
      });
      c.getZr().on('globalout', () => show(last, true));
    }
    show(last, true);
  };
  box.querySelectorAll('.stk-rng button').forEach((bt) => bt.addEventListener('click', () => {
    box.querySelectorAll('.stk-rng button').forEach((o) => { o.classList.toggle('on', o === bt); o.setAttribute('aria-pressed', o === bt); });
    draw(bt.dataset.r);
  }));
  draw(pick);
}

// --- what changed: two photos side by side, the change highlighted
const CHG = { exposed: '#f5c542', flooded: '#3d6bff' };   // yellow = lakebed that dried up, blue = land that went under
const BACK = [[0, 'Last image'], [1, '1 month'], [3, '3 months'], [6, '6 months'], [12, '1 year'], [24, '2 years'], [30, '30 months']];
const ago = (iso) => { if (!iso) return 'not yet';
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 2 ? 'just now' : m < 90 ? `${m} minutes ago` : m < 36 * 60 ? `${Math.round(m / 60)} hours ago` : `${Math.round(m / 1440)} days ago`; };

async function changeBlock(box, rid) {
  const [D, G] = await Promise.all([api(`/api/r/${rid}/monitor`, { fresh: true }).catch(() => null), api(`/api/r/${rid}/geo`).catch(() => null)]);
  if (!G || !G.water_now) { box.append(h('<p class="muted">The water has not been outlined on a clear image yet.</p>')); return; }
  const st = (D && D.state) || {};
  // online copy: only the comparisons that were packed, and the day photos only where both days have one
  const back = window.RIS_ONLINE && D ? BACK.filter(([m]) => (m ? (D.packed || []).includes(m) : D.change)) : BACK;
  if (!back.length) { box.append(h('<p class="muted">There is no earlier clear photo of this lake to compare with yet.</p>')); return; }
  const start = back[0][0];
  box.append(h(`<div class="seg periods" role="group" aria-label="Compare today with">${back.map(([m, t]) =>
    `<button class="${m === start ? 'on' : ''}" data-m="${m}" aria-pressed="${m === start}">${t}</button>`).join('')}</div>`));
  const story = h('<p class="story" aria-live="polite"></p>'); box.append(story);
  const wrap = h(`<div class="cmpgrid">
    <div class="map cmpmap" id="cmapA" role="img" aria-label="The lake on the earlier date"><span class="cmptag" id="ctagA"></span></div>
    <div class="map cmpmap" id="cmapB" role="img" aria-label="The lake today"><span class="cmptag" id="ctagB"></span></div></div>`);
  box.append(wrap);
  box.append(h(`<div class="cmpbar"><div class="cmpleg">
      <span class="key"><i style="background:${CHG.exposed}"></i>Dried up since then</span>
      <span class="key"><i style="background:${CHG.flooded}"></i>Newly under water</span>
      <span class="key"><i class="line"></i>Edge of the water that day</span>
      <span class="key"><i style="background:#8a939b"></i>Not seen that day (cloud), no change claimed there</span></div>
    <label class="tog"><input type="checkbox" id="cphoto" checked> Photo of each day</label></div>`));
  box.append(h(`<p class="srcline">Sentinel-2 and Landsat. New photos are looked for every ${D ? D.every_hours : 5} hours; last look ${ago(st.checked)}.
    <button class="linkbtn" id="mnow">Look now</button> <span id="mmsg"></span></p>`));

  const bbox = (gj) => { let x0 = 180, y0 = 90, x1 = -180, y1 = -90;
    const walk = (a) => (typeof a[0] === 'number' ? (x0 = Math.min(x0, a[0]), y0 = Math.min(y0, a[1]), x1 = Math.max(x1, a[0]), y1 = Math.max(y1, a[1])) : a.forEach(walk));
    walk(gj.coordinates); return [x0, y0, x1, y1]; };
  const photoBox = box.querySelector('#cphoto');
  const maps = await Promise.all(['#cmapA', '#cmapB'].map((id) => map3d(box.querySelector(id), { bounds: bbox(G.water_now.geojson), pitch: 0, bearing: 0, exaggeration: 1 })));
  let lock = false;
  maps.forEach((m, i) => m.on('move', () => { if (lock) return; lock = true;
    maps[1 - i].jumpTo({ center: m.getCenter(), zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() }); lock = false; }));
  const photo = (s, d) => (s && d ? api(`/api/r/${rid}/photo?sensor=${s}&date=${d}`).catch(() => null) : null);
  let cur = null;
  const side = (ph, outline, patch, col, hidden) => {
    const S = {}, Ls = [];
    // The background map is a photo from some other date: hide it under the day's own photo, so a slow
    // tile never shows old water next to this day's edge.
    if (ph) { S.ph = { type: 'image', url: ph.url, coordinates: ph.coordinates };
      Ls.push({ id: 'cover', type: 'background', paint: { 'background-color': '#1c2226' } },
        { id: 'ph', type: 'raster', source: 'ph', paint: { 'raster-fade-duration': 0, 'raster-resampling': 'linear' } }); }
    if (outline) { S.ol = { type: 'geojson', data: outline };
      Ls.push({ id: 'of', type: 'fill', source: 'ol', paint: { 'fill-color': C.water, 'fill-opacity': ph ? 0 : 0.22 } },
        { id: 'ol', type: 'line', source: 'ol', paint: { 'line-color': '#e8f8ff', 'line-width': 1.3 } }); }
    if (hidden) { S.hd = { type: 'geojson', data: hidden };
      Ls.push({ id: 'hf', type: 'fill', source: 'hd', paint: { 'fill-color': '#8a939b', 'fill-opacity': 0.55 } }); }
    if (patch) { S.pt = { type: 'geojson', data: patch };
      Ls.push({ id: 'pf', type: 'fill', source: 'pt', paint: { 'fill-color': col, 'fill-opacity': 0.82 } }); }
    return [S, Ls];
  };
  const draw = async (c) => {
    cur = c;
    const tA = box.querySelector('#ctagA'), tB = box.querySelector('#ctagB');
    if (!c) { tA.textContent = ''; tB.textContent = `${dstr(G.water_now.date)}, today`;
      setLayers(maps[0], 'cmp', {}, []); setLayers(maps[1], 'cmp', ...side(null, G.water_now.geojson)); return; }
    tA.textContent = dstr(c.from_date); tB.textContent = `${dstr(c.to_date)}, today`;
    const paint = (pa, pb) => {
      if (cur !== c) return;
      setLayers(maps[0], 'cmp', ...side(pa, c.from_geojson, c.exposed, CHG.exposed, c.from_hidden));
      setLayers(maps[1], 'cmp', ...side(pb, c.to_geojson || G.water_now.geojson, c.flooded, CHG.flooded, c.to_hidden));
    };
    paint(null, null);                       // the outlines straight away; the day photos when they are ready
    if (photoBox.checked) Promise.all([photo(c.from_sensor, c.from_date), photo(c.to_sensor, c.to_date)])
      .then(([pa, pb]) => { if (window.RIS_ONLINE && !(pa && pb)) return;      // a photo on one side only would mislead
        if ((pa && pa.url) || (pb && pb.url)) paint(pa && pa.url ? pa : null, pb && pb.url ? pb : null); });
  };
  photoBox.onchange = () => draw(cur);
  const tell = (c) => {
    if (!c) { story.textContent = 'There is no earlier clear photo to compare with yet.'; return; }
    const d = c.change_km2, dry = c.exposed_km2, wet = c.flooded_km2;
    const size = Math.abs(d) < 0.05 ? `stayed at about ${fmt(c.to_km2, 0)} km²`
      : `${d < 0 ? 'shrank' : 'grew'} from ${fmt(c.from_km2, 0)} to ${fmt(c.to_km2, 0)} km²${c.change_pct != null ? ` (${pct(c.change_pct, 0)})` : ''}`;
    const parts = [];
    if (dry >= 0.05) parts.push(`<mark class="y">${fmt(dry, 1)} km² of lakebed dried up</mark>`);
    if (wet >= 0.05) parts.push(`<mark class="b">${fmt(wet, 1)} km² went under water</mark>`);
    const lv = c.from_level_m != null && c.to_level_m != null
      ? ` The water level ${Math.abs(c.to_level_m - c.from_level_m) < 0.1 ? `stayed near ${fmt(c.to_level_m, 1)} m` : `${c.to_level_m < c.from_level_m ? 'fell' : 'rose'} from ${fmt(c.from_level_m, 1)} to ${fmt(c.to_level_m, 1)} m`}.` : '';
    const dm = Math.abs(new Date(c.from_date).getMonth() - new Date(c.to_date).getMonth()), season = c.months && Math.min(dm, 12 - dm) >= 2
      ? ' <span class="muted">These dates fall in different seasons; compare 1 or 2 years apart to see the year-on-year change.</span>' : '';
    const strip = Math.abs(d) - Math.abs(wet - dry);
    const thin = Math.abs(d) >= 0.1 && strip >= Math.max(0.1, 0.1 * Math.abs(d))
      ? ` The other ${fmt(strip, 1)} km² is a thin strip all along the shore, ${d > 0 ? 'where the rising water crept up the bank' : 'where the falling water left the bank'}; it is too narrow to colour at this zoom.` : '';
    story.innerHTML = `Between ${dstr(c.from_date)} and ${dstr(c.to_date)} the lake ${size}.${lv}${parts.length ? ` ${parts.join(' and ')}.` : ''}${thin}${season}`;
  };
  const pick = async (m, btn) => {
    box.querySelectorAll('.periods button').forEach((x) => { const on = x === btn; x.classList.toggle('on', on); x.setAttribute('aria-pressed', on); });
    if (!m) { tell(D && D.change); return draw(D && D.change); }
    let c = await api(`/api/r/${rid}/compare/${m}`, { fresh: true });
    for (let tries = 0; c.available === null && tries < 3; tries++) {
      story.textContent = 'Drawing the lake’s edge on the photo from then… about half a minute.';
      await post(`/api/r/${rid}/jobs/compare${m}`);
      for (;;) { await new Promise((r) => setTimeout(r, 2500));
        const j = await api(`/api/r/${rid}/job`, { fresh: true });
        if (j.state !== 'running') { if (j.state !== 'done') { story.textContent = `Stopped: ${j.message}`; return; } break; } }
      c = await api(`/api/r/${rid}/compare/${m}`, { fresh: true });
    }
    if (btn.getAttribute('aria-pressed') !== 'true') return;
    if (!c.available) { story.textContent = `No clear photo from about ${BACK.find((b) => b[0] === m)[1]} ago to compare with.`; return draw(null); }
    tell(c); draw(c);
  };
  box.querySelector('.periods').onclick = (e) => { const b = e.target.closest('button[data-m]'); if (b) pick(+b.dataset.m, b); };
  if (D && D.change) { tell(D.change); draw(D.change); } else { const m = start || 1, b = box.querySelector(`.periods button[data-m="${m}"]`); if (b) pick(m, b); else tell(null); }
  if (window.RIS_ONLINE) { if (!(D && D.day_photos)) box.querySelector('.tog').remove(); box.querySelector('#mnow').remove(); return; }
  box.querySelector('#mnow').onclick = async (e) => {
    e.target.disabled = true; const msg = box.querySelector('#mmsg'); msg.textContent = 'Looking…';
    await post(`/api/r/${rid}/jobs/monitor`);
    const poll = async () => { const j = await api(`/api/r/${rid}/job`, { fresh: true });
      if (j.state === 'running') { msg.textContent = j.message || 'Looking…'; return setTimeout(poll, 2500); }
      msg.textContent = j.state === 'done' ? 'Done. Reloading…' : `Stopped: ${j.message}`;
      if (j.state === 'done') { forget(`/api/r/${rid}`); setTimeout(() => location.reload(), 800); } };
    poll();
  };
}

// --- the reservoir and its catchment
/** Every [lon, lat] pair in any GeoJSON object (Feature, FeatureCollection or geometry). */
function coordsOf(g, out = []) {
  if (!g) return out;
  if (typeof g[0] === 'number') { out.push(g); return out; }
  if (Array.isArray(g)) { g.forEach((x) => coordsOf(x, out)); return out; }
  if (g.features) g.features.forEach((f) => coordsOf(f, out));
  else if (g.geometry) coordsOf(g.geometry, out);
  else if (g.geometries) g.geometries.forEach((x) => coordsOf(x, out));
  else if (g.coordinates) coordsOf(g.coordinates, out);
  return out;
}
/** [west, south, east, north] of a list of [lon, lat] pairs, or null. */
function bboxOf(c) {
  if (!c.length) return null;
  const xs = c.map((p) => p[0]), ys = c.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

/** Plain-words card for one river feeding the reservoir. */
function riverCardHtml(p, RV) {
  const t = (x) => (x == null ? 'not known' : x >= 1e6 ? `${fmt(x / 1e6, 1)} million tonnes` : x >= 1e3 ? `${fmt(x / 1e3, 0)} thousand tonnes` : `${fmt(x, 0)} tonnes`);
  const now = p.flow_now, typ = p.flow_typical;
  const vs = now != null && typ ? (now > 1.5 * typ ? 'much more than usual' : now > 1.1 * typ ? 'more than usual' : now < 0.5 * typ ? 'much less than usual' : now < 0.9 * typ ? 'less than usual' : 'about usual') : '';
  if (p.no_flow) return `<b>${esc(p.name)}</b>`
    + (p.share != null ? `<br>Drains ${fmt(100 * Math.min(p.share, 1), 0)}% of the land that feeds the dam` : '')
    + (p.upstream_km2 != null ? `<br>${fmt(p.upstream_km2, 0)} km² of land drains into it` : '')
    + '<br><span class="muted small">River line: HydroRIVERS. No river-flow record for this dam yet.</span>';
  return `<b>${esc(p.name)}</b>`
    + (p.share != null ? `<br>Drains ${fmt(100 * Math.min(p.share, 1), 0)}% of the land that feeds the dam` : '')
    + (now != null ? `<br><b>Water now:</b> ${fmt(now, 0)} m³ a second${vs ? ` (${vs})` : ''}` : '')
    + `<br><b>Mud now:</b> about ${t(p.mud_now_t)} a day`
    + `<br><b>Mud this year:</b> ${t(p.mud_year_t)}${p.mud_share != null ? `, ${fmt(100 * p.mud_share, 0)}% of the dam's mud` : ''}`
    + (RV.rain_7d_mm != null ? `<br><b>Rain on the catchment, last 7 days:</b> ${fmt(RV.rain_7d_mm, 0)} mm` : '')
    + `<br><span class="muted small">River water: GloFAS river model. Mud: estimate, yearly total fixed to the dam's real silt loss. ${dstr(p.date)}</span>`;
}

async function mapBlock(box, rid, R) {
  const G = await api(`/api/r/${rid}/geo`);
  const RV = await api(`/api/r/${rid}/rivers`).catch(() => ({ available: false, features: [] }));
  const opts = [['water', 'Water today', !!G.water_now], ['rivers', 'Rivers', RV.features.length > 0], ['catch', 'Catchment', !!G.catchment], ['inlets', 'River inlets', G.inlets.length > 0],
    ['wall', 'Dam wall', !!G.dam_wall], ['ups', 'Dams upstream', G.upstream.length > 0], ['depth', 'Depth', R.has.depth_info], ['laser', 'Laser heights', true]];
  if (window.RIS_ONLINE && !(await api(`/api/r/${rid}/laser`).catch(() => ({}))).available) opts.find((o) => o[0] === 'laser')[2] = false;
  const on = { water: !!G.water_now, rivers: RV.features.length > 0, catch: false, inlets: RV.features.length === 0, wall: true, ups: false, depth: false, laser: false };
  const mapWrap = h(`<div class="mapwrap"><div class="map" style="height:620px"></div><div class="chips" role="group" aria-label="Show on the map">${opts.filter((o) => o[2]).map(([k, t]) =>
    `<button data-k="${k}" aria-pressed="${on[k]}">${t}</button>`).join('')}</div></div>`);
  box.append(mapWrap); const mapEl = mapWrap.querySelector('.map');
  const keysEl = h('<div class="cmpleg mapkeys"></div>'); box.append(keysEl);
  const buttons = [['Reservoir', G.view]]; if (G.catchment) buttons.push(['Whole catchment', G.catchment.bounds]);
  const jobs = [];
  if (!G.water_now) jobs.push(['water_now', "Outline today's water"]);
  if (!G.catchment) jobs.push(['catchment', 'Find the catchment']);
  if (!G.dam_wall) jobs.push(['dam_wall', 'Find the dam wall']);
  if (jobs.length && !window.RIS_ONLINE) {
    const jb = h(`<p class="srcline">Missing: ${jobs.map(([k, t]) => `<button class="linkbtn" data-job="${k}">${t}</button>`).join(', ')} <span id="ojmsg"></span></p>`);
    box.append(jb);
    jb.onclick = async (e) => {
      const b = e.target.closest('button[data-job]'); if (!b) return;
      b.disabled = true; jb.querySelector('#ojmsg').textContent = 'Working… a few minutes.';
      await post(`/api/r/${rid}/jobs/${b.dataset.job}`);
      const poll = async () => { const j = await api(`/api/r/${rid}/job`, { fresh: true });
        if (j.state === 'running') return setTimeout(poll, 2500);
        jb.querySelector('#ojmsg').textContent = j.state === 'done' ? 'Done. Reloading…' : `Stopped: ${j.message}`;
        if (j.state === 'done') { forget(`/api/r/${rid}`); setTimeout(() => location.reload(), 600); } };
      poll();
    };
  }
  const map = await map3d(mapEl, { bounds: G.view, buttons });
  let depth = null, laser = null, dayPh = null;
  const draw = async () => {
    const S = {}, L = [];
    if (on.catch && G.catchment) { S.catch = { type: 'geojson', data: G.catchment.geojson };
      L.push({ id: 'cf', type: 'fill', source: 'catch', paint: { 'fill-color': '#e6c36a', 'fill-opacity': 0.05 } },
        { id: 'cl', type: 'line', source: 'catch', paint: { 'line-color': '#e6c36a', 'line-width': 2 } }); }
    if (on.depth) { depth = depth || await api(`/api/r/${rid}/depth-overlay`);
      S.depth = { type: 'image', url: depth.url, coordinates: depth.coordinates };
      L.push({ id: 'd', type: 'raster', source: 'depth', paint: { 'raster-opacity': 0.85, 'raster-resampling': 'linear' } }); }
    if (on.water && G.water_now && !on.depth) {
      if (dayPh === null) { dayPh = {};      // ask once; the map is drawn now and again when the photo is ready
        api(`/api/r/${rid}/photo?sensor=${G.water_now.sensor}&date=${G.water_now.date}`, { fresh: true })
          .then((x) => { if (x && x.url) { dayPh = x; draw(); } }).catch(() => {}); }
      if (dayPh && dayPh.url) { S.dph = { type: 'image', url: dayPh.faded || `${dayPh.url}?fade=1`, coordinates: dayPh.coordinates };
        L.push({ id: 'dph', type: 'raster', source: 'dph', paint: { 'raster-fade-duration': 0 } }); } }
    if (on.water && G.water_now) { S.water = { type: 'geojson', data: G.water_now.geojson };
      L.push({ id: 'wf', type: 'fill', source: 'water', paint: { 'fill-color': C.water, 'fill-opacity': on.depth || (dayPh && dayPh.url) ? 0 : 0.28 } },
        { id: 'wl', type: 'line', source: 'water', paint: { 'line-color': '#bfe9f4', 'line-width': 1.3 } }); }
    if (on.wall && G.dam_wall) { S.wall = { type: 'geojson', data: G.dam_wall };
      L.push({ id: 'wc', type: 'line', source: 'wall', paint: { 'line-color': '#ffffff', 'line-width': 8, 'line-opacity': 0.7 } },
        { id: 'w', type: 'line', source: 'wall', paint: { 'line-color': '#ff5a4f', 'line-width': 5 } }); }
    if (on.rivers && RV.features.length) { S.riv = { type: 'geojson', data: RV };
      L.push({ id: 'rvh', type: 'line', source: 'riv', filter: ['!=', ['geometry-type'], 'Point'], paint: { 'line-color': '#7fd0ff', 'line-width': 14, 'line-opacity': 0 } },
        { id: 'rv', type: 'line', source: 'riv', filter: ['!=', ['geometry-type'], 'Point'], layout: { 'line-cap': 'round', 'line-join': 'round' },
          paint: { 'line-color': '#7fd0ff', 'line-width': ['interpolate', ['linear'], ['coalesce', ['get', 'share'], 0.1], 0, 1.5, 1, 4.5], 'line-opacity': 0.9 } },
        { id: 'rvp', type: 'circle', source: 'riv', filter: ['==', ['geometry-type'], 'Point'], paint: { 'circle-color': '#7fd0ff', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2,
          'circle-radius': ['interpolate', ['linear'], ['coalesce', ['get', 'share'], 0.1], 0, 5, 1, 10] } }); }
    if (on.inlets && G.inlets.length) { S.inl = { type: 'geojson', data: { type: 'FeatureCollection', features: G.inlets.map((i) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [i.lon, i.lat] },
        properties: { up: i.upstream_km2, share: Math.min(1, i.share_of_dam_catchment || 0) } })) } };
      L.push({ id: 'i', type: 'circle', source: 'inl', paint: { 'circle-color': '#2fd0b0', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2, 'circle-radius': ['interpolate', ['linear'], ['get', 'share'], 0, 5, 1, 11] } }); }
    if (on.laser) { laser = laser || await api(`/api/r/${rid}/laser`);
      if (laser.available) { S.las = { type: 'geojson', data: laser.geojson };
        L.push({ id: 'lz', type: 'circle', source: 'las', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 9, 2, 13, 4.5],
          'circle-color': ['interpolate', ['linear'], ['get', 'h'], laser.lo, LASER[0], (laser.lo + laser.hi) / 2, LASER[1], laser.hi, LASER[2]],
          'circle-stroke-color': '#000000', 'circle-stroke-width': 0.6 } }); } }
    if (on.ups && G.upstream.length) { S.ups = { type: 'geojson', data: { type: 'FeatureCollection', features: G.upstream.map((u) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [u.lon, u.lat] }, properties: u })) } };
      L.push({ id: 'u', type: 'circle', source: 'ups', paint: { 'circle-color': '#fff', 'circle-radius': 4.5, 'circle-stroke-color': '#ff5a4f', 'circle-stroke-width': 2 } }); }
    setLayers(map, 'ov', S, L);
    const riverCard = (p) => riverCardHtml(p, RV);
    hovers(map, 'ov:rvh', riverCard); hovers(map, 'ov:rvp', riverCard);
    popups(map, 'ov:w', (p) => `<b>${esc(p.name)}</b><br>${fmt(p.length_m)} m long${G.dam_height_m ? `<br>dam ${fmt(G.dam_height_m)} m high` : ''}`);
    popups(map, 'ov:lz', (p) => `<b>Ground height ${fmt(p.h, 1)} m</b><br>ICESat-2 laser, ${p.d}`);
    popups(map, 'ov:i', (p) => `<b>River inlet</b><br>${fmt(p.up)} km² drain here`);
    popups(map, 'ov:u', (p) => `<b>${esc(p.display_name)}</b><br>dam upstream${p.cap_mcm ? `, ${fmt(p.cap_mcm)} MCM` : ''}`);
    const k = [];
    if (on.water && G.water_now) k.push(`<span class="key"><i style="background:${C.water}"></i>Water on ${dstr(G.water_now.date)}, ${fmt(G.water_now.area_km2)} km²${dayPh && dayPh.url ? ', drawn on that day’s satellite photo' : ''}</span>`);
    if (on.wall && G.dam_wall) k.push('<span class="key"><i style="background:#ff5a4f"></i>Dam wall</span>');
    if (on.inlets && G.inlets.length) k.push('<span class="key"><i style="background:#2fd0b0;border-radius:50%"></i>River inlet, bigger brings more water</span>');
    if (on.rivers && RV.features.length) k.push('<span class="key"><i style="background:#7fd0ff"></i>Rivers bringing water in, thicker carries more (hover one)</span>');
    if (on.catch && G.catchment) k.push(`<span class="key"><i style="background:#e6c36a"></i>Catchment, ${fmt(G.catchment.area_km2)} km²</span>`);
    if (on.ups) k.push(`<span class="key"><i style="background:#fff;border-radius:50%"></i>${G.upstream.length} dams upstream</span>`);
    keysEl.innerHTML = k.join('')
      + (on.laser && laser ? (laser.available ? legendBar(LASER, `${fmt(laser.lo, 0)} m`, `${fmt(laser.hi, 0)} m`, `ground height, ${fmt(laser.points)} laser points`) : '<span class="muted small">No laser points on the dry bed yet.</span>') : '')
      + (on.depth && depth ? legendBar(depth.palette, '0 m', `${fmt(depth.max_depth_m)} m`, 'depth at full level') : '')
      + (on.depth && depth && /not measured/.test((depth.info || {}).deep_source || '')
        ? `<span class="small muted">The clear middle has never been dry in any satellite image and this reservoir has no gauge, so its depth there is not measured. Only the bed that dries out (${fmt(depth.info.lowest_seen_m, 1)}–${fmt(depth.info.full_level_m, 1)} m) is shown.</span>` : '');
  };
  // Turning a layer on moves the camera to it: the whole catchment, a close look at the dam wall, all inlets /
  // upstream dams. Turning the catchment off comes back to the reservoir.
  // A big area is framed nearly straight down (a steep tilt pushes its far half off the top); close views keep the tilt.
  const fly = (b, maxZoom = 16, padding = 50, pitch = 60) => b && map.fitBounds([[b[0], b[1]], [b[2], b[3]]],
    { padding, maxZoom, pitch, bearing: pitch < 30 ? 0 : -20, duration: 2200 });
  const pts = (list) => bboxOf(list.map((p) => [p.lon, p.lat]).concat(G.view ? [[G.view[0], G.view[1]], [G.view[2], G.view[3]]] : []));
  const focus = { catch: () => fly(G.catchment && G.catchment.bounds, 12, 60, 15),
    wall: () => fly(bboxOf(coordsOf(G.dam_wall)), 15.5, 140, 50),
    inlets: () => fly(pts(G.inlets)), rivers: () => fly(G.catchment ? G.catchment.bounds : G.view, 11, 60, 25), ups: () => fly(G.catchment ? G.catchment.bounds : pts(G.upstream), 12, 60, 15),
    water: () => fly(G.view), depth: () => fly(G.view), laser: () => fly(G.view) };
  box.querySelector('.chips').onclick = (e) => { const b = e.target.closest('button[data-k]'); if (!b) return;
    const k = b.dataset.k; on[k] = !on[k]; b.setAttribute('aria-pressed', on[k]); draw();
    if (on[k]) focus[k] && focus[k](); else if (k === 'catch' || k === 'ups') fly(G.view); };
  draw();
}

// --- how sure: one line per result, the evidence one click away
function trustBlock(el, T) {
  const b = block('How sure we are', 'Each result is graded by how well it was checked against an independent measurement. Open one to see the evidence.');
  b.append(h(`<ul class="trust2">${T.map((t) => `<li><details><summary>${grade(t.grade)}<span class="r">${esc(t.result)}</span></summary>
    <p>${esc(t.evidence)}</p></details></li>`).join('')}</ul>`));
  el.append(b);
}

// ------------------------------------------------------------------------------------------ water
const LASER = ['#fbeccd', '#e3a35a', '#9c5b1c'];      // one hue, light = low (near the water), dark = high

async function water(el, rid) {
  const W = await api(`/api/r/${rid}/water`);
  el.append(h(`<section><h2>Water area seen from space</h2><p class="muted">Every clear image since 1985, with the water outlined. Gaps under cloud are filled from 40 years of water history.</p>
    <div class="panel"><div id="wa" class="chart"></div></div></section>`));
  const groups = {};
  for (const r of W.area) { if (!r.usable || r.outlier) continue; const g = SENSOR[r.sensor] || r.sensor; (groups[g] = groups[g] || []).push([r.date, r.area_km2]); }
  const order = ['Landsat 5/7', 'Landsat 8/9', 'Sentinel-2'];
  if (!Object.keys(groups).length) {
    document.getElementById('wa').outerHTML = '<p class="empty" style="padding:40px 0;margin:0">The water record is being recomputed with the latest image checks. It appears here when that run finishes.</p>';
  } else chart(document.getElementById('wa'), {
    tooltip: { trigger: 'item', formatter: (p) => `${p.seriesName}<br>${dstr(p.value[0])}: <b>${fmt(p.value[1], 1)} km²</b>` },
    xAxis: { type: 'time' }, yAxis: { type: 'value', name: 'km²', nameLocation: 'end', nameGap: 12, scale: true },
    series: order.filter((g) => groups[g]).map((g, i) => ({ name: g, type: 'scatter', symbolSize: 4.5, data: groups[g], itemStyle: { color: SERIES[i], opacity: 0.85 } })),
  });
  el.append(h(`<section><h2>Water level</h2><p class="muted">Official daily readings where published, satellite radar altimetry (SWOT, DAHITI), and, before gauges were online, levels read from the shoreline in old images.</p>
    <div class="panel"><div id="wl" class="chart"></div></div><p class="small muted" id="hc"></p></section>`));
  const bySrc = {};
  for (const r of W.levels) (bySrc[r.source] = bySrc[r.source] || []).push([r.date, r.level_m]);
  // Daily gauges and the image record are continuous; altimetry passes are sparse snapshots, so draw them as dots.
  const sparse = (d) => d.length < 120;
  const series = Object.entries(bySrc).slice(0, 6).map(([k, d], i) => sparse(d)
    ? { name: k, type: 'scatter', symbolSize: 6, data: d, itemStyle: { color: SERIES[i], borderColor: C.basin, borderWidth: 1.5 } }
    : { name: k, type: 'line', showSymbol: false, data: d, lineStyle: { width: 1.6 }, itemStyle: { color: SERIES[i] } });
  if (W.history.length) series.push({ name: 'From old shorelines', type: 'scatter', symbolSize: 4, data: W.history.map((r) => [r.date, r.level_cal_m]), itemStyle: { color: C.silt, opacity: 0.8 } });
  chart(document.getElementById('wl'), { xAxis: { type: 'time' }, yAxis: { type: 'value', name: 'm', nameLocation: 'end', nameGap: 12, scale: true },
    tooltip: { valueFormatter: (v) => `${fmt(v, 2)} m` }, dataZoom: [{ type: 'inside' }], series });
  const hc = W.history_check;
  if (hc && hc.median_abs_error_m != null) document.getElementById('hc').innerHTML = `${tag('Satellite')}Old-shoreline levels agree with gauge readings to ${fmt(hc.median_abs_error_m, 2)} m typically (${hc.matched_days} days compared; ${fmt(100 * hc.share_within_1m, 0)}% within 1 m).`;
}


// ------------------------------------------------------------------------------------------ storage
async function storage(el, rid) {
  const S = await api(`/api/r/${rid}/storage`);
  const v = S.validation || {};
  if (v.comparison) {
    const c = v.comparison;
    el.append(h(`<section><h2>Usable storage today</h2><div class="nums">
      ${num('Satellite estimate', fmt(v.satellite.live_mcm), 'MCM', `5–95%: ${fmt(v.satellite.live_p05_mcm)}–${fmt(v.satellite.live_p95_mcm)}`, 'Satellite')}
      ${num(`CWC survey ${c.survey_year}`, fmt(c.survey_live_now_mcm), 'MCM', 'official, live storage', 'Observed')}
      ${num('Difference', pct(c.difference_pct), '', `${fmt(100 * v.satellite.measured_share, 0)}% of the range seen by satellite`)}
      ${c.satellite_loss_rate_mcm_yr != null ? num('Loss rate (satellite)', fmt(c.satellite_loss_rate_mcm_yr, 1), 'MCM/yr', 'live storage', 'Satellite') : ''}
    </div></section>`));
  }
  el.append(h(`<section><h2>Area at each water level</h2><p class="muted">Each dot is one image paired with that day's water level. The fitted curve gives the volume between any two levels; curves from different periods show storage lost in between. The dashed line, where shown, is the area the official daily storage table implies (how much storage rises per metre): a check from a different source.</p>
    <div class="panel"><div id="al" class="chart" style="height:380px"></div></div></section>`));
  const curves = S.curves || [];
  const eraOf = (d) => { const y = new Date(d).getFullYear(); return curves.find((c) => y >= c.start && y <= c.end); };
  const series = curves.map((c, i) => ({ name: c.era, type: 'scatter', symbolSize: 4, itemStyle: { color: SERIES[i], opacity: 0.55 },
    data: S.pairs.filter((p) => eraOf(p.date) === c).map((p) => [p.level_m, p.area_km2]) }));
  curves.forEach((c, i) => series.push({ name: c.era, type: 'line', showSymbol: false, data: c.points, lineStyle: { width: 1.8, color: SERIES[i] }, itemStyle: { color: SERIES[i] }, tooltip: { show: false } }));
  if (S.official_area) series.push({ name: 'Implied by official storage table', type: 'line', showSymbol: false, data: S.official_area.points,
    lineStyle: { width: 1.2, type: [5, 4], color: '#cfcfcf' }, itemStyle: { color: '#cfcfcf' }, tooltip: { show: false }, z: 6 });
  chart(document.getElementById('al'), { tooltip: { trigger: 'item', formatter: (p) => `${p.seriesName}<br>${fmt(p.value[0], 2)} m: <b>${fmt(p.value[1], 1)} km²</b>` },
    xAxis: { type: 'value', name: 'Water level (m)', nameLocation: 'middle', scale: true }, yAxis: { type: 'value', name: 'km²', nameLocation: 'end', nameGap: 12, scale: true }, series });
  if (S.change.length) {
    el.append(h(`<section><h2>Storage lost between periods</h2><table><thead><tr><th>From</th><th>To</th><th class="n">Level range</th>
      <th class="n">Volume then</th><th class="n">Volume later</th><th class="n">Lost</th><th class="n">90% range</th><th class="n">Per year</th></tr></thead><tbody>
      ${S.change.map((r) => `<tr><td>${r.from_era}</td><td>${r.to_era}</td><td class="n">${fmt(r.level_lo_m, 1)}–${fmt(r.level_hi_m, 1)} m</td>
        <td class="n">${fmt(r.volume_old_mcm)}</td><td class="n">${fmt(r.volume_new_mcm)}</td><td class="n">${fmt(r.loss_mcm)}</td>
        <td class="n muted">${fmt(r.loss_p05_mcm)} to ${fmt(r.loss_p95_mcm)}</td><td class="n">${fmt(r.loss_rate_mcm_per_year, 1)}</td></tr>`).join('')}</tbody></table>
      <p class="small muted">${tag('Satellite')}Only the level range both periods saw is compared, so this is a lower bound; silt below the lowest level seen is not counted here. A negative loss means no loss was detected within the noise.</p></section>`));
  }
}

// ------------------------------------------------------------------------------------------ 3D
async function threeD(el, rid, R) {
  if (!R.has.depth_info) { el.append(h(`<div class="empty"><h2>No depth map yet</h2><p>The 3D views need this reservoir's depth map, which is built after the water and level analysis.</p></div>`)); return; }
  const frame = h('<div></div>');
  const show = (v) => {
    frame.innerHTML = v === 'bed'
      ? `<iframe class="viewer" src="/view/${rid}/bed?h=620" style="height:630px" title="3D model of the reservoir bed"></iframe>
         <p class="small muted">The reservoir drained: its floor coloured by height (blue deep, red shallow), set in the real land around it (dark, open terrain data; high ground flattened so the bed stays readable). Heights are stretched so the shape shows. Drag to turn, scroll to zoom, hover for heights, tick Water surface to flood it.
         ${tag('Satellite')}shallow zone measured from images and levels; deep part modelled.</p>`
      : `<div class="note"><b>Modelled.</b> Past and future beds are today's bed with the modelled silt taken away or added; the totals come from our silt model, which learned from boat surveys of other dams; this dam's own survey is not used.</div>
         <iframe class="viewer" src="/view/${rid}/timeline?h=880" style="height:890px" title="The bed as built, today and in future years"></iframe>`;
  };
  const bar = h('<div style="margin:24px 0 16px"></div>');
  if (R.has.sediment) bar.append(seg([['bed', 'Underwater bed'], ['time', 'As built, today and future']], 'bed', show));
  if (R.has.sediment) bar.append(h(`<a class="btn ghost" style="margin-left:12px;text-decoration:none" href="/view/${rid}/sheet" target="_blank" rel="noopener">Open survey-style sheet</a>`));
  el.append(bar);
  el.append(frame); show('bed');
}

// ------------------------------------------------------------------------------------------ sediment
// --- mud coming in: rain on the catchment -> river flow in -> mud carried in, every day
const MUD = { rain: '#6aa9e0', flow: '#3fc1b0', mud: '#c8925a' };
// why a dam has rain and river flow but no mud number (said plainly, never guessed)
function mudWhy(F) {
  if (F.loss_mcm_yr == null) return 'Mud is not worked out yet: how fast this dam fills with silt is not known yet, and the mud amount is tied to that.';
  return 'Mud is not worked out: this dam is small next to the river feeding it and keeps almost none of the mud, so its silt loss cannot tell how much mud passes through.';
}

async function inflowBlock(el, rid) {
  const F = await api(`/api/r/${rid}/inflow`).catch(() => null);
  const sec = h('<section class="inflow"><h2>Mud coming in</h2></section>'); el.append(sec);
  if (!F || !F.available) {
    sec.append(h('<p class="muted">Not worked out for this reservoir yet. Every reservoir is being added a few at a time (the free weather service allows about 40 a day), so check back in a day or two.</p>'));
    return;
  }
  const days = F.days.map((r) => ({ t: new Date(r.date).getTime(), rain: r.rain_mm, q: r.flow_m3s, mud: r.mud_t, lost: r.space_lost_m3 }));
  const last = days[days.length - 1];
  const yr = new Date(last.t).getFullYear();
  const Y = (F.years || []).find((y) => y.year === yr) || {};
  const typical = (F.years || []).filter((y) => y.days >= 360).map((y) => y.mud_t).sort((a, b) => a - b);
  const mid = typical.length ? typical[Math.floor(typical.length / 2)] : null;
  const t = (x) => (x >= 1e6 ? `${fmt(x / 1e6, 1)} million tonnes` : x >= 1e3 ? `${fmt(x / 1e3, 1)} thousand tonnes` : `${fmt(x, 0)} tonnes`);
  const pctCap = F.capacity_mcm && Y.space_lost_m3 ? 100 * Y.space_lost_m3 / (F.capacity_mcm * 1e6) : null;
  const noMud = !days.some((d) => d.mud != null);
  if (noMud) sec.append(h(`<p class="lede">Rain on the land around the dam fills the rivers. Yesterday ${fmt(last.q, 0)} m³ of river water a second came in.
    ${mudWhy(F)}</p>`));
  else sec.append(h(`<p class="lede">Rain on the land around the dam fills the rivers, and the rivers carry mud in. <b>Yesterday about ${t(last.mud)}</b> of mud came in with ${fmt(last.q, 0)} m³ of river water a second.
    So far in ${yr}: <b>${t(Y.mud_t || 0)}</b>${mid ? ` (a typical full year: ${t(mid)})` : ''}, filling about ${fmt((Y.space_lost_m3 || 0) / 1e6, 2)} million m³ of the dam${pctCap != null ? ` (${fmt(pctCap, 2)}% of its space)` : ''}.</p>`));
  const box = h('<div class="panel"><div class="seg" role="group" aria-label="Time range" id="mrng"></div><div class="chart" id="mud3" style="height:460px"></div></div>'); sec.append(box);
  const ev = (F.events || []).slice(0, 5);
  if (ev.length) {
    sec.append(h(`<div><h3>Biggest mud events</h3><ol class="mudev">${ev.map((e) => `<li><b>${dstr(e.start)}${e.end !== e.start ? ` – ${dstr(e.end)}` : ''}</b>: ${t(e.mud_t)}, river up to ${fmt(e.peak_flow_m3s, 0)} m³/s${e.rain_mm != null ? `, ${fmt(e.rain_mm, 0)} mm of rain` : ''}</li>`).join('')}</ol></div>`));
  }
  sec.append(h(`<p class="small muted">How this is worked out: rain from Open-Meteo averaged over the catchment; river flow from the GloFAS river model at ${F.inlets} river inlet${F.inlets > 1 ? 's' : ''}${noMud ? '.' : `; mud from the river flow (more water carries much more mud: mud grows with flow to the power ${F.rating_b}).`}
    ${noMud ? '' : `The yearly total is fixed to the space this dam really loses each year — ${esc(F.loss_source || 'our sediment model')}${F.loss_kind === 'observed' ? ' (measured)' : ' (estimated)'} — about ${fmt(F.loss_mcm_yr, 1)} million m³ a year, with ${fmt(100 * F.trap_efficiency, 0)}% of the mud staying in the dam.
    So the yearly amount is checked; the day-by-day split is an estimate.`} Updated every day.</p>`));

  const RNG = [['3M', 92], ['1Y', 366], ['All', Infinity]];
  let rng = '1Y';
  const c = chart(box.querySelector('#mud3'), {});
  const draw = () => {
    const span = RNG.find(([n]) => n === rng)[1];
    const p = days.filter((d) => last.t - d.t <= span * 864e5);
    const grids = [{ top: 26, height: 90 }, { top: 168, height: 110 }, { top: 330, height: 100 }];
    const xa = grids.map((g, k) => ({ type: 'time', gridIndex: k, axisLabel: { show: k === 2 } }));
    const ya = [['Rain, mm', 0], ['River flow, m³/s', 1], ['Mud in, tonnes', 2]].map(([n, k]) => ({ type: 'value', gridIndex: k, name: n, nameLocation: 'end', nameGap: 10, nameTextStyle: { align: 'right', padding: [0, 0, 0, 0] }, splitNumber: 3, position: 'right' }));
    c.setOption(base({
      grid: grids.map((g) => ({ ...g, left: 8, right: 60, containLabel: false })), xAxis: xa, yAxis: ya,
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      tooltip: { trigger: 'axis', formatter: (ps) => { const d = new Date(ps[0].value[0]).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
        const row = days.find((x) => x.t === ps[0].value[0]) || {};
        return `<b>${d}</b><br>Rain ${row.rain != null ? `${fmt(row.rain, 1)} mm` : 'not known'}<br>River ${fmt(row.q, 0)} m³/s<br>Mud in ${t(row.mud || 0)}`; } },
      series: [
        { type: 'bar', xAxisIndex: 0, yAxisIndex: 0, data: p.map((d) => [d.t, d.rain]), itemStyle: { color: MUD.rain }, barMaxWidth: 6 },
        { type: 'line', xAxisIndex: 1, yAxisIndex: 1, data: p.map((d) => [d.t, d.q]), showSymbol: false, lineStyle: { width: 2, color: MUD.flow }, areaStyle: { color: MUD.flow, opacity: 0.12 } },
        { type: 'line', xAxisIndex: 2, yAxisIndex: 2, data: p.map((d) => [d.t, d.mud]), showSymbol: false, lineStyle: { width: 2, color: MUD.mud }, areaStyle: { color: MUD.mud, opacity: 0.25 } },
      ],
    }), { replaceMerge: ['series', 'xAxis', 'yAxis', 'grid'] });
  };
  box.querySelector('#mrng').replaceWith(seg(RNG.map(([n]) => [n, n]), rng, (v) => { rng = v; draw(); }));
  draw();
}

async function sediment(el, rid, R) {
  await inflowBlock(el, rid);
  let first;
  try { first = await api(`/api/r/${rid}/sediment`); } catch (e) {
    el.append(h(`<div class="empty"><h2>No sediment picture yet</h2><p>${esc(e.message)}.</p></div>`)); return; }
  const M = first.meta, hasMeas = R.has.bed_change;
  let style = 'heat', year = M.now_year, ready = false;      // ready: the map has loaded (a button may be pressed before)
  const intro = h('<div></div>'); el.append(intro);
  const top = h('<div style="margin:22px 0 14px;display:flex;gap:16px;align-items:center;flex-wrap:wrap"></div>'); el.append(top);
  top.append(seg([['heat', 'Heat surface'], ['cells', 'Raised cells'], ...(hasMeas ? [['measured', 'Measured change']] : [])], style, (v) => { style = v; if (ready) draw(); }));
  top.append(h(`<a class="btn ghost" style="text-decoration:none" href="/view/${rid}/sheet" target="_blank" rel="noopener" title="Capacity table at every level, curves, new zero level, loss and useful life">Open survey-style sheet</a>`));
  const wrap = h(`<div class="split"><div class="map" id="smap"></div><div class="ctl" id="sctl"></div></div>`); el.append(wrap);
  el.append(h(`<p class="small muted">${attribution}</p>`));
  el.append(h(`<section><h2>Storage lost to silt over time</h2><div class="panel"><div id="sl" class="chart"></div></div></section>`));
  const G = await api(`/api/r/${rid}/geo`);
  const map = await map3d(document.getElementById('smap'), { bounds: G.view, buttons: [['Reservoir', G.view]] });
  const ctl = document.getElementById('sctl');
  const vb = G.view, extent = Math.max(vb[2] - vb[0], vb[3] - vb[1]) * 111320;
  const draw = async () => {
    if (style === 'measured') {
      const D = await api(`/api/r/${rid}/measured`);
      const lim = Math.max(0.5, ...D.cells.features.map((f) => Math.abs(f.properties.dz)).sort((a, b) => a - b).slice(-Math.ceil(D.cells.features.length * 0.05)).slice(0, 1));
      setLayers(map, 'sd', { m: { type: 'geojson', data: D.cells } }, [{ id: 'm', type: 'fill-extrusion', source: 'm', paint: {
        'fill-extrusion-color': ['interpolate', ['linear'], ['get', 'dz'], -lim, '#2f7fd6', -0.5, '#7fb3e6', 0, '#5d6670', 0.5, '#f0a77a', lim, '#d6372b'],
        'fill-extrusion-height': ['*', ['abs', ['get', 'dz']], 0.02 * extent / lim], 'fill-extrusion-opacity': 0.9 } }]);
      popups(map, 'sd:m', (p) => `<b>${(+p.dz).toFixed(1)} m</b> bed change<br>${esc(p.cls)}<br>measured`);
      const s = D.summary;
      intro.innerHTML = `<div class="note measured"><b>Measured.</b> Bed heights in the zone that dries out each year, from satellite images matched to water levels, ${s.old_era} against ${s.new_era}. Changes under 0.5 m are within the noise. Nothing below the lowest water level can be seen this way.</div>`;
      ctl.innerHTML = `<div>${num('Net bed change', fmt(s.net_change_mcm, 1), 'MCM', `${s.old_era} to ${s.new_era}`, 'Satellite')}</div>
        <div class="key"><i style="width:14px;height:14px;border-radius:3px;background:#d6372b"></i>Bed rose (silt laid down)</div>
        <div class="key"><i style="width:14px;height:14px;border-radius:3px;background:#5d6670"></i>No clear change</div>
        <div class="key"><i style="width:14px;height:14px;border-radius:3px;background:#2f7fd6"></i>Bed fell (scour)</div>`;
      return;
    }
    const D = await api(`/api/r/${rid}/sediment?year=${year}&style=${style}`);
    year = D.year;                                  // the online copy holds a few years only
    const pal = D.palette.map((c) => '#' + c);
    if (style === 'heat') {
      setLayers(map, 'sd', { o: { type: 'image', url: D.overlay.url, coordinates: D.overlay.coordinates } },
        [{ id: 'o', type: 'raster', source: 'o', paint: { 'raster-opacity': 0.85, 'raster-resampling': 'linear' } }]);
    } else {
      const ts = D.cells.features.map((f) => f.properties.t).sort((a, b) => a - b), tmax = Math.max(0.5, ts[Math.floor(ts.length * 0.99)] || 1);
      const stops = pal.flatMap((c, i) => [tmax * i / (pal.length - 1), c]);
      setLayers(map, 'sd', { c: { type: 'geojson', data: D.cells } }, [{ id: 'c', type: 'fill-extrusion', source: 'c', paint: {
        'fill-extrusion-color': ['interpolate', ['linear'], ['get', 't'], ...stops], 'fill-extrusion-height': ['*', ['get', 't'], 0.025 * extent / tmax], 'fill-extrusion-opacity': 0.9 } }]);
      popups(map, 'sd:c', (p) => `About <b>${(+p.t).toFixed(1)} m</b> of silt<br>modelled`);
    }
    const ck = M.survey_check;
    const range = M.loss_now_lo_mcm != null ? ` The amount comes from our silt model (trained on 438 CWC sonar surveys${M.held_out ? ', with this dam\'s own survey left out' : ''}; ${M.satellite_check ? `corrected by the usable space satellites measure today: the model alone said ${fmt(M.satellite_check.model_only_mcm)} MCM, the satellites alone ${fmt(M.satellite_check.satellite_mcm)} MCM; typical error 31% on 23 checked dams` : 'typical error about 48%'}): 90% likely ${fmt(M.loss_now_lo_mcm)}–${fmt(M.loss_now_hi_mcm)} MCM today.` + (M.dead_zone ? ` Below the lowest usable level: about ${fmt(M.dead_zone.dead_loss_mcm)} MCM (${Math.round(100 * M.dead_zone.dead_fill)}% of that zone full; ${M.dead_zone.dead_tier === 'high' ? 'reliable, typical error 12%' : 'typical error 34%'}).` : '') : '';
    const chk = M.check ? ` Checked against measured bed change ${M.check.eras[0]} to ${M.check.eras[1]}: <b>${esc(M.check.verdict)}</b>.` : ' Not checked against a measurement at this lake.';
    const check = ck ? ` <b>Check against a real survey (not used by the model):</b> the CWC sonar survey of ${ck.year} found ${fmt(ck.survey_mcm)} MCM lost; our estimate for ${ck.year} is ${fmt(ck.ours_mcm)} MCM (${ck.error_pct > 0 ? '+' : ''}${fmt(ck.error_pct, 0)}%, ${ck.in_range ? 'inside' : 'outside'} our 90% range)${ck.survey_dead_mcm != null ? `; below the lowest usable level the survey found ${fmt(ck.survey_dead_mcm)} and we estimate ${fmt(ck.ours_dead_mcm)} MCM (${ck.dead_error_pct > 0 ? '+' : ''}${fmt(ck.dead_error_pct, 0)}%)` : ''}.` : '';
    intro.innerHTML = `<div class="note"><b>Modelled. This dam's own boat survey is not used, but the silt model learned from surveys of other dams.</b> Where it sits is our own estimate: ${M.dead_share != null ? `${Math.round(100 * M.dead_share)}% of it below the lowest usable level (from our bottom-part model), ` : ''}spread across the lake by a model that learned from satellite-laser measurements of how lake beds rose in 71 lakes (tested on lakes it never saw: about as good as the standard engineering curves, not better).${range}${check}${chk} <a href="/view/${rid}/sheet" target="_blank" rel="noopener">Open the survey-style sheet</a>.</div>`;
    ctl.innerHTML = `<div class="row"><span>Year</span><b style="color:${C.ink}">${year}</b></div>
      <input type="range" id="yr" min="${Math.round(M.year_built) + 1}" max="${first.end}" value="${year}">
      ${num(`Lost to silt by ${year}`, fmt(D.loss_mcm), 'MCM', M.original_mcm ? `${fmt(100 * D.loss_mcm / M.original_mcm, 1)}% of ${fmt(M.original_mcm)} MCM${R.head && R.head.cap_source ? ' (capacity from official Indian dam records)' : ''}` : '', 'Modelled')}
      ${legendBar(pal, 'thin', 'thickest', 'silt depth')}`;
    ctl.querySelector('#yr').addEventListener('change', (e) => { year = +e.target.value; draw(); });
  };
  ready = true; draw();
  const yrs = first.series.map((s) => s.year);
  const now = M.now_year;
  const ser = [{ name: 'Lost to silt', type: 'line', showSymbol: false, data: first.series.map((s) => [s.year, s.loss_mcm]), lineStyle: { color: C.silt, width: 1.6 }, itemStyle: { color: C.silt }, areaStyle: fade(C.silt, 0.18),
    markLine: { silent: true, symbol: 'none', label: { color: C.faint, formatter: 'today', fontSize: 11 }, lineStyle: { color: '#3a3a3a', type: 'dashed', width: 1 }, data: [{ xAxis: now }] } }];
  if (M.anchor) ser.push({ name: 'CWC survey', type: 'scatter', symbolSize: 11, data: [[M.anchor.year, M.anchor.loss_mcm]], itemStyle: { color: C.ink, borderColor: C.abyss, borderWidth: 2 } });
  if (M.rate_lo_mcm_yr) ser.push({ name: 'Likely range', type: 'line', showSymbol: false, data: yrs.map((y) => [y, Math.max(0, M.rate_hi_mcm_yr * (y - M.year_built))]), lineStyle: { color: C.silt, type: 'dotted', width: 1 }, itemStyle: { color: C.silt } },
    { name: 'Likely range', type: 'line', showSymbol: false, data: yrs.map((y) => [y, Math.max(0, M.rate_lo_mcm_yr * (y - M.year_built))]), lineStyle: { color: C.silt, type: 'dotted', width: 1 } });
  chart(document.getElementById('sl'), { xAxis: { type: 'value', min: yrs[0], max: yrs[yrs.length - 1], axisLabel: { formatter: (v) => String(v) } },
    yAxis: { type: 'value', name: 'MCM', nameLocation: 'end', nameGap: 12, max: M.original_mcm ? Math.round(M.original_mcm) : null },
    tooltip: { valueFormatter: (v) => `${fmt(v)} MCM`, axisPointer: { type: 'line' } }, series: ser });
}

// ------------------------------------------------------------------------------------------ future
async function future(el, rid) {
  const F = await api(`/api/r/${rid}/forecast`);
  const M = F.sediment, f = F.forecast;
  if (!M && !f) { el.append(h('<div class="empty"><h2>No forecast yet</h2><p>A forecast needs either a survey, a sediment model, or two periods of satellite storage curves.</p></div>')); return; }
  el.append(h(`<section><h2>Storage left in the years ahead</h2><p class="muted">If silt keeps arriving at the rate seen so far. Dams built upstream, land-use change and big flood years can all change that, so read it as a direction, not a date.</p>
    <div class="panel"><div id="fc" class="chart" style="height:380px"></div></div></section>`));
  const ser = [];
  if (M && M.original_mcm) {
    const ys = []; for (let y = Math.round(M.year_built); y <= 2100; y++) ys.push(y);
    const left = (r) => ys.map((y) => [y, Math.max(0, M.original_mcm - Math.min(r * (y - M.year_built), 0.95 * M.original_mcm))]);
    ser.push({ name: 'Capacity left', type: 'line', showSymbol: false, data: left(M.rate_mcm_yr), lineStyle: { color: C.water, width: 1.6 }, itemStyle: { color: C.water }, areaStyle: fade(C.water, 0.16),
      markLine: { silent: true, symbol: 'none', label: { color: C.faint, formatter: 'today', fontSize: 11 }, lineStyle: { color: '#3a3a3a', type: 'dashed', width: 1 }, data: [{ xAxis: M.now_year }] } });
    if (M.rate_lo_mcm_yr) ser.push({ name: 'Likely range', type: 'line', showSymbol: false, data: left(M.rate_hi_mcm_yr), lineStyle: { color: C.water, type: 'dotted', width: 1 }, itemStyle: { color: C.water } },
      { name: 'Likely range', type: 'line', showSymbol: false, data: left(M.rate_lo_mcm_yr), lineStyle: { color: C.water, type: 'dotted', width: 1 } });
    if (M.anchor) ser.push({ name: 'CWC survey', type: 'scatter', symbolSize: 11, data: [[M.anchor.year, M.original_mcm - M.anchor.loss_mcm]], itemStyle: { color: C.ink, borderColor: C.abyss, borderWidth: 2 } });
  }
  chart(document.getElementById('fc'), { xAxis: { type: 'value', min: M ? Math.round(M.year_built) : null, max: 2100, axisLabel: { formatter: String } },
    yAxis: { type: 'value', name: 'MCM', nameLocation: 'end', nameGap: 12, min: 0 }, tooltip: { valueFormatter: (v) => `${fmt(v)} MCM` }, series: ser });
  if (M) {
    const half = M.original_mcm ? M.year_built + 0.5 * M.original_mcm / M.rate_mcm_yr : null;
    el.append(h(`<div class="nums">${num('Silt arriving', fmt(M.rate_mcm_yr, 1), 'MCM/yr', esc(M.source), M.kind === 'observed' ? 'Observed' : 'Modelled')}
      ${half ? num('Half the storage gone', half > 2300 ? 'after 2300' : `about ${Math.round(half)}`, '', 'at that rate', 'Projected') : ''}</div>`));
  }
  if (f && f.lines && Object.keys(f.lines).length) {
    el.append(h(`<section><h3>Other estimates of the rate</h3><table><thead><tr><th>Method</th><th class="n">Rate (MCM/yr)</th><th class="n">Range</th><th>Note</th></tr></thead><tbody>
      ${Object.values(f.lines).map((l) => `<tr><td>${esc(l.method)}</td><td class="n">${fmt(l.rate.rate, 1)}</td><td class="n muted">${fmt(l.rate.rate_lo, 1)} to ${fmt(l.rate.rate_hi, 1)}</td><td class="muted">${esc(l.kind_note || '')}</td></tr>`).join('')}
      </tbody></table></section>`));
  }
}

// ------------------------------------------------------------------------------------------ methods
async function methods(el, rid, R) {
  const M = await api(`/api/r/${rid}/methods`);
  el.append(h(`<section><h2>How these results were made</h2>
    <p>Water area comes from every clear Landsat and Sentinel-2 image since 1985, with the water outlined by its spectral signature and gaps under cloud filled from the 40-year JRC water history. Water levels come from official daily bulletins, satellite radar (SWOT, DAHITI), and, for the years before, from where the shoreline sat on steep stable banks. Pairing each image's water area with that day's level gives the area at every level; integrating gives volume. Comparing curves from different periods shows storage lost in between.</p>
    <p>The depth map places each pixel of the zone that dries out at the water level at which it is wet half the time. The part that is always under water cannot be seen and is modelled from the shape of the curve, deeper towards the dam. The silt total comes from our silt model, which learned from boat surveys of other dams, corrected by satellite measurements where those are good enough. A dam's own survey is only used as a check.</p>
    <h3>Processing steps</h3><table><thead><tr><th>Step</th><th>Status</th><th class="n">Seconds</th><th>Notes</th></tr></thead><tbody>
    ${Object.entries(M.steps || {}).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v.status)}</td><td class="n">${v.seconds ?? ''}</td><td class="muted small">${esc(v.reason || JSON.stringify(v.info || {}).slice(0, 140))}</td></tr>`).join('')}
    </tbody></table><p class="small muted">Last updated ${esc(M.updated || '')} UTC.</p>
    ${M.files.length ? `<h3>Download the data</h3><p>${M.files.map((f) => `<a href="/api/r/${rid}/file/${encodeURIComponent(f)}">${esc(f)}</a>`).join(' &nbsp; ')}</p>` : ''}
    ${R && R.availability ? `<h3>Data behind this page</h3><table><tbody>${R.availability.items.map((i) => `<tr>
      <td style="width:28px;color:${i.status === 'available' ? C.ink : i.status === 'limited' ? C.mist : C.faint}">${i.status === 'available' ? '●' : i.status === 'limited' ? '◐' : '○'}</td>
      <td>${esc(i.data)}</td><td class="muted">${esc(i.detail)}</td></tr>`).join('')}</tbody></table>` : ''}
    ${M.recommendations && M.recommendations.length ? `<h3>What would make this better</h3><ul>${M.recommendations.map((r) => `<li>${esc(typeof r === 'string' ? r : r.text || JSON.stringify(r))}</li>`).join('')}</ul>` : ''}
  </section>`));
}
