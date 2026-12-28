// Home, 'how it works': one real reservoir full screen, drawn live in WebGL from its own saved grids.
// The scroll steps through the data itself - the water spreads to every spot it reached, contour lines
// appear metre by metre, the bed fills from shallow to deep, the silt builds up - and a readout gives
// the value at each moment. Inputs come from scripts/build_home_steps.py (img/home/how/).

const BASE = '/static/img/home/how/';

const VERT = `#version 300 es
in vec2 p; out vec2 v; void main() { v = p * .5 + .5; gl_Position = vec4(p, 0., 1.); }`;

const FRAG = `#version 300 es
precision highp float;
in vec2 v; out vec4 o;
uniform sampler2D uPhoto, uData;
uniform vec2 uRes; uniform float uAspect, uS, uZoom, uStepM, uMaxM;
float k(float x) { return clamp(x, 0., 1.); }
void main() {
  // cover the screen with the image, centred, with a slow zoom
  float sa = uRes.x / uRes.y;
  vec2 uv = v - .5;
  if (sa > uAspect) uv.y *= uAspect / sa; else uv.x *= sa / uAspect;
  uv = uv * uZoom + .5; uv.y = 1. - uv.y;
  vec3 ph = texture(uPhoto, uv).rgb;
  vec4 d = texture(uData, uv);
  float f = d.r, wet = step(.5 / 255., d.g), dep = max(d.g * 255. - 1., 0.) / 254. * uMaxM, silt = d.b;
  float t0 = k(uS), t1 = k(uS - 1.), t2 = k(uS - 2.), t3 = k(uS - 3.);

  float grey = dot(ph, vec3(.3, .59, .11));
  vec3 col = mix(ph, vec3(grey), .35) * mix(.75, .38, t0);

  // 1 - water: spreads from the spots that were always wet out to the ones wet on few days
  float thr = 1. - t0 * .985;
  float inW = smoothstep(thr - .02, thr + .002, f) * step(.012, f);
  vec3 wcol = mix(vec3(.74, .91, 1.), vec3(.1, .4, .74), pow(f, 2.2));
  col = mix(col, wcol, inW * .92 * (1. - .8 * t2));
  float shore = (1. - smoothstep(0., .018, abs(f - thr))) * step(.012, f) * step(t0, .999) * step(.001, t0);
  col = mix(col, vec3(1.), shore * .95);

  // 2 - contours: one line per step of depth, drawn from the shore inward
  float c = dep / uStepM, w = fwidth(c);
  float line = (1. - smoothstep(0., w * 1.2, abs(fract(c + .5) - .5))) * wet;
  float shownTo = t1 * (uMaxM + uStepM);
  line *= step(dep, shownTo);
  col = mix(col, vec3(.93, .97, 1.), line * .9 * (1. - .55 * t2) * (1. - .5 * t3));

  // 3 - the bed: fills from shallow to deep, pale at the shore, dark at the bottom
  float fill = wet * smoothstep(dep - uMaxM * .04, dep, t2 * uMaxM * 1.04);
  vec3 bcol = mix(vec3(.72, .9, 1.), vec3(.03, .2, .5), pow(dep / uMaxM, .8));
  col = mix(col, bcol, fill * .94 * (1. - .6 * t3));

  // 4 - silt: builds up where it settles
  float sl = smoothstep(0., 1., t3) * silt * wet;
  col = mix(col, vec3(.95, .66, .23), k(pow(sl, 1.7) * 1.15) * .92);

  // edges darken so the type reads
  float vig = smoothstep(1.25, .35, length((v - vec2(.5, .62)) * vec2(1., 1.25)));
  col *= mix(.45, 1., vig);
  o = vec4(col, 1.);
}`;

const STEPS = [
  { t: "The water's edge", p: 'Every clear Landsat and Sentinel image since 1984 shows where the water stopped that day. Here the water spreads to every spot it ever reached.' },
  { t: 'Edges become contours', p: 'On a day the water level is known, the edge is a contour line of the bed. One line per metre, drawn from the shore inward.' },
  { t: 'Contours become the bed', p: 'Stacked together, the contours give the shape of the bed and the volume it holds. Darker is deeper.' },
  { t: 'The bed shows the silt', p: 'Compared with the original survey, the volume that is gone is silt. Amber marks where the method places it on the bed.' },
];

export const HOW_HTML = `
  <section id="s-how" class="h-how">
    <canvas class="how-gl" aria-hidden="true"></canvas>
    <div class="how-ui">
      <div class="how-top">
        <p class="kicker">How it works</p>
        <p class="how-place" data-place></p>
        <p class="how-count"><b data-k>01</b><span> / 04</span></p>
      </div>
      <div class="how-bottom">
        <h2 class="how-title" data-title><span>${STEPS[0].t}</span></h2>
        <div class="how-row">
          <p class="how-text" data-text>${STEPS[0].p}</p>
          <p class="how-read"><b data-val>&nbsp;</b><span data-lab></span></p>
        </div>
        <div class="how-prog" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
      </div>
    </div>
  </section>`;

function shader(gl, type, src) {
  const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
  if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
  return s;
}
const load = (src) => new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });

export async function howSection(page, G, ST, kills, fmt) {
  const sec = page.querySelector('.h-how'), cv = sec.querySelector('canvas');
  const $ = (s) => sec.querySelector(s);
  const [meta, photo, data] = await Promise.all([
    fetch(BASE + 'meta.json').then((r) => r.json()), load(BASE + 'photo.jpg'), load(BASE + 'data.png'),
  ]).catch(() => [null]);
  if (!meta) { sec.classList.add('flat'); return; }
  $('[data-place]').textContent = `${meta.name}, ${Math.abs(meta.lat).toFixed(2)}°N ${Math.abs(meta.lon).toFixed(2)}°E`;
  const lostM = +(String(meta.silt_source || '').match(/([\d.]+)\s*MCM/) || [])[1] || null;

  // ---------------------------------------------------------------- GL
  const gl = cv.getContext('webgl2', { antialias: false, premultipliedAlpha: false });
  if (!gl) { sec.classList.add('flat'); sec.style.backgroundImage = `url(${BASE}photo.jpg)`; return; }
  const prog = gl.createProgram();
  gl.attachShader(prog, shader(gl, gl.VERTEX_SHADER, VERT));
  gl.attachShader(prog, shader(gl, gl.FRAGMENT_SHADER, FRAG));
  gl.linkProgram(prog); gl.useProgram(prog);
  const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const loc = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
  const tex = (img, unit, linear) => {
    const t = gl.createTexture(); gl.activeTexture(gl.TEXTURE0 + unit); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    const flt = linear ? gl.LINEAR : gl.NEAREST;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, flt); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, flt);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  };
  tex(photo, 0, true); tex(data, 1, true);
  const U = (n) => gl.getUniformLocation(prog, n);
  gl.uniform1i(U('uPhoto'), 0); gl.uniform1i(U('uData'), 1);
  gl.uniform1f(U('uAspect'), meta.aspect); gl.uniform1f(U('uStepM'), meta.contour_m); gl.uniform1f(U('uMaxM'), meta.max_depth_m);

  let S = 0, P = 0, dirty = true;
  const size = () => {
    const r = Math.min(devicePixelRatio, 2), w = cv.clientWidth, h = cv.clientHeight;
    cv.width = Math.round(w * r); cv.height = Math.round(h * r);
    gl.viewport(0, 0, cv.width, cv.height); gl.uniform2f(U('uRes'), cv.width, cv.height); dirty = true;
  };
  size(); addEventListener('resize', size); kills.push(() => removeEventListener('resize', size));
  const draw = () => {
    if (!dirty) return; dirty = false;
    gl.uniform1f(U('uS'), S); gl.uniform1f(U('uZoom'), 1 - 0.12 * P);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
  G.ticker.add(draw); kills.push(() => G.ticker.remove(draw));

  // ---------------------------------------------------------------- type and readout
  const title = $('[data-title]'), text = $('[data-text]'), kEl = $('[data-k]'), val = $('[data-val]'), lab = $('[data-lab]');
  const bars = [...sec.querySelectorAll('.how-prog i')];
  let cur = 0;
  const swap = (n) => {
    if (n === cur) return;
    const dir = n > cur ? 1 : -1; cur = n;
    // fast scrolling can swap again mid-animation: drop every title but the newest, then slide that one out
    const spans = [...title.children];
    G.killTweensOf(spans);
    spans.slice(0, -1).forEach((s) => s.remove());
    const old = spans[spans.length - 1], nu = document.createElement('span');
    nu.textContent = STEPS[n].t; title.append(nu);
    G.fromTo(nu, { yPercent: 105 * dir }, { yPercent: 0, duration: 0.7, ease: 'expo.out' });
    if (old) G.to(old, { yPercent: -105 * dir, duration: 0.7, ease: 'expo.out', onComplete: () => old.remove() });
    G.fromTo(text, { opacity: 0, y: 12 }, { opacity: 1, y: 0, duration: 0.6, ease: 'power2.out' });
    text.textContent = STEPS[n].p;
    kEl.textContent = String(n + 1).padStart(2, '0');
  };
  const read = (s, n) => {
    const t = Math.min(1, Math.max(0, s - n));
    if (n === 0) { val.textContent = `${Math.round((1 - t * 0.985) * 100)}%`; lab.textContent = 'of clear days had water at the moving shoreline'; }
    if (n === 1) { val.textContent = `${fmt(Math.min(meta.max_depth_m, t * meta.max_depth_m), 1)} m`; lab.textContent = 'deep, the lowest contour drawn so far'; }
    if (n === 2) { val.textContent = `${fmt(t * meta.max_depth_m, 1)} m`; lab.textContent = `of ${fmt(meta.max_depth_m, 1)} m measured depth filled in`; }
    if (n === 3) {
      if (lostM) { val.textContent = `${fmt(t * lostM, 0)} MCM`; lab.textContent = `lost to silt: ${meta.silt_source}`; }
      else { val.textContent = ''; lab.textContent = meta.silt_source || ''; }
    }
    bars.forEach((b, i) => { b.style.setProperty('--p', Math.max(0, Math.min(1, s - i)).toFixed(3)); });
  };

  // each step gets a stretch of scroll; the data moves in the middle of it and rests at both ends
  const ease = (x) => { const y = Math.min(1, Math.max(0, (x - 0.12) / 0.7)); return y * y * (3 - 2 * y); };
  const t = ST.create({ trigger: sec, start: 'top top', end: '+=420%', pin: true, scrub: true,
    onUpdate: (st) => {
      P = st.progress;
      const raw = P * 4, n = Math.min(3, Math.floor(raw));
      S = n + ease(raw - n); dirty = true;
      swap(n);
      read(S, n);
    } });
  kills.push(() => t.kill());
  read(0, 0);
}
