// Home: India reservoir atlas (interactive dark map) + live status + satellite-vs-survey benchmark.
import { api, chart, C, fmt, pct, esc, h, seg, legendBar } from './lib.js';
import { createIndiaMap } from './india_map.js';

// change from last year, diverging: orange = lower, blue = higher, grey midpoint
const DOWN = '#f0862e', FLAT = '#8a8a8a', UP = '#3fb6ff';
function mix(a, b, t) {
  const p = (hx) => [1, 3, 5].map((i) => parseInt(hx.slice(i, i + 2), 16));
  const x = p(a), y = p(b);
  return '#' + x.map((v, i) => Math.round(v + (y[i] - v) * t).toString(16).padStart(2, '0')).join('');
}
function changeColour(r) {
  if (r.last_year_share == null) return FLAT;
  const d = r.share - r.last_year_share, t = Math.min(Math.abs(d) / 0.3, 1);
  return Math.abs(d) < 0.03 ? FLAT : mix(FLAT, d < 0 ? DOWN : UP, 0.35 + 0.65 * t);
}

export async function home(app) {
  const [{ rows, stats }, damsData, liveData] = await Promise.all([
    api('/api/benchmark'),
    api('/api/india/dams'),
    api('/api/live/india').catch(() => ({ available: false })),
  ]);

  const ok = rows.filter((r) => r.satellite_live_mcm != null && r.survey_live_now_mcm != null);
  const sum = damsData.summary;

  app.append(h(`<section class="hero atlas-hero">
    <div class="atlas-side">
      <h1>How much water can India's reservoirs still hold?</h1>
      <p class="lead">Free satellite images and radar altimetry track storage, silt loss, and bed change across India's dams — checked against official Central Water Commission surveys.</p>
      <div id="lens-seg" style="margin-top:22px"></div>
      <div id="lens-stat"></div>
      <div class="atlas-counts">
        <div><span>${fmt(sum.total_dams)}</span><small>reservoirs mapped (10 km² or more, plus analysed)</small></div>
        <div><span>${fmt(sum.analysed)}</span><small>satellite-analysed</small></div>
        <div><span>${stats ? fmt(stats.checked) : '–'}</span><small>CWC-checked</small></div>
      </div>
      <p class="small muted" style="margin-top:18px">Search any dam above, click a marker on the map, or open one from the table below.</p>
    </div>
    <div class="india-map" id="india-map" aria-label="Interactive map of Indian dams and reservoirs"></div>
  </section>`));

  const statBox = document.getElementById('lens-stat');
  const renderStat = (mode) => {
    if (mode === 'live') {
      if (liveData && liveData.available && liveData.rows && liveData.rows.length) {
        const d = new Date(liveData.date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
        const diff = liveData.share_same_set != null && liveData.last_year_share != null
          ? 100 * (liveData.share_same_set - liveData.last_year_share) : null;
        statBox.innerHTML = `<div class="bigstat"><div class="v">${fmt(100 * liveData.share, 0)}%</div>
          <p class="muted">of usable storage full across ${liveData.reservoirs} CEA-monitored reservoirs on ${d}
          (${fmt(liveData.live_mcm)} of ${fmt(liveData.cap_mcm)} MCM).${diff != null ? ` ${fmt(Math.abs(diff), 0)} pts ${diff >= 0 ? 'higher' : 'lower'} than last year.` : ''}</p></div>
          <div class="keys">
            <span class="key"><i style="background:${DOWN}"></i>lower than last year</span>
            <span class="key"><i style="background:${FLAT}"></i>steady</span>
            <span class="key"><i style="background:${UP}"></i>higher</span>
            <span class="key"><i style="background:#555;border-radius:50%;width:7px;height:7px"></i>GDW catalogue</span>
          </div>`;
      } else {
        statBox.innerHTML = `<div class="bigstat"><div class="v">${fmt(sum.analysed)}</div>
          <p class="muted">major Indian reservoirs analysed from 40 years of Landsat &amp; Sentinel-2 imagery.</p></div>`;
      }
    } else if (mode === 'silt') {
      statBox.innerHTML = `<div class="bigstat"><div class="v">${fmt(sum.analysed)}</div>
        <p class="muted">reservoirs with satellite depth maps and siltation totals (observed from CWC surveys or modelled from catchment yield).</p></div>
        <div style="margin-top:14px;max-width:300px">${legendBar(['4cc2ff', 'a6b7c2', 'f2a93b'], '0%', '25%+', 'capacity lost to silt')}</div>`;
    } else {
      statBox.innerHTML = `${stats ? `<div class="bigstat"><div class="v">${stats.median_abs_pct.toFixed(1)}%</div>
        <p class="muted">typical gap between satellite live storage and the latest CWC survey across ${stats.checked} reservoirs (${stats.within_10} of ${stats.checked} within 10%).</p></div>` : ''}
        <div class="keys">
          <span class="key"><i style="background:#4cc2ff"></i>within 5%</span>
          <span class="key"><i style="background:#ededed"></i>within 12%</span>
          <span class="key"><i style="background:#f2a93b"></i>&gt; 12% gap</span>
        </div>`;
    }
  };

  const imap = createIndiaMap(document.getElementById('india-map'), {
    damsGeo: damsData.geojson,
  });

  const defaultMode = (liveData && liveData.available) ? 'live' : 'accuracy';
  document.getElementById('lens-seg').append(seg(
    [['live', 'Live water'], ['silt', 'Silt loss'], ['accuracy', 'Survey check']],
    defaultMode,
    (v) => { renderStat(v); imap.setMode(v); },
  ));
  renderStat(defaultMode);
  imap.setMode(defaultMode);

  // Two-up benchmark + live bulletin section
  app.append(h(`<section class="home-grid">
    <div class="panel">
      <h2>Satellite vs official survey</h2>
      <p class="small muted" style="margin:-4px 0 12px">Live storage: satellite estimate vs latest CWC survey. Dashed line is 1:1 agreement; shaded band is &plusmn;10%.</p>
      <div id="sc" class="chart" style="height:400px"></div>
    </div>
    <div id="live-box"></div>
  </section>`));

  const max = Math.max(...ok.map((r) => Math.max(r.satellite_live_mcm, r.survey_live_now_mcm))) * 1.08;
  const label = new Set(ok.slice().sort((a, b) => Math.abs(b.difference_pct) - Math.abs(a.difference_pct)).slice(0, 4).map((r) => r.gdw_id)
    .concat(ok.slice().sort((a, b) => b.survey_live_now_mcm - a.survey_live_now_mcm).slice(0, 3).map((r) => r.gdw_id)));
  const c = chart(document.getElementById('sc'), {
    legend: false, grid: { left: 66, right: 20, bottom: 52, top: 16 },
    tooltip: { trigger: 'item', formatter: (p) => p.data.r ? `<b>${esc(p.data.r.name)}</b><br>survey ${p.data.r.survey_year}: ${fmt(p.data.r.survey_live_now_mcm)} MCM<br>satellite: ${fmt(p.data.r.satellite_live_mcm)} MCM<br>difference ${pct(p.data.r.difference_pct)}` : '' },
    xAxis: { type: 'value', name: 'Survey (MCM)', nameLocation: 'middle', min: 0, max, splitLine: { show: true, lineStyle: { color: '#161616' } } },
    yAxis: { type: 'value', name: 'Satellite (MCM)', nameLocation: 'middle', nameGap: 50, min: 0, max },
    series: [
      { type: 'custom', z: 1, silent: true, data: [0], renderItem: (p, api2) => ({ type: 'polygon',
          shape: { points: [[0, 0], [max, max * 1.1], [max, max * 0.9]].map((q) => api2.coord(q)) }, style: { fill: 'rgba(63,182,255,.08)' } }) },
      { type: 'line', data: [[0, 0], [max, max]], lineStyle: { color: '#444', type: [4, 4], width: 1 }, symbol: 'none', silent: true, z: 3 },
      { type: 'custom', z: 4, silent: true, data: ok.filter((r) => r.satellite_p05 != null).map((r) => [r.survey_live_now_mcm, r.satellite_p05, r.satellite_p95]),
        renderItem: (p, api2) => { const a = api2.coord([api2.value(0), api2.value(1)]), b = api2.coord([api2.value(0), api2.value(2)]);
          return { type: 'line', shape: { x1: a[0], y1: a[1], x2: b[0], y2: b[1] }, style: { stroke: '#4a4a4a', lineWidth: 1 } }; } },
      { type: 'scatter', z: 5, symbolSize: 8.5, itemStyle: { color: C.water, borderColor: C.abyss, borderWidth: 1.5 },
        data: ok.map((r) => ({ value: [r.survey_live_now_mcm, r.satellite_live_mcm], r,
          label: { show: label.has(r.gdw_id), formatter: r.name.split(' (')[0], position: 'right', color: C.mist, fontSize: 11 } })) },
    ],
  });
  c.on('click', (p) => { if (p.data && p.data.r) location.hash = `#/r/${p.data.r.rid}`; });
  c.on('mouseover', (p) => { if (p.data && p.data.r) imap.previewDam(Number(p.data.r.gdw_id)); });
  c.on('mouseout', () => imap.clearHighlight());

  indiaToday(document.getElementById('live-box'), liveData, imap);

  app.append(h(`<section><h2>Every reservoir checked so far</h2>
    <p class="muted small">Live storage is the water that can be used, between the lowest and the full operating level.
      "Seen by satellite" is the share of that range covered by real images; the rest is extended from the curve. Click a row to open, or hover to locate on the map.</p>
    <table id="bt"><thead><tr><th>Reservoir</th><th>State</th><th class="n">Survey year</th><th class="n">Survey (MCM)</th>
      <th class="n">Satellite (MCM)</th><th class="n">Difference</th><th class="n">Seen by satellite</th><th class="n">Past-level error</th></tr></thead>
    <tbody>${rows.slice().sort((a, b) => (a.name || '').localeCompare(b.name || '')).map((r) => `<tr class="click" data-rid="${r.rid}" data-gid="${r.gdw_id}">
      <td>${esc(r.name)}</td><td class="muted">${esc(r.state || '')}</td><td class="n">${r.survey_year ?? '–'}</td>
      <td class="n">${fmt(r.survey_live_now_mcm)}</td><td class="n">${fmt(r.satellite_live_mcm)}</td>
      <td class="n ${r.difference_pct > 0 ? 'pos' : 'neg'}">${pct(r.difference_pct)}</td>
      <td class="n">${r.measured_share != null ? fmt(100 * r.measured_share, 0) + '%' : '–'}</td>
      <td class="n">${r.history_median_err_m != null ? fmt(r.history_median_err_m, 2, 'm') : '–'}</td></tr>`).join('')}</tbody></table></section>`));
  const bt = document.getElementById('bt');
  bt.addEventListener('click', (e) => { const tr = e.target.closest('tr[data-rid]'); if (tr) location.hash = `#/r/${tr.dataset.rid}`; });
  bt.addEventListener('mouseover', (e) => { const tr = e.target.closest('tr[data-gid]'); if (tr) imap.previewDam(Number(tr.dataset.gid)); });
  bt.addEventListener('mouseleave', () => imap.clearHighlight());
}

export async function allReservoirs(app) {
  const list = await api('/api/reservoirs');
  app.append(h(`<section><h1>All analysed reservoirs</h1>
    <p class="muted">${list.length} reservoirs have results.${window.RIS_ONLINE ? '' : ' To add another, find it with the search box and choose Analyse.'}</p>
    <table id="at"><thead><tr><th>Reservoir</th><th>River</th><th>State</th><th class="n">Built</th><th class="n">Original capacity</th></tr></thead>
    <tbody>${list.map((r) => `<tr class="click" data-rid="${r.rid}"><td>${esc(r.name)}</td><td class="muted">${esc(r.river || '')}</td>
      <td class="muted">${esc(r.state || '')}</td><td class="n">${r.year ? Math.round(r.year) : '–'}</td><td class="n">${fmt(r.cap_mcm, 0, 'MCM')}</td></tr>`).join('')}</tbody></table></section>`));
  document.getElementById('at').addEventListener('click', (e) => { const tr = e.target.closest('tr[data-rid]'); if (tr) location.hash = `#/r/${tr.dataset.rid}`; });
}

// Today across the reservoirs in the CEA daily bulletin: % full now, with last year's level as a tick.
function indiaToday(box, L, imap) {
  if (!L || !L.available || !L.rows || !L.rows.length) { box.remove(); return; }
  const fresh = L.age_days <= 3, d = new Date(L.date).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  box.innerHTML = `<div class="livehead"><h2>Today across India</h2><span class="pulse ${fresh ? 'on' : ''}" aria-hidden="true"></span>
      <span class="muted small">${fresh ? 'Live' : 'Last reading'}: ${d} (${L.reservoirs} CEA reservoirs)</span></div>
    <p class="small muted" style="margin:6px 0 10px">Share full today vs same day last year (white tick). Click an analysed reservoir to open it.</p>
    <div class="chart" id="india" style="height:${Math.max(320, 17 * L.rows.length + 34)}px"></div>`;
  const rows = L.rows.slice().reverse();
  const c = chart(document.getElementById('india'), {
    legend: false, grid: { left: 118, right: 24, top: 8, bottom: 26 },
    tooltip: { trigger: 'item', formatter: (p) => { const r = rows[p.dataIndex]; return `<b>${esc(r.name)}</b><br>${fmt(100 * r.share, 0)}% full today, ${fmt(r.live_mcm)} of ${fmt(r.cap_mcm)} MCM`
      + (r.last_year_share != null ? `<br>last year ${fmt(100 * r.last_year_share, 0)}%` : ''); } },
    xAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' } },
    yAxis: { type: 'category', data: rows.map((r) => r.name), axisLabel: { color: C.mist, fontSize: 10.5 }, axisTick: { show: false } },
    series: [
      { type: 'bar', barWidth: 5.5, data: rows.map((r) => ({ value: 100 * Math.min(r.share, 1), itemStyle: { color: changeColour(r), borderRadius: [0, 2, 2, 0] } })) },
      { type: 'scatter', symbol: 'rect', symbolSize: [1.5, 11], silent: true, itemStyle: { color: C.ink },
        data: rows.map((r, i) => (r.last_year_share != null ? [100 * Math.min(r.last_year_share, 1), i] : null)).filter(Boolean) },
    ],
  });
  c.on('click', (p) => { const r = rows[p.dataIndex]; if (p.seriesType === 'bar' && r && r.rid) location.hash = `#/r/${r.rid}`; });
  if (imap) {
    c.on('mouseover', (p) => {
      const r = rows[p.dataIndex];
      if (r && r.rid && r.rid.startsWith('gdw-')) imap.previewDam(Number(r.rid.slice(4)));
    });
    c.on('mouseout', () => imap.clearHighlight());
  }
}
