// Home: a 3D relief of India. Hover lights a state; click flies into it, sets the rest aside,
// and shows that state's dams. Click a dam to open the reservoir. Esc or "India" flies back.
import { api, post, fmt, esc, h } from './lib.js';
import { SHARED } from './gl.js';
import { makeFlat } from './flatmap.js';

const THREE_URL = 'https://unpkg.com/three@0.169.0/build/three.module.js';
const GSAP_URL = 'https://cdn.jsdelivr.net/npm/gsap@3.13.0/index.js';
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const INDIA = { lon: 82.0, lat: 22.3, dist: 21.5, pitch: 1.5 };

export async function intro(app) {
  document.body.classList.add('is-intro');
  app.append(h(`<div class="intro">
    <div class="stage" aria-hidden="true"></div>
    <div class="map-tip" aria-hidden="true"></div>
    <aside class="side">
      <div class="side-india">
        <h1>Reservoir Intelligence</h1>
        <p>How much water India's dams can still hold, measured from space and checked against official surveys.</p>
        <div class="facts" data-india-facts></div>
        <div class="legend"><span><i class="d1"></i>Dam</span><span><i class="d2"></i>Analysed reservoir</span></div>
        <p class="hint">Select a state to see its dams.</p>
        <ol class="dam-list" data-top></ol>
      </div>
      <div class="side-state" hidden>
        <button class="back" type="button">India</button>
        <h2 data-name></h2>
        <div class="facts"><div><b data-dams></b><span>dams</span></div><div><b data-done></b><span>analysed</span></div><div><b data-cap></b><span>capacity, MCM</span></div></div>
        <ol class="dam-list"></ol>
      </div>
    </aside>
  </div>`));
  const root = app.querySelector('.intro'), bar = document.querySelector('.bar');
  requestAnimationFrame(() => root.classList.add('in'));

  let alive = true, raf, renderer, scene, U, flat = null, G = null;
  const listeners = [];
  const on = (t, ev, fn, o) => { t.addEventListener(ev, fn, o); listeners.push([t, ev, fn]); };
  const stop = () => {
    alive = false; cancelAnimationFrame(raf); G?.globalTimeline.clear();
    listeners.forEach(([t, ev, fn]) => t.removeEventListener(ev, fn));
    document.body.classList.remove('is-intro'); document.body.style.cursor = '';
    // keep the one shared renderer (and its WebGL context) alive: forcing a context loss on every visit
    // makes Chrome block WebGL for the whole site; free only this visit's GPU objects
    scene?.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    Object.values(U || {}).forEach((u) => u.value?.isTexture && u.value.dispose());
    renderer?.domElement.remove(); flat?.remove();
  };
  on(window, 'hashchange', stop);

  const [THREE, meta, img, damData, osm, lab, gsapMod] = await Promise.all([
    import(THREE_URL),
    fetch('/static/geo/india_terrain.json').then((r) => r.json()),
    new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = '/static/geo/india_terrain.png'; }),
    api('/api/india/dams').catch(() => null),
    fetch('/static/geo/osm_dams.json').then((r) => r.json()).catch(() => null),
    fetch('/static/geo/dam_labels.json').then((r) => r.json()).catch(() => null),
    import(GSAP_URL).catch(() => null),
  ]).catch(() => []);
  if (!THREE || !alive) return;
  // GSAP drives the camera, the fades and the side panels; without it the frame loop eases them as before
  G = gsapMod ? (gsapMod.gsap || gsapMod.default) : null;
  const dur = (s) => (still ? 0 : s);
  if (G) root.classList.add('gs');

  // ------------------------------------------------------------ geography
  const [L0, B0, L1, B1] = meta.bbox, SW = 10, SH = SW * meta.h / meta.w, EX = 0.7;
  const wx = (lon) => ((lon - L0) / (L1 - L0) - 0.5) * SW;
  const wz = (lat) => ((B1 - lat) / (B1 - B0) - 0.5) * SH;
  const cv = document.createElement('canvas'); cv.width = meta.w; cv.height = meta.h;
  const cx = cv.getContext('2d', { willReadFrequently: true }); cx.drawImage(img, 0, 0);
  const px = cx.getImageData(0, 0, meta.w, meta.h).data;
  const texel = (lon, lat) => {
    const x = Math.floor((lon - L0) / (L1 - L0) * meta.w), y = Math.floor((B1 - lat) / (B1 - B0) * meta.h);
    return (x < 0 || y < 0 || x >= meta.w || y >= meta.h) ? null : (y * meta.w + x) * 4;
  };
  const stateAt = (lon, lat) => { const i = texel(lon, lat); return i != null && px[i + 3] > 250 ? px[i + 1] : 0; };
  // per-state extent, from the id raster
  const box = {}, cen = {};
  for (let y = 0; y < meta.h; y++) for (let x = 0; x < meta.w; x++) {
    const o = (y * meta.w + x) * 4, id = px[o + 1]; if (!id || px[o + 3] < 250) continue;
    const c = cen[id] || (cen[id] = [0, 0, 0]); c[0] += x; c[1] += y; c[2]++;
    const b = box[id] || (box[id] = [x, y, x, y]);
    if (x < b[0]) b[0] = x; if (y < b[1]) b[1] = y; if (x > b[2]) b[2] = x; if (y > b[3]) b[3] = y;
  }

  // dams, each tagged with the state it sits in
  const dams = (damData?.geojson.features || []).map((f) => {
    const [lon, lat] = f.geometry.coordinates, i = texel(lon, lat);
    const p = { ...f.properties, lon, lat, sid: stateAt(lon, lat), y: i == null ? 0 : (px[i] / 255) * EX };
    if (/^Unnamed/.test(p.n || '') && osm?.names?.[p.gid]) p.n = osm.names[p.gid];
    if (/^Unnamed/.test(p.n || '')) unnamed(p, lab?.gdw?.[p.gid], 'dam');
    return p;
  });
  // only reservoirs of 10 km2+ with an outline are shown (server default); OpenStreetMap-only dams are left off
  // no name in any source: say where it is instead (scripts/build_dam_labels.py) - never an invented name
  function unnamed(d, L, kind) {
    const word = kind === 'weir' ? 'Weir' : 'Dam';
    if (!L || !L[0]) { d.note = 'No name on record' + (L?.[3] ? ` · ${L[3]} district` : ''); return; }
    const [label, how, km, district] = L;
    d.n = how === 'lake' ? label : `${word} near ${label}`;
    d.note = (how === 'lake' ? 'Named after the reservoir it holds back (OpenStreetMap)' : `No name on record · ${km} km from ${label}`)
      + (district ? ` · ${district} district` : '');
  }

  // ------------------------------------------------------------ terrain
  const mkTex = (filter) => {
    const t = new THREE.Texture(img); t.premultiplyAlpha = false; t.generateMipmaps = false;
    t.minFilter = t.magFilter = filter; t.needsUpdate = true; return t;
  };
  U = {
    uH: { value: mkTex(THREE.LinearFilter) }, uS: { value: mkTex(THREE.NearestFilter) }, uEx: { value: EX },
    uTx: { value: new THREE.Vector2(1 / meta.w, 1 / meta.h) }, uIntro: { value: 0 },
    uHover: { value: 0 }, uHoverK: { value: 0 }, uSel: { value: 0 }, uSelK: { value: 0 },
  };
  const terrain = new THREE.Mesh(new THREE.PlaneGeometry(SW, SH, 520, Math.round(520 * SH / SW)), new THREE.ShaderMaterial({
    uniforms: U, transparent: true,
    vertexShader: `uniform sampler2D uH, uS; uniform float uEx, uIntro, uSel, uSelK; varying vec2 vUv; varying float vH, vOut;
      void main(){ vUv = uv; vec4 t = texture2D(uH, uv); vH = t.r;
        float me = floor(texture2D(uS, uv).g * 255. + .5);
        vOut = step(.5, uSel) * (1. - step(abs(me - uSel), .5)) * uSelK;
        vec3 p = position; p.z = t.r * uEx * uIntro * step(.5, t.a) ;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.); }`,
    fragmentShader: `uniform sampler2D uH, uS; uniform vec2 uTx; uniform float uHover, uHoverK, uIntro, uSel; varying vec2 vUv; varying float vH, vOut;
      float id(vec2 o){ return floor(texture2D(uS, vUv + o * uTx).g * 255. + .5); }
      float ht(vec2 o){ return texture2D(uH, vUv + o * uTx).r; }
      void main(){
        float a = texture2D(uH, vUv).a; if (a < .02) discard;
        float dx = ht(vec2(1.,0.)) - ht(vec2(-1.,0.)), dy = ht(vec2(0.,1.)) - ht(vec2(0.,-1.));
        vec3 n = normalize(vec3(-dx * 40. * uIntro, -dy * 40. * uIntro, 1.));
        float lit = clamp(dot(n, normalize(vec3(-.55, .55, .6))), 0., 1.);
        vec3 c = mix(vec3(.075,.08,.09), vec3(.34,.35,.37), smoothstep(.05, .75, vH));
        c = mix(c, vec3(.88,.9,.92), smoothstep(.80, .94, vH));
        c *= .3 + 1.1 * lit;
        float me = id(vec2(0.));
        float b = max(step(.5, abs(id(vec2(1.,0.)) - me)), step(.5, abs(id(vec2(0.,1.)) - me)));
        float hov = step(abs(me - uHover), .5) * step(.5, uHover) * uHoverK;
        float coast = 1. - smoothstep(.35, .95, a);
        c += vec3(.55,.63,.74) * b * (.42 + .6 * hov) * (1. - vOut);
        c += vec3(.3,.45,.62) * hov * .2;
        c += vec3(.7,.82,1.) * coast * .6 * (1. - vOut);
        c = mix(c, vec3(dot(c, vec3(.33))) * .35, vOut);
        gl_FragColor = vec4(c, smoothstep(.02, .5, a) * (1. - vOut * .75)); }`,
  }));
  terrain.rotation.x = -Math.PI / 2;

  const glow = new THREE.Mesh(new THREE.PlaneGeometry(SW * 1.7, SH * 1.7), new THREE.ShaderMaterial({
    transparent: true, depthWrite: false,
    vertexShader: `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.); }`,
    fragmentShader: `varying vec2 vUv; void main(){ float d = length(vUv - .5) * 2.; gl_FragColor = vec4(.22,.36,.55, .09 * (1. - smoothstep(0., 1., d))); }`,
  }));
  glow.rotation.x = -Math.PI / 2; glow.position.y = -0.8;

  // ------------------------------------------------------------ dams (shown only for the selected state)
  const pos = new Float32Array(dams.length * 3), sid = new Float32Array(dams.length), size = new Float32Array(dams.length), done = new Float32Array(dams.length);
  dams.forEach((d, i) => {
    pos.set([wx(d.lon), d.y + 0.1, wz(d.lat)], i * 3); sid[i] = d.sid; done[i] = d.an ? 1 : 0;
    size[i] = d.cap ? 3 + Math.min(8, Math.sqrt(d.cap) / 9) : 1.8;
    d.size = size[i];
  });
  const dg = new THREE.BufferGeometry();
  dg.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  dg.setAttribute('aSid', new THREE.BufferAttribute(sid, 1));
  dg.setAttribute('aSize', new THREE.BufferAttribute(size, 1));
  dg.setAttribute('aDone', new THREE.BufferAttribute(done, 1));
  const DU = { uAll: { value: 0 }, uSel: { value: 0 }, uK: { value: 0 }, uPick: { value: -1 }, uPx: { value: Math.min(devicePixelRatio, 2) } };
  const damPts = new THREE.Points(dg, new THREE.ShaderMaterial({
    uniforms: DU, transparent: true, depthWrite: false, depthTest: false,
    vertexShader: `attribute float aSid, aSize, aDone; uniform float uSel, uK, uPick, uPx, uAll; varying float vA, vDone, vPick;
      void main(){ float mine = step(abs(aSid - uSel), .5) * step(.5, uSel) * uK; float all = (1. - step(.5, uSel)) * uAll; vA = max(mine * (aSize < 2. ? .45 : 1.), all * (.5 + .5 * aDone)); vDone = aDone;
        vPick = step(abs(float(gl_VertexID) - uPick), .5);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.);
        gl_PointSize = vA > 0. ? uPx * (step(.5, uSel) > .5 ? aSize : (aDone > .5 ? 4.5 : 1.8)) * (1. + vPick * .8) : 0.; }`,
    fragmentShader: `varying float vA, vDone, vPick; void main(){ float r = length(gl_PointCoord - .5) * 2.; if (r > 1.) discard;
      vec3 water = vec3(.30,.76,1.);
      float ring = smoothstep(.62, .75, r) * (1. - smoothstep(.88, 1., r));
      float fill = 1. - smoothstep(.55, .7, r);
      vec3 c = mix(water, vec3(1.), max(vDone * fill * .9, vPick));
      float a = max(fill * (.55 + .45 * vDone), ring * .9);
      gl_FragColor = vec4(c, a * vA); }`,
  }));

  scene = new THREE.Scene(); scene.add(terrain, damPts);
  const cam = new THREE.PerspectiveCamera(32, 1, 0.1, 200);
  try {
    renderer = SHARED.renderer || (SHARED.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }));
  } catch (e) {
    // no WebGL in this browser: draw the same map in 2D
    renderer = null;
    flat = makeFlat(root.querySelector('.stage'), { meta, px, SW, SH, dams, pos });
  }
  const fit = () => {
    if (flat) { flat.size(); return; }
    renderer.setSize(innerWidth, innerHeight); cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix();
  };
  if (renderer) { renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); root.querySelector('.stage').append(renderer.domElement); }
  fit(); on(window, 'resize', fit);
  const v2 = new THREE.Vector3();
  const scr = (x, y, z) => {
    if (flat) return flat.toScreen(x, z);
    v2.set(x, y, z).project(cam);
    return [(v2.x + 1) / 2 * innerWidth, (1 - v2.y) / 2 * innerHeight];
  };

  // ------------------------------------------------------------ state selection
  const sideIndia = root.querySelector('.side-india'), sideState = root.querySelector('.side-state');
  const list = root.querySelector('.side-state .dam-list');
  let sel = 0, target = { ...INDIA }, inState = [];
  function select(id) {
    sel = id; DU.uK.value = 0;
    if (!id) {
      target = { ...INDIA }; DU.uSel.value = 0; DU.uAll.value = 0; inState = [];
      showPanel(sideIndia, sideState); move(0);
      showDistricts(0);
      return;
    }
    U.uSel.value = id; DU.uSel.value = id;
    const [x0, y0, x1, y1] = box[id];
    const lon = L0 + ((x0 + x1) / 2 / meta.w) * (L1 - L0), lat = B1 - ((y0 + y1) / 2 / meta.h) * (B1 - B0);
    const span = Math.max((x1 - x0) / meta.w * SW, (y1 - y0) / meta.h * SH * 1.15);
    target = { lon, lat, dist: Math.max(2.4, span * 2.1), pitch: 1.5 };
    inState = dams.map((d, i) => ({ ...d, i })).filter((d) => d.sid === id).sort((a, b) => (b.cap || 0) - (a.cap || 0));
    const nDone = inState.filter((d) => d.an).length, cap = inState.reduce((s, d) => s + (d.cap || 0), 0);
    root.querySelector('[data-name]').textContent = meta.names[id - 1];
    root.querySelector('[data-dams]').textContent = fmt(inState.length);
    root.querySelector('[data-done]').textContent = fmt(nDone);
    root.querySelector('[data-cap]').textContent = fmt(cap);
    list.innerHTML = inState.slice(0, 14).map((d) => `<li><a href="#" data-i="${d.i}">
      <span>${esc(d.n)}</span><small>${d.cap ? fmt(d.cap, 0) : '–'}${d.an ? '<i class="done" title="Analysed"></i>' : ''}</small></a></li>`).join('')
      + (inState.length > 14 ? `<li class="more">${fmt(inState.length - 14)} more on the map</li>` : '');
    showPanel(sideState, sideIndia); move(1);
    showDistricts(id);
  }
  // one timeline per change of view: camera glides in, the rest of India dims, then the state's dams come up
  function move(into) {
    if (!G) return;
    G.killTweensOf([cur, U.uSelK, DU.uK, DU.uAll]);
    G.to(cur, { ...target, duration: dur(1.6), ease: 'power3.inOut' });
    G.to(U.uSelK, { value: into, duration: dur(into ? 1.2 : 0.9), ease: 'power2.inOut', onComplete: () => { if (!sel) U.uSel.value = 0; } });
    if (into) G.fromTo(DU.uK, { value: 0 }, { value: 1, duration: dur(0.7), delay: dur(1.0), ease: 'power2.out' });
    G.to(DU.uAll, { value: 1 - into, duration: dur(0.8), delay: into ? 0 : dur(0.9), ease: 'power1.inOut' });
  }
  // side panels: the old one goes, the new one's lines come in one after another
  function showPanel(show, hide) {
    hide.hidden = true; hide.classList.remove('on');
    show.hidden = false;
    if (!G) { show.classList.remove('on'); requestAnimationFrame(() => requestAnimationFrame(() => show.classList.add('on'))); return; }
    show.classList.add('on');
    const items = [...show.children].flatMap((c) => (c.tagName === 'OL' ? [...c.children].slice(0, 10) : [c]));
    G.killTweensOf(items);
    G.fromTo(items, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: dur(0.55), ease: 'power2.out', stagger: dur(0.035), delay: dur(0.15), clearProps: 'transform' });
  }
  let opening = false;
  async function openDam(d) {
    if (d.osm) {
      if (opening) return; opening = true;
      note(`Finding the lake behind ${d.n} in 38 years of satellite water records…`);
      const q = new URLSearchParams({ id: d.oid, lon: d.lon, lat: d.lat, name: /^Unnamed/.test(d.n) ? '' : d.n, kind: d.kind });
      let r = null, fails = 0;
      const t0 = Date.now();
      while (Date.now() - t0 < 10 * 60 * 1000) {
        r = await post(`/api/open-osm?${q}`).catch(() => null);
        if (r && !r.pending) break;
        if (!r && ++fails > 4) break;
        if (r && r.waited_s > 20) note(`Earth Engine is busy; still looking for the lake behind ${d.n} (${r.waited_s} s)…`);
        await new Promise((w) => setTimeout(w, 3000));
      }
      opening = false;
      if (r && r.ok) { location.hash = `#/r/${r.rid}`; return; }
      note(r && r.reason ? `${d.n}: ${r.reason}` : r && r.error ? `${r.error}. Try again in a minute.` : 'The server did not answer. Check that it is running, then try again.', 9000);
      return;
    }
    if (!d.an) await post(`/api/open/${d.gid}`).catch(() => {});
    location.hash = `#/r/${d.rid || `gdw-${d.gid}`}`;
  }
  const noteEl = h('<div class="map-note" role="status"></div>'); root.append(noteEl);
  let noteT;
  function note(text, ms = 0) {
    noteEl.textContent = text; noteEl.classList.add('on'); clearTimeout(noteT);
    if (ms) noteT = setTimeout(() => noteEl.classList.remove('on'), ms);
  }
  root.querySelector('.back').addEventListener('click', () => select(0));
  on(window, 'keydown', (e) => { if (e.key === 'Escape' && sel) select(0); });
  list.addEventListener('click', (e) => { const a = e.target.closest('a[data-i]'); if (a) { e.preventDefault(); openDam(dams[+a.dataset.i]); } });
  list.addEventListener('pointerover', (e) => { const a = e.target.closest('a[data-i]'); DU.uPick.value = a ? +a.dataset.i : -1; });
  list.addEventListener('pointerleave', () => { DU.uPick.value = -1; });
  showPanel(sideIndia, sideState);
  if (G) {
    G.fromTo(U.uIntro, { value: 0 }, { value: 1, duration: dur(2.6), ease: 'power2.out' });
    G.to(DU.uAll, { value: 1, duration: dur(1.2), delay: dur(1.2), ease: 'power1.out' });
  }
  {
    const nDone = dams.filter((d) => d.an).length, cap = dams.reduce((t, d) => t + (d.cap || 0), 0);
    root.querySelector('[data-india-facts]').innerHTML = `<div><b>${fmt(dams.length)}</b><span>dams</span></div>
      <div><b>${fmt(nDone)}</b><span>analysed</span></div><div><b>${fmt(cap / 1000, 0)}</b><span>capacity, km³</span></div>`;
    const top = dams.map((d, i) => ({ ...d, i })).filter((d) => d.cap).sort((a, b) => b.cap - a.cap).slice(0, 8);
    const tl = root.querySelector('[data-top]');
    tl.innerHTML = top.map((d) => `<li><a href="#" data-i="${d.i}"><span>${esc(d.n)}</span><small>${fmt(d.cap, 0)}${d.an ? '<i class="done" title="Analysed"></i>' : ''}</small></a></li>`).join('');
    tl.addEventListener('click', (e) => { const a = e.target.closest('a[data-i]'); if (a) { e.preventDefault(); openDam(dams[+a.dataset.i]); } });
    tl.addEventListener('pointerover', (e) => { const a = e.target.closest('a[data-i]'); DU.uPick.value = a ? +a.dataset.i : -1; });
  }

  // ------------------------------------------------------------ pointer: hover a state (India) or a dam (state)
  const tip = root.querySelector('.map-tip'), ray = new THREE.Raycaster(), m2 = new THREE.Vector2(), hit = new THREE.Vector3(), v = new THREE.Vector3();
  const ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.08);
  let mx = 0, my = 0, hover = 0, hoverDam = null;
  const overUi = (e) => e.target.closest && e.target.closest('a, button, input, .bar, .side');
  function nearestDam(cxp, cyp) {
    let best = null, bd = 196;
    for (const d of inState) {
      const [sx, sy] = scr(pos[d.i * 3], pos[d.i * 3 + 1], pos[d.i * 3 + 2]), dd = (sx - cxp) ** 2 + (sy - cyp) ** 2;
      if (dd < bd) { bd = dd; best = d; }
    }
    return best;
  }
  // plain lines for a hovered dam: how full, level, rivers, rain, mud, silt (only what is known)
  const tonnes = (x) => (x >= 1e6 ? `${fmt(x / 1e6, 1)} million t` : x >= 1e3 ? `${fmt(x / 1e3, 0)} thousand t` : `${fmt(x, 0)} t`);
  function damLines(p) {
    const L = [];
    if (p.lv != null) L.push(['Full now', `${fmt(p.lv, 0)}%${p.dy == null ? '' : Math.abs(p.dy) < 0.5 ? ' <small>(same as a year ago)</small>' : ` <small>(${p.dy > 0 ? '+' : ''}${fmt(p.dy, 0)} pts vs a year ago)</small>`}`]);
    if (p.wl != null) L.push(['Water level', `${fmt(p.wl, 2)} m <small>${p.wd ? new Date(p.wd).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }) : ''}${p.ws ? `, ${esc(p.ws)}` : ''}</small>`]);
    if (p.rvs) L.push(['Rivers in', esc(p.rvs)]);
    if (p.r7 != null) L.push(['Rain, 7 days', `${fmt(p.r7, 0)} mm${p.r7 < 1 ? ' <small>(dry)</small>' : p.r7 > 100 ? ' <small>(very wet)</small>' : ''}`]);
    if (p.mud != null) L.push(['Mud this year', `${tonnes(p.mud)}${p.mudt ? ` <small>(normal ${tonnes(p.mudt)})</small>` : ''}`]);
    if (p.sl != null) L.push(['Lost to silt', `${fmt(p.sl, 1)}% of space`]);
    return L.length ? `<dl class="tip-lines">${L.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>` : '';
  }
  on(window, 'pointermove', (e) => {
    mx = e.clientX / innerWidth - 0.5; my = e.clientY / innerHeight - 0.5;
    hover = 0; hoverDam = null;
    if (!overUi(e)) {
      if (sel) hoverDam = nearestDam(e.clientX, e.clientY);
      else {
        if (flat) {
          const [gx, gz] = flat.toWorld(e.clientX, e.clientY);
          hover = stateAt(L0 + (gx / SW + 0.5) * (L1 - L0), B1 - (gz / SH + 0.5) * (B1 - B0));
        } else {
          m2.set(mx * 2, -my * 2); ray.setFromCamera(m2, cam);
          if (ray.ray.intersectPlane(ground, hit)) hover = stateAt(L0 + (hit.x / SW + 0.5) * (L1 - L0), B1 - (hit.z / SH + 0.5) * (B1 - B0));
        }
      }
    }
    if (!overUi(e)) DU.uPick.value = hoverDam ? hoverDam.i : -1;
    const label = hoverDam ? `<b>${esc(hoverDam.n)}</b><span>${hoverDam.cap ? `${fmt(hoverDam.cap, 0)} MCM` : ''}${hoverDam.an ? ' · analysed' : ''}${hoverDam.osm ? `${hoverDam.kind === 'weir' ? 'Weir' : 'Dam'} · OpenStreetMap · click to analyse` : ''}</span>${hoverDam.note ? `<span class="note">${esc(hoverDam.note)}</span>` : ''}${damLines(hoverDam)}` : hover && !labels.some((L) => L.id === hover) ? esc(meta.names[hover - 1]) : '';
    tip.innerHTML = label; tip.classList.toggle('on', !!label);
    // keep the card on screen near the right and bottom edges
    const tw = tip.offsetWidth, th = tip.offsetHeight;
    const tx = e.clientX + 16 + tw > innerWidth ? e.clientX - 16 - tw : e.clientX + 16;
    const ty = e.clientY + 16 + th > innerHeight ? e.clientY - 16 - th : e.clientY + 16;
    tip.style.transform = `translate(${tx}px, ${ty}px)`;
    document.body.style.cursor = (hover || hoverDam) ? 'pointer' : '';
  });
  on(window, 'click', (e) => {
    if (overUi(e)) return;
    if (sel) { if (hoverDam) openDam(hoverDam); else select(0); }
    else if (hover) select(hover);
  });

  // ------------------------------------------------------------ state names on the map
  const labelBox = h('<div class="map-labels" aria-hidden="true"></div>'); root.append(labelBox);
  const labels = Object.entries(cen).filter(([, c]) => c[2] > 1800).map(([id, c]) => {
    const el = document.createElement('span'); el.textContent = meta.names[id - 1]; labelBox.append(el);
    const lon = L0 + (c[0] / c[2] / meta.w) * (L1 - L0), lat = B1 - (c[1] / c[2] / meta.h) * (B1 - B0);
    return { id: +id, el, p: new THREE.Vector3(wx(lon), 0.12, wz(lat)) };
  });
  const lv = new THREE.Vector3();
  function placeLabels() {
    labelBox.style.opacity = Math.max(0, 1 - U.uSelK.value * 2.5).toFixed(2);
    for (const L of labels) {
      const [lx, ly] = scr(L.p.x, L.p.y, L.p.z);
      L.el.style.transform = `translate(${lx.toFixed(1)}px, ${ly.toFixed(1)}px) translate(-50%, -50%)`;
      L.el.classList.toggle('on', L.id === hover);
    }
    // district names in the open state: largest district first, skip any that would overlap a placed one
    const k = sel ? Math.max(0, (U.uSelK.value - 0.6) / 0.4) : 0;
    distBox.style.opacity = k.toFixed(2);
    if (borders) borders.material.opacity = 0.5 * k;
    if (!districts.length || U.uSelK.value < 0.6) return;
    const placed = [];
    for (const c of districts) {
      const [x, y] = scr(c.p.x, c.p.y, c.p.z);
      const r = [x - c.w / 2 - 4, y - 9, x + c.w / 2 + 4, y + 9];
      const ok = r[0] > innerWidth * 0.36 && r[2] < innerWidth - 10 && y > 70 && y < innerHeight - 20
        && !placed.some((q) => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1]);
      if (ok) placed.push(r);
      c.el.style.visibility = ok ? 'visible' : 'hidden';
      if (ok) c.el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)`;
    }
  }
  // districts: geoBoundaries ADM2 (2021, from lgdirectory.gov.in), one file per state, loaded when the state opens
  const distBox = h('<div class="map-districts" aria-hidden="true"></div>'); root.append(distBox);
  const distCache = {};
  let districts = [], borders = null;
  const ht = (lon, lat) => { const i = texel(lon, lat); return i == null ? 0 : (px[i] / 255) * EX; };
  async function showDistricts(id) {
    distBox.innerHTML = ''; districts = [];
    if (borders) { scene?.remove(borders); borders.geometry.dispose(); borders.material.dispose(); borders = null; }
    flat?.setLines(null);
    if (!id) return;
    const data = distCache[id] || (distCache[id] = await fetch(`/static/geo/districts/${id}.json`).then((r) => r.json()).catch(() => null));
    if (!data || sel !== id || !alive) return;
    districts = data.names.map(([n, lon, lat]) => {
      const el = document.createElement('span'); el.textContent = n; el.style.visibility = 'hidden'; distBox.append(el);
      return { el, w: n.length * 6.2, p: new THREE.Vector3(wx(lon), ht(lon, lat) + 0.03, wz(lat)) };
    });
    const world = data.lines.map((l) => { const o = []; for (let j = 0; j < l.length; j += 2) o.push(wx(l[j]), wz(l[j + 1])); return o; });
    if (flat) { flat.setLines(world); return; }
    const v = [];
    data.lines.forEach((l, li) => {
      const w = world[li];
      for (let j = 0; j + 3 < l.length; j += 2)
        v.push(w[j], ht(l[j], l[j + 1]) + 0.03, w[j + 1], w[j + 2], ht(l[j + 2], l[j + 3]) + 0.03, w[j + 3]);
    });
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.Float32BufferAttribute(v, 3));
    borders = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x9fb2c8, transparent: true, opacity: 0, depthTest: false, depthWrite: false }));
    borders.renderOrder = 1; damPts.renderOrder = 2;
    scene.add(borders);
  }

  // ------------------------------------------------------------ render loop
  const cur = { ...INDIA }, t0 = performance.now();
  let last = t0;
  function frame(t) {
    if (!alive) return;
    const dt = Math.min(0.05, (t - last) / 1000); last = t;
    if (!G) {
      const k = still ? 1 : 1 - Math.exp(-dt * 2.4);
      for (const key in cur) cur[key] += (target[key] - cur[key]) * k;
      U.uIntro.value = still ? 1 : Math.min(1, ((t - t0) / 2600) ** 0.7);
    }
    if (hover) U.uHover.value = hover;
    U.uHoverK.value += ((hover ? 1 : 0) - U.uHoverK.value) * 0.14;
    if (!G) {
      U.uSelK.value += ((sel ? 1 : 0) - U.uSelK.value) * (still ? 1 : 0.06);
      if (!sel && U.uSelK.value < 0.01) U.uSel.value = 0;
      if (sel) DU.uK.value += (1 - DU.uK.value) * (U.uSelK.value > 0.6 ? 0.08 : 0);
    }
    const yaw = 0, pitch = cur.pitch;
    if (!G) DU.uAll.value += ((sel ? 0 : 1) - DU.uAll.value) * 0.08;
    const tx = wx(cur.lon), tz = wz(cur.lat);
    if (flat) {
      flat.setView(tx, tz, cur.dist);
      placeLabels();
      flat.draw({ sel: U.uSel.value, selK: U.uSelK.value, hover: U.uHover.value, hoverK: U.uHoverK.value,
                  all: DU.uAll.value, damK: DU.uK.value, pick: DU.uPick.value, lineK: sel ? Math.max(0, (U.uSelK.value - 0.6) / 0.4) : 0 });
    } else {
      cam.position.set(tx + Math.sin(yaw) * Math.cos(pitch) * cur.dist, Math.sin(pitch) * cur.dist, tz + Math.cos(yaw) * Math.cos(pitch) * cur.dist);
      cam.lookAt(tx, 0, tz);
      cam.setViewOffset(innerWidth, innerHeight, innerWidth > 900 ? -innerWidth * 0.15 : 0, 0, innerWidth, innerHeight);
      placeLabels();
      renderer.render(scene, cam);
    }
    raf = requestAnimationFrame(frame);
  }
  raf = requestAnimationFrame(frame);
}
