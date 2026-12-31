// Shared helpers: API calls, formatting, small DOM builders, chart styling.
export const FONT = 'Archivo, system-ui, -apple-system, "Segoe UI", sans-serif';
export const C = {
  abyss: '#000000', basin: '#0c0c0c', shoal: '#181818', rule: '#1f1f1f', rule2: '#333333', ink: '#ededed', mist: '#8a8a8a',
  faint: '#5c5c5c', accent: '#ffffff', water: '#4cc2ff', silt: '#f2a93b',
};
// categorical order (dark steps of the validated reference palette); assigned in order, never cycled
export const SERIES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'];

const cache = new Map();
export async function api(path, { fresh = false } = {}) {
  if (!fresh && cache.has(path)) return cache.get(path);
  const p = fetch(path).then(async (r) => {
    const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
    if (!r.ok) throw Object.assign(new Error(j.error || r.statusText), { status: r.status });
    return j;
  });
  cache.set(path, p);
  p.catch(() => cache.delete(path));
  return p;
}
export const post = (path) => fetch(path, { method: 'POST' }).then((r) => r.json());
export const forget = (prefix) => { for (const k of cache.keys()) if (k.startsWith(prefix)) cache.delete(k); };

export function fmt(v, d = 0, unit = '') {
  if (v == null || Number.isNaN(v)) return '–';
  const s = Number(v).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d });
  return unit ? `${s} ${unit}` : s;
}
export const pct = (v, d = 1) => (v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(d)}%`);
export const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
// provenance (Observed / Satellite / Modelled / Projected): a plain word in front of the note
export const tag = (kind) => (kind ? `<span class="src">${kind}</span>` : '');
// trust grade as a three-step meter plus the word
const STEPS = { Good: 3, Fair: 2, Weak: 1 };
export function grade(g) {
  const n = STEPS[String(g).split(' ')[0]] || 0;
  return `<span class="g n${n}"><span class="m" aria-hidden="true">${[1, 2, 3].map((i) => `<i class="${i <= n ? 'on' : ''}"></i>`).join('')}</span>${g}</span>`;
}
// vertical fade under a line, from the series colour to nothing
export function fade(hex, top = 0.22) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
    colorStops: [{ offset: 0, color: `rgba(${r},${g},${b},${top})` }, { offset: 1, color: `rgba(${r},${g},${b},0)` }] } };
}

export function h(html) { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstElementChild; }

export function num(k, v, unit, sub = '', kind = '') {
  return `<div class="num"><div class="k">${k}</div><div class="v">${v}${unit ? `<small>${unit}</small>` : ''}</div>
    ${sub || kind ? `<div class="s">${kind ? tag(kind) : ''}${sub}</div>` : ''}</div>`;
}

export function seg(options, value, onChange) {
  const el = h(`<div class="seg" role="tablist">${options.map(([v, t]) =>
    `<button role="tab" data-v="${v}" class="${v === value ? 'on' : ''}" aria-selected="${v === value}">${t}</button>`).join('')}</div>`);
  el.addEventListener('click', (e) => {
    const b = e.target.closest('button'); if (!b) return;
    el.querySelectorAll('button').forEach((x) => { x.classList.toggle('on', x === b); x.setAttribute('aria-selected', x === b); });
    onChange(b.dataset.v);
  });
  return el;
}

export function legendBar(palette, lo, hi, label) {
  return `<div class="scale"><div class="ramp" style="background:linear-gradient(90deg,${palette.map((c) => (c.startsWith('#') ? c : '#' + c)).join(',')})"></div>
    <div class="ends"><span>${lo}</span><span>${label}</span><span>${hi}</span></div></div>`;
}

// ----------------------------------------------------------------------------- charts (ECharts)
const charts = new Set();
window.addEventListener('resize', () => charts.forEach((c) => c.resize()));
export function chart(el, option) {
  const c = echarts.init(el, null, { renderer: 'canvas' });
  c.setOption(base(option));
  charts.add(c);
  return c;
}
export function disposeCharts() { charts.forEach((c) => c.dispose()); charts.clear(); }

// Hover a series (or its legend entry) and it keeps its colour while the others fade: colour does the
// pointing, the black-and-white frame stays quiet. Lines are thin with no markers until hovered.
function interactive(sr) {
  if (sr.silent || sr.type === 'custom') return sr;
  const line = sr.type === 'line', scatter = sr.type === 'scatter';
  return {
    ...(line ? { symbol: 'circle', symbolSize: 6, showSymbol: false } : {}),
    ...(scatter ? { symbolSize: 4 } : {}),
    blur: { itemStyle: { opacity: 0.15 }, lineStyle: { opacity: 0.15 }, areaStyle: { opacity: 0.04 }, label: { opacity: 0.2 } },
    ...sr,
    ...(line ? { lineStyle: { width: 1.5, cap: 'round', join: 'round', ...(sr.lineStyle || {}) } } : {}),
    emphasis: { focus: 'series', blurScope: 'coordinateSystem', scale: scatter ? 1.6 : true,
      ...(line ? { lineStyle: { width: ((sr.lineStyle || {}).width || 1.5) + 0.6 } } : {}), ...(sr.emphasis || {}) },
  };
}

const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
export function base(o) {
  const axis = (a, isY) => {
    const d = {
      axisLine: { show: !isY, lineStyle: { color: C.rule2 } }, axisTick: { show: false },
      axisLabel: { color: '#6e6e6e', fontFamily: FONT, fontSize: 11, margin: 12, hideOverlap: true },
      splitLine: { lineStyle: { color: '#161616' } }, nameTextStyle: { color: C.faint, fontFamily: FONT, fontSize: 11 },
      axisPointer: { label: { backgroundColor: C.shoal, color: C.ink, fontFamily: FONT, fontSize: 11, padding: [3, 6] } },
      nameGap: 30,
    };
    // time axes: plain month and year words, no bold year ticks
    if (a.type === 'time') d.axisLabel.formatter = (v) => { const t = new Date(v);
      return t.getMonth() === 0 && t.getDate() === 1 ? String(t.getFullYear()) : t.toLocaleDateString('en-GB', { month: 'short' }); };
    const out = { ...d, ...a };
    for (const k of ['axisLine', 'axisLabel', 'splitLine', 'nameTextStyle', 'axisPointer']) if (a[k]) out[k] = { ...d[k], ...a[k] };
    return out;
  };
  return {
    backgroundColor: 'transparent',
    animation: !still, animationDuration: 700, animationEasing: 'cubicOut', animationDurationUpdate: 250,
    textStyle: { fontFamily: FONT, color: C.ink },
    grid: { left: 56, right: 24, top: 34, bottom: 40, ...(o.grid || {}) },
    tooltip: { trigger: 'axis', backgroundColor: 'rgba(12,12,12,.96)', borderColor: C.rule2, borderWidth: 1, padding: [8, 12],
      extraCssText: 'border-radius:6px;box-shadow:none;', textStyle: { color: C.ink, fontFamily: FONT, fontSize: 12 },
      axisPointer: { type: 'line', lineStyle: { color: '#4a4a4a', width: 1, type: 'dashed' } }, ...(o.tooltip || {}) },
    legend: o.legend === false ? undefined : { top: 0, right: 0, icon: 'circle', itemWidth: 7, itemHeight: 7, itemGap: 18,
      textStyle: { color: C.mist, fontFamily: FONT, fontSize: 12 }, inactiveColor: '#3a3a3a', ...(o.legend || {}) },
    ...o,
    series: (o.series || []).map(interactive),
    xAxis: Array.isArray(o.xAxis) ? o.xAxis.map((a) => axis(a)) : axis({ splitLine: { show: false }, ...o.xAxis }),
    yAxis: Array.isArray(o.yAxis) ? o.yAxis.map((a) => axis(a, true)) : axis(o.yAxis || {}, true),
  };
}
