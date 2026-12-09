// Mobile dashboard: hash-routed single page app, polls the FastAPI backend.
'use strict';

const $view = document.getElementById('view');
const LABEL = { temp_c: 'Temperature', vib_g: 'Vibration (RMS)', current_a: 'Motor current' };
const UNIT = { temp_c: '°C', vib_g: 'g', current_a: 'A' };
const DIGITS = { temp_c: 1, vib_g: 2, current_a: 1 };
const STATUS_TXT = { healthy: 'Healthy', attention: 'Attention', critical: 'Critical', offline: 'Offline' };
const state = { cfg: null, chart: 'temp_c', alertFilter: 'open', formOpen: false, scanner: null, busy: false };

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const fmt = (v, f) => (v == null ? '–' : Number(v).toFixed(DIGITS[f] ?? 2));
const ago = (ts) => {
  if (!ts) return 'never';
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.round(s)} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
};
const timeOf = (ts) => {
  const d = new Date(ts * 1000);
  const today = new Date();
  return d.toDateString() === today.toDateString()
    ? d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : d.toLocaleDateString([], { day: '2-digit', month: 'short' }) + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

function header(sub, title, right = '') {
  return `<div class="top"><div><div class="sub">${esc(sub)}</div><h1>${esc(title)}</h1></div>${right}</div>`;
}

// ---------- Health ----------
function ring(score) {
  const c = 2 * Math.PI * 50;
  const v = score == null ? 0 : score;
  const col = v >= 80 ? '#0E7C6B' : v >= 50 ? '#B45309' : '#B42318';
  return `<svg width="112" height="112" viewBox="0 0 120 120" role="img" aria-label="Overall health ${score ?? 'unknown'} of 100">
    <circle cx="60" cy="60" r="50" fill="none" stroke="#E7E9E4" stroke-width="12"/>
    <circle cx="60" cy="60" r="50" fill="none" stroke="${col}" stroke-width="12" stroke-linecap="round" stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 60 60)"/>
    <text x="60" y="60" text-anchor="middle" font-family="Space Grotesk, sans-serif" font-size="32" font-weight="600" fill="#121619">${score ?? '–'}</text>
    <text x="60" y="82" text-anchor="middle" font-family="Inter, sans-serif" font-size="12" fill="#555B61">of 100</text></svg>`;
}

function trendSvg(trend, today) {
  const days = [];
  for (let d = today - 6; d <= today; d++) days.push(d);
  const map = Object.fromEntries(trend.map((t) => [t.day, t.health]));
  const pts = days.map((d, i) => (map[d] == null ? null : [i * (320 / 6), 64 - (map[d] / 100) * 56]));
  const valid = pts.filter(Boolean);
  const names = days.map((d, i) => (i === 6 ? 'Today' : new Date(d * 86400000).toLocaleDateString([], { weekday: 'short', timeZone: 'UTC' })));
  const first = trend.find((t) => t.day >= today - 6);
  const last = map[today];
  const delta = first && last != null ? last - first.health : null;
  return `<div class="card col" style="gap:10px">
    <div class="between"><div class="h2">Recent health · 7 days</div>
    ${delta == null ? '' : `<div class="muted" style="font-weight:500;color:${delta < 0 ? '#B45309' : '#0A5A4E'}">${delta > 0 ? '+' : ''}${delta} pts</div>`}</div>
    ${valid.length ? `<svg width="100%" height="72" viewBox="0 0 320 72" preserveAspectRatio="none" role="img" aria-label="Daily health for the last 7 days">
      <line x1="0" y1="64" x2="320" y2="64" stroke="#EEF0EB"/>
      <polyline points="${valid.map((p) => p.join(',')).join(' ')}" fill="none" stroke="#0E7C6B" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
      ${valid.map((p) => `<circle cx="${p[0]}" cy="${p[1]}" r="3" fill="#0E7C6B"/>`).join('')}</svg>` : '<div class="muted">No data yet.</div>'}
    <div class="between small" style="font-size:11px">${names.map((n) => `<span>${n}</span>`).join('')}</div></div>`;
}

async function viewHealth() {
  const o = await api('/api/overview');
  const c = o.counts;
  return `${header(`${o.machines.length} machine${o.machines.length === 1 ? '' : 's'}`, 'Machine health', state.cfg?.simulate ? '<span class="tag">Simulated data</span>' : '')}
  <div class="card row" style="gap:18px">${ring(o.overall_health)}
    <div class="col" style="flex:1"><div class="h2">Overall health</div><div class="muted">Updated ${ago(o.updated)}</div>
      <div class="col" style="font-size:13px">
        <div class="row" style="gap:8px"><span class="dot" style="background:#0E7C6B"></span>${c.healthy} healthy</div>
        <div class="row" style="gap:8px"><span class="dot" style="background:#B45309;border-radius:2px"></span>${c.attention} needs attention</div>
        <div class="row" style="gap:8px"><span class="dot" style="background:#B42318;border-radius:2px;transform:rotate(45deg)"></span>${c.critical} critical</div>
        ${c.offline ? `<div class="row" style="gap:8px"><span class="dot" style="background:#888780"></span>${c.offline} offline</div>` : ''}
      </div></div></div>
  ${trendSvg(o.trend, o.today)}
  <div class="col" style="gap:10px"><div class="h2">Machines</div>
  ${o.machines.map((m) => `<a class="card mcard" href="#/machine/${encodeURIComponent(m.id)}">
      <div class="col" style="flex:1;gap:3px"><div class="h2">${esc(m.id)}</div><div class="small">${esc(m.summary)}</div></div>
      <span class="pill s-${m.status}">${STATUS_TXT[m.status]}</span>
      <div class="num" style="font-size:22px;width:38px;text-align:right">${m.health ?? '–'}</div></a>`).join('')}
  </div>`;
}

// ---------- Predict ----------
async function viewPredict() {
  const p = await api('/api/predictions');
  const big = p.items.filter((i) => i.risk !== 'low');
  const low = p.items.filter((i) => i.risk === 'low');
  const RISK = { high: 'High risk', medium: 'Medium', low: 'Low' };
  return `${header('Fix it before it breaks', 'Predictive maintenance')}
  <div class="grid3">
    <div class="tile r-high"><div class="num">${p.counts.high}</div><div style="font-size:12px">High risk</div></div>
    <div class="tile r-medium"><div class="num">${p.counts.medium}</div><div style="font-size:12px">Medium</div></div>
    <div class="tile r-low"><div class="num">${p.counts.low}</div><div style="font-size:12px">Low</div></div>
  </div>
  ${big.map((i) => `<div class="card col" style="gap:10px">
      <div class="between"><div class="h2">${esc(i.machine_id)} · ${esc(i.component)}</div><span class="pill r-${i.risk}">${RISK[i.risk]}</span></div>
      <div class="text"><b>Signal:</b> ${esc(i.signal)}</div>
      <div class="text"><b>Do:</b> ${esc(i.action)}</div>
      <div class="row" style="gap:8px"><a class="btn" style="flex:1" href="#/service/${encodeURIComponent(i.machine_id)}">Log service</a>
      <a class="btn ghost" href="#/machine/${encodeURIComponent(i.machine_id)}">Readings</a></div></div>`).join('')}
  ${low.length ? `<div class="card col" style="gap:0;padding:4px 16px">${low.map((i) => `<div class="rec between"><div style="font-size:14px">${esc(i.machine_id)} · ${esc(i.component)}</div><span class="pill r-low">Low</span></div>`).join('')}</div>` : ''}
  ${!p.items.length ? '<div class="card muted">No data from the last hour yet.</div>' : ''}
  <div class="small" style="line-height:1.45">Risk comes from the last hour's readings and recent alerts, compared with each machine's learned normal baseline. It is not a failure-date forecast.</div>`;
}

// ---------- Machine detail ----------
function chartSvg(series, f, base) {
  const ys = series[f] || [];
  if (ys.length < 2) return '<div class="muted">Waiting for readings…</div>';
  const b = base[f];
  const alertLine = b.mean + 3.6 * b.std;
  const lo = Math.min(...ys, b.mean - 2 * b.std);
  const hi = Math.max(...ys, alertLine);
  const pad = (hi - lo) * 0.08 || 1;
  const y = (v) => 124 - ((v - (lo - pad)) / (hi - lo + 2 * pad)) * 118;
  const x = (i) => (i / (ys.length - 1)) * 320;
  const pts = ys.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  const last = ys[ys.length - 1];
  return `<svg width="100%" height="130" viewBox="0 0 320 130" preserveAspectRatio="none" role="img" aria-label="${LABEL[f]} over the last 30 minutes">
    <rect x="0" y="${y(b.mean + 2 * b.std)}" width="320" height="${y(b.mean - 2 * b.std) - y(b.mean + 2 * b.std)}" fill="#E3F3EF"/>
    <line x1="0" y1="${y(alertLine)}" x2="320" y2="${y(alertLine)}" stroke="#B45309" stroke-width="1.5" stroke-dasharray="5 4" vector-effect="non-scaling-stroke"/>
    <polyline points="${pts}" fill="none" stroke="#121619" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
    <circle cx="320" cy="${y(last)}" r="4" fill="${last > alertLine ? '#B45309' : '#121619'}"/></svg>
  <div class="row small" style="gap:14px;font-size:11px"><span class="row" style="gap:6px"><span style="width:14px;height:8px;background:#CFEAE3"></span>Normal band</span>
  <span class="row" style="gap:6px"><span style="width:14px;border-top:2px dashed #B45309"></span>≈ alert level ${fmt(alertLine, f)} ${UNIT[f]}</span></div>`;
}

async function viewMachine(id) {
  const m = await api(`/api/machines/${encodeURIComponent(id)}`);
  const L = m.latest || {};
  const stat = (f) => {
    const b = m.baseline[f];
    const bad = L[f] != null && Math.abs(L[f] - b.mean) / b.std >= 3.6;
    return `<div class="stat ${bad ? 'bad' : ''}"><div class="small">${LABEL[f]}</div>
      <div class="num" style="${bad ? 'color:#8A3B06' : ''}">${fmt(L[f], f)} <span style="font-size:14px">${UNIT[f]}</span></div>
      <div class="small" style="${bad ? 'color:#8A3B06' : ''}">Normal ~${fmt(b.mean, f)} ${UNIT[f]}</div></div>`;
  };
  const sBad = L.score != null && L.score >= m.threshold;
  return `<a href="#/health" class="row" style="min-height:44px;gap:6px;color:#0E7C6B;font-size:14px;font-weight:500;margin-top:-8px">
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>Health</a>
  <div class="between" style="align-items:flex-end"><div class="col" style="gap:4px"><h1>${esc(m.id)}</h1>
    <div class="row muted" style="gap:6px"><span class="dot" style="background:${m.status === 'offline' ? '#888780' : '#0E7C6B'}"></span>${m.status === 'offline' ? 'Offline' : 'Live'} · last reading ${ago(m.last_seen)}</div></div>
    <div class="col" style="align-items:flex-end;gap:4px"><span class="pill s-${m.status}">${STATUS_TXT[m.status]}</span>
    <div class="muted">Health <span class="num" style="font-size:18px;color:#121619">${m.health ?? '–'}</span></div></div></div>
  ${m.trained ? '' : `<div class="card small">Learning this machine's normal baseline: ${Math.round(m.training_progress * 100)}%. Keep it running normally until this reaches 100%.</div>`}
  <div class="grid2">${stat('temp_c')}${stat('vib_g')}${stat('current_a')}
    <div class="stat ${sBad ? 'bad' : ''}"><div class="small">Anomaly score</div><div class="num" style="${sBad ? 'color:#8A3B06' : ''}">${L.score == null ? '–' : L.score.toFixed(2)}</div><div class="small">Alert above ${m.threshold.toFixed(2)}</div></div></div>
  <div class="card col" style="gap:8px"><div class="between"><div class="h2">Last 30 min</div><div class="chips">
    ${['temp_c', 'vib_g', 'current_a'].map((f) => `<button class="chip ${state.chart === f ? 'on' : ''}" style="min-height:32px;padding:0 10px" data-chart="${f}">${{ temp_c: 'Temp', vib_g: 'Vib', current_a: 'Amps' }[f]}</button>`).join('')}</div></div>
    ${chartSvg(m.series, state.chart, m.baseline)}</div>
  <div class="row" style="gap:8px"><a class="btn" style="flex:1" href="#/predict">See prediction</a><a class="btn ghost" style="flex:1" href="#/service/${encodeURIComponent(m.id)}">Service history</a></div>
  ${state.cfg?.simulate ? `<div class="card col" style="gap:8px"><div class="h2">Demo: inject a fault</div><div class="chips">
    ${['temp_c', 'vib_g', 'current_a'].map((f) => `<button class="chip" data-fault="${f}" data-machine="${esc(m.id)}">${LABEL[f]}</button>`).join('')}</div></div>` : ''}
  <button class="btn ghost" data-retrain="${esc(m.id)}">Re-learn normal baseline</button>`;
}

// ---------- Alerts ----------
async function viewAlerts() {
  const list = await api(`/api/alerts?status=${state.alertFilter}`);
  const chips = [['open', 'Open'], ['all', 'All'], ['resolved', 'Resolved']];
  const statusTxt = { open: 'Open · not acknowledged', acknowledged: 'Acknowledged', resolved: 'Resolved' };
  return `${header('Also sent by Telegram', 'Alerts')}
  <div class="chips">${chips.map(([k, l]) => `<button class="chip ${state.alertFilter === k ? 'on' : ''}" data-filter="${k}">${l}</button>`).join('')}</div>
  ${list.length ? list.map((a) => `<div class="card col" style="gap:6px;padding:12px 16px">
    <div class="between"><span class="pill v-${a.status === 'resolved' ? 'resolved' : a.severity}">${a.status === 'resolved' ? 'Resolved' : a.severity === 'critical' ? 'Critical' : 'Warning'}</span><span class="small">${timeOf(a.ts)}</span></div>
    <div class="h2">${esc(a.machine_id)} · ${esc(LABEL[a.cause] || a.cause)}</div>
    <div class="text">${esc(a.message)}</div>
    <div class="between"><span class="small">${statusTxt[a.status] || esc(a.status)}</span>
    ${a.status === 'open' ? `<button class="btn" style="min-height:40px" data-ack="${a.id}">Acknowledge</button>` : ''}</div></div>`).join('') : '<div class="card muted">No alerts here.</div>'}`;
}

// ---------- Service ----------
async function viewService(id) {
  const cfg = state.cfg;
  const ids = Object.keys(cfg.machines);
  id = id || state.lastService || ids[0];
  state.lastService = id;
  const s = await api(`/api/service/${encodeURIComponent(id)}`);
  const m = s.machine;
  const lastTs = s.records[0]?.ts;
  return `${header('Scan the QR sticker on a machine', 'Service history')}
  <button class="btn dark" data-scan="1"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><path d="M7 12h10"/></svg>${state.scanner ? 'Stop scanning' : 'Scan machine QR'}</button>
  <div id="reader"></div>
  <div class="chips">${ids.map((x) => `<a class="chip ${x === id ? 'on' : ''}" style="display:flex;align-items:center" href="#/service/${encodeURIComponent(x)}">${esc(x)}</a>`).join('')}</div>
  <div class="card col" style="gap:10px">
    <div class="between"><div class="col" style="gap:2px"><div class="small">Machine</div><div class="h2" style="font-size:16px">${esc(id)}</div></div>
    <span class="pill s-${m.status}">${STATUS_TXT[m.status]}</span></div>
    <div class="grid3 small"><div class="col" style="gap:2px">Health<span style="font-size:14px;color:#121619;font-weight:500">${m.health ?? '–'}</span></div>
      <div class="col" style="gap:2px">Records<span style="font-size:14px;color:#121619;font-weight:500">${s.records.length}</span></div>
      <div class="col" style="gap:2px">Last service<span style="font-size:14px;color:#121619;font-weight:500">${lastTs ? ago(lastTs) : 'none'}</span></div></div>
    ${state.formOpen ? `<form class="col" style="gap:10px" id="svcForm">
      <label>Work done<input name="work" required maxlength="200" placeholder="e.g. Lint duct cleaned"></label>
      <label>Technician<input name="technician" maxlength="80"></label>
      <label>Note<textarea name="note" rows="2" maxlength="500"></textarea></label>
      <div class="err" id="svcErr"></div>
      <div class="row" style="gap:8px"><button class="btn" style="flex:1" type="submit">Save record</button><button class="btn ghost" type="button" data-form="0">Cancel</button></div></form>`
      : '<button class="btn" data-form="1">Log new service</button>'}
  </div>
  <div class="h2">Records · ${esc(id)}</div>
  <div class="card" style="padding:4px 16px">${s.records.length ? s.records.map((r) => `<div class="rec"><div class="small" style="width:56px;flex:none">${new Date(r.ts * 1000).toLocaleDateString([], { day: '2-digit', month: 'short' })}</div>
    <div class="col" style="gap:3px"><div style="font-size:14px;font-weight:500">${esc(r.work)}</div><div class="small">${esc(r.technician || '—')}${r.note ? ' · ' + esc(r.note) : ''}</div></div></div>`).join('') : '<div class="rec muted">No records yet.</div>'}</div>
  <a class="small" style="text-align:center;text-decoration:underline" href="qr.html" target="_blank">Print QR labels for machines</a>`;
}

// ---------- router ----------
async function render() {
  if (state.busy) return;
  const [, page = 'health', arg] = (location.hash || '#/health').split('/');
  const tab = page === 'machine' ? 'health' : page;
  document.querySelectorAll('#tabs a').forEach((a) => a.classList.toggle('on', a.dataset.tab === tab));
  state.busy = true;
  try {
    if (!state.cfg) state.cfg = await api('/api/config');
    const views = { health: viewHealth, predict: viewPredict, machine: () => viewMachine(decodeURIComponent(arg || '')), alerts: viewAlerts, service: () => viewService(arg && decodeURIComponent(arg)) };
    $view.innerHTML = await (views[page] || viewHealth)();
  } catch (e) {
    $view.innerHTML = `<div class="banner">Can't reach the server (${esc(e.message)}). Retrying…</div>`;
  } finally {
    state.busy = false;
  }
}

$view.addEventListener('click', async (ev) => {
  const t = ev.target.closest('button');
  if (!t) return;
  const d = t.dataset;
  try {
    if (d.chart) { state.chart = d.chart; }
    else if (d.filter) { state.alertFilter = d.filter; }
    else if (d.ack) { await api(`/api/alerts/${d.ack}/ack`, { method: 'POST' }); }
    else if (d.fault) { await api('/api/simulate/fault', { method: 'POST', body: JSON.stringify({ machine_id: d.machine, feature: d.fault }) }); }
    else if (d.retrain) {
      if (!confirmRetrain()) return;
      await api(`/api/machines/${encodeURIComponent(d.retrain)}/retrain`, { method: 'POST' });
    }
    else if (d.form) { state.formOpen = d.form === '1'; }
    else if (d.scan) { await toggleScanner(); return; }
    else return;
    render();
  } catch (e) { console.error(e); }
});

function confirmRetrain() {
  return window.confirm('Forget the learned baseline and re-learn it from the next readings? Only do this while the machine runs normally.');
}

$view.addEventListener('submit', async (ev) => {
  if (ev.target.id !== 'svcForm') return;
  ev.preventDefault();
  const f = new FormData(ev.target);
  const work = (f.get('work') || '').trim();
  const err = document.getElementById('svcErr');
  if (!work) { err.textContent = 'Enter the work done first.'; return; }
  try {
    await api(`/api/service/${encodeURIComponent(state.lastService)}`, { method: 'POST', body: JSON.stringify({ work, technician: f.get('technician') || '', note: f.get('note') || '' }) });
    state.formOpen = false;
    render();
  } catch (e) { err.textContent = 'Could not save: ' + e.message; }
});
$view.addEventListener('input', (ev) => { if (ev.target.closest('#svcForm')) document.getElementById('svcErr').textContent = ''; });

async function toggleScanner() {
  if (state.scanner) {
    try { await state.scanner.stop(); } catch (e) { /* already stopped */ }
    state.scanner = null;
    render();
    return;
  }
  if (!window.Html5Qrcode) { alert('QR scanner library did not load. Check your internet connection.'); return; }
  state.scanner = new Html5Qrcode('reader');
  state.formOpen = false;
  try {
    await state.scanner.start({ facingMode: 'environment' }, { fps: 10, qrbox: 220 }, async (text) => {
      // Labels encode a URL ending in #/service/<machine_id>; a bare machine id also works.
      const id = decodeURIComponent(text.split('#/service/').pop().trim());
      await state.scanner.stop().catch(() => {});
      state.scanner = null;
      location.hash = `#/service/${encodeURIComponent(id)}`;
      render();
    });
    document.querySelector('[data-scan]').lastChild.textContent = 'Stop scanning';
  } catch (e) {
    state.scanner = null;
    alert('Camera not available: ' + e + '\nThe page must be opened over HTTPS and camera permission allowed.');
  }
}

window.addEventListener('hashchange', () => {
  state.formOpen = false;
  if (state.scanner) { state.scanner.stop().catch(() => {}); state.scanner = null; }
  render();
});

// Poll: 2 s on the live machine page, 5 s elsewhere. Pause while a form or the scanner is open.
let lastPoll = 0;
setInterval(() => {
  if (document.hidden || state.formOpen || state.scanner) return;
  const live = location.hash.startsWith('#/machine/');
  if (Date.now() - lastPoll >= (live ? 2000 : 5000)) { lastPoll = Date.now(); render(); }
}, 1000);

if ('serviceWorker' in navigator) navigator.serviceWorker.register('sw.js').catch(() => {});
render();
