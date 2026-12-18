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
  missing_part:'Missing part', none:'No defect', unknown:'Unclassified'};
const statuses = {pending:'Pending approval', approved:'Approved', in_progress:'In progress',
  closed:'Closed', handoff:'Handoff', fixed:'Fix confirmed', false_alarm:'False alarm'};
let data, ranked, page, filter, zoom = 1, simulation = false;
let timer, requestId = 0;
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const icon = (name, size=18) => `<svg aria-hidden="true" class="icon" width="${size}" height="${size}"><use href="/assets/icons.svg#${name}"/></svg>`;
const towerIcon = `<svg class="icon" viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="m6 22 6-20 6 20M4 8h16M2 13h20M8 18l8-5M16 18l-8-5M4 8l8-5 8 5M2 13l8-4m4 0 8 4"/></svg>`;
const date = value => new Date(value).toLocaleDateString('en-US', {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
const time = value => new Date(value).toLocaleTimeString('en-GB');
const tower = id => data.towers.find(t => t.id === id);
const finding = id => data.findings.find(f => f.id === id);
const orderFor = f => data.orders.find(o => o.id === f.id.replace('F-', 'WO-'));
const photo = f => `<img loading="lazy" src="/photo/${f.id}" alt="${names[f.defect]} at ${f.tower_id}">`;
const risk = f => !f ? 'Uninspected' : f.risk_score >= 75 ? 'Critical' : f.risk_score >= 55 ? 'High' : f.risk_score > 0 ? 'Medium' : 'Normal';
const badge = f => `<span class="badge ${risk(f)}">${risk(f)}</span>`;
const link = (to, text='View all') => `<a class="link" href="#${to}">${text} ${icon('arrow-right',16)}</a>`;
const empty = (title, detail) => `<div class="empty"><strong>${title}</strong><p>${detail}</p></div>`;
const iconBtn = (action, symbol, label) => `<button data-action="${action}" title="${label}" aria-label="${label}" class="icon-btn">${icon(symbol)}</button>`;

async function api(path, body) {
  const res = await fetch('/' + path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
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
    data = state;
    ranked = data.findings.slice().sort((a,b) => b.risk_score - a.risk_score);
    render();
  } catch (error) {
    if (!data) main.innerHTML = empty('Could not load the dashboard', '<button class="link" data-action="refresh">Try again</button>');
    notify(error.message);
  }
}

function stats() {
  const rows = [
    ['images','Photos inspected',data.findings.length,'blue','inspections'],
    ['triangle-alert','Defects detected',ranked.filter(f => !['unknown','none'].includes(f.defect)).length,'red','inspections/defects'],
    ['eye','Needs review',ranked.filter(f => f.needs_review).length,'amber','inspections/review'],
    ['clipboard-list','Open work orders',data.orders.filter(o => o.status !== 'closed').length,'purple','orders/open']
  ];
  return `<section class="stats">${rows.map(([symbol,label,count,color,to]) =>
    `<a class="panel stat ${color}" href="#${to}"><span class="tile">${icon(symbol,23)}</span>
      <div><span>${label}</span><strong>${count}</strong></div>${icon('chevron-right',16)}</a>`).join('')}</section>`;
}

function mapPanel() {
  const xy = t => [(t.lon - 16.925) / .34 * 100, (48.243 - t.lat) / .164 * 100];
  const lines = [[1,7,4,5,10,9,3,6,2,8,7],[8,3]].map(route =>
    `<polyline points="${route.map(id => xy(data.towers[id-1]).join(',')).join(' ')}"/>`).join('');
  const labels = [['Bratislava',49,56],['Devín',15,43],['Dúbravka',30,21],['Rača',62,11],['Svätý Jur',85,7],
    ['Petržalka',44,78],['Vrakuňa',91,63],['Ružinov',68,48],['Danube',26,64],['Vajnory',81,17]];
  const pins = data.towers.map(t => {
    const row = ranked.find(f => f.tower_id === t.id && orderFor(f)?.status !== 'closed')
      || ranked.find(f => f.tower_id === t.id);
    const [x,y] = xy(t);
    return `<button class="pin ${risk(row)}" style="left:${x}%;top:${y}%" data-action="tower" data-id="${t.id}"
      aria-label="${t.id} ${t.name}, ${risk(row)}" title="${t.id} · ${t.name} · ${risk(row)}">${towerIcon}</button>`;
  }).join('');
  return `<section class="panel network"><div class="section-head"><h2>Tower network</h2>
    <span class="muted">${data.towers.length} towers</span>${iconBtn('expand','maximize-2','Expand map')}</div>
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
  const rows = ranked.filter(f => f.risk_score && orderFor(f)?.status !== 'closed');
  const top = rows.filter((f,i) => rows.findIndex(r => r.tower_id === f.tower_id) === i).slice(0,5);
  return `<section class="panel ranking"><div class="section-head"><h2>Risk ranking</h2>${link('inspections/risk')}</div>
    <div class="risk-list">${top.map(f => `<button class="risk-row" data-action="detail" data-id="${f.id}">
      ${photo(f)}<span class="row-info"><b>${names[f.defect]}</b><small>${f.tower_id} · ${tower(f.tower_id).name}</small></span>
      ${badge(f)}${icon('chevron-right',16)}</button>`).join('') || empty('No open risks','Check inspections for new findings.')}</div></section>`;
}

function gallery(rows) {
  return `<div class="gallery">${rows.map(f => `
    <button class="photo-card panel" data-action="detail" data-id="${f.id}">
      <div class="picture">${photo(f)}<span class="photo-id">${towerIcon}${f.tower_id}</span></div>
      <div class="caption"><b>${names[f.defect]}</b>
        ${f.needs_review ? '<span class="badge review">Review</span>' : badge(f)}</div>
    </button>`).join('') || empty('No matching photos','Try another filter.')}</div>`;
}

function evaluation() {
  const a = data.accuracy;
  const available = data.findings.filter(f => f.label !== null).length;
  return `<section class="panel evaluation">${icon('chart-no-axes-column',22)}<div><h3>Detection accuracy</h3>
    ${a.labeled ? `Matched ${a.correct} of ${a.labeled} labels (${Math.round(a.correct*100/a.labeled)}%) · Caught ${a.caught} of ${a.defects} defects · ${a.false_alarms} false alarms`
    : `0 of ${available} labeled photos evaluated · ${data.mode === 'demo' ? 'Demo predictions are excluded.' : 'Only Grok predictions with ground-truth labels count.'}`}</div></section>`;
}

function tabs(items) {
  return `<div class="tabs">${Object.entries(items).map(([key,label]) =>
    `<a class="${filter === key ? 'active' : ''}" href="#${page}/${key}">${label}</a>`).join('')}</div>`;
}

function inspections() {
  let rows = data.findings;
  if (filter === 'risk') rows = ranked.filter(f => f.risk_score);
  if (filter === 'defects') rows = rows.filter(f => !['unknown','none'].includes(f.defect));
  if (filter === 'review') rows = rows.filter(f => f.needs_review);
  return tabs({all:'All photos', defects:'Defects', review:'Needs review', risk:'Risk ranking'}) + gallery(rows) + evaluation();
}

function approval(o) {
  return o.status === 'pending' ? `<button class="primary compact" data-action="approve" data-id="${o.id}" ${data.running?'disabled':''}>${icon('check',16)} Approve</button>` : '';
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
        <div>${approval(o)}</div></div>`;
    }).join('') || empty('No work orders here','Reviewed defects create pending orders.')}</section>`;
}

function calls() {
  const approved = data.orders.find(o => o.status === 'approved');
  return `<section class="panel"><div class="section-head"><h2>${icon('activity')} Live activity</h2>
    ${simulation ? `<span class="link running">${icon('loader-circle')} Simulating call</span>` :
      data.mode === 'demo' && approved ? `<button class="primary compact" data-action="simulate" data-id="${approved.id}">${icon('play',15)} Simulate ${approved.id}</button>` : ''}
    </div>
    <div class="call-tip">${simulation ? 'Simulating a technician call through the field endpoints…' :
      'Mazed tool calls and office updates appear here as they happen.'}
      ${!approved && !simulation ? link('orders','View work orders') : ''}</div>
    ${data.events.slice().reverse().map(e => `<div class="event"><time>${time(e.timestamp)}</time>
    <code>${esc(e.type)}</code><span>${esc(e.message)}</span><b>${esc(e.work_order_id || '')}</b></div>`).join('')
      || empty('Waiting for activity','Approve a work order, then start a technician call.')}</section>`;
}

function reports() {
  return `<div class="reports">${data.reports.slice().reverse().map(r =>
    `<article class="panel"><div class="section-head"><h2>${r.work_order_id} · Repair report</h2><span class="state ${r.result}">${statuses[r.result]}</span></div>
    <div class="report-body"><p>${esc(r.summary)}</p>
    <h3>Safety checks</h3>${r.safety_checks.map(c => `<p>${esc(data.checks[c.check_id])} · ${c.passed?'Passed':'Failed'}<br><time class="muted" datetime="${esc(c.timestamp)}">${date(c.timestamp)} · ${new Date(c.timestamp).toLocaleTimeString('en-GB',{timeZone:'UTC'})} UTC</time></p>`).join('') || 'No checks logged'}
    <h3>Findings</h3>${esc(r.findings.join(' · ') || 'None recorded')}
    <h3>Steps completed</h3>${esc(r.steps_done.join(', ') || 'None recorded')}
    <h3>Parts used</h3>${esc(r.parts.join(', ') || 'None recorded')}
    <p class="muted">${r.source === 'grok'?'Grok summary':'Local report · transcript excerpt'} · Verify against the field log</p></div></article>`).join('')
    || `<div class="panel">${empty('No repair reports yet','A technician’s call transcript generates a report here.')}</div>`}</div>${evaluation()}`;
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
  const progress = data.running ? `<div class="progress">${esc(data.events.at(-1)?.message || 'Inspecting photos…')}</div>` : '';
  main.innerHTML = lead + progress + (home ? `${stats()}
    <div class="overview">${mapPanel()}${risks()}</div>
    <div class="photos-head"><h2>Inspection photos</h2>${link('inspections',`View all ${data.findings.length}`)}</div>
    ${gallery(data.findings.slice(0,5))}${evaluation()}` : {inspections,orders,calls,reports}[page]());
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

function detail(f) {
  const t = tower(f.tower_id), o = orderFor(f), w = f.weather;
  const tech = o && data.technicians.find(a => a.id === o.technician_id);
  const note = data.part_notes?.[o?.part];
  modal(`${f.tower_id} · ${t.name}`,`<div class="detail">
    ${photo(f)}<div class="detail-body"><div class="detail-title"><h2>${names[f.defect]}</h2>${badge(f)}</div>
    <p>${esc(f.reason)}</p>
    <p class="muted">${f.source === 'demo' ? 'Sample' : f.source === 'grok' ? 'Grok' : 'Unavailable'} confidence · ${Math.round(f.confidence*100)}% &nbsp; / &nbsp; Severity ${f.severity} of 5</p>
    ${f.risk_score ? `<h3>${f.needs_review ? 'Review' : 'Fix'} by ${date(f.fix_by)} · Risk ${f.risk_score}/100</h3><p>${esc(f.risk_reason)}. Heuristic only.</p>` : ''}
    <p>${icon('wind',16)} ${w.gusts == null ? 'Forecast unavailable' : `${w.temperature} °C · ${w.humidity}% humidity · ${w.next_hour_gusts} km/h gusts (${w.source})`}</p>
    ${f.needs_review ? `<form id="review" data-id="${f.id}"><h3>Human review required</h3>
      <label>Finding<select name="defect" required><option value="">Choose a classification</option>
      ${Object.entries(names).filter(([key])=>key!=='unknown').map(([key,name])=>`<option value="${key}">${name}</option>`).join('')}</select></label>
      <label>Severity<select name="severity">${[1,2,3,4,5].map(n=>`<option ${n===f.severity?'selected':''}>${n}</option>`).join('')}</select></label>
      <button class="primary">Save review</button></form>` : ''}
    ${o ? `<h3>${o.id} · ${statuses[o.status]}</h3>
    <p>${tech.name} · ${o.part ? `${o.part} (${data.stock[o.part]} in stock)` : 'Specialist review'}</p>
    ${note ? `<details><summary>Supplier reference · ${esc(note.supplier)}</summary>
      <p>${esc(note.excerpt)}</p><p class="muted">Olostep · ${date(note.fetched_at)} · Unverified catalog text</p></details>` : ''}
    <details><summary>Procedure and safety checks</summary>
    <ul>${Object.values(data.checks).map(text=>`<li>${esc(text)}</li>`).join('')}</ul>
    <ol>${data.procedures[o.procedure_id].map(step=>`<li>${esc(step)}</li>`).join('')}</ol></details>
    ${approval(o) || link('calls','Field calls')}` : ''}</div></div>`);
}

function showTower(id) {
  const t = tower(id);
  modal(`${t.id} · ${t.name}`,`<div class="detail-body"><p>${t.section} section · ${t.age} years old · ${t.lat}° N, ${t.lon}° E</p>
    <h3>Repair history</h3>${t.history.map(h=>`<p>${date(h.date)} · ${esc(h.repair)}</p>`).join('')}
    <h3>Inspection photos</h3>${gallery(ranked.filter(f => f.tower_id === id))}</div>`);
}

function upload() {
  modal('New inspection',`<form id="upload" class="detail-body">
    <label class="drop">${icon('cloud-upload',32)}<b>Select inspection photos</b>
      JPEG, PNG or WebP · up to 50 photos / 50 MB
      <input type="file" accept="image/jpeg,image/png,image/webp" multiple></label>
    <p>${data.grok ? 'Selected photos will be sent to Grok for inspection.' :
      'Grok is not configured. Uploaded photos will need manual review.'}
      Running a new batch replaces the current photo grid and pending orders.</p>
    <div class="actions"><button type="button" data-action="folder" class="secondary">${icon('folder-open')} Scan server folder</button>
    <button class="primary" disabled>Start inspection</button></div>
    <p class="muted">If the server folder is empty, scanning it loads the InsPLAD demo.</p></form>`);
  $('#upload input').onchange = e => $('#upload .primary').disabled = !e.target.files.length;
}

async function startBatch(files) {
  if (files.length > 50 || files.some(f => f.size > 10*1024*1024) || files.reduce((n,f) => n+f.size,0) > 50*1024*1024) {
    throw Error('Limit: 50 photos, 10 MB each, 50 MB total.');
  }
  const images = await Promise.all(files.map(file => new Promise((resolve,reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({name:file.name,data:reader.result.split(',')[1]});
    reader.onerror = () => reject(Error('Cannot read photo'));
    reader.readAsDataURL(file);
  })));
  await api('pipeline',{images});
  dialog.close();
  location.hash = 'inspections';
  await refresh();
}

async function simulate(id) {
  const o = data.orders.find(o => o.id === id);
  const send = (tool,fields={}) => api(tool,{work_order_id:id,...fields});
  const pause = () => new Promise(resolve => setTimeout(resolve,750));
  simulation = true;
  render();
  try {
    await api(`work_order/${id}`);
    await api(`tower/${o.tower_id}`);
    const checklist = await api(`safety_checklist/${id}`);
    for (const check of checklist.checks) {
      await pause();
      await send('log_check',{check_id:check.id,passed:true});
    }
    await pause();
    await send('log_finding',{finding:`Simulated call: ${names[o.defect]} confirmed`,false_alarm:false});
    const steps_done = [];
    for (const [i] of data.procedures[o.procedure_id].entries()) {
      await pause();
      await api(`procedure/${o.procedure_id}/step/${i+1}`);
      steps_done.push(i+1);
    }
    await send('confirm_fix',{steps_done,parts:o.part?[o.part]:[]});
    await pause();
    await send('close_work_order');
    await send('call_transcript',{transcript:`Demo technician: Confirmed ${names[o.defect]} at ${o.tower_id}. All safety checks logged. Completed steps 1, 2 and 3. Repair verified by site lead.`});
    notify('Simulation complete. View the repair report in Reports.');
  } finally { simulation = false; await refresh(); }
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
    if (action === 'folder') await startBatch([]);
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

dialog.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  event.submitter.disabled = true;
  try {
    if (form.id === 'upload') return await startBatch([...form.querySelector('input').files]);
    const {defect,severity} = Object.fromEntries(new FormData(form));
    await api('review',{finding_id:form.dataset.id,defect,severity:defect==='none'?1:Number(severity)});
    dialog.close();
    notify(defect === 'none' ? 'Review saved · No defect' : 'Review saved · Work order awaits approval');
    await refresh();
  } catch (err) { event.submitter.disabled = false; showError(err); }
});

window.addEventListener('hashchange', () => { dialog.close(); window.scrollTo(0,0); render(); });
const stream = new EventSource('/events');
const status = $('#connection');
let pending;
stream.onopen = () => { status.textContent = 'Live'; status.className = 'online'; refresh(); };
stream.onerror = () => { status.textContent = 'Reconnecting'; status.className = 'connecting'; };
stream.onmessage = event => {
  const update = JSON.parse(event.data);
  if (update.id <= (data?.events.at(-1)?.id || 0)) return;
  if (update.type === 'pipeline' || update.type === 'fallback') notify(update.message);
  clearTimeout(pending);
  pending = setTimeout(refresh,80);
};
refresh();
