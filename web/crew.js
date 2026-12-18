function lineReady() {
  const place = data.place;
  if (!data.calls_enabled || !place) return false;
  const order = data.orders.find(row => row.id === place.work_order_id);
  if (!order || !['approved', 'in_progress'].includes(order.status) || order.weather_stop) return false;
  return data.demo || order.dispatch?.dispatch === 'accepted';
}

function placeCopy() {
  const place = data.place;
  if (!place) {
    return `<div class="empty"><strong>Nowhere to go yet</strong><p>No approved job is assigned to you. The office will send one when there is work.</p></div>`;
  }
  const tower = place.tower;
  const where = tower
    ? `<h2>${esc(tower.name || tower.id)}</h2>
      <p>${[tower.section, tower.id].filter(Boolean).map(esc).join(' · ') || 'Tower on this job'}</p>
      ${Number.isFinite(tower.lat) && Number.isFinite(tower.lon) ? `<p class="muted">${esc(tower.lat)}, ${esc(tower.lon)}</p>` : ''}`
    : `<h2>Tower not on the board</h2><p>This job names ${esc(place.tower_id || 'a tower')} and that record is not in the workspace.</p>`;
  const watch = data.watch;
  const look = watch
    ? `<p class="crew-look">Latest sample · ${esc(names[watch.defect] || watch.observation || 'Unclear')}. A few seconds apart, not every frame. This does not approve the climb.</p>`
    : '';
  return `<div class="crew-where">${where}${look}</div>`;
}

function crewPage() {
  const jobs = data.orders.map(order => {
    const site = data.towers.find(item => item.id === order.tower_id);
    return `<li><b>${esc(names[order.defect] || order.defect)}</b>
      <span>${esc(statuses[order.status] || order.status)} · ${esc(site?.name || order.tower_id || 'Tower unavailable')}</span>
      <small>${esc(order.id)}</small></li>`;
  }).join('');
  const blocked = data.place && !lineReady()
    ? `<p class="muted">Accept the job on the dispatcher call, then call the agent from the tower.</p>`
    : '';
  const button = lineReady()
    ? `<button class="primary crew-call" type="button" data-phone="line">Call the agent</button>`
    : '';
  return `<section class="crew-board">
    <div class="lead"><div><div class="meta"><span>${esc(data.person_id)}</span><i></i><span>Technician</span></div>
      <h1>${esc(data.name)}</h1></div></div>
    <section class="panel crew-place"><div class="section-head"><h2>Where you should be now</h2></div>${placeCopy()}</section>
    <section class="panel"><div class="section-head"><h2>Your work</h2></div>
      ${jobs ? `<ul class="crew-jobs">${jobs}</ul>` : empty('No job assigned', 'Orders for other people stay on the manager dashboard.')}
      ${blocked}${button}
    </section>
  </section>`;
}
