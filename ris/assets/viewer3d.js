// Reservoir bed viewer (three.js). Two modes, chosen by window.RIS.mode:
//   "bed"      - one block model of the reservoir floor: elevation colours, hill shading, grey side
//                walls, lat/lon grid on the base, a movable water surface, hover read-out.
//   "timeline" - two block models side by side (a reference year | the playhead year) with a timeline,
//                play / step buttons; the bed rises as sediment builds up.
// Data (window.RIS): grid of nx x ny cells (row 0 = north), base64 float32 arrays:
//   bed  - bed height today (m above sea level, NaN = not reservoir)
//   sed  - sediment thickness today (m) (timeline only), room - depth below full level of the original bed
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const D = window.RIS;
const f32 = (b) => { const s = atob(b), u = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i); return new Float32Array(u.buffer); };
const NX = D.nx, NY = D.ny, N = NX * NY;
const BED = f32(D.bed), SED = D.sed ? f32(D.sed) : null, ROOM = D.room ? f32(D.room) : null;
const [X0, Y0, X1, Y1] = D.bounds;                       // lon/lat of the outer cell centres
const latc = (Y0 + Y1) / 2;
const WM = (X1 - X0) * 111320 * Math.cos(latc * Math.PI / 180), HM = (Y1 - Y0) * 110540;
const S = 100 / Math.max(WM, HM);                         // metres -> scene units (longest side = 100)
const SX = WM * S / Math.max(NX - 1, 1), SZ = HM * S / Math.max(NY - 1, 1);
const LAND = D.land ? f32(D.land) : null;                 // real terrain around the lake (NaN on the lake)
const wet = new Uint8Array(N), drawn = new Uint8Array(N);
for (let k = 0; k < N; k++) { wet[k] = Number.isFinite(BED[k]) ? 1 : 0; drawn[k] = wet[k] || (LAND && Number.isFinite(LAND[k])) ? 1 : 0; }

// ---------------------------------------------------------------- colours
const RAMPS = {
  bathy: ['#1b1f9e', '#1f5fd8', '#17b6e3', '#2fc46a', '#9bd92b', '#f2e12a', '#f39a1d', '#dc2f1d', '#9e1118'],
  twin: ['#2c3e8f', '#2a78b8', '#35aab0', '#7cc98a', '#d2dc72', '#f0b552', '#e0703a', '#c23b2b'],
  sediment: ['#2fbf4f', '#9fdc3a', '#f3e43a', '#f8b132', '#f0662a', '#d8231c'],
};
const LAND_LO = [0.022, 0.032, 0.030], LAND_HI = [0.055, 0.062, 0.045];   // dark slate-olive (linear light): land is context, not data
const hex = (h) => [parseInt(h.slice(1, 3), 16) / 255, parseInt(h.slice(3, 5), 16) / 255, parseInt(h.slice(5, 7), 16) / 255];
const RGB = Object.fromEntries(Object.entries(RAMPS).map(([k, v]) => [k, v.map(hex)]));
function ramp(name, t, out, o) {
  const c = RGB[name], x = Math.min(Math.max(t, 0), 1) * (c.length - 1), i = Math.min(Math.floor(x), c.length - 2), w = x - i;
  out[o] = c[i][0] * (1 - w) + c[i + 1][0] * w; out[o + 1] = c[i][1] * (1 - w) + c[i + 1][1] * w; out[o + 2] = c[i][2] * (1 - w) + c[i + 1][2] * w;
}

// ---------------------------------------------------------------- heights
const SED_NOW = D.years ? D.years.loss_now : 0;
function lossAt(y) { const Y = D.years; return Math.max(0, Math.min(Y.rate * (y - Y.built), 0.95 * (Y.original || 1e12))); }
function bedFor(year, out) {               // bed height in `year` (today's bed - deposit now + deposit then)
  if (!SED || year == null) { out.set(BED); return; }
  const f = SED_NOW > 0 ? lossAt(year) / SED_NOW : 0;
  for (let k = 0; k < N; k++) {
    if (!wet[k]) { out[k] = NaN; continue; }
    const t = Math.min(SED[k] * f, ROOM[k]);
    out[k] = BED[k] - SED[k] + t;
  }
}
function sedFor(year, out) {
  const f = SED_NOW > 0 ? lossAt(year) / SED_NOW : 0;
  for (let k = 0; k < N; k++) out[k] = wet[k] ? Math.min(SED[k] * f, ROOM[k]) : NaN;
}
let hmin = Infinity, hmax = -Infinity;
for (let k = 0; k < N; k++) if (wet[k]) { const o = SED ? BED[k] - SED[k] : BED[k]; hmin = Math.min(hmin, o); hmax = Math.max(hmax, BED[k]); }
hmax = Math.max(hmax, D.frl);                             // colour range: the bed only, never the land
const HBASE = hmin - 0.1 * (hmax - hmin);                 // bottom of the block
let EXAG = D.exag;
const yOf = (h) => (h - HBASE) * S * EXAG;

// ---------------------------------------------------------------- one block model
function makeBlock() {
  const pos = new Float32Array(N * 3), col = new Float32Array(N * 3);
  for (let r = 0; r < NY; r++) for (let c = 0; c < NX; c++) {
    const k = r * NX + c; pos[3 * k] = (c - (NX - 1) / 2) * SX; pos[3 * k + 2] = (r - (NY - 1) / 2) * SZ;
  }
  const Q = new Uint8Array((NX - 1) * (NY - 1)), idx = [], widxWater = [];
  for (let r = 0; r < NY - 1; r++) for (let c = 0; c < NX - 1; c++) {
    const k = r * NX + c;
    if (drawn[k] && drawn[k + 1] && drawn[k + NX] && drawn[k + NX + 1]) {
      Q[r * (NX - 1) + c] = 1; idx.push(k, k + NX, k + 1, k + 1, k + NX, k + NX + 1);
      if (wet[k] || wet[k + 1] || wet[k + NX] || wet[k + NX + 1]) widxWater.push(k, k + NX, k + 1, k + 1, k + NX, k + NX + 1);
    }
  }
  const q = (r, c) => (r >= 0 && c >= 0 && r < NY - 1 && c < NX - 1) ? Q[r * (NX - 1) + c] : 0;
  const top = new THREE.BufferGeometry();
  top.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  top.setAttribute('color', new THREE.BufferAttribute(col, 3));
  top.setIndex(idx);
  // walls along every edge that borders exactly one drawn cell
  const edges = [];
  for (let r = 0; r < NY; r++) for (let c = 0; c < NX - 1; c++) if (q(r - 1, c) + q(r, c) === 1) edges.push(r * NX + c, r * NX + c + 1);
  for (let r = 0; r < NY - 1; r++) for (let c = 0; c < NX; c++) if (q(r, c - 1) + q(r, c) === 1) edges.push(r * NX + c, (r + 1) * NX + c);
  const ne = edges.length / 2, wpos = new Float32Array(ne * 12), widx = [];
  for (let e = 0; e < ne; e++) {
    const a = edges[2 * e], b = edges[2 * e + 1], o = e * 12;
    for (const [j, k] of [[0, a], [1, b], [2, b], [3, a]]) { wpos[o + 3 * j] = pos[3 * k]; wpos[o + 3 * j + 2] = pos[3 * k + 2]; }
    widx.push(4 * e, 4 * e + 1, 4 * e + 2, 4 * e, 4 * e + 2, 4 * e + 3);
  }
  const wall = new THREE.BufferGeometry();
  wall.setAttribute('position', new THREE.BufferAttribute(wpos, 3));
  wall.setIndex(widx);
  const topMesh = new THREE.Mesh(top, new THREE.MeshLambertMaterial({ vertexColors: true, side: THREE.DoubleSide }));
  const wallMesh = new THREE.Mesh(wall, new THREE.MeshLambertMaterial({ color: 0x5c5c5c, side: THREE.DoubleSide }));
  const wgeo = new THREE.BufferGeometry();
  wgeo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pos), 3)); wgeo.setIndex(widxWater);
  const water = new THREE.Mesh(wgeo, new THREE.MeshLambertMaterial({ color: 0x3d8fd6, transparent: true, opacity: 0.38, depthWrite: false, side: THREE.DoubleSide }));
  water.visible = false;
  const g = new THREE.Group(); g.add(topMesh, wallMesh, water);
  const heights = new Float32Array(N), extra = new Float32Array(N);
  function update(year, colourBy, lo, hi) {
    bedFor(year, heights);
    for (let k = 0; k < N; k++) pos[3 * k + 1] = wet[k] ? yOf(heights[k]) : drawn[k] ? yOf(LAND[k]) : 0;
    let vals = heights, rampName = D.ramp || 'bathy', vlo = lo, vhi = hi;
    if (colourBy === 'sediment' && SED) { sedFor(year, extra); vals = extra; rampName = 'sediment'; vlo = 0; vhi = D.sed_max; }
    for (let k = 0; k < N; k++) {
      if (wet[k]) ramp(rampName, (vals[k] - vlo) / (vhi - vlo || 1), col, 3 * k);
      else if (drawn[k]) {
        const t = Math.min(Math.max((LAND[k] - D.frl) / ((D.land_cap - D.frl) || 1), 0), 1);
        for (let j = 0; j < 3; j++) col[3 * k + j] = LAND_LO[j] * (1 - t) + LAND_HI[j] * t;
      }
    }
    top.attributes.position.needsUpdate = true; top.attributes.color.needsUpdate = true; top.computeVertexNormals();
    for (let e = 0; e < ne; e++) {
      const a = edges[2 * e], b = edges[2 * e + 1], o = e * 12;
      wpos[o + 1] = pos[3 * a + 1]; wpos[o + 4] = pos[3 * b + 1]; wpos[o + 7] = 0; wpos[o + 10] = 0;
    }
    wall.attributes.position.needsUpdate = true; wall.computeVertexNormals();
  }
  function setWater(level) {
    water.visible = level != null;
    if (level == null) return;
    const wp = water.geometry.attributes.position;
    for (let k = 0; k < N; k++) wp.array[3 * k + 1] = yOf(level);
    wp.needsUpdate = true; water.geometry.computeVertexNormals();
  }
  return { group: g, update, setWater, top: topMesh, heights, extra };
}

// ---------------------------------------------------------------- lat / lon grid on the base
function gridLines(scene, dark) {
  const g = new THREE.Group(), pad = 0.18;
  const lx0 = X0 - (X1 - X0) * pad, lx1 = X1 + (X1 - X0) * pad, ly0 = Y0 - (Y1 - Y0) * pad, ly1 = Y1 + (Y1 - Y0) * pad;
  const span = Math.max(lx1 - lx0, ly1 - ly0) * 60;           // minutes
  const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120].find((s) => span / s <= 7) / 60;
  const px = (lon) => ((lon - X0) / (X1 - X0 || 1) - 0.5) * WM * S, pz = (lat) => -((lat - Y0) / (Y1 - Y0 || 1) - 0.5) * HM * S;
  const pts = [], col = dark ? 0x2e2e2e : 0x8c8c8c;
  const fmt = (v, pos, neg) => { const a = Math.abs(v), d = Math.floor(a + 1e-9), m = Math.round((a - d) * 60); return `${v >= 0 ? pos : neg}${d}° ${String(m).padStart(2, '0')}′`; };
  const label = (text, x, z) => {
    const cv = document.createElement('canvas'), ctx = cv.getContext('2d'); cv.width = 256; cv.height = 64;
    ctx.font = '28px sans-serif'; ctx.fillStyle = dark ? '#9b9b9b' : '#333'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(text, 128, 32);
    const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(cv), depthTest: false }));
    sp.scale.set(14, 3.5, 1); sp.position.set(x, 0, z); g.add(sp);
  };
  for (let lon = Math.ceil(lx0 / step) * step; lon <= lx1; lon += step) {
    pts.push(px(lon), 0, pz(ly0), px(lon), 0, pz(ly1)); label(fmt(lon, 'E', 'W'), px(lon), pz(ly0) + 5);
  }
  for (let lat = Math.ceil(ly0 / step) * step; lat <= ly1; lat += step) {
    pts.push(px(lx0), 0, pz(lat), px(lx1), 0, pz(lat)); label(fmt(lat, 'N', 'S'), px(lx0) - 9, pz(lat));
  }
  const geo = new THREE.BufferGeometry(); geo.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
  g.add(new THREE.LineSegments(geo, new THREE.LineBasicMaterial({ color: col })));
  scene.add(g);
}

function lights(scene) {
  scene.add(new THREE.AmbientLight(0xffffff, 0.55));
  const sun = new THREE.DirectionalLight(0xffffff, 1.9); sun.position.set(-60, 90, -30); scene.add(sun);
  const fill = new THREE.DirectionalLight(0xffffff, 0.35); fill.position.set(50, 40, 60); scene.add(fill);
}

// ---------------------------------------------------------------- page
const host = document.getElementById('view');
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
host.appendChild(renderer.domElement);
const dark = D.theme === 'dark';
const camera = new THREE.PerspectiveCamera(32, 1, 0.5, 5000);
if (D.mode === 'bed') camera.position.set(-28, 54, 80); else camera.position.set(-36, 74, 110);
const controls = new OrbitControls(camera, renderer.domElement);
controls.target.set(0, 4, 0); controls.enableDamping = true; controls.maxPolarAngle = Math.PI * 0.49;
const views = [];
function addView() {
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0x000000);
  lights(scene); gridLines(scene, dark);
  const b = makeBlock(); scene.add(b.group); views.push({ scene, block: b }); return views[views.length - 1];
}
const lo = hmin, hi = hmax;
const legend = document.getElementById('legend');
function drawLegend(colourBy) {
  const name = colourBy === 'sediment' ? 'sediment' : (D.ramp || 'bathy');
  const a = colourBy === 'sediment' ? 0 : lo, b = colourBy === 'sediment' ? D.sed_max : hi;
  const unit = colourBy === 'sediment' ? 'sediment thickness (m)' : 'bed height (m above sea level)';
  legend.innerHTML = `<div class="bar" style="background:linear-gradient(90deg,${RAMPS[name].join(',')})"></div>
    <div class="ends"><span>${a.toFixed(0)}</span><span>${unit}</span><span>${b.toFixed(0)}</span></div>`;
}

function resize() {
  const w = host.clientWidth, h = host.clientHeight; renderer.setSize(w, h);
  camera.aspect = (views.length > 1 ? w / 2 : w) / h; camera.updateProjectionMatrix();
}
function render() {
  controls.update();
  const w = host.clientWidth, h = host.clientHeight;
  if (views.length === 1) { renderer.setScissorTest(false); renderer.setViewport(0, 0, w, h); renderer.render(views[0].scene, camera); }
  else {
    renderer.setScissorTest(true);
    views.forEach((v, i) => { renderer.setViewport(i * w / 2, 0, w / 2, h); renderer.setScissor(i * w / 2, 0, w / 2, h); renderer.render(v.scene, camera); });
  }
  requestAnimationFrame(render);
}

// hover read-out
const tip = document.getElementById('tip'), ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
renderer.domElement.addEventListener('pointermove', (ev) => {
  const rect = renderer.domElement.getBoundingClientRect();
  const half = views.length > 1 ? (ev.clientX - rect.left > rect.width / 2 ? 1 : 0) : 0;
  const vw = views.length > 1 ? rect.width / 2 : rect.width;
  mouse.set(((ev.clientX - rect.left - half * vw) / vw) * 2 - 1, -((ev.clientY - rect.top) / rect.height) * 2 + 1);
  ray.setFromCamera(mouse, camera);
  const hit = ray.intersectObject(views[half].block.top)[0];
  if (!hit) { tip.style.display = 'none'; return; }
  const c = Math.round(hit.point.x / SX + (NX - 1) / 2), r = Math.round(hit.point.z / SZ + (NY - 1) / 2), k = r * NX + c;
  const hgt = views[half].block.heights[k];
  const place = () => { tip.style.display = 'block'; tip.style.left = (ev.clientX - rect.left + 14) + 'px'; tip.style.top = (ev.clientY - rect.top + 10) + 'px'; };
  if (k >= 0 && k < N && !wet[k] && drawn[k]) {
    tip.innerHTML = `Land around the lake <b>${LAND[k] >= D.land_cap - 0.01 ? 'above ' : ''}${LAND[k].toFixed(0)} m</b>`; place(); return;
  }
  if (!Number.isFinite(hgt)) { tip.style.display = 'none'; return; }
  let html = `Bed <b>${hgt.toFixed(1)} m</b> · depth at full level <b>${Math.max(0, D.frl - hgt).toFixed(1)} m</b>`;
  if (SED && views[half].year != null) { sedFor(views[half].year, views[half].block.extra); html += `<br>sediment since built <b>${views[half].block.extra[k].toFixed(1)} m</b>`; }
  tip.innerHTML = html; tip.style.display = 'block';
  tip.style.left = (ev.clientX - rect.left + 14) + 'px'; tip.style.top = (ev.clientY - rect.top + 10) + 'px';
});
renderer.domElement.addEventListener('pointerleave', () => { tip.style.display = 'none'; });

const exagIn = document.getElementById('exag');
exagIn.max = Math.max(12, Math.ceil(D.exag * 2.5)); exagIn.step = D.exag > 20 ? 1 : 0.5;
if (D.mode === 'bed') {
  const v = addView();
  let colourBy = 'elevation';
  const redraw = () => { v.block.update(null, colourBy, lo, hi); v.block.setWater(waterOn.checked ? +level.value : null); drawLegend(colourBy); };
  const level = document.getElementById('level'), waterOn = document.getElementById('water'), lvOut = document.getElementById('levelOut');
  level.min = Math.floor(hmin); level.max = D.frl.toFixed(1); level.value = Math.min(D.level, D.frl).toFixed(1);
  const showLv = () => { lvOut.textContent = (+level.value).toFixed(1) + ' m'; };
  level.oninput = () => { showLv(); v.block.setWater(waterOn.checked ? +level.value : null); };
  waterOn.onchange = level.oninput;
  exagIn.oninput = () => { EXAG = +exagIn.value; document.getElementById('exagOut').textContent = '×' + EXAG; redraw(); };
  exagIn.value = EXAG; document.getElementById('exagOut').textContent = '×' + EXAG; showLv();
  redraw();
} else {
  const Y = D.years, A = addView(), B = addView();
  let colourBy = 'elevation', year = Y.now, playing = false, speed = 5, refYear = Y.built;
  A.year = refYear; B.year = year;
  const track = document.getElementById('track'), head = document.getElementById('head'), bubble = document.getElementById('bubble');
  const xOf = (y) => (y - Y.built) / (Y.end - Y.built) * 100;
  // ticks and events
  const tickStep = (Y.end - Y.built) > 120 ? 20 : 10;
  let html = '';
  for (let t = Math.ceil(Y.built / tickStep) * tickStep; t <= Y.end; t += tickStep) html += `<div class="tick" style="left:${xOf(t)}%"><span>${t}</span></div>`;
  for (const ev of Y.events) html += `<div class="ev ${ev.kind}" style="left:${xOf(ev.year)}%" title="${ev.label}"><span>${ev.short}</span></div>`;
  document.getElementById('ticks').innerHTML = html;
  const fmtN = (v) => v.toLocaleString(undefined, { maximumFractionDigits: 0 });
  function setYear(y) {
    year = Math.round(Math.min(Math.max(y, Y.built), Y.end));
    B.year = year; B.block.update(year, colourBy, lo, hi);
    head.style.left = xOf(year) + '%'; bubble.style.left = xOf(year) + '%'; bubble.textContent = year;
    const lost = lossAt(year), left = Y.original ? Y.original - lost : null;
    const tag = year === Y.built ? 'as built' : year === Y.now ? 'today' : year < Y.now ? 'past' : 'projected';
    document.getElementById('rYear').textContent = `${year} (${tag})`;
    document.getElementById('rLost').textContent = fmtN(lost) + ' MCM';
    document.getElementById('rLeft').textContent = left != null ? fmtN(left) + ' MCM' : '–';
    document.getElementById('rPct').textContent = Y.original ? (100 * lost / Y.original).toFixed(1) + ' %' : '–';
    document.getElementById('labB').textContent = `${year} · ${tag}`;
  }
  function setRef(y) { refYear = y; A.year = y; A.block.update(y, colourBy, lo, hi); document.getElementById('labA').textContent = `${y} · ${y === Y.built ? 'as built' : y === Y.now ? 'today' : ''}`; }
  const fromEvent = (ev) => { const r = track.getBoundingClientRect(); return Y.built + (ev.clientX - r.left) / r.width * (Y.end - Y.built); };
  let drag = false;
  track.addEventListener('pointerdown', (ev) => { drag = true; track.setPointerCapture(ev.pointerId); setYear(fromEvent(ev)); });
  track.addEventListener('pointermove', (ev) => { if (drag) setYear(fromEvent(ev)); });
  track.addEventListener('pointerup', () => { drag = false; });
  const playBtn = document.getElementById('play');
  let last = 0;
  function tick(t) {
    if (!playing) return;
    if (t - last > 1000 / speed) { last = t; if (year >= Y.end) { playing = false; playBtn.innerHTML = PLAY; return; } setYear(year + 1); }
    requestAnimationFrame(tick);
  }
  const PLAY = '<svg viewBox="0 0 24 24"><path d="M7 5v14l12-7z"/></svg>', PAUSE = '<svg viewBox="0 0 24 24"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>';
  playBtn.innerHTML = PLAY;
  playBtn.onclick = () => { playing = !playing; playBtn.innerHTML = playing ? PAUSE : PLAY; if (playing) { if (year >= Y.end) setYear(Y.built); requestAnimationFrame(tick); } };
  document.getElementById('first').onclick = () => setYear(Y.built);
  document.getElementById('prev').onclick = () => setYear(year - 1);
  document.getElementById('next').onclick = () => setYear(year + 1);
  document.getElementById('last').onclick = () => setYear(Y.end);
  document.getElementById('speed').onchange = (e) => { speed = +e.target.value; };
  document.getElementById('ref').onchange = (e) => setRef(+e.target.value);
  document.getElementById('colour').onchange = (e) => { colourBy = e.target.value; A.block.update(refYear, colourBy, lo, hi); B.block.update(year, colourBy, lo, hi); drawLegend(colourBy); };
  exagIn.oninput = () => { EXAG = +exagIn.value; document.getElementById('exagOut').textContent = '×' + EXAG; A.block.update(refYear, colourBy, lo, hi); B.block.update(year, colourBy, lo, hi); };
  exagIn.value = EXAG; document.getElementById('exagOut').textContent = '×' + EXAG;
  setRef(Y.built); setYear(Y.now); drawLegend(colourBy);
}
window.addEventListener('resize', resize); resize(); render();
