// Router, search box, and the two top-level pages (accuracy home, all reservoirs).
import { api, post, forget, esc, fmt, h, disposeCharts } from './lib.js';
import { disposeMaps } from './map.js';
import { home, allReservoirs } from './home.js';
import { reservoirPage } from './reservoir.js';
import { intro } from './intro.js';
import { story } from './story.js';

const app = document.getElementById('app');

async function route() {
  disposeCharts(); disposeMaps();
  const [, a, rid, section] = location.hash.split('/');
  document.querySelectorAll('.links a').forEach((x) => x.classList.toggle('on', x.getAttribute('href') === `#/${a || ''}`));
  app.innerHTML = '';
  scrollTo(0, 0);
  try {
    if (a === 'r' && rid) await reservoirPage(app, rid, section || 'overview');
    else if (a === 'all') await allReservoirs(app);
    else if (a === 'india') await home(app);
    else if (a === 'map') await intro(app);
    else await story(app);
  } catch (e) {
    app.innerHTML = `<div class="empty"><h2>That page could not load</h2><p>${esc(e.message)}. Check that the server is running, then reload.</p></div>`;
  }
}
window.addEventListener('hashchange', () => { route(); syncNow(); });
route();

// ------------------------------------------------------------------------------- update to the latest data
// Opening the app asks the server to update every dam (new satellite images, official bulletins, rain and river
// flow); the dam on screen goes first. If new data comes in for that dam while it is open, its page redraws.
const pill = document.getElementById('sync');
let polling = false;
const openDam = () => { const [, a, rid] = location.hash.split('/'); return a === 'r' && rid ? rid : null; };
function showSync(S) {
  const t = S.finished ? new Date(S.finished * 1000).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' }) : '';
  pill.hidden = S.state === 'saved';               // online copy: nothing to show in the bar
  pill.classList.toggle('busy', S.state === 'running');
  pill.textContent = S.state === 'running' ? `Updating to the latest data: ${S.done} of ${S.total} dams`
    : S.state === 'failed' ? 'Could not update just now; showing the last saved data'
    : S.state === 'done' ? `Latest data, checked ${t}` : '';
  pill.title = S.message || '';
}
async function poll() {
  if (polling) return; polling = true;
  const seen = new Set();
  try {
    for (;;) {
      const S = await api('/api/sync', { fresh: true }).catch(() => null);
      if (!S) break;
      showSync(S);
      const rid = openDam();
      if (rid && (S.updated || []).includes(rid) && !seen.has(rid)) { seen.add(rid); forget(`/api/r/${rid}`); route(); }
      if (S.state !== 'running') break;
      await new Promise((r) => setTimeout(r, 4000));
    }
  } finally { polling = false; }
}
async function syncNow() {
  const rid = openDam();
  const S = await post(`/api/sync${rid ? `?first=${encodeURIComponent(rid)}` : ''}`).catch(() => null);
  if (S) { showSync(S); poll(); }
}
syncNow();

// ------------------------------------------------------------------------------- search
const q = document.getElementById('q'), list = document.getElementById('hits');
let hits = [], sel = -1, timer;
function show() {
  list.hidden = !hits.length;
  list.innerHTML = hits.map((r, i) => `<li role="option" data-i="${i}" aria-selected="${i === sel}">
    <span>${esc(r.name)}</span><span class="cap">${r.analysed ? 'analysed · ' : ''}${r.cap_mcm ? fmt(r.cap_mcm, 0, 'MCM') : ''}</span></li>`).join('');
}
async function pick(r) {
  q.value = ''; hits = []; show();
  if (!r.analysed) await post(`/api/open/${r.gdw_id}`);
  location.hash = `#/r/${r.rid}`;
}
q.addEventListener('input', () => {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    hits = q.value.trim().length < 2 ? [] : await api(`/api/search?q=${encodeURIComponent(q.value.trim())}`).catch(() => []);
    sel = hits.length ? 0 : -1; show();
  }, 180);
});
q.addEventListener('keydown', (e) => {
  if (e.key === 'ArrowDown') { sel = Math.min(sel + 1, hits.length - 1); show(); e.preventDefault(); }
  if (e.key === 'ArrowUp') { sel = Math.max(sel - 1, 0); show(); e.preventDefault(); }
  if (e.key === 'Enter' && hits[sel]) pick(hits[sel]);
  if (e.key === 'Escape') { hits = []; show(); }
});
list.addEventListener('mousedown', (e) => { const li = e.target.closest('li'); if (li) pick(hits[+li.dataset.i]); });
q.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 150));
q.addEventListener('focus', () => { if (hits.length) list.hidden = false; });
export { h };
