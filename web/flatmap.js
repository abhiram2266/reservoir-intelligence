// 2D fallback for the home map, used when the browser cannot create a WebGL context.
// Same data and interactions as the 3D view: shaded relief, state borders, hover, fly-to-state, dams.
// World coordinates are the 3D scene's (x east, z south); the view is centred on (tx, tz) with a scale
// derived from the 3D camera distance, so the page logic drives both renderers identically.

export function makeFlat(stage, { meta, px, SW, SH, dams, pos }) {
  const cv = document.createElement('canvas'); stage.append(cv);
  const cx = cv.getContext('2d');
  const W = meta.w, H = meta.h;

  // shaded relief + borders + coast, baked once into an offscreen image
  const base = document.createElement('canvas'); base.width = W; base.height = H;
  const bx = base.getContext('2d'), img = bx.createImageData(W, H), o = img.data;
  const at = (x, y) => px[(Math.min(H - 1, Math.max(0, y)) * W + Math.min(W - 1, Math.max(0, x))) * 4];
  const id = (x, y) => (x < 0 || y < 0 || x >= W || y >= H ? 0 : px[(y * W + x) * 4 + 1]);
  const L = [-0.55, 0.55, 0.6], ln = Math.hypot(...L);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const i = (y * W + x) * 4, a = px[i + 3];
    if (a < 8) continue;
    const h = px[i] / 255;
    const dx = (at(x + 1, y) - at(x - 1, y)) / 255, dy = (at(x, y - 1) - at(x, y + 1)) / 255;
    const n = [-dx * 40, -dy * 40, 1], nl = Math.hypot(...n);
    const lit = Math.max(0, (n[0] * L[0] + n[1] * L[1] + n[2] * L[2]) / (nl * ln));
    const t = Math.min(1, Math.max(0, (h - 0.05) / 0.7)), s = Math.min(1, Math.max(0, (h - 0.8) / 0.14));
    let c = [0.075 + (0.34 - 0.075) * t, 0.08 + (0.35 - 0.08) * t, 0.09 + (0.37 - 0.09) * t].map((v, k) => v + ([0.88, 0.9, 0.92][k] - v) * s);
    c = c.map((v) => v * (0.3 + 1.1 * lit));
    const me = px[i + 1];
    const border = me && ((id(x + 1, y) && id(x + 1, y) !== me) || (id(x, y + 1) && id(x, y + 1) !== me));
    if (border) c = c.map((v, k) => v + [0.55, 0.63, 0.74][k] * 0.42);
    const coast = 1 - Math.min(1, Math.max(0, (a / 255 - 0.35) / 0.6));
    c = c.map((v, k) => v + [0.7, 0.82, 1][k] * coast * 0.6);
    o[i] = Math.min(255, c[0] * 255); o[i + 1] = Math.min(255, c[1] * 255); o[i + 2] = Math.min(255, c[2] * 255); o[i + 3] = a;
  }
  bx.putImageData(img, 0, 0);

  // one state cut out of the base (for the selected state) and a tinted copy (for hover), built on demand
  const cache = {};
  function stateLayer(sid, tint) {
    const k = `${sid}-${tint ? 1 : 0}`;
    if (cache[k]) return cache[k];
    const c = document.createElement('canvas'); c.width = W; c.height = H;
    const g = c.getContext('2d'), d = bx.getImageData(0, 0, W, H), q = d.data;
    for (let i = 0; i < q.length; i += 4) {
      if (px[i + 1] !== sid || px[i + 3] < 250) { q[i + 3] = 0; continue; }
      if (tint) { q[i] = Math.min(255, q[i] * 0.7 + 60); q[i + 1] = Math.min(255, q[i + 1] * 0.7 + 85); q[i + 2] = Math.min(255, q[i + 2] * 0.7 + 115); q[i + 3] = 150; }
    }
    g.putImageData(d, 0, 0);
    return (cache[k] = c);
  }

  let view = { cx: 0, cz: 0, s: 1, ox: 0 };
  function setView(tx, tz, dist) {
    const shift = innerWidth > 900 ? 0.15 : 0;
    view = { cx: tx, cz: tz, s: innerHeight / (dist * 0.66), ox: innerWidth * (0.5 + shift) };
  }
  const toScreen = (x, z) => [view.ox + (x - view.cx) * view.s, innerHeight / 2 + (z - view.cz) * view.s];
  const toWorld = (sx, sy) => [view.cx + (sx - view.ox) / view.s, view.cz + (sy - innerHeight / 2) / view.s];

  function size() {
    const r = Math.min(devicePixelRatio || 1, 2);
    cv.width = innerWidth * r; cv.height = innerHeight * r;
    cv.style.width = `${innerWidth}px`; cv.style.height = `${innerHeight}px`;
  }
  size();

  let lines = null;
  function draw({ sel, selK, hover, hoverK, all, damK, pick, lineK }) {
    const r = cv.width / innerWidth;
    cx.setTransform(r, 0, 0, r, 0, 0);
    cx.clearRect(0, 0, innerWidth, innerHeight);
    const [x0, y0] = toScreen(-SW / 2, -SH / 2), w = SW * view.s, hgt = SH * view.s;
    cx.imageSmoothingEnabled = true;
    cx.globalAlpha = sel ? 1 - 0.75 * selK : 1;
    cx.drawImage(base, x0, y0, w, hgt);
    cx.globalAlpha = 1;
    if (sel && selK > 0.01) cx.drawImage(stateLayer(sel, false), x0, y0, w, hgt);
    if (hover && hoverK > 0.02 && !sel) { cx.globalAlpha = hoverK; cx.drawImage(stateLayer(hover, true), x0, y0, w, hgt); cx.globalAlpha = 1; }
    // district borders of the open state
    if (lines && lineK > 0.01) {
      cx.globalAlpha = 0.5 * lineK; cx.strokeStyle = '#9fb2c8'; cx.lineWidth = 0.8; cx.beginPath();
      for (const l of lines) {
        for (let j = 0; j < l.length; j += 2) { const [sx, sy] = toScreen(l[j], l[j + 1]); j ? cx.lineTo(sx, sy) : cx.moveTo(sx, sy); }
      }
      cx.stroke(); cx.globalAlpha = 1;
    }
    // dams
    for (let i = 0; i < dams.length; i++) {
      const d = dams[i];
      const mine = sel && d.sid === sel;
      const a = mine ? damK : (sel ? 0 : all * (d.an ? 1 : 0.55));
      if (a < 0.02) continue;
      const [sx, sy] = toScreen(pos[i * 3], pos[i * 3 + 2]);
      if (sx < -10 || sy < -10 || sx > innerWidth + 10 || sy > innerHeight + 10) continue;
      const rad = (mine ? Math.max(1.5, d.size / 2) : (d.an ? 2.5 : 1.1)) * (i === pick ? 1.8 : 1);
      cx.globalAlpha = a;
      cx.fillStyle = d.an || i === pick ? '#ffffff' : '#4cc2ff';
      cx.beginPath(); cx.arc(sx, sy, rad, 0, Math.PI * 2); cx.fill();
    }
    cx.globalAlpha = 1;
  }

  return {
    setView, draw, size, toScreen, toWorld, setLines: (l) => { lines = l; },
    remove: () => cv.remove(),
  };
}
