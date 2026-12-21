const $ = selector => document.querySelector(selector);
const main = $('main'), dialog = $('dialog');
const pages = {
  overview: ['layout-dashboard', 'Overview'],
  inspections: ['scan-line', 'Inspections'],
  orders: ['clipboard-list', 'Work orders'],
  calls: ['phone-call', 'Field calls'],
  reports: ['file-text', 'Reports'],
  resources: ['layers', 'Resources'],
  chief: ['headset', 'Chief']
};
const names = {broken_insulator:'Broken insulator', corrosion:'Corrosion', birds_nest:'Bird’s nest',
  missing_part:'Missing part', none:'No defect', unknown:'Unassessed', not_visible:'Not visible', unclear:'Unclear'};
const statuses = {pending:'Pending approval', approved:'Approved', in_progress:'In progress',
  closed:'Closed', handoff:'Handoff', fixed:'Fix confirmed', false_alarm:'False alarm'};
let data, ranked, page, filter;
let timer, requestId = 0, appliedId = 0;
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const icon = (name, size=18) => `<svg aria-hidden="true" class="icon" width="${size}" height="${size}"><use href="/assets/icons.svg#${name}"/></svg>`;
const towerIcon = `<svg class="icon" viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="m6 22 6-20 6 20M4 8h16M2 13h20M8 18l8-5M16 18l-8-5M4 8l8-5 8 5M2 13l8-4m4 0 8 4"/></svg>`;
const date = value => value ? new Date(value).toLocaleDateString('en-US', {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'}) : 'Not set';
const time = value => new Date(value).toLocaleTimeString('en-GB');
const tower = id => data.towers.find(t => t.id === id);
const finding = id => data.findings.find(f => f.id === id);
const orderFor = f => data.orders.find(o => o.id === f.id.replace('F-', 'WO-'));
const shortOrder = id => id.length > 14 ? `${id.slice(0,9)}…${id.slice(-4)}` : id;
const fieldFinding = f => f?.source === 'field_agent';
const hasPhoto = f => !fieldFinding(f) && Boolean(f.image);
const photo = f => hasPhoto(f) ? `<img loading="lazy" src="/photo/${encodeURIComponent(f.id)}" alt="${names[f.defect]} at ${esc(f.tower_id)}">`
  : `<span class="field-mark" title="Field report">${icon('file-text',22)}<span>Field report</span></span>`;
const needsReview = f => f.defect === 'unknown' || f.needs_review;
const unassessed = f => f.defect === 'unknown' || (fieldFinding(f) && needsReview(f));
const hasRisk = f => !unassessed(f) && f.risk_score > 0;
const risk = f => !f || unassessed(f) ? 'Uninspected' : f.risk_score >= 75 ? 'Critical' : f.risk_score >= 55 ? 'High' : f.risk_score > 0 ? 'Medium' : 'Normal';
const reviewBadge = '<span class="badge review">Review</span>';
const badge = f => unassessed(f) ? reviewBadge : `<span class="badge ${risk(f)}">${risk(f)}</span>`;
const link = (to, text='View all') => `<a class="link" href="#${to}">${text} ${icon('arrow-right',16)}</a>`;
const empty = (title, detail) => `<div class="empty"><strong>${title}</strong><p>${detail}</p></div>`;
const iconBtn = (action, symbol, label) => `<button data-action="${action}" title="${label}" aria-label="${label}" class="icon-btn">${icon(symbol)}</button>`;

async function api(path, body) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  const res = await fetch('/' + path, {cache:'no-store', headers,
    method:body ? 'POST' : 'GET', body:JSON.stringify(body)});
  if (!res.ok) {
    const error = await res.json().catch(() => ({}));
    if (Array.isArray(error.detail)) throw Error(error.detail.map(e=>`${e.loc?.at(-1) || 'Input'}: ${e.msg}`).join(' · '));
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
    if (id < appliedId) return;
    appliedId = id;
    connection(stream?.readyState === 1 ? 'Live' : 'Polling');
    if (JSON.stringify(state) === JSON.stringify(data)) return;
    data = state;
    window.sessionPerson = state.person_id || 'MANAGER';
    for (const event of state.events || []) window.phoneEvent(event);
    const score = f => hasRisk(f) ? f.risk_score : 0;
    ranked = (data.findings || []).slice().sort((a,b) => score(b) - score(a));
    render();
    if (state.role !== 'technician') watchWeather();
  } catch (error) {
    if (id !== requestId) return;
    connection('Offline');
    if (!data) main.innerHTML = empty('Could not load the dashboard', '<button class="link" data-action="refresh">Try again</button>');
    notify(error.message);
  }
}

function stats() {
  const rows = [
    ['images','Photos uploaded',data.findings.filter(hasPhoto).length,'inspections'],
    ['triangle-alert','Defects detected',ranked.filter(f => !['unknown','none'].includes(f.defect)).length,'inspections/defects'],
    ['eye','Needs review',ranked.filter(needsReview).length,'inspections/review'],
    ['clipboard-list','Open work orders',data.orders.filter(o => o.status !== 'closed').length,'orders/open']
  ];
  return `<section class="stats">${rows.map(([symbol,label,count,to]) =>
    `<a class="stat" href="#${to}"><span class="tile">${icon(symbol,20)}</span>
      <div><span>${label}</span><strong>${count}</strong></div>${icon('chevron-right',16)}</a>`).join('')}</section>`;
}

function risks() {
  const rows = ranked.filter(f => hasRisk(f) && orderFor(f)?.status !== 'closed');
  const awaiting = ranked.filter(unassessed).length;
  const top = rows.filter((f,i) => rows.findIndex(r => r.tower_id === f.tower_id) === i).slice(0,5);
  return `<section class="panel ranking"><div class="section-head"><h2>${icon('triangle-alert')}Risk ranking</h2>${rows.length ? link('inspections/risk') : ''}</div>
    <div class="risk-list">${top.map(f => `<button class="risk-row" data-action="detail" data-id="${esc(f.id)}">
      ${photo(f)}<span class="row-info"><b>${names[f.defect]}</b><small>${esc(f.tower_id)} · ${esc(tower(f.tower_id)?.name || 'Tower unavailable')}</small></span>
      <span class="risk-score ${risk(f)}" aria-label="Risk ${esc(f.risk_score)} out of 100">${esc(f.risk_score)}<small>/100</small>
        <span><i style="width:${Math.min(100, Number(f.risk_score))}%"></i></span></span>
      ${badge(f)}${icon('chevron-right',16)}</button>`).join('') || (awaiting ? empty('Awaiting classification','Review outstanding findings before ranking risk.') :
        data.findings.length ? empty('No open risks','Check inspections for new findings.') : empty('No inspections yet','Findings will appear here in order of risk.'))}</div>
      ${awaiting ? `<div class="call-tip">${awaiting} unassessed ${link('inspections/review','Review findings')}</div>`:''}</section>`;
}

function gallery(rows=data.findings.filter(hasPhoto)) {
  return `<div class="gallery">${rows.map(f => `
    <button class="photo-card panel" data-action="detail" data-id="${esc(f.id)}">
      <div class="picture">${photo(f)}<span class="photo-id">${towerIcon}${esc(f.tower_id)}${Number.isFinite(f.frame_time)?` · ${f.frame_time} s`:''}</span></div>
      <div class="caption"><b>${names[f.defect]}</b>
        ${needsReview(f) ? reviewBadge : badge(f)}</div>
    </button>`).join('') || empty('No matching findings',data.findings.length ? 'Try another filter.' : 'Upload photos or record a finding in the field.')}</div>`;
}

function evaluation() {
  const a = data.accuracy;
  if (!a?.eligible) return '';
  const pct = n => Number.isFinite(n) ? `${Number((n*100).toFixed(1))}%` : '—';
  const classes = a.classes || [];
  const label = key => esc(names[key] || key);
  const metrics = [['Coverage',a.coverage],['Accuracy',a.accuracy],['Precision',a.precision],['Recall',a.recall],['F1',a.f1]];
  return `<section class="panel evaluation">${icon('chart-no-axes-column',22)}<div><h3>Detection accuracy</h3>
    ${a.labeled} of ${a.eligible ?? 0} labeled photos evaluated · ${a.failed ?? 0} failed ·
    Only original Grok predictions with ground-truth labels count.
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
  if (o.status==='pending' && data.proposals.some(p=>p.work_order_id===o.id && p.status==='pending')) {
    return link('orders/pending','Agent proposal');
  }
  const call = o.technician_id || data.technicians.length;
  const label = call ? 'Approve and call' : 'Approve';
  return o.status === 'pending' ? `<button class="primary compact" data-action="approve" data-id="${esc(o.id)}" ${data.running?'disabled':''}>${icon('check',16)} ${label}</button>` : '';
}

function dispatchDetails(o) {
  const {dispatch:d, outage, reservation, purchase_request:request} = o;
  if (!d && !outage && !reservation && !request && o.status === 'pending') return '';
  const exhausted = d && (d.dispatch === 'exhausted' || (d.dispatch === 'declined' && !d.next_technician_id));
  const status = !d ? 'Awaiting technician acceptance' : exhausted ? 'Exhausted · Office handoff'
    : d.dispatch === 'accepted' ? `Accepted · ${esc(d.technician_id)}`
    : `${esc(d.technician_id)} declined · Next: ${esc(d.next_technician_id)}`;
  return `<div class="dispatch">
    <span><b>Dispatch</b> <span class="${exhausted?'exhausted':''}">${status}</span></span>
    ${outage ? `<span><b>Outage booked</b> ${esc(outage.outage_id)} · ${stamp(outage.start)} · ${esc(outage.hours)} h</span>` : ''}
    ${reservation ? `<span><b>${reservation.reserved?'Reserved':reservation.stock_left==null?'Stock unknown':'Out of stock'}</b> ${esc(reservation.part)}${reservation.stock_left==null?'':` · ${esc(reservation.stock_left)} left at request`}</span>` : ''}
    ${request ? `<span><b>Part order</b> ${esc(request.request_id)}${request.quantity ? ` · ${esc(request.quantity)} × ${esc(request.part)}` : ''} · ${esc(request.status)}</span>` : ''}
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
        <button class="order-main" data-action="${f?'detail':'tower'}" data-id="${esc(f?.id || o.tower_id)}">
        ${f ? photo(f) : towerIcon}<span class="row-info"><b>${names[o.defect]}</b><small>${esc(o.tower_id)} · ${esc(tower(o.tower_id)?.name || 'Tower unavailable')}</small>
          ${(data.watches || []).filter(w => w.work_order_id === o.id).slice(-1).map(w => `<small>Live look · ${esc(names[w.defect] || w.observation)}</small>`).join('')}
          <small class="reference-id">${esc(o.id)}</small></span></button>
        <span class="deadline">${o.fix_by ? `Fix by ${date(o.fix_by)}`:'No deadline'}</span><span class="state ${esc(o.status)}">${statuses[o.status]}</span>
        <div>${approval(o) || link(`calls/${esc(o.id)}`,o.weather_stop?'Weather stop':'Call details')}</div>
        ${dispatchDetails(o)}</div>`;
    }).join('') || empty('No work orders here','Reviewed defects create pending orders.')}</section>`;
}

const stamp = value => value ? `${date(value)} · ${new Date(value).toLocaleTimeString('en-GB',{timeZone:'UTC'})} UTC` : 'Not recorded';
const recorded = items => esc(items?.join(' · ') || 'None recorded');
function weather(w) {
  if (!w) return 'Not checked';
  const status = w.alert === false ? 'Below threshold' : w.alert ? 'Alert' : 'Unknown';
  return `<strong>${status}</strong>${w.gusts_kmh == null ? '' : ` · ${esc(w.gusts_kmh)} km/h gusts`}
    · ${esc(w.reason)}<br><small>${esc(w.source)} · ${stamp(w.timestamp)}</small>`;
}

const forecasts = new Map();
function monitored(o) {
  if (o.dispatch?.dispatch!=='accepted') return false;
  if (['approved','in_progress'].includes(o.status)) return true;
  const report = data.reports.find(r=>r.work_order_id===o.id);
  return ['fixed','closed'].includes(o.status) && ['fixed','closed'].includes(report?.result)
    && Date.now()-Date.parse(report.generated_at)<1800000;
}
function forecastText(id) {
  const result = forecasts.get(id)?.result;
  if (!result) return 'Checking forecast…';
  if (result.alert == null) return 'Forecast unavailable · verify conditions directly';
  const rows = result.forecast.map(r =>
    `${time(r.time)} · ${esc(r.wind_gusts_10m)} km/h · ${esc(r.precipitation)} mm`);
  return `${result.alert ? '<b class="error">Weather advisory</b><br>' : ''}${rows.join('<br>')}`;
}
function watchWeather() {
  if (data?.role === 'technician') return;
  for (const o of data?.orders.filter(monitored) || []) {
    const prior = forecasts.get(o.id);
    if (prior && Date.now() - prior.started < 60000) continue;
    const entry = {started:Date.now(), result:prior?.result};
    forecasts.set(o.id,entry);
    api('weather_watch',{work_order_id:o.id}).catch(()=>({alert:null})).then(result=>{
      entry.result = result;
      const node = $('#short-forecast');
      if (node?.dataset.id===o.id) node.innerHTML = forecastText(o.id);
    });
  }
}
setInterval(watchWeather, 10000);

function closeupEvidence(items) {
  if (!items?.length) return '';
  return `<section class="closeup-list"><h3>Call close-ups</h3>${items.map(item=>
    `<figure><a href="/closeups/${encodeURIComponent(item.closeup_id)}" target="_blank" rel="noopener">
      <img alt="Tower close-up" loading="lazy" src="/closeups/${encodeURIComponent(item.closeup_id)}"></a>
      <figcaption><b>${esc(item.observation)}</b>
        <p>${item.needs_review ? 'Needs review' : 'Grok'} · ${Math.round(item.confidence*100)}%${item.recommended_step ? ` · Related step ${esc(item.recommended_step)}` : ''}</p>
        <small>${stamp(item.timestamp)} · Does not replace a safety check</small></figcaption>
    </figure>`).join('')}</section>`;
}

function callPanel(o) {
  const tech = data.technicians.find(t => t.id === o.technician_id);
  const report = data.reports.find(r => r.work_order_id === o.id);
  const checks = Object.entries(data.checks).map(([id,text]) => {
    const check = o.safety_checks.findLast(c => c.check_id === id);
    return `<div class="check-row"><span>${esc(text)}</span>
      <span class="state ${!check?'pending':check.passed?'fixed':'handoff'}">${!check?'Waiting':check.passed?'Passed':'Failed'}</span></div>`;
  });
  return `<article class="panel call-panel"><div class="section-head">
    <h2>${icon('phone-call')} ${esc(o.id)} · ${names[o.defect]}</h2><span class="state ${esc(o.status)}">${statuses[o.status]}</span></div>
    ${dispatchDetails(o)}${phoneOrder(o)}
    <div class="evidence report-body">
    <div><h3>${esc(tech?.name || o.technician_id || 'Unassigned')}</h3>${esc(o.tower_id)} · ${esc(tower(o.tower_id)?.name || 'Tower unavailable')}
      ${!o.technician_id && o.status==='approved' ? '<p>Assignment starts when a technician accepts the dispatch.</p>' : ''}
      <p class="muted">Office approval · ${stamp(o.approved_at)}</p>
      <h3>Weather check</h3>${weather(o.weather)}
      ${monitored(o)?`<h3>Next 30 min · Open-Meteo</h3><div id="short-forecast" data-id="${esc(o.id)}">${forecastText(o.id)}</div>`:''}
      ${o.handoff ? `<p class="error">Handoff to ${esc(o.handoff.who)} · ${esc(o.handoff.reason)}</p>`:''}
      ${o.weather_stop ? `<p class="error">Weather stop in effect</p><button class="secondary compact" data-action="weather" data-id="${esc(o.id)}">Refresh forecast &amp; review stop</button>`:''}
    </div>
    <div><h3>Safety checks</h3>${checks.join('')}</div>
    <div><h3>Procedure · ${o.steps_done.length} of ${esc(o.total_steps)} logged</h3>
      <progress max="${esc(o.total_steps)}" value="${o.steps_done.length}" aria-label="Steps logged"></progress>
      ${o.next_step ? `Next step ${esc(o.next_step)} · ${esc(data.procedures[o.procedure_id]?.[o.next_step-1] || '')}` : ''}
      <p><b>Findings</b> · ${recorded(o.findings)}</p><p><b>Parts</b> · ${recorded(o.parts)}</p>
    </div></div>
    ${closeupEvidence(data.closeups.filter(item=>item.work_order_id===o.id))}
    <div class="call-tip">${report ? link(`reports/${esc(o.id)}`,'View repair report') : 'No report submitted'}
      ${!o.technician_id && o.status==='approved' && !data.technicians.length ?
        '<button class="link" data-action="resource" data-id="technicians">Add technician for dispatch</button>' : ''}</div></article>`;
}

function calls() {
  const rows = data.orders.filter(o => o.status !== 'pending');
  const selected = rows.find(o => o.id === filter) || rows.find(o => o.weather_stop) ||
    rows.find(o => ['in_progress','approved'].includes(o.status)) || rows.at(-1);
  return `${phoneControls()}<div class="call-selector">${rows.length ? `<label>Work order
    <select id="call-order">${rows.map(o =>
      `<option value="${esc(o.id)}" ${selected===o?'selected':''}>${esc(o.tower_id)} · ${esc(shortOrder(o.id))} · ${o.weather_stop?'Weather stop':statuses[o.status]}</option>`).join('')}</select></label>` : ''}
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
    `<article class="panel"><div class="section-head"><h2>${esc(r.work_order_id)} · Repair report</h2><span class="state ${esc(r.result)}">${statuses[r.result]}</span></div>
    <div class="report-body">
    <b>${esc(r.technician || 'Unassigned')} · ${esc(r.tower_id)} · ${esc(r.tower_name || 'Tower unavailable')}</b>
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
    ${closeupEvidence(r.closeups)}
    <div class="actions"><button class="secondary compact" data-action="print">Print report</button>
    <a class="primary compact" href="/reports/${encodeURIComponent(r.work_order_id)}.pdf" download>Download PDF</a></div></div></article>`).join('')
    || `<div class="panel">${empty('No repair reports yet','A technician’s call transcript generates a report here.')}</div>`}</div>${filter==='all' && !rows.some(r=>fieldFinding(finding(r.finding_id))) ? evaluation() : ''}`;
}

// Only stage a new view on navigation, not on every live dashboard update.
function enterView(view) {
  if (main.dataset.view === view) return;
  main.dataset.view = view;
  if (document.body.classList.contains('paused')) return;
  const entrance = (selector, distance, stagger) => {
    main.querySelectorAll(selector).forEach((element, i) => {
      element.animate([
        {opacity: 0, transform: `translateY(${distance}px)`},
        {opacity: 1, transform: 'none'}
      ], {duration: 500, delay: i * stagger, easing: 'cubic-bezier(.2,.75,.22,1)', fill: 'backwards'});
    });
  };
  entrance('.meta, h1, .stat>div, .chief-strip, .ranking, .activity, .crew-board>.panel', 16, 42);
  entrance('.order-row:nth-child(-n+8), .photo-card:nth-child(-n+10), .risk-row, .resource-row:nth-child(-n+8)', 9, 48);
  // Roll the actual totals into place without showing made-up intermediate counts.
  main.querySelectorAll('.stat strong').forEach((value, i) => value.animate(
    [{transform: 'translateY(-100%)', filter: 'blur(5px)'}, {transform: 'none', filter: 'none'}],
    {duration: 680, delay: 180 + i * 85, easing: 'cubic-bezier(.18,.78,.18,1)', fill: 'backwards'}
  ));
  main.querySelectorAll('.risk-score i').forEach(bar => bar.animate(
    [{transform: 'scaleX(0)'}, {transform: 'scaleX(1)'}],
    {duration: 780, delay: 320, easing: 'ease-out', fill: 'backwards'}
  ));
}

function render() {
  if (!data) return;
  window.sessionPerson = data.person_id || 'MANAGER';
  const ring = $('[data-action="ring"]');
  if (data.role === 'technician') {
    ring.hidden = true;
    document.body.classList.add('crew');
    document.title = `${data.name} · Elostirion`;
    $('nav').replaceChildren();
    main.innerHTML = crewPage();
    enterView('crew');
    return;
  }
  ring.hidden = false;
  document.body.classList.remove('crew');
  ring.disabled = !data.calls_enabled;
  ring.title = data.calls_enabled ? 'New call' : 'Calling is not configured on this server';
  const [key,selected] = location.hash.slice(1).split('/');
  page = Object.hasOwn(pages,key) ? key : 'overview';
  filter = page==='resources' ? (Object.hasOwn(resourceTabs,selected) ? selected : 'towers') : selected || 'all';
  const home = page === 'overview';
  const title = home ? 'Operations overview' : page === 'chief' ? 'Chief technician' : pages[page][1];
  document.title = `${title} · Elostirion`;
  $('nav').innerHTML = Object.entries(pages).map(([id,[symbol,name]]) =>
    `<a href="#${id}" aria-label="${name}" ${id === page?'aria-current="page"':''}>${icon(symbol,17)}<span>${name}</span><small>${({orders:'Orders',calls:'Calls'})[id] || name}</small></a>`).join('');
  const lead = `<div class="lead">${home ? '<div class="weather-layer" aria-hidden="true"></div>' : ''}<div><div class="meta">
    <span>${data.workspace === 'demo' ? 'Demo · InsPLAD' : 'Office'}</span><i></i>
    ${new Date().toLocaleDateString('en-GB',{month:'short',day:'numeric',year:'numeric'})}</div>
    <h1>${title}</h1></div>
    ${(home && (data.findings.length || data.running)) || page === 'inspections' ? `<button class="primary" data-action="upload" ${data.running?'disabled':''}>
    ${data.running?icon('refresh-cw')+' Inspecting…':icon('upload')+' Upload<span> photos or video</span>'}</button>` : ''}</div>`;
  const p = data.progress;
  const progress = data.running || ['failed','error'].includes(p?.stage) || (page==='inspections' && p) ? `<div class="progress" role="status">
    <b>${esc((p?.stage || 'Starting').replaceAll('_',' ').replace(/^./,c=>c.toUpperCase()))}</b> · ${p?.stage==='ranking' ? 'Checking forecasts' : esc(p?.message || 'Inspecting photos…')}
    ${data.running && p?.total ? ` · ${esc(p.completed)}/${esc(p.total)}<progress aria-label="Photos processed" max="${esc(p.total)}" value="${esc(p.completed)}"></progress>`:''}</div>` : '';
  const proposals = (page==='orders' || home) && data.proposals?.length ? assignmentPanel() : '';
  main.innerHTML = lead + progress + proposals + (home ? overview() : {inspections,orders,calls,reports,resources,chief:chiefPage}[page]());
  chiefMounted();
  enterView(`${page}/${filter}`);
}

function modal(title, content, wide=false) {
  dialog.classList.toggle('wide',wide);
  dialog.innerHTML = `<div class="section-head"><h2 id="dialog-title">${esc(title)}</h2>${iconBtn('close','x','Close')}</div>${content}`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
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
  modal(`${f.tower_id} · ${t?.name || 'Tower unavailable'}`,`<div class="detail">
    ${fieldFinding(f) ? '' : unknown ? photo(f) : inspectionPhoto(f)}<div class="detail-body"><div class="detail-title"><h2>${names[f.defect]}</h2>${badge(f)}</div>
    ${Number.isFinite(f.frame_time)?`<p>Drone video · Frame at ${f.frame_time} s</p>`:''}
    ${fieldFinding(f) ? `<p class="field-source">${icon('file-text',16)} Field report · ${esc(f.id)} · Severity ${esc(f.severity)} of 5</p>`:''}
    ${f.reason && (f.source!=='error' || unknown) ? `<p>${esc(f.reason)}</p>`:''}
    ${unknown || fieldFinding(f) ? '' : `<p class="muted">${f.source==='grok' && Number.isFinite(f.confidence) ? `Grok confidence · ${Math.round(f.confidence*100)}%` : f.source==='demo'?'Demo finding':'Manual review'} &nbsp; / &nbsp; Severity ${esc(f.severity)} of 5</p>`}
    ${hasRisk(f) ? `<h3>${f.needs_review ? 'Review' : 'Fix'} by ${date(f.fix_by)} · Risk ${esc(f.risk_score)}/100</h3><p>${esc(f.risk_reason)}. Heuristic only.</p>` : ''}
    <p>${icon('wind',16)} ${w?.next_hour_gusts == null ? 'Forecast unavailable' :
      [w.temperature==null?'':`${esc(w.temperature)} °C`, w.humidity==null?'':`${esc(w.humidity)}% humidity`,
       `${esc(w.next_hour_gusts)} km/h gusts`,esc(w.source || '')].filter(Boolean).join(' · ')}</p>
    ${needsReview(f) ? `<form id="review" data-id="${esc(f.id)}" autocomplete="off"><h3>Human review required</h3>
      <label>Finding<select name="defect" required><option value="">Choose a classification</option>
      ${Object.entries(names).filter(([key])=>key!=='unknown').map(([key,name])=>`<option value="${key}">${name}</option>`).join('')}</select></label>
      <div id="severity-input"></div>
      <button class="primary">Save review</button></form>` : ''}
    ${o ? `<h3>${esc(o.id)} · ${statuses[o.status]}</h3>
    <p>${esc(tech?.name || o.technician_id || (o.status==='pending' ? 'Awaiting approval' : 'Awaiting technician acceptance'))} · ${o.part ? `${esc(o.part)} (${stockLabel(o.part)})` : 'Specialist review'}</p>
    ${note ? `<details><summary>Supplier reference · ${esc(note.supplier)}</summary>
      <p>${esc(note.excerpt)}</p>
      ${(note.specifications || []).map(spec=>`<p>• ${esc(spec)}</p>`).join('')}
      <p class="muted">Olostep · ${date(note.fetched_at)} · Unverified catalog text, not stock or repair guidance</p>
      ${reference(note.url,'Source')}${reference(note.datasheet_url,'Datasheet')}</details>` : ''}
    <details><summary>Procedure and safety checks</summary>
    <ul>${Object.values(data.checks).map(text=>`<li>${esc(text)}</li>`).join('')}</ul>
    <ol>${(data.procedures[o.procedure_id] || []).map(step=>`<li>${esc(step)}</li>`).join('')}</ol></details>
    <p class="muted">Office approval does not authorize field work or switching.</p>
    ${o.status === 'pending' && data.calls_enabled && data.role !== 'technician' ? `<button class="primary" data-action="call-manager" data-id="${esc(o.id)}">${icon('phone-call',17)} Call me about this</button>` : ''}
    ${approval(o) || link(`calls/${esc(o.id)}`,'Field calls')}` : ''}
    ${data.role !== 'technician' ? `<button class="secondary danger" data-action="delete-finding" data-id="${esc(f.id)}">Delete detection</button>` : ''}</div></div>`);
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
  if (!t) return notify('Tower unavailable');
  modal(`${t.id} · ${t.name}`,`<div class="detail-body"><p>Section ${esc(t.section)} · ${ageLabel(t.age)} · ${esc(t.lat)}, ${esc(t.lon)}</p>
    <a class="link" href="https://www.openstreetmap.org/?mlat=${encodeURIComponent(t.lat)}&amp;mlon=${encodeURIComponent(t.lon)}#map=16/${encodeURIComponent(t.lat)}/${encodeURIComponent(t.lon)}" target="_blank" rel="noopener noreferrer">View location on OpenStreetMap ${icon('arrow-right',15)}</a>
    <button class="primary" data-action="upload" data-id="${esc(t.id)}" ${data.running?'disabled':''}>Upload photos or video</button>
    <h3>Repair history</h3>${t.history?.map(h=>`<p>${date(h.date)} · ${esc(h.repair)}</p>`).join('') || 'None recorded'}
    <h3>Inspection findings</h3>${gallery(ranked.filter(f => f.tower_id === id))}</div>`);
}

const batchLimit = 3 * 1024 * 1024;
const batchBytes = files => files.reduce((size,file)=>size+file.size,0);
const isVideo = file => file.type.startsWith('video/') || /\.(mp4|mov|webm)$/i.test(file.name);

function upload(files=[], towerId='') {
  if (data.running) return notify('An inspection is already running.');
  modal('Upload photos or video',`<form id="upload" class="detail-body">
    <label>Tower<select name="tower_id" required>
      <option value="">Choose a tower for this batch</option>
      ${data.towers.map(t=>`<option value="${esc(t.id)}" ${t.id===towerId?'selected':''}>${esc(t.id)} · ${esc(t.name)}</option>`).join('')}
    </select></label>
    <button type="button" class="link" data-action="add-tower" ${data.demo?'hidden':''}>${icon('plus',15)} Add tower</button>
    <label class="drop">${icon('cloud-upload',32)}<b>Drop media here or choose files</b>
      Up to 50 photos (JPEG, PNG, WebP) or one video (MP4, MOV, WebM) · 3 MiB total
      <input name="photos" type="file" accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm,.mov" multiple required>
      <span id="size" class="muted"></span></label>
    <button type="button" class="secondary sample-photo" id="use-sample">${icon('images',16)} Use our sample photo · rusted shackle</button>
    <div id="resize" hidden><label class="consent"><input type="checkbox" name="resize">
      Resize large photos to fit this batch</label><p class="muted">JPEG compression may hide small defects. For full detail, upload smaller batches.</p></div>
    <label class="consent"><input type="checkbox" name="live" autocomplete="off" ${data.paid_enabled?'checked':'disabled'}>
      Allow paid Grok inspection for this batch</label>
    <p class="muted" id="cost"></p>
    <p class="muted">Open-Meteo receives the tower coordinates for the forecast.</p>
    <div class="actions"><button class="primary" disabled>Start inspection</button></div>
    <p role="status"></p></form>`);
  const form = $('#upload'), drop = form.querySelector('.drop');
  const {photos,live,tower_id,resize} = form.elements;
  const update = () => {
    const bytes = batchBytes([...photos.files]);
    $('#size').textContent = photos.files.length ? `${photos.files.length} selected · ${(bytes/1024/1024).toFixed(2)} MiB` : '';
    const video = [...photos.files].some(isVideo);
    const issue = !video ? '' : photos.files.length!==1 ? 'Select one video without photos.' :
      bytes>batchLimit ? 'Choose a shorter clip, up to 3 MiB.' : '';
    $('#resize').hidden = video || bytes <= batchLimit;
    form.querySelector('[role=status]').textContent = issue;
    form.querySelector('.primary').disabled = !!issue || !photos.files.length || !tower_id.value || (bytes>batchLimit && !resize.checked);
    $('#cost').textContent = (video?'One frame per second, up to 30 frames. ':'') +
      (live.checked ? 'Each uncached image may incur an xAI charge. New defects trigger a manager call.' :
      `${data.paid_enabled?'Paid inspection is off.':'Paid inspection is disabled on this server.'} Uncached images require manual review.`);
  };
  const setFiles = selected => {
    const transfer = new DataTransfer();
    for (const file of selected) transfer.items.add(file);
    photos.files = transfer.files;
    // Grok inspection stays on by default when the server allows it.
    live.checked = !!data.paid_enabled;
    resize.checked = false;
    update();
  };
  // No drone photo at hand? Load the bundled InsPLAD sample as if it had been chosen.
  $('#use-sample').onclick = async () => {
    const res = await fetch('/samples/sample-rust-shackle.jpg', {cache: 'force-cache'});
    if (!res.ok) return notify('Sample photo unavailable');
    setFiles([new File([await res.blob()], 'sample-rust-shackle.jpg', {type: 'image/jpeg'})]);
    live.checked = !!data.paid_enabled;
    update();
  };
  form.onchange = e => {
    if (e.target === photos) resize.checked = false;
    // Grok stays on: only the person unticking the box turns it off.
    update();
  };
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = e => {
    e.preventDefault();
    drop.classList.remove('over');
    if (!photos.disabled) setFiles(e.dataTransfer.files);
  };
  if (files.length) setFiles(files);
  else update();
}

async function resizePhoto(file, limit) {
  if (file.size <= limit) return file;
  const image = await createImageBitmap(file);
  try {
    const canvas = document.createElement('canvas');
    let scale = Math.min(1, 3200/Math.max(image.width,image.height));
    for (let i=0;i<8;i++,scale*=.75) {
      canvas.width = Math.max(1,Math.round(image.width*scale));
      canvas.height = Math.max(1,Math.round(image.height*scale));
      canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);
      const blob = await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.9));
      if (blob && blob.size<=limit) return new File([blob],file.name.replace(/\.[^.]+$/,'')+'.jpg',{type:blob.type});
    }
    throw Error('Could not fit these photos. Select fewer photos.');
  } finally { image.close(); }
}

async function startBatch(form) {
  const {tower_id,photos,live,resize} = form.elements;
  const files = [...photos.files];
  if (!tower(tower_id.value)) throw Error('Choose a registered tower.');
  if (!files.length || files.length>50) throw Error('Choose between 1 and 50 photos.');
  const video = files.some(isVideo);
  if (video && (files.length!==1 || batchBytes(files)>batchLimit)) throw Error('Select one video up to 3 MiB.');
  if (!video && files.some(f=>!['image/jpeg','image/png','image/webp'].includes(f.type))) throw Error('Choose JPEG, PNG or WebP photos.');
  const oversized = batchBytes(files)>batchLimit;
  if (oversized && !resize.checked) throw Error('Batch limit: 3 MiB. Select fewer photos or allow resizing.');
  const batch = {tower_id:tower_id.value,live:Boolean(data.paid_enabled && live.checked)};
  if (!video) batch.images = [];
  const message = form.querySelector('[role=status]');
  const add = form.querySelector('[data-action="add-tower"]');
  add.disabled = tower_id.disabled = photos.disabled = live.disabled = resize.disabled = true;
  try {
    for (const [index,original] of files.entries()) {
      if (!dialog.open || !form.isConnected) return;
      message.textContent = video ? 'Preparing video…' : `Preparing photos · ${index+1}/${files.length}`;
      const file = oversized ? await resizePhoto(original,Math.floor(batchLimit/files.length)) : original;
      const encoded = await new Promise((resolve,reject)=>{
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(',')[1]);
        reader.onerror = () => reject(Error('Cannot read media'));
        reader.readAsDataURL(file);
      });
      const upload = {name:file.name,data:encoded};
      if (video) batch.video = upload;
      else batch.images.push(upload);
    }
    if (!dialog.open || !form.isConnected) return;
    message.textContent = video ? 'Extracting video frames…' : `Uploading ${files.length} photos…`;
    await api('pipeline',batch);
  } finally {
    add.disabled = tower_id.disabled = photos.disabled = resize.disabled = false;
    live.disabled = !data.paid_enabled;
    message.textContent = '';
  }
  if (!form.isConnected || !dialog.open) return;
  dialog.close();
  location.hash = 'inspections';
  await refresh();
}

document.addEventListener('click', async e => {
  const button = e.target.closest('[data-action]');
  if (!button) return;
  const {action,id} = button.dataset;
  try {
    if (action === 'close') dialog.close();
    if (action === 'ring' && data?.role !== 'technician') await callDialog();
    if (action === 'refresh') await refresh();
    if (action === 'detail') detail(finding(id));
    if (action === 'delete-finding') {
      if (button.dataset.confirm !== 'yes') {
        button.dataset.confirm = 'yes';
        button.textContent = 'Click again to delete';
        return;
      }
      await api('delete_finding', {finding_id: id});
      dialog.close();
      notify(`Deleted ${id}`);
      await refresh();
    }
    if (action === 'close-guide') {
      try { localStorage.setItem('elo-guide-closed', '1'); } catch {}
      render();
    }
    if (action === 'call-manager') {
      // Same manager call as after a new inspection, focused on this one finding.
      await api('calls', {kind: 'manager', work_order_id: id});
      dialog.close();
      notify(`Calling you about ${id}. Answer on this dashboard.`);
    }
    if (action === 'tower') showTower(id);
    if (action === 'upload') upload([],id);
    if (action === 'add-tower') {
      const form = button.closest('#upload');
      const files = form ? [...form.elements.photos.files] : [];
      addTower(form ? saved=>upload(files,saved.id) : undefined);
    }
    if (action === 'resource') resourceModal(id,button.dataset.part);
    if (action === 'approve') {
      button.disabled = true;
      const result = await api('approve',{work_order_id:id});
      dialog.close();
      const tech = data.technicians.find(t => t.id === result.technician_id);
      notify(result.call_id && tech ? `${shortOrder(id)} approved · Calling ${tech.name}`
        : tech ? `${shortOrder(id)} approved · ${tech.name} is assigned`
        : `${shortOrder(id)} approved · Add a technician to place the call`);
      await refresh();
    }
    if (action === 'print') {
      const article = button.closest('article');
      article.classList.add('printing');
      window.print();
      article.classList.remove('printing');
    }
    if (action === 'weather') {
      const o = data.orders.find(o=>o.id===id);
      button.disabled = true;
      const w = await api(`weather_alert/${encodeURIComponent(o.tower_id)}`);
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
  message.scrollIntoView({block:'nearest'});
}

dialog.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  const submit = event.submitter || form.querySelector('.primary');
  submit.disabled = true;
  try {
    // A named input such as "id" shadows properties on HTMLFormElement.
    if (form.matches('#upload')) return await startBatch(form);
    if (form.matches('#resource')) return await form.saveResource();
    if (form.matches('#ring')) return await ringPerson(form);
    const {defect,severity,reason} = Object.fromEntries(new FormData(form));
    if (form.matches('#clear-stop')) {
      await api('clear_stop',{work_order_id:form.dataset.id,reason:reason.trim()});
      dialog.close();
      notify('Weather stop cleared. Recheck C3 before resuming.');
      return await refresh();
    }
    if (!form.matches('#review')) throw Error('Unknown office form.');
    await api('review',{finding_id:form.dataset.id,defect,severity:defect==='none'?1:Number(severity)});
    dialog.close();
    notify(defect === 'none' ? 'Review saved · No defect' : 'Review saved · Work order awaits approval');
    await refresh();
  } catch (err) { submit.disabled = false; showError(err); }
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
  window.phoneEvent(update);
  if (update.id <= (data?.events.at(-1)?.id || 0)) return;
  // The stream replays history on page load, before the first snapshot can arrive.
  if (data && (update.type === 'pipeline' || update.type === 'fallback')) notify(update.message);
  clearTimeout(pending);
  pending = setTimeout(refresh,80);
});
setInterval(() => {
  if (stream?.readyState !== 1 || data?.running || status.textContent === 'Offline') refresh();
}, 4000);
refresh();
