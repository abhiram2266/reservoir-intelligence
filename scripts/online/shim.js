// Online saved copy: answers the app's /api/ calls from packed files, because there is no Python server behind it.
(() => {
  const real = window.fetch.bind(window), packs = new Map(), SAVED = '__SAVED__';
  const only = 'This online copy shows saved results. New checks run only in the full app';
  const unzip = async (url) => {
    const r = await real(url);
    if (!r.ok) throw new Error('not in this copy');
    const b = new Uint8Array(await r.arrayBuffer());
    if (b[0] !== 0x1f) return new TextDecoder().decode(b);          // already unpacked by the browser
    return new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
  };
  window.unzipSaved = unzip; window.RIS_ONLINE = true;
  const ring = (a) => { if (typeof a[0] !== 'number') return a.map(ring); const o = []; let x = 0, y = 0;
    for (let i = 0; i < a.length; i += 2) { x += a[i]; y += a[i + 1]; o.push([x / 1e5, y / 1e5]); } return o; };
  const shapes = (k, v) => (v && typeof v === 'object' && v['~'] ? ring(v['~']) : v);      // see pack_shapes in build.py
  const pack = (url) => {
    if (!packs.has(url)) { const p = unzip(url).then((t) => JSON.parse(t, shapes)); packs.set(url, p); p.catch(() => packs.delete(url)); if (packs.size > 24) packs.delete(packs.keys().next().value); }
    return packs.get(url).then((j) => structuredClone(j));
  };
  const reply = (j, status = 200) => new Response(JSON.stringify(j), { status, headers: { 'content-type': 'application/json' } });
  const plain = (s) => String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9 ]/g, '');
  async function answer(u, method) {
    const p = u.pathname, Q = u.searchParams;
    if (p === '/api/sync') return reply({ state: 'saved', saved_on: SAVED });
    if (p === '/api/search') {
      const q = plain(Q.get('q')).trim(), all = await pack('/d/search.gz');
      const hit = all.filter((r) => plain(`${r.name} ${r.river} ${r.state}`).includes(q));
      hit.sort((a, b) => plain(b.name).startsWith(q) - plain(a.name).startsWith(q) || b.analysed - a.analysed || (b.cap_mcm || 0) - (a.cap_mcm || 0));
      return reply(hit.slice(0, 10));
    }
    if (p.startsWith('/api/open/')) return reply({ rid: `gdw-${p.split('/').pop()}` });
    if (p === '/api/open-osm') return reply({ pending: false, reason: `${only}.` });
    const m = p.match(/^\/api\/r\/([\w-]+)(?:\/(.*))?$/);
    if (!m) { try { return reply(await pack(`/d${p.replace('/api', '')}.gz`)); } catch { return reply({ error: only }, 404); } }
    const [, rid, tail = ''] = m, d = `/d/${rid}`;
    if (tail === 'hero-photo') return real(`${d}/hero.webp`);
    if (tail.startsWith('jobs/')) return reply({ state: 'failed', message: only });
    if (tail === 'job') return reply({ state: 'failed', message: only });
    try {
      if (tail === 'depth-overlay') return reply(await pack(`${d}/depth.gz`));
      if (tail === 'sediment') {
        const S = await pack(`${d}/silt.gz`);
        if (S.error) return reply(S, 404);
        const ask = +(Q.get('year') || S.meta.now_year), y = Object.keys(S.years).map(Number).reduce((a, b) => (Math.abs(b - ask) < Math.abs(a - ask) ? b : a));
        const Y = S.years[y], out = { meta: S.meta, year: y, end: S.end, series: S.series, loss_mcm: Y.loss_mcm };
        if (Q.get('style') === 'cells') { out.palette = S.pal_cells; out.cells = Array.isArray(Y.cells) ? { ...S.cells, features: S.cells.features.map((f, i) => ({ ...f, properties: { ...f.properties, t: Y.cells[i] } })) } : Y.cells; }
        else { out.palette = S.pal_heat; out.overlay = Y.heat; }
        return reply(out);
      }
      const c = tail.match(/^compare\/(\d+)$/);
      if (c) return reply((await pack(`${d}/compare.gz`))[c[1]] || { available: null, months: +c[1] });
      const C = await pack(`${d}/core.gz`);
      if (tail === 'photo') { const ph = (C.photos || {})[`${Q.get('date')}_${Q.get('sensor')}`]; return ph ? reply(ph) : reply({ error: 'not in this copy' }, 404); }
      const j = C[tail || 'head'];
      if (tail === 'laser' && j && j.dots) { const o = j.dots; let x = 0, y = 0; delete j.dots;
        j.geojson = { type: 'FeatureCollection', features: o.h.map((h, i) => { x += o.x[i]; y += o.y[i];
          return { type: 'Feature', geometry: { type: 'Point', coordinates: [x / 1e5, y / 1e5] }, properties: { h, d: o.days[o.d[i]] } }; }) }; }
      return j ? reply(j, j.error ? 404 : 200) : reply({ error: 'not in this copy' }, 404);
    } catch { return reply({ error: 'This dam is not in the online copy' }, 404); }
  }
  window.fetch = (input, init = {}) => {
    const u = new URL(typeof input === 'string' ? input : input.url, location.href);
    return u.origin === location.origin && u.pathname.startsWith('/api/') ? answer(u, init.method) : real(input, init);
  };
})();
