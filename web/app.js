const $ = selector => document.querySelector(selector);
const main = $('main'), dialog = $('dialog');
const pages = {
  overview: ['layout-dashboard', 'Overview'],
  inspections: ['scan-line', 'Inspections'],
  orders: ['clipboard-list', 'Work orders'],
  calls: ['phone-call', 'Field calls'],
  reports: ['file-text', 'Reports']
};
const names = {broken_insulator:'Broken insulator', corrosion:'Corrosion', birds_nest:'Bird’s nest',
  missing_part:'Missing part', none:'No defect', unknown:'Unassessed'};
const statuses = {pending:'Pending approval', approved:'Approved', in_progress:'In progress',
  closed:'Closed', handoff:'Handoff', fixed:'Fix confirmed', false_alarm:'False alarm'};
let data, ranked, page, filter, zoom = 1, simulation;
let timer, requestId = 0;
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const icon = (name, size=18) => `<svg aria-hidden="true" class="icon" width="${size}" height="${size}"><use href="/assets/icons.svg#${name}"/></svg>`;
const towerIcon = `<svg class="icon" viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="m6 22 6-20 6 20M4 8h16M2 13h20M8 18l8-5M16 18l-8-5M4 8l8-5 8 5M2 13l8-4m4 0 8 4"/></svg>`;
const date = value => new Date(value).toLocaleDateString('en-US', {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
const time = value => new Date(value).toLocaleTimeString('en-GB');
const tower = id => data.towers.find(t => t.id === id);
const finding = id => data.findings.find(f => f.id === id);
const orderFor = f => data.orders.find(o => o.id === f.id.replace('F-', 'WO-'));
const fieldFinding = f => f?.source === 'field_agent';
const hasPhoto = f => !fieldFinding(f) && Boolean(f.image);
const photo = f => hasPhoto(f) ? `<img loading="lazy" src="/photo/${f.id}" alt="${names[f.defect]} at ${f.tower_id}">`
  : `<span class="field-mark" title="Field report">${icon('file-text',22)}<span>Field report</span></span>`;
const needsReview = f => f.defect === 'unknown' || f.needs_review;
const unassessed = f => f.defect === 'unknown' || (fieldFinding(f) && needsReview(f));
const hasRisk = f => !unassessed(f) && f.risk_score > 0;
const risk = f => !f || unassessed(f) ? 'Uninspected' : f.risk_score >= 75 ? 'Critical' : f.risk_score >= 55 ? 'High' : f.risk_score > 0 ? 'Medium' : 'Normal';
const reviewBadge = '<span class="badge review">Review</span>';
const badge = f => unassessed(f) ? reviewBadge : `<span class="badge ${risk(f)}">${risk(f)}</span>`;
const mappingNotice = `<p class="muted">Towers are mock locations. A filename prefix like <code>T-001_</code> selects the tower; otherwise photos are assigned by batch position. Uploads query Open-Meteo for tower forecasts even without paid inference. The demo preset is offline.</p>`;
const link = (to, text='View all') => `<a class="link" href="#${to}">${text} ${icon('arrow-right',16)}</a>`;
const empty = (title, detail) => `<div class="empty"><strong>${title}</strong><p>${detail}</p></div>`;
const iconBtn = (action, symbol, label) => `<button data-action="${action}" title="${label}" aria-label="${label}" class="icon-btn">${icon(symbol)}</button>`;

async function api(path, body, demo=false) {
  const headers = demo ? {'X-Demo-Call':'1'} : {};
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/' + path, {cache:'no-store', headers,
    method:body ? 'POST' : 'GET', body:JSON.stringify(body)});
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    throw Error(typeof error.detail === 'string' ? error.detail : `Request failed (${res.status}). Check your input.`);
  }
  return res.json();
}

function notify(text) {
  const toast = $('.toast');
  clearTimeout(timer);
  toast.hidden = false;
  toast.textContent = text;
  timer = setTimeout(() => toast.hidden = true, 4500);
}

async function refresh() {
  const id = ++requestId;
  try {
    const state = await api('dashboard');
    if (id !== requestId) return;
    connection(stream?.readyState === 1 ? 'Live' : 'Polling');
    if (JSON.stringify(state) === JSON.stringify(data)) return;
    data = state;
    const score = f => hasRisk(f) ? f.risk_score : 0;
    ranked = data.findings.slice().sort((a,b) => score(b) - score(a));
    render();
  } catch (error) {
    if (id !== requestId) return;
    connection('Offline');
    if (!data) main.innerHTML = empty('Could not load the dashboard', '<button class="link" data-action="refresh">Try again</button>');
    notify(error.message);
  }
}

function stats() {
  const rows = [
    ['images','Photos inspected',data.findings.filter(hasPhoto).length,'blue','inspections'],
    ['triangle-alert','Defects detected',ranked.filter(f => !['unknown','none'].includes(f.defect)).length,'red','inspections/defects'],
    ['eye','Needs review',ranked.filter(needsReview).length,'amber','inspections/review'],
    ['clipboard-list','Open work orders',data.orders.filter(o => o.status !== 'closed').length,'purple','orders/open']
  ];
  return `<section class="stats">${rows.map(([symbol,label,count,color,to]) =>
    `<a class="panel stat ${color}" href="#${to}"><span class="tile">${icon(symbol,23)}</span>
      <div><span>${label}</span><strong>${count}</strong></div>${icon('chevron-right',16)}</a>`).join('')}</section>`;
}

function impact() {
  const defects = ranked.filter(f => !['unknown','none'].includes(f.defect));
  const triaged = ranked.filter(f => hasPhoto(f) && ['demo','grok'].includes(f.source) && f.confidence >= .6);
  const work = ranked.map(orderFor).filter(o => o && !['closed','false_alarm'].includes(o.status));
  const sections = new Set(work.map(o => tower(o.tower_id).section));
  const combined = work.length - sections.size;
  const total = work.reduce((sum,o)=>sum + 180 + (o.part ? 75 : 0),0);
  return `<details class="panel impact"><summary>Operational impact · ${data.mode==='demo'?'demo scenario':'current batch'} estimates</summary>
    <p>${defects.filter(f=>risk(f)==='Critical').length} critical defects · ${ranked.filter(f=>hasPhoto(f) && needsReview(f)).length} photos and ${ranked.filter(f=>fieldFinding(f) && needsReview(f)).length} field reports awaiting manual review</p>
    <p><b>${triaged.length*2} min</b> potential inspection time saved at 2 minutes per first-pass result ≥60% confidence. Excludes manual review and failed inspections.</p>
    <p><b>€${total.toLocaleString('en-GB')}</b> estimated repairs · ${work.length} open orders at 2 people × 2 hours × €45, plus €75 for each order with a listed part.</p>
    <p><b>${combined} potential outage consolidations · ${combined} crew-hours saved</b> if all open jobs in each of ${sections.size} line sections can share a visit, avoiding 30 minutes per person for a two-person crew. Scheduling and electrical feasibility are not checked.</p></details>`;
}

async function scenario(section='L01') {
  modal('N−1 connectivity simulation','<p class="detail-body" role="status">Checking supply paths…</p>',true);
  const result = await api(`grid?section=${encodeURIComponent(section)}`);
  if (!dialog.open) return;
  const options = result.links.map(l=>`<option value="${l.id}" ${l.id===section?'selected':''}>${l.id} · ${l.ends.join(' – ')}</option>`).join('');
  const verdict = result.connected ? 'Pass · Every station retains a path to supply.' :
    `Rejected · No supply path to ${result.isolated.map(id=>`${id} ${tower(id).name}`).join(', ')}.`;
  modal('N−1 connectivity simulation',`<div class="scenario">
    <label>Remove line <select id="outage">${options}</select></label>
    <strong role="status">${verdict}</strong>
    <small>Supply: ${result.sources.join(', ')} · Red line removed. Towers represent simulated substations. Connectivity only, not load-flow certification or switching permission.</small>
    </div>${mapPanel(result)}`,true);
  centerMap(dialog);
}

function mapPanel(test) {
  const xy = t => [(t.lon - 16.925) / .34 * 100, (48.243 - t.lat) / .164 * 100];
  const lines = test ? test.links.map(l =>
    `<polyline class="${l.id===test.removed?'removed':''}" points="${l.ends.map(id=>xy(tower(id)).join(',')).join(' ')}"/>`).join('') :
    [[1,7,4,5,10,9,3,6,2,8,7],[8,3]].map(route =>
    `<polyline points="${route.map(id => xy(data.towers[id-1]).join(',')).join(' ')}"/>`).join('');
  const labels = [['Bratislava',49,56],['Devín',15,43],['Dúbravka',30,21],['Rača',62,11],['Svätý Jur',85,7],
    ['Petržalka',44,78],['Vrakuňa',91,63],['Ružinov',68,48],['Danube',26,64],['Vajnory',81,17]];
  const pins = data.towers.map(t => {
    const row = ranked.find(f => f.tower_id === t.id && orderFor(f)?.status !== 'closed')
      || ranked.find(f => f.tower_id === t.id);
    const [x,y] = xy(t);
    return `<button class="pin ${risk(row)} ${test?.isolated.includes(t.id)?'isolated':''}" style="left:${x}%;top:${y}%" data-action="tower" data-id="${t.id}"
      aria-label="${t.id} ${t.name}, ${risk(row)}" title="${t.id} · ${t.name} · ${risk(row)}">${towerIcon}</button>`;
  }).join('');
  return `<section class="panel network"><div class="section-head"><h2>Tower network</h2>
    <button class="link" data-action="scenario">N−1 test</button>${iconBtn('expand','maximize-2','Expand map')}</div>
    <div class="map"><div class="viewport" tabindex="0" aria-label="Tower map, drag or scroll to pan when zoomed"><div class="terrain" style="--zoom:${zoom}">
      <svg class="lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">${lines}</svg>
      ${labels.map(([name,x,y],i) => `<span class="place p${i}" style="left:${x}%;top:${y}%">${name}</span>`).join('')}
      ${pins}</div></div>
      <div class="zoom">${iconBtn('zoom-in','plus','Zoom in')}${iconBtn('zoom-out','minus','Zoom out')}</div>
      <div class="legend">${['Critical','High','Medium','Normal'].map(s => `<span class="${s}"><i></i>${s}</span>`).join('')}</div>
      <small class="attribution"><a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> · <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">© OpenMapTiles</a> · Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a></small>
    </div></section>`;
}

function risks() {
  const rows = ranked.filter(f => hasRisk(f) && orderFor(f)?.status !== 'closed');
  const awaiting = ranked.filter(unassessed).length;
  const top = rows.filter((f,i) => rows.findIndex(r => r.tower_id === f.tower_id) === i).slice(0,5);
  return `<section class="panel ranking"><div class="section-head"><h2>Risk ranking</h2>${link('inspections/risk')}</div>
    <div class="risk-list">${top.map(f => `<button class="risk-row" data-action="detail" data-id="${f.id}">
      ${photo(f)}<span class="row-info"><b>${names[f.defect]}</b><small>${f.tower_id} · ${tower(f.tower_id).name}</small></span>
      ${badge(f)}${icon('chevron-right',16)}</button>`).join('') || (awaiting ? empty('Awaiting classification','Review outstanding findings before ranking risk.') : empty('No open risks','Check inspections for new findings.'))}</div>
      ${awaiting ? `<div class="call-tip">${awaiting} unassessed ${link('inspections/review','Review findings')}</div>`:''}</section>`;
}

function gallery(rows) {
  return `<div class="gallery">${rows.map(f => `
    <button class="photo-card panel" data-action="detail" data-id="${f.id}">
      <div class="picture">${photo(f)}<span class="photo-id">${towerIcon}${f.tower_id}</span></div>
      <div class="caption"><b>${names[f.defect]}</b>
        ${needsReview(f) ? reviewBadge : badge(f)}</div>
    </button>`).join('') || empty('No matching findings','Try another filter.')}</div>`;
}

function evaluation() {
  const a = data.accuracy;
  const pct = n => Number.isFinite(n) ? `${Number((n*100).toFixed(1))}%` : '—';
  const classes = a.classes || [];
  const label = key => esc(names[key] || key);
  const metrics = [['Coverage',a.coverage],['Accuracy',a.accuracy],['Precision',a.precision],['Recall',a.recall],['F1',a.f1]];
  return `<section class="panel evaluation">${icon('chart-no-axes-column',22)}<div><h3>Detection accuracy</h3>
    ${a.labeled} of ${a.eligible ?? 0} labeled photos evaluated · ${a.failed ?? 0} failed ·
    ${data.mode === 'demo' ? 'Demo predictions are excluded.' : 'Only original Grok predictions with ground-truth labels count.'}
    ${a.labeled ? `<div class="metrics">${metrics.map(([key,value])=>`<span>${key} <b>${pct(value)}</b></span>`).join('')}</div>
    Matched ${a.correct} labels · Caught ${a.caught} of ${a.defects} defects · ${a.false_alarms} false alarms · ${a.false_negatives} missed
    <details><summary>Class scores and confusion matrix</summary>
    <div class="scores" tabindex="0"><table><caption>Per-class scores · — means undefined</caption>
    <thead><tr><th>Class</th><th>Precision</th><th>Recall</th><th>F1</th><th>Support</th></tr></thead><tbody>
    ${classes.map(key=>{
      const row = a.per_class[key];
      return `<tr><th scope="row">${label(key)}</th><td>${pct(row.precision)}</td><td>${pct(row.recall)}</td><td>${pct(row.f1)}</td><td>${row.support}</td></tr>`;
    }).join('')}</tbody></table>
    <table><caption>Confusion matrix · Actual rows, predicted columns</caption>
    <thead><tr><th>Actual</th>${classes.map(key=>`<th>${label(key)}</th>`).join('')}</tr></thead>
    <tbody>${classes.map((key,i)=>`<tr><th scope="row">${label(key)}</th>${a.matrix[i].map((n,j)=>`<td class="${i===j?'match':''}">${n}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    </details>`:''}</div></section>`;
}

function tabs(items) {
  return `<div class="tabs">${Object.entries(items).map(([key,label]) =>
    `<a class="${filter === key ? 'active' : ''}" href="#${page}/${key}">${label}</a>`).join('')}</div>`;
}

function inspections() {
  let rows = data.findings;
  if (filter === 'all') rows = rows.filter(hasPhoto);
  if (filter === 'field') rows = rows.filter(fieldFinding);
  if (filter === 'risk') rows = ranked.filter(hasRisk);
  if (filter === 'defects') rows = rows.filter(f => !['unknown','none'].includes(f.defect));
  if (filter === 'review') rows = rows.filter(needsReview).sort((a,b)=>fieldFinding(b)-fieldFinding(a));
  return tabs({all:'All photos', field:'Field reports', defects:'Defects', review:'Needs review', risk:'Risk ranking'})
    + (filter==='all' ? evaluation() : '') + gallery(rows);
}

function approval(o) {
  return o.status === 'pending' ? `<button class="primary compact" data-action="approve" data-id="${o.id}" ${data.running?'disabled':''}>${icon('check',16)} Approve</button>` : '';
}

function dispatchDetails(o) {
  const {dispatch:d, outage, reservation, purchase_request:request} = o;
  if (!d && !outage && !reservation && !request && o.status === 'pending') return '';
  const exhausted = d && (d.dispatch === 'exhausted' || (d.dispatch === 'declined' && !d.next_technician_id));
  const status = !d ? 'Not recorded' : exhausted ? 'Exhausted · Office handoff'
    : d.dispatch === 'accepted' ? `Accepted · ${esc(d.technician_id)}`
    : `${esc(d.technician_id)} declined · Next: ${esc(d.next_technician_id)}`;
  return `<div class="dispatch">
    <span><b>Dispatch</b> <span class="${exhausted?'exhausted':''}">${status}</span></span>
    ${outage ? `<span><b>Outage booked</b> ${esc(outage.outage_id)} · ${stamp(outage.start)} · ${esc(outage.hours)} h</span>` : ''}
    ${reservation ? `<span><b>${reservation.reserved?'Reserved':'Out of stock'}</b> ${esc(reservation.part)} · ${esc(reservation.stock_left)} left at request</span>` : ''}
    ${request ? `<span><b>Purchase request</b> ${esc(request.request_id)} · ${esc(request.status)} · Not purchased</span>` : ''}
  </div>`;
}

function orders() {
  const rows = data.orders.filter(o => filter === 'all' || (filter === 'open' ? o.status !== 'closed' : o.status === filter));
  const score = o => finding(o.id.replace('WO-', 'F-'))?.risk_score || 0;
  rows.sort((a,b) => score(b)-score(a) || a.id.localeCompare(b.id));
  return tabs({all:'All orders',open:'Open',pending:'Pending approval',closed:'Closed'}) +
    `<section class="panel orders">${rows.map(o => {
      const f = finding(o.id.replace('WO-', 'F-'));
      return `<div class="order-row">
        <button class="order-main" data-action="${f?'detail':'tower'}" data-id="${f?.id || o.tower_id}">
        ${f ? photo(f) : towerIcon}<span class="row-info"><b>${names[o.defect]}</b><small>${o.id} · ${o.tower_id} · ${tower(o.tower_id).name}</small></span></button>
        <span class="deadline">Fix by ${date(o.fix_by)}</span><span class="state ${o.status}">${statuses[o.status]}</span>
        <div>${approval(o) || link(`calls/${o.id}`,o.weather_stop?'Weather stop':'Call details')}</div>
        ${dispatchDetails(o)}</div>`;
    }).join('') || empty('No work orders here','Reviewed defects create pending orders.')}</section>`;
}

const stamp = value => value ? `${date(value)} · ${new Date(value).toLocaleTimeString('en-GB',{timeZone:'UTC'})} UTC` : 'Not recorded';
const recorded = items => esc(items.join(' · ') || 'None recorded');
function weather(w) {
  if (!w) return 'Not checked';
  const status = w.alert === false ? 'Below threshold' : w.alert ? 'Alert' : 'Unknown';
  return `<strong>${status}</strong>${w.gusts_kmh == null ? '' : ` · ${esc(w.gusts_kmh)} km/h gusts`}
    · ${esc(w.reason)}<br><small>${esc(w.source)} · ${stamp(w.timestamp)}</small>`;
}

function callPanel(o) {
  const tech = data.technicians.find(t => t.id === o.technician_id);
  const report = data.reports.find(r => r.work_order_id === o.id);
  const canSimulate = data.mode === 'demo' && o.channel !== 'field' && !o.weather_stop &&
    (['approved','in_progress','fixed','false_alarm'].includes(o.status) || (o.status === 'closed' && !report));
  const checks = Object.entries(data.checks).map(([id,text]) => {
    const check = o.safety_checks.findLast(c => c.check_id === id);
    return `<div class="check-row"><span>${esc(text)}</span>
      <span class="state ${!check?'pending':check.passed?'fixed':'handoff'}">${!check?'Waiting':check.passed?'Passed':'Failed'}</span></div>`;
  });
  return `<article class="panel call-panel"><div class="section-head">
    <h2>${icon('phone-call')} ${o.id} · ${names[o.defect]}</h2><span class="state ${o.status}">${statuses[o.status]}</span></div>
    ${dispatchDetails(o)}
    <div class="evidence report-body">
    <div><h3>${esc(tech?.name || o.technician_id)}${o.channel ? ` · ${o.channel==='field'?'Mazed':'Simulation'}`:''}</h3>${o.tower_id} · ${esc(tower(o.tower_id).name)}
      <p class="muted">Office approval · ${stamp(o.approved_at)}</p>
      <h3>Weather check</h3>${weather(o.weather)}
      ${o.handoff ? `<p class="error">Handoff to ${esc(o.handoff.who)} · ${esc(o.handoff.reason)}</p>`:''}
      ${o.weather_stop ? `<p class="error">Weather stop in effect</p><button class="secondary compact" data-action="weather" data-id="${o.id}">Refresh forecast &amp; review stop</button>`:''}
    </div>
    <div><h3>Safety checks</h3>${checks.join('')}</div>
    <div><h3>Procedure · ${o.steps_done.length} of ${o.total_steps} logged</h3>
      <progress max="${o.total_steps}" value="${o.steps_done.length}" aria-label="Steps logged"></progress>
      ${o.next_step ? `Next step ${o.next_step} · ${esc(data.procedures[o.procedure_id]?.[o.next_step-1] || '')}` : ''}
      <p><b>Findings</b> · ${recorded(o.findings)}</p><p><b>Parts</b> · ${recorded(o.parts)}</p>
    </div></div>
    <div class="call-tip">${report ? link(`reports/${o.id}`,'View repair report') : 'No report submitted'}
      ${simulation?.id === o.id ? `<button class="secondary compact running" data-action="pause">${icon('loader-circle')} Pause simulation</button>` :
        canSimulate && !simulation ? `<button class="primary compact" data-action="simulate" data-id="${o.id}" ${data.running?'disabled':''}>${icon('play',15)}
          ${o.status==='approved' && !o.safety_checks.length?'Simulate':'Resume'} ${o.id}</button>`:''}
    </div></article>`;
}

function calls() {
  const rows = data.orders.filter(o => o.status !== 'pending');
  const selected = rows.find(o => o.id === filter) || rows.find(o => o.weather_stop) ||
    rows.find(o => ['in_progress','approved'].includes(o.status)) || rows.at(-1);
  return `<div class="call-selector"><label>Work order
    <select id="call-order" ${rows.length?'':'disabled'}>${rows.map(o =>
      `<option value="${o.id}" ${selected===o?'selected':''}>${o.id} · ${o.tower_id} · ${o.weather_stop?'Weather stop':statuses[o.status]}</option>`).join('')}</select></label>
    ${link('orders','View work orders')}</div>
    ${selected ? callPanel(selected) : `<section class="panel call-panel">${empty('Waiting for approval','Approve a work order to follow its field call.')}</section>`}
    <section class="panel"><div class="section-head"><h2>${icon('activity')} Live activity · All orders</h2></div>
    ${data.events.slice().reverse().map(e => `<div class="event"><time>${time(e.timestamp)}</time>
    <code>${esc(e.type)}</code><span>${esc(e.message)}</span><b>${esc(e.work_order_id || '')}</b></div>`).join('')
      || empty('Waiting for activity','Mazed tool calls and office updates will appear here.')}</section>`;
}

document.addEventListener('change', e => {
  if (e.target.id === 'call-order') location.hash = `calls/${e.target.value}`;
});

function reports() {
  const rows = data.reports.slice().reverse().filter(r => filter==='all' || r.work_order_id===filter);
  return `${filter==='all'?'':link('reports','All reports')}<div class="reports">${rows.map(r =>
    `<article class="panel"><div class="section-head"><h2>${r.work_order_id} · Repair report</h2><span class="state ${r.result}">${statuses[r.result]}</span></div>
    <div class="report-body">
    <b>${esc(r.technician)} · ${esc(r.tower_id)} · ${esc(r.tower_name)}</b>
    <p>${esc(r.finding_id)} · ${names[r.defect]} · Severity ${esc(r.severity)}/5</p>
    <p class="muted">${stamp(r.generated_at)} · ${fieldFinding(finding(r.finding_id))?'Field-reported finding':r.source==='grok'?'Grok summary':'Local summary'} · Verify against the tool log</p>
    <p>${esc(r.summary)}</p>
    <div class="evidence"><div>
    <h3>Office approval</h3>${stamp(r.approved_at)}
    <p>${esc(r.sign_off)}</p>
    <h3>Weather evidence</h3>${weather(r.weather)}
    ${r.weather_stop ? '<p class="error">Weather stop recorded</p>' : ''}
    ${r.handoff ? `<p>Handoff to ${esc(r.handoff.who)} · ${esc(r.handoff.reason)}</p>` : ''}
    </div><div>
    <h3>Safety checks</h3>${r.safety_checks.map(c => `<p>${esc(data.checks[c.check_id])} · ${c.passed?'Passed':'Failed'}<br><time class="muted" datetime="${esc(c.timestamp)}">${stamp(c.timestamp)}</time></p>`).join('') || 'No checks logged'}
    </div><div><h3>Steps completed</h3>${r.step_log?.map(s=>`<p>Step ${esc(s.step)} · <small>${stamp(s.timestamp)}</small></p>`).join('') || recorded(r.steps_done)}
    <h3>Findings</h3>${r.finding_log?.map(f=>`<p>${esc(f.finding)} · <small>${stamp(f.timestamp)}</small></p>`).join('') || recorded(r.findings)}
    <h3>Parts used</h3>${recorded(r.parts)}</div></div>
    <h3>Unresolved</h3>${recorded(r.unresolved || [])}
    <div class="actions"><button class="secondary compact" data-action="print">Print report</button>
    <a class="primary compact" href="/reports/${encodeURIComponent(r.work_order_id)}.pdf" download>Download PDF</a></div></div></article>`).join('')
    || `<div class="panel">${empty('No repair reports yet','A technician’s call transcript generates a report here.')}</div>`}</div>${filter==='all' && !rows.some(r=>fieldFinding(finding(r.finding_id))) ? evaluation() : ''}`;
}

function render() {
  if (!data) return;
  const [key,selected] = location.hash.slice(1).split('/');
  page = Object.hasOwn(pages,key) ? key : 'overview';
  filter = selected || 'all';
  const home = page === 'overview';
  const title = home ? 'Operations overview' : pages[page][1];
  document.title = `${title} · Elostirion`;
  $('nav').innerHTML = Object.entries(pages).map(([id,[symbol,name]]) =>
    `<a href="#${id}" aria-label="${name}" ${id === page?'aria-current="page"':''}>${icon(symbol,17)}<span>${name}</span><small>${({orders:'Orders',calls:'Calls'})[id] || name}</small></a>`).join('');
  const lead = `<div class="lead"><div><h1>${title}</h1>
    <div class="meta">${icon('map-pin',15)} Bratislava, Slovakia <i></i> ${icon('calendar-days',15)} ${date(Date.now())}
    ${data.mode === 'demo' ? '<span class="demo">Demo data</span>' : ''}</div></div>
    ${home || page === 'inspections' ? `<button class="primary" data-action="upload" ${data.running?'disabled':''}>
    ${data.running?icon('refresh-cw')+' Inspecting…':icon('upload')+' Upload<span> photos</span>'}</button>` : ''}</div>`;
  const p = data.progress;
  const progress = data.running || ['failed','error'].includes(p?.stage) || (page==='inspections' && p) ? `<div class="progress" role="status">
    <b>${esc((p?.stage || 'Starting').replaceAll('_',' '))}</b> · ${p?.stage==='ranking' ? 'Checking forecasts' : esc(p?.message || 'Inspecting photos…')}
    ${data.running && p?.total ? ` · ${p.completed}/${p.total}<progress aria-label="Photos processed" max="${p.total}" value="${p.completed}"></progress>`:''}</div>` : '';
  const warning = `<aside class="notice">${icon('triangle-alert',16)} Simulation only. Not authorization for field work or electrical switching.</aside>`;
  const photos = data.findings.filter(hasPhoto);
  main.innerHTML = lead + progress + (home ? `${stats()}
    <div class="overview">${mapPanel()}${risks()}</div>
    <div class="photos-head"><h2>Inspection photos</h2>${link('inspections',`View all ${photos.length}`)}</div>
    ${gallery(photos.slice(0,5))}${evaluation()}${impact()}` : warning + {inspections,orders,calls,reports}[page]());
  centerMap(main);
}

let drag;
function centerMap(container) {
  const view = container.querySelector('.viewport');
  if (!view) return;
  view.scrollLeft = (view.scrollWidth-view.clientWidth)/2;
  view.scrollTop = (view.scrollHeight-view.clientHeight)/2;
  view.classList.toggle('zoomed',zoom > 1);
}

document.addEventListener('pointerdown', e => {
  const view = e.target.closest('.viewport.zoomed');
  if (!view || e.pointerType !== 'mouse' || e.target.closest('button')) return;
  view.setPointerCapture(e.pointerId);
  drag = {view, x:e.clientX+view.scrollLeft, y:e.clientY+view.scrollTop};
});
document.addEventListener('pointermove', e => {
  if (drag) drag.view.scrollTo(drag.x-e.clientX, drag.y-e.clientY);
});
document.addEventListener('lostpointercapture', () => drag = null);

function modal(title, content, wide=false) {
  dialog.classList.toggle('wide',wide);
  dialog.innerHTML = `<div class="section-head"><h2 id="dialog-title">${esc(title)}</h2>${iconBtn('close','x','Close')}</div>${content}`;
  if (!dialog.open) dialog.showModal();
}

function inspectionPhoto(f) {
  const box = f.bounding_box;
  if (f.source !== 'grok' || f.confidence < .6 || !Array.isArray(box) || box.length !== 4 ||
      !box.every(n => Number.isFinite(n) && n >= 0 && n <= 1)) return photo(f);
  const [left,top,right,bottom] = box;
  if (left >= right || top >= bottom) return photo(f);
  return `<div class="annotation"><div>${photo(f)}<span style="inset:${top*100}% ${(1-right)*100}% ${(1-bottom)*100}% ${left*100}%"></span></div>
    <small>Grok estimate · ${esc(names[f.prediction] || f.prediction)}</small></div>`;
}

function reference(url,label) {
  try {
    const target = new URL(url);
    if (target.protocol === 'https:' && !target.username && !target.password)
      return `<a class="link" href="${esc(target.href)}" rel="noopener noreferrer" target="_blank">${label} ${icon('arrow-right',14)}</a>`;
  } catch { /* Ignore malformed supplier links. */ }
  return '';
}

function detail(f) {
  const t = tower(f.tower_id), o = orderFor(f), w = f.weather;
  const unknown = f.defect === 'unknown';
  const tech = o && data.technicians.find(a => a.id === o.technician_id);
  const note = data.part_notes?.[o?.part];
  modal(`${f.tower_id} · ${t.name}`,`<div class="detail">
    ${fieldFinding(f) ? '' : unknown ? photo(f) : inspectionPhoto(f)}<div class="detail-body"><div class="detail-title"><h2>${names[f.defect]}</h2>${badge(f)}</div>
    ${fieldFinding(f) ? `<p class="field-source">${icon('file-text',16)} Field report · ${esc(f.id)} · Severity ${esc(f.severity)} of 5</p>`:''}
    <p>${esc(f.reason)}</p>
    ${unknown || fieldFinding(f) ? '' : `<p class="muted">${['demo','grok'].includes(f.source) ? `${f.source === 'demo' ? 'Sample' : 'Grok'} confidence · ${Math.round(f.confidence*100)}%` : 'No model result'} &nbsp; / &nbsp; Severity ${f.severity} of 5</p>`}
    ${hasRisk(f) ? `<h3>${f.needs_review ? 'Review' : 'Fix'} by ${date(f.fix_by)} · Risk ${f.risk_score}/100</h3><p>${esc(f.risk_reason)}. Heuristic only.</p>` : ''}
    <p>${icon('wind',16)} ${w?.gusts == null ? 'Forecast unavailable' : `${w.temperature} °C · ${w.humidity}% humidity · ${w.next_hour_gusts} km/h gusts (${w.source})`}</p>
    ${fieldFinding(f) ? '' : mappingNotice}
    ${needsReview(f) ? `<form id="review" data-id="${f.id}" autocomplete="off"><h3>Human review required</h3>
      <label>Finding<select name="defect" required><option value="">Choose a classification</option>
      ${Object.entries(names).filter(([key])=>key!=='unknown').map(([key,name])=>`<option value="${key}">${name}</option>`).join('')}</select></label>
      <div id="severity-input"></div>
      <button class="primary">Save review</button></form>` : ''}
    ${o ? `<h3>${o.id} · ${statuses[o.status]}</h3>
    <p>${tech.name} · ${o.part ? `${o.part} (${data.stock[o.part]} in stock)` : 'Specialist review'}</p>
    ${note ? `<details><summary>Supplier reference · ${esc(note.supplier)}</summary>
      <p>${esc(note.excerpt)}</p>
      ${(note.specifications || []).map(spec=>`<p>• ${esc(spec)}</p>`).join('')}
      <p class="muted">Olostep · ${date(note.fetched_at)} · Unverified catalog text, not stock or repair guidance</p>
      ${reference(note.url,'Source')}${reference(note.datasheet_url,'Datasheet')}</details>` : ''}
    <details><summary>Procedure and safety checks</summary>
    <ul>${Object.values(data.checks).map(text=>`<li>${esc(text)}</li>`).join('')}</ul>
    <ol>${data.procedures[o.procedure_id].map(step=>`<li>${esc(step)}</li>`).join('')}</ol></details>
    <p class="muted">Simulation only · Not authorization for field work or switching.</p>
    ${approval(o) || link(`calls/${o.id}`,'Field calls')}` : ''}</div></div>`);
  if (needsReview(f)) {
    const select = $('#review select');
    const updateSeverity = () => {
      const show = select.value !== 'none' && (!unknown || select.value);
      $('#severity-input').innerHTML = show ? `<label>Severity<select name="severity" required>
        <option value="">Choose severity</option>
        ${[1,2,3,4,5].map(n=>`<option ${!unknown && n===f.severity?'selected':''}>${n}</option>`).join('')}</select></label>` : '';
    };
    select.onchange = updateSeverity;
    updateSeverity();
  }
}

function showTower(id) {
  const t = tower(id);
  modal(`${t.id} · ${t.name}`,`<div class="detail-body"><p>${t.section} section · ${t.age} years old · ${t.lat}° N, ${t.lon}° E</p>
    <h3>Repair history</h3>${t.history.map(h=>`<p>${date(h.date)} · ${esc(h.repair)}</p>`).join('')}
    <h3>Inspection findings</h3>${gallery(ranked.filter(f => f.tower_id === id))}</div>`);
}

function upload() {
  modal('New inspection',`<form id="upload" class="detail-body">
    <label>Photo source<select name="source">
      <option value="files">Upload photos</option><option value="sample">InsPLAD · Labeled sample subset</option>
      <option value="folder">Scan server folder</option></select></label>
    <label class="drop">${icon('cloud-upload',32)}<b>Drop photos here or choose files</b>
      JPEG, PNG or WebP · 50 photos · 10 MB each · 50 MB total
      <input name="photos" type="file" accept="image/jpeg,image/png,image/webp" multiple></label>
    <label class="consent"><input type="checkbox" name="live" autocomplete="off" ${data.paid_enabled?'':'disabled'}>
      Allow paid Grok inspection for this batch</label>
    <p class="muted" id="cost"></p>
    ${mappingNotice}
    <p>A new batch replaces the current photo grid and pending orders. Active field work blocks a batch change.</p>
    <div class="actions"><button class="primary" disabled>Start inspection</button></div>
    <p role="status"></p></form>`);
  const form = $('#upload'), drop = form.querySelector('.drop');
  const {source,photos,live} = form.elements;
  const update = () => {
    drop.hidden = source.value !== 'files';
    form.querySelector('button').disabled = !drop.hidden && !photos.files.length;
    $('#cost').textContent = live.checked ? 'Photos may be sent to xAI and incur charges. Cached results may be reused.' :
      `${data.paid_enabled?'Paid inspection is off.':'Paid inspection is disabled on this server.'} ${
        source.value === 'folder'?'Uncached photos need manual review. An empty folder loads the demo.':'Cached results may be reused. Uncached photos need manual review.'}`;
  };
  form.onchange = e => {
    if (e.target !== live) live.checked = false;
    update();
  };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => {
    e.preventDefault();
    drop.classList.remove('over');
    if (photos.disabled) return;
    photos.files = e.dataTransfer.files;
    live.checked = false;
    update();
  };
  update();
}

async function startBatch(form) {
  const {source,photos,live} = form.elements;
  const files = source.value === 'files' ? [...photos.files] : [];
  if (source.value === 'files' && !files.length) throw Error('Choose photos first.');
  if (files.some(f=>!['image/jpeg','image/png','image/webp'].includes(f.type))) throw Error('Choose JPEG, PNG or WebP photos.');
  if (files.length > 50 || files.some(f => f.size > 10*1024*1024) || files.reduce((n,f) => n+f.size,0) > 50*1024*1024) {
    throw Error('Limit: 50 photos, 10 MB each, 50 MB total.');
  }
  const batch = {live:Boolean(data.paid_enabled && live.checked)};
  if (source.value === 'sample') batch.sample = true;
  const message = form.querySelector('[role=status]');
  source.disabled = photos.disabled = live.disabled = true;
  try {
    let count = 0;
    if (files.length) batch.images = await Promise.all(files.map(file => new Promise((resolve,reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        message.textContent = `Preparing photos · ${++count}/${files.length}`;
        resolve({name:file.name,data:reader.result.split(',')[1]});
      };
      reader.onerror = () => reject(Error('Cannot read photo'));
      reader.readAsDataURL(file);
    })));
    if (!dialog.open || !form.isConnected) return;
    message.textContent = files.length ? `Uploading ${files.length} photos…` : 'Starting inspection…';
    await api('pipeline',batch);
  } finally {
    source.disabled = photos.disabled = false;
    live.disabled = !data.paid_enabled;
    message.textContent = '';
  }
  dialog.close();
  location.hash = 'inspections';
  await refresh();
}

async function simulate(id) {
  if (simulation) return;
  simulation = {id};
  location.hash = `calls/${id}`;
  render();
  const get = path => api(path,undefined,true);
  const send = async (tool,fields={}) => {
    await new Promise(resolve => setTimeout(resolve,750));
    if (simulation.paused) throw Error('Simulation paused. Resume from the last logged action.');
    await api(tool,{work_order_id:id,...fields},true);
    await refresh();
  };
  try {
    let o = await get(`work_order/${id}`);
    if (o.weather_stop || !['approved','in_progress','fixed','false_alarm','closed'].includes(o.status)) {
      throw Error('Simulation blocked. Check approval and safety status.');
    }
    await get(`tower/${o.tower_id}`);
    if (['approved','in_progress'].includes(o.status)) {
      const checklist = await get(`safety_checklist/${id}`);
      for (const check of checklist.checks) {
        if (check.passed === false) throw Error('Safety check failed. Simulation stopped.');
        if (check.passed == null) await send('log_check',{check_id:check.id,passed:true});
      }
      if (!o.findings.length) await send('log_finding',{finding:`Simulated call: ${names[o.defect]} confirmed`,false_alarm:false});
      const resumeAt = o.next_step;
      const checkWeather = async () => {
        const w = await get(`weather_alert/${o.tower_id}`);
        if (w.alert !== false) throw Error('Simulation stopped. Weather not cleared.');
      };
      if (resumeAt == null) await checkWeather();
      while (o.next_step != null) {
        const step = o.next_step;
        if (step === resumeAt || step === o.total_steps) await checkWeather();
        await get(`procedure/${o.procedure_id}/step/${step}`);
        await send('log_step',{step});
        o = await get(`work_order/${id}`);
        if (!o.steps_done.includes(step) || o.next_step === step) throw Error('Step not recorded. Simulation stopped.');
      }
      await send('confirm_fix',{steps_done:o.steps_done,parts:o.part?[o.part]:[]});
    }
    if (o.status !== 'closed') await send('close_work_order');
    await send('call_transcript',{transcript:`Demo technician: ${names[o.defect]} at ${o.tower_id}. Logged steps: ${o.steps_done.join(', ') || 'none'}.`});
    notify('Simulation complete. View the repair report in Reports.');
  } finally { simulation = null; render(); await refresh(); }
}

document.addEventListener('click', async e => {
  const button = e.target.closest('[data-action]');
  if (!button) return;
  const {action,id} = button.dataset;
  try {
    if (action === 'close') dialog.close();
    if (action === 'refresh') await refresh();
    if (action === 'detail') detail(finding(id));
    if (action === 'tower') showTower(id);
    if (action === 'upload') upload();
    if (action === 'scenario') await scenario();
    if (action === 'expand') {
      modal('Tower network',mapPanel(),true);
      centerMap(dialog);
    }
    if (action.startsWith('zoom-')) {
      const previous = zoom;
      zoom = Math.max(1,Math.min(3,zoom + (action==='zoom-in' ? .5 : -.5)));
      document.querySelectorAll('.viewport').forEach(view => {
        const x = view.scrollLeft + view.clientWidth/2, y = view.scrollTop + view.clientHeight/2;
        view.firstElementChild.style.setProperty('--zoom',zoom);
        view.scrollTo(x*zoom/previous-view.clientWidth/2,y*zoom/previous-view.clientHeight/2);
        view.classList.toggle('zoomed',zoom>1);
      });
    }
    if (action === 'approve') {
      button.disabled = true;
      await api('approve',{work_order_id:id});
      dialog.close();
      notify(`${id} approved · Ready for a field call`);
      await refresh();
    }
    if (action === 'simulate') await simulate(id);
    if (action === 'pause' && simulation) simulation.paused = true;
    if (action === 'print') {
      const article = button.closest('article');
      article.classList.add('printing');
      window.print();
      article.classList.remove('printing');
    }
    if (action === 'weather') {
      const o = data.orders.find(o=>o.id===id);
      button.disabled = true;
      const w = await api(`weather_alert/${o.tower_id}`);
      button.disabled = false;
      modal(`${id} · Weather stop`, `<div class="detail-body">${weather(w)}
        ${w.alert !== false ? '<p>Stop remains in effect. The forecast is not clear.</p>' :
          `<form id="clear-stop" data-id="${id}"><p>Clearing the weather stop requires another C3 safety check. Other handoffs remain in effect.</p>
          <label>Office reason<input type="text" name="reason" required pattern=".*\\S.*"></label>
          <button class="primary">Clear weather stop</button></form>`}</div>`);
      await refresh();
    }
  } catch (err) { button.disabled = false; showError(err); }
});

function showError(err) {
  if (!dialog.open) return notify(err.message);
  dialog.querySelector('.error')?.remove();
  const message = document.createElement('p');
  message.className = 'error';
  message.textContent = err.message;
  dialog.append(message);
}

dialog.addEventListener('change',event=>{
  if (event.target.id==='outage') scenario(event.target.value).catch(showError);
});

dialog.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  event.submitter.disabled = true;
  try {
    if (form.id === 'upload') return await startBatch(form);
    const {defect,severity,reason} = Object.fromEntries(new FormData(form));
    if (form.id === 'clear-stop') {
      await api('clear_stop',{work_order_id:form.dataset.id,reason:reason.trim()});
      dialog.close();
      notify('Weather stop cleared. Recheck C3 before resuming.');
      return await refresh();
    }
    await api('review',{finding_id:form.dataset.id,defect,severity:defect==='none'?1:Number(severity)});
    dialog.close();
    notify(defect === 'none' ? 'Review saved · No defect' : 'Review saved · Work order awaits approval');
    await refresh();
  } catch (err) { event.submitter.disabled = false; showError(err); }
});

window.addEventListener('hashchange', () => { dialog.close(); window.scrollTo(0,0); render(); });
const stream = window.EventSource ? new EventSource('/events') : null;
const status = $('#connection');
function connection(label) {
  status.textContent = label;
  status.className = label === 'Live' ? 'online' : 'connecting';
}
let pending;
stream?.addEventListener('open',refresh);
stream?.addEventListener('error',() => connection('Polling'));
stream?.addEventListener('message',event => {
  const update = JSON.parse(event.data);
  if (update.id <= (data?.events.at(-1)?.id || 0)) return;
  if (update.type === 'pipeline' || update.type === 'fallback') notify(update.message);
  clearTimeout(pending);
  pending = setTimeout(refresh,80);
});
setInterval(() => {
  if (stream?.readyState !== 1 || data?.running || status.textContent === 'Offline') refresh();
}, 4000);
refresh();
