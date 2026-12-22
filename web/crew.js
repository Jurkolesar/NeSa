async function openTechnicianPage() {
  try {
    const {role, technicians} = await api('technician_roster');
    const manager = role === 'manager';
    const person = manager ? new URLSearchParams(location.search).get('as') : technicians[0]?.id;
    if (!person) {
      $('#connection').hidden = true;
      main.innerHTML = `<div class="lead"><div><div class="meta">Field operations</div>
        <h1>Choose a technician</h1></div></div>
        <section class="panel roster"><div class="section-head"><h2>Technicians</h2>
          <a class="link" href="/office.html">Manager ${icon('arrow-right', 16)}</a></div>
        ${technicians.map(t => `<a class="crew-member" href="${technicianURL(t.id)}">
          <small>${esc(t.id)}</small><b>${esc(t.name)}</b>${icon('arrow-right')}</a>`).join('') ||
          empty('No technicians registered', 'Add a technician in the manager workspace.')}</section>`;
      enterView('roster');
      return;
    }
    if (!technicians.some(t => t.id === person)) throw Error('Technician not on the roster.');
    if (manager) mountViewSwitch(technicians, person);
    connectDashboard(() => {
      document.title = `${data.name} · Technician · Elostirion`;
      main.innerHTML = crewPage();
      enterView('crew');
    }, person);
  } catch (error) {
    connection('Offline');
    main.innerHTML = empty('Could not open technician page', '<a class="link" href="/technician.html">Try again</a>');
    notify(error.message);
  }
}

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
    return `<div class="empty">${icon('clipboard-list', 30)}<strong>No active assignment</strong>
      <p>When the office approves a job, its tower and dispatch details will appear here.</p></div>`;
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
  return `<div class="crew-where"><p class="meta">${esc(place.work_order_id)} · ${esc(names[place.defect] || place.defect)}</p>${where}${look}</div>`;
}

function crewPage() {
  const jobs = data.orders.map(order => {
    const site = data.towers.find(item => item.id === order.tower_id);
    return `<li><div><small>${esc(order.id)} · ${esc(order.tower_id || 'Tower unavailable')}</small>
      <b>${esc(names[order.defect] || order.defect)}</b>
      ${site?.name ? `<span>${esc(site.name)}</span>` : ''}</div>
      <span class="state ${esc(order.status)}">${esc(statuses[order.status] || order.status)}</span></li>`;
  }).join('');
  const active = data.orders.find(order => order.id === data.place?.work_order_id);
  const blocked = data.place && !lineReady()
    ? `<p class="crew-note">${active?.weather_stop ? 'Weather hold. Contact the office.' :
      !data.calls_enabled ? 'Calling is not configured on this server.' :
      'Accept the job on the dispatcher call before calling the agent.'}</p>`
    : '';
  const button = lineReady()
    ? `<button class="primary crew-call" type="button" data-phone="line">Call the agent</button>`
    : '';
  return `<section class="crew-board">
    <div class="lead"><div><div class="meta"><span>Technician · ${esc(data.person_id)}</span>${data.demo ? '<i></i> Demo' : ''}</div>
      <h1>${esc(data.name)}</h1></div></div>
    <section class="panel crew-place"><div class="section-head"><h2>${icon('activity')}Current assignment</h2></div>
      ${placeCopy()}${blocked}${button}</section>
    <section class="panel"><div class="section-head"><h2>${icon('clipboard-list')}My work orders</h2><small>${data.orders.length}</small></div>
      ${jobs ? `<ul class="crew-jobs">${jobs}</ul>` : empty('No job assigned', 'Orders for other people stay on the manager dashboard.')}
    </section>
  </section>`;
}

openTechnicianPage();
