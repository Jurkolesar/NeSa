const resourceTabs = {towers:'Towers', technicians:'Technicians', outages:'Windows', stock:'Stock'};
const resourceActions = {towers:'Add tower', technicians:'Add technician', outages:'Add window', stock:'Set stock'};
const inventoryParts = ['insulator','coating','fastener'];
const stockLabel = part => data.stock?.[part] == null ? 'Stock unknown' : `${esc(data.stock[part])} in stock`;
const ageLabel = age => age == null ? 'Age unknown' : `${esc(age)} ${age===1?'year':'years'} old`;

// The bundled basemap covers only this extent. Never pin an out-of-area
// asset to the edge or infer a line connection from the order of registration.
function towerMap() {
  const points = data.towers.filter(t => t.lon>=16.925 && t.lon<=17.265 && t.lat>=48.079 && t.lat<=48.243);
  if (!points.length) return '';
  return `<section class="panel resource-map">
    <div class="section-head"><h2>Bratislava</h2><small>${points.length} of ${data.towers.length} in view</small>
      <button class="icon-btn" data-scale="1" aria-label="Zoom out" disabled>${icon('minus')}</button>
      <button class="icon-btn" data-scale="2" aria-label="Zoom in">${icon('plus')}</button>
    </div>
    <div class="map-viewport" tabindex="0" aria-label="Tower locations">
      <div class="basemap">${points.map(t => {
        const label = esc(`${t.id} · ${t.name}`);
        return `<button class="pin" data-action="tower" data-id="${esc(t.id)}" aria-label="${label}" title="${label}"
          style="left:clamp(17px,${(t.lon-16.925)/.34*100}%,100% - 17px);top:clamp(17px,${(48.243-t.lat)/.164*100}%,100% - 17px)">${towerIcon}</button>`;
      }).join('')}</div>
    </div>
    <small class="map-credit"><span class="pan-hint">Drag to pan</span><a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> ·
      <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> ·
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a></small>
  </section>`;
}

document.addEventListener('click', event => {
  const zoom = event.target.closest('.resource-map [data-scale]');
  if (!zoom) return;
  const view = $('.map-viewport');
  const scale = Number(zoom.dataset.scale);
  view.firstElementChild.classList.toggle('zoomed',scale===2);
  view.scrollTo((view.scrollWidth-view.clientWidth)/2,(view.scrollHeight-view.clientHeight)/2);
  document.querySelectorAll('.resource-map [data-scale]').forEach(b => b.disabled = b===zoom);
});

// Use native touch and keyboard scrolling, and allow grabbing the zoomed map with a mouse.
document.addEventListener('pointerdown', event => {
  const map = event.target.closest('.basemap.zoomed');
  if (!map || event.pointerType !== 'mouse' || event.button || event.target.closest('button')) return;
  event.preventDefault();
  const view = map.parentElement;
  const x = view.scrollLeft + event.clientX, y = view.scrollTop + event.clientY;
  map.setPointerCapture(event.pointerId);
  map.onpointermove = move => view.scrollTo(x-move.clientX,y-move.clientY);
  map.onlostpointercapture = () => { map.onpointermove = null; };
});

function resources() {
  const type = Object.hasOwn(resourceTabs,filter) ? filter : 'towers';
  const rows = {
    towers: () => data.towers.map(t => `<div class="resource-row">
      <button class="order-main" data-action="tower" data-id="${esc(t.id)}">${towerIcon}
        <span class="row-info"><b>${esc(t.name)}</b><small>${esc(t.id)} · ${esc(t.section)}</small></span></button>
      <span class="muted">${esc(t.lat)}, ${esc(t.lon)} · ${ageLabel(t.age)}</span>
      <button class="link" data-action="upload" data-id="${esc(t.id)}" ${data.running?'disabled':''}>Upload photos</button></div>`),
    technicians: () => data.technicians.map(t => `<div class="resource-row">
      <span class="row-info"><b>${esc(t.name)}</b><small>${esc(t.id)}</small></span></div>`),
    outages: () => (data.outages || []).map(w => `<div class="resource-row">
      <span class="row-info"><b>${esc(w.id)} · ${esc(w.section)}</b><small>${stamp(w.start)} · ${esc(w.hours)} h</small></span>
      <span class="state ${w.available?'approved':'pending'}">${w.booked_by ? `Booked · ${esc(w.booked_by)}` : w.available?'Available':'Unavailable'}</span></div>`),
    stock: () => inventoryParts.filter(part => data.stock?.[part] != null).map(part => `<div class="resource-row">
      <span class="row-info"><b>${part}</b><small>${stockLabel(part)}</small></span>
      ${data.demo?'':`<button class="link" data-action="resource" data-id="stock" data-part="${part}">Set stock</button>`}</div>`)
  };
  return tabs(resourceTabs) + (type==='towers' ? towerMap() : '') + `<section class="panel resources"><div class="section-head">
    <h2>${type==='outages'?'Outage windows':resourceTabs[type]}</h2>
    ${data.demo?'':`<button class="primary compact" data-action="resource" data-id="${type}">${icon('plus',16)}${resourceActions[type]}</button>`}</div>
    ${rows[type]().join('') || empty(`No ${resourceTabs[type].toLowerCase()} yet`,{
      towers:'Register a tower to inspect photos at its location.',
      technicians:'Register a technician before dispatching work.',
      outages:'Add a future window for a tower section.',
      stock:'Set the available quantity for each part you keep in stock.'
    }[type])}</section>`;
}

function addTower(afterSave) {
  resourceModal('towers',null,afterSave);
}

function resourceModal(type, part, afterSave) {
  const id = `<label>ID<input name="id" required pattern="[A-Za-z0-9_\\-]{1,40}" maxlength="40" autocapitalize="off"
    title="Use letters A–Z, numbers, underscores or hyphens"></label>`;
  const name = '<label>Name<input name="name" required maxlength="100" pattern=".*\\S.*"></label>';
  const sections = [...new Set(data.towers.map(t=>t.section))];
  const options = sections.map(s=>`<option value="${esc(s)}">${esc(s)}</option>`).join('');
  const fields = {
    towers:`${id}${name}<label>Section<input name="section" list="sections" required maxlength="100" pattern=".*\\S.*"></label>
      <datalist id="sections">${options}</datalist>
      <div class="form-pair">
        <label>Latitude<input name="lat" type="number" step="any" min="-90" max="90" required></label>
        <label>Longitude<input name="lon" type="number" step="any" min="-180" max="180" required></label>
      </div>
      <label>Age in years (optional)<input name="age" type="number" min="0" step="1"></label>`,
    technicians:id+name,
    outages:`${id}<label>Section<select name="section" required><option value="">Choose section</option>${options}</select></label>
      <label>Start (local time)<input type="datetime-local" name="start" required></label>
      <small>${esc(Intl.DateTimeFormat().resolvedOptions().timeZone)} · Saved as UTC</small>
      <label>Duration in hours<input type="number" name="hours" min="1" step="1" required></label>`,
    stock:`<label>Part<select name="part" required><option value="">Choose part</option>
      ${inventoryParts.map(p=>`<option value="${p}" ${p===part?'selected':''}>${p}</option>`).join('')}</select></label>
      <label>Current quantity<input type="number" name="quantity" min="0" step="1" required></label>
      <p class="muted">Enter the total available quantity, not the change in stock.</p>`
  };
  if (type==='outages' && !sections.length) {
    modal('Add window',`<div class="detail-body"><p>Register a tower to define its section first.</p>
      <button class="primary" data-action="add-tower">Add tower</button></div>`);
    return;
  }
  modal(resourceActions[type],`<form id="resource" class="detail-body resource-form">
    ${fields[type]}<div class="actions"><button type="button" class="secondary" data-action="close">Cancel</button>
    <button class="primary">${resourceActions[type]}</button></div></form>`);
  const form = $('#resource');
  form.saveResource = async () => {
    const payload = {};
    for (const [key,value] of new FormData(form)) {
      const input = form.elements.namedItem(key);
      if (input.type==='number') payload[key] = value === '' ? null : input.valueAsNumber;
      else if (key==='start') {
        const start = new Date(value);
        if (!(start.getTime()>Date.now())) throw Error('Choose a future start time.');
        payload.start = start.toISOString();
      } else payload[key] = value.trim();
    }
    const saved = await api(`resources/${type}`,payload);
    await refresh();
    if (!form.isConnected || !dialog.open) return;
    dialog.close();
    notify(type==='stock'?'Stock updated':'Resource added');
    if (afterSave) afterSave(saved);
  };
}
