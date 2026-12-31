// Home: what the project is and what it has measured, set in type. No 3D. Big condensed words carry the page;
// a ribbon of text runs like a river and bends as the page scrolls. Every figure is read live from the
// server's own checks (/api/benchmark, /api/india/dams); nothing here is typed in by hand.
import { api, fmt } from './lib.js';
import { HOW_HTML, howSection } from './how.js';

const GSAP_URL = 'https://cdn.jsdelivr.net/npm/gsap@3.13.0/index.js';
const ST_URL = 'https://cdn.jsdelivr.net/npm/gsap@3.13.0/ScrollTrigger.js';
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

const PAGE = `
<div class="home">
  <nav class="rail" aria-label="Sections">
    <a href="#s-intro" data-for="s-intro"><i>I.</i><span>Intro</span></a>
    <a href="#s-why" data-for="s-why"><i>II.</i><span>Why</span></a>
    <a href="#s-how" data-for="s-how"><i>III.</i><span>How</span></a>
    <a href="#s-proof" data-for="s-proof"><i>IV.</i><span>Proof</span></a>
    <a href="#s-open" data-for="s-open"><i>V.</i><span>Open</span></a>
  </nav>

  <section id="s-intro" class="h-hero">
    <figure class="shot" data-hero>
      <img class="ph" alt="" decoding="async"><img class="dp" alt="" decoding="async">
      <figcaption></figcaption>
    </figure>
    <h1 class="stack" aria-label="Measure every reservoir in India">
      <span class="ln" style="--in:0"><span>Measure</span></span>
      <span class="ln" style="--in:1"><span>every</span></span>
      <span class="ln" style="--in:2"><span>reservoir</span></span>
      <span class="ln" style="--in:3"><span>in India</span></span>
    </h1>
    <div class="aside">
      <p class="sub">How much water India's reservoirs can still hold, and how much silt has taken its place, measured from forty years of free satellite images.</p>
      <p class="acts"><a class="pill" href="#/map">Open the map</a><a href="#/all">All analysed reservoirs</a></p>
    </div>
  </section>

  <section class="h-ribbon" aria-hidden="true"><svg class="ribbon"></svg></section>

  <section id="s-why" class="h-why">
    <p class="kicker">Why it matters</p>
    <p class="statement">Every reservoir fills with silt. Each tonne on the bed takes the place of water that farms and cities were promised. Surveys that measure it are slow and costly, so most dams go a decade or more without one.</p>
    <div class="cols">
      <p>Official capacity figures often date from the year a dam was built. The real number today is smaller, and nobody can say by how much without measuring.</p>
      <p>This project measures it for any reservoir in India, using only free, public data, and shows where each number came from.</p>
    </div>
  </section>

  <section class="h-wall">
    <div class="lead"><p class="kicker">Measured beds</p>
      <p class="say">Blue is the bed under the water, measured from where the shore sat on every clear day since 1984. Darker is deeper.</p>
      <p class="sub">Hover a reservoir to see the plain satellite image.</p></div>
    <div class="wall" data-wall></div>
  </section>

${HOW_HTML}

  <section id="s-proof" class="h-proof">
    <div class="lead"><p class="kicker">Checked against official surveys</p>
      <p class="say">Before any number is shown for a new reservoir, the method is tested on reservoirs that already have an official survey.</p></div>
    <div class="figs" data-figs></div>
  </section>

  <section class="h-ribbon two" aria-hidden="true"><svg class="ribbon"></svg></section>

  <section class="h-none">
    <p class="nope"><span>No</span> <span>guesses.</span></p>
    <p class="sub">Where satellites saw nothing, the page says so. A gap stays a gap; no value is filled in to make a chart look complete.</p>
  </section>

  <section id="s-open" class="h-open">
    <a class="big-link" href="#/map"><span class="roll" data-t="Open the map"><span>Open the map</span></span></a>
    <div class="end">
      <p class="sub">India’s large reservoirs on one map. Choose a state, then a reservoir, to see its measured history. Or go straight to <a href="#/all">all analysed reservoirs</a>.</p>
      <dl class="src">
        <div><dt>Water extent</dt><dd>Landsat 5–9, Sentinel-2</dd></div>
        <div><dt>Water level</dt><dd>Satellite altimetry, official daily records</dd></div>
        <div><dt>Dams</dt><dd>Global Dam Watch, OpenStreetMap</dd></div>
        <div><dt>Processing</dt><dd>Google Earth Engine, free tier</dd></div>
      </dl>
    </div>
  </section>
</div>`;

// a river-like wave; x runs past both edges so the ends never show
function wavePath(w, h, phase, amp, tilt) {
  const pts = [];
  for (let i = 0; i <= 48; i++) {
    const x = -0.15 * w + (1.3 * w * i) / 48, u = x / w;
    const y = h / 2 + tilt * (u - 0.5) * h + amp * h * (Math.sin(u * 5.2 + phase) * 0.7 + Math.sin(u * 11.3 - phase * 1.6) * 0.3);
    pts.push([x, y]);
  }
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(1)}`;
  for (let i = 1; i < pts.length - 1; i++) {     // quadratic curves through the midpoints
    const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
    d += ` Q${pts[i][0].toFixed(1)},${pts[i][1].toFixed(1)} ${mx.toFixed(1)},${my.toFixed(1)}`;
  }
  return d;
}

function buildRibbon(svg, words, k) {
  svg.setAttribute('viewBox', '0 0 1600 520');
  svg.setAttribute('preserveAspectRatio', 'xMidYMid slice');
  const id = `rib${k}`;
  svg.innerHTML = `<defs><path id="${id}"/></defs><use href="#${id}" class="band"/>
    <text class="rtxt" dy="0.35em"><textPath href="#${id}">${words.repeat(5)}</textPath></text>`;
  return { path: svg.querySelector('path'), tp: svg.querySelector('textPath'), k };
}

let stopPrev = null;
export async function story(app) {
  stopPrev?.();
  document.body.classList.add('is-home');
  app.innerHTML = PAGE;
  const page = app.querySelector('.home');
  let alive = true;
  const kills = [];
  const stop = () => {
    if (!alive) return;
    alive = false;
    document.body.classList.remove('is-home');
    kills.forEach((k) => k());
    window.removeEventListener('hashchange', stop);
    stopPrev = null;
  };
  stopPrev = stop;
  window.addEventListener('hashchange', stop);

  const [gsapMod, stMod, india, bench, osm, pics] = await Promise.all([
    import(GSAP_URL).catch(() => null),
    import(ST_URL).catch(() => null),
    api('/api/india/dams').catch(() => null),           // the same large reservoirs the map shows
    api('/api/benchmark').catch(() => null),
    fetch('/static/geo/osm_dams.json').then((r) => r.json()).catch(() => null),
    fetch('/static/img/home/index.json').then((r) => r.json()).catch(() => []),
  ]);
  if (!alive) return;

  // ---------------------------------------------------------------- pictures: the project's own Sentinel-2 images and measured beds
  const img = (p, k) => `/static/img/home/${p.rid}_${k}.jpg`;
  const ll = (p) => `${Math.abs(p.lat).toFixed(2)}°${p.lat >= 0 ? 'N' : 'S'}, ${Math.abs(p.lon).toFixed(2)}°${p.lon >= 0 ? 'E' : 'W'}`;
  const hero = pics[0], fig = page.querySelector('[data-hero]');
  if (hero) {
    fig.querySelector('.ph').src = img(hero, 'photo');
    fig.querySelector('.dp').src = img(hero, 'depth');
    fig.querySelector('figcaption').innerHTML = `<b>${hero.name}</b><span>${ll(hero)}. Sentinel-2 image; blue is the measured bed.</span>`;
  } else fig.remove();
  const rest = pics.slice(1), cols = [[], [], []];
  rest.forEach((p, i) => cols[i % 3].push(p));
  page.querySelector('[data-wall]').innerHTML = cols.map((c) => `<div class="col">${c.map((p) => `
    <a class="card" href="#/r/${p.rid}" style="aspect-ratio:${p.w}/${p.h}">
      <img class="ph" src="${img(p, 'photo')}" alt="" loading="lazy" decoding="async">
      <img class="dp" src="${img(p, 'depth')}" alt="Measured bed of ${p.name}" loading="lazy" decoding="async">
      <span><b>${p.name}</b><i>${ll(p)}</i></span></a>`).join('')}</div>`).join('');

  // ---------------------------------------------------------------- figures: live from the server's own checks
  const st = bench?.stats || {}, sm = india?.summary || {};
  const mapped = sm.total_dams || 0;
  const figs = [
    st.median_abs_pct != null && { v: st.median_abs_pct, d: 1, u: '%', t: `median difference from official capacity surveys, across ${st.checked} surveyed reservoirs` },
    st.history_median_err_m != null && { v: st.history_median_err_m, d: 2, u: ' m', t: `median error of water levels read from old satellite images, against official daily gauge records${st.history_checked ? ` at ${st.history_checked} reservoirs` : ''}` },
    mapped && { v: mapped, d: 0, u: '', t: `large reservoirs on the India map (${sm.min_km2 || 10} km² of water or more, plus every one analysed)` },
    sm.analysed != null && { v: sm.analysed, d: 0, u: '', t: 'reservoirs analysed so far; any other can be opened from the map' },
  ].filter(Boolean);
  page.querySelector('[data-figs]').innerHTML = figs.map((f) => `<div class="fig">
    <b>${fmt(f.v, f.d)}${f.u}</b><span>${f.t}</span></div>`).join('');

  // the ribbons say the same live figures in words
  const sep = ' — ';
  const said = [
    st.median_abs_pct != null && `${fmt(st.median_abs_pct, 1)}% from official surveys`,
    st.history_median_err_m != null && `${fmt(st.history_median_err_m, 2)} m water level error`,
    mapped && `${fmt(mapped, 0)} large reservoirs mapped`,
    sm.analysed != null && `${sm.analysed} reservoirs analysed`,
    'satellite record since 1984',
    'free public data only',
  ].filter(Boolean).join(sep) + sep;
  const ribbons = [...page.querySelectorAll('.ribbon')].map((svg, k) => buildRibbon(svg, said, k));
  const shape = (r, p) => {
    const ph = p * Math.PI * 2.4 + r.k * 1.7;
    r.path.setAttribute('d', wavePath(1600, 520, r.k ? -ph : ph, 0.16 + 0.07 * Math.sin(p * Math.PI), r.k ? 0.3 : -0.3));
    r.tp.setAttribute('startOffset', (r.k ? -1500 + p * 1300 : -p * 1300).toFixed(0));
  };
  ribbons.forEach((r) => shape(r, 0.4));

  // the rail marks the section in view
  const rail = [...page.querySelectorAll('.rail a')];
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (e.isIntersecting) rail.forEach((a) => a.classList.toggle('on', a.dataset.for === e.target.id));
  }), { rootMargin: '-45% 0px -45% 0px' });
  page.querySelectorAll('section[id]').forEach((s) => io.observe(s));
  kills.push(() => io.disconnect());
  rail.forEach((a) => a.addEventListener('click', (e) => {
    e.preventDefault();
    document.getElementById(a.dataset.for)?.scrollIntoView({ behavior: still ? 'auto' : 'smooth' });
  }));

  // statement: one span per word; hero: one masked letter per glyph
  const statement = page.querySelector('.statement');
  statement.innerHTML = statement.textContent.trim().split(/\s+/).map((w) => `<span>${w}</span>`).join(' ');
  page.querySelectorAll('.stack .ln > span').forEach((s) => {
    s.innerHTML = [...s.textContent].map((c) => (c === ' ' ? ' ' : `<i>${c}</i>`)).join('');
  });

  const G = gsapMod ? (gsapMod.gsap || gsapMod.default) : null;
  const ST = stMod ? (stMod.ScrollTrigger || stMod.default) : null;
  if (!G || !ST || still) { page.classList.add('static'); return; }
  G.registerPlugin(ST);
  const tw = (t) => { kills.push(() => { t.scrollTrigger?.kill(); t.kill(); }); return t; };

  // ---------------------------------------------------------------- hero: one entrance, then the lines part as you scroll
  const intro = tw(G.timeline({ delay: 0.1 }));
  intro.from(page.querySelectorAll('.stack i'), { yPercent: 110, duration: 1.1, ease: 'expo.out', stagger: 0.028 })
    .from(page.querySelectorAll('.h-hero .aside > *'), { opacity: 0, y: 16, duration: 0.8, ease: 'power2.out', stagger: 0.1 }, '-=0.6')
    .from(page.querySelector('.rail'), { opacity: 0, x: -16, duration: 0.8, ease: 'power2.out' }, '<');
  if (hero) {
    intro.from(fig, { opacity: 0, scale: 1.04, duration: 1.4, ease: 'power2.out' }, 0)
      .fromTo(fig.querySelector('.dp'), { clipPath: 'inset(0 0 100% 0)' }, { clipPath: 'inset(0 0 0% 0)', duration: 2.2, ease: 'power2.inOut' }, 0.9)
      .from(fig.querySelector('figcaption'), { opacity: 0, y: 10, duration: 0.8 }, '-=0.6');
    tw(G.to(fig, { yPercent: 12, ease: 'none', scrollTrigger: { trigger: '.h-hero', start: 'top top', end: 'bottom top', scrub: true } }));
  }
  // the wall: three columns drift at different speeds
  page.querySelectorAll('.wall .col').forEach((c, i) => tw(G.fromTo(c, { yPercent: [10, -4, 14][i] }, { yPercent: [-14, 4, -20][i], ease: 'none',
    scrollTrigger: { trigger: '.h-wall', start: 'top bottom', end: 'bottom top', scrub: 0.5 } })));
  page.querySelectorAll('.stack .ln').forEach((ln, i) => tw(G.to(ln, { xPercent: i % 2 ? 14 : -14, ease: 'none',
    scrollTrigger: { trigger: '.h-hero', start: 'top top', end: 'bottom top', scrub: 0.6 } })));
  tw(G.to('.h-hero .aside', { opacity: 0, ease: 'none',
    scrollTrigger: { trigger: '.h-hero', start: '15% top', end: '50% top', scrub: true } }));

  // ---------------------------------------------------------------- ribbons: the wave travels and bends with the scroll
  ribbons.forEach((r) => {
    const sec = r.path.ownerSVGElement.closest('section');
    const t = ST.create({ trigger: sec, start: 'top bottom', end: 'bottom top', scrub: 0.8, onUpdate: (s) => shape(r, s.progress) });
    kills.push(() => t.kill());
    shape(r, t.progress);
  });

  // ---------------------------------------------------------------- why: words light in reading order
  tw(G.fromTo(statement.children, { opacity: 0.14 }, { opacity: 1, ease: 'none', stagger: 0.1,
    scrollTrigger: { trigger: statement, start: 'top 78%', end: 'bottom 45%', scrub: true } }));
  tw(G.from('.h-why .cols p', { opacity: 0, y: 24, duration: 0.9, ease: 'power3.out', stagger: 0.12,
    scrollTrigger: { trigger: '.h-why .cols', start: 'top 88%', toggleActions: 'play none none reverse' } }));

  // ---------------------------------------------------------------- how: one reservoir, drawn from its own grids (how.js)
  await howSection(page, G, ST, kills, fmt).catch((e) => console.warn('how section:', e));
  if (!alive) return;

  // ---------------------------------------------------------------- proof: each figure counts up once as it comes into view
  page.querySelectorAll('.fig').forEach((el, i) => {
    const b = el.querySelector('b'), f = figs[i], o = { v: 0 };
    tw(G.to(o, { v: f.v, duration: 1.6, ease: 'power2.out', onUpdate: () => { b.textContent = fmt(o.v, f.d) + f.u; },
      scrollTrigger: { trigger: el, start: 'top 85%', toggleActions: 'play none none none' } }));
    tw(G.from(el.querySelector('span'), { opacity: 0, x: 30, duration: 0.9, ease: 'power3.out',
      scrollTrigger: { trigger: el, start: 'top 80%', toggleActions: 'play none none reverse' } }));
  });

  // ---------------------------------------------------------------- no guesses: the two words close in
  tw(G.fromTo('.nope span', { x: (i) => (i ? '20vw' : '-20vw') }, { x: 0, ease: 'none',
    scrollTrigger: { trigger: '.h-none', start: 'top bottom', end: 'center 55%', scrub: 0.6 } }));

  ST.refresh();
}
