// Reuse the website's rendering without its demo data, probes or call controls.
customElements.define('office-landscape', class extends HTMLElement {
  connectedCallback() {
    this.innerHTML = '<canvas></canvas><canvas></canvas>';
    this.observer = mountLandscape(this, true);
  }
  disconnectedCallback() { this.observer.disconnect(); }
});

function intake() {
  if (data.findings.length || data.running) return '';
  const first = !data.towers.length;
  return `<section class="panel intake">
    <office-landscape aria-hidden="true"></office-landscape>
    <div class="intake-copy">
      <h2>${first ? 'Add your first tower' : 'Start your first inspection'}</h2>
      <p>${first ? 'Enter the tower location to pair inspection photos with local weather and plan repairs.'
        : 'Drop drone photos or a video here, then select the tower before starting the inspection.'}</p>
      <button class="primary" data-action="${first ? 'add-tower' : 'upload'}">
        ${icon(first ? 'plus' : 'upload',17)} ${first ? 'Add tower' : 'Upload photos or video'}
      </button>
    </div>
  </section>`;
}

function activity() {
  const entries = data.events.slice(-5).reverse().map(event => {
    const symbol = event.work_order_id ? 'clipboard-list' : event.type === 'resource' ? 'layers' : 'scan-line';
    const when = new Date(event.timestamp);
    return `<li>${icon(symbol,17)}<span>${esc(event.message)}
      ${event.work_order_id ? `<small>${esc(event.work_order_id)}</small>` : ''}</span>
      <time title="${esc(when.toLocaleString())}" datetime="${esc(event.timestamp)}">${when.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</time></li>`;
  });
  return `<section class="panel activity"><div class="section-head"><h2>${icon('activity')}Recent activity</h2></div>
    ${entries.length ? `<ul class="activity-list">${entries.join('')}</ul>` :
      empty('No activity yet','Tower updates, inspections and field actions will appear here.')}</section>`;
}

function overview() {
  const latest = data.findings.filter(hasPhoto).slice(-5).reverse();
  const last = (data.chief || []).findLast(message => message.role === 'chief');
  const strip = `<a class="panel chief-strip" href="#chief"><span class="tile">${icon('headset',20)}</span>
    <div><b>Chief technician</b><p>${last ? esc(last.text) : 'Propose a crew, place the dispatch call, and order the part on the work order.'}</p></div>
    ${icon('chevron-right',16)}</a>`;
  return `${intake()}${stats()}${strip}
    <div class="overview">${risks()}${activity()}</div>
    ${latest.length ? `<div class="photos-head"><h2>Recent photos</h2>${link('inspections')}</div>${gallery(latest)}` : ''}
    ${evaluation()}`;
}

// Open the same confirmation flow on drop; never auto-submit photos to a provider.
for (const eventName of ['dragover','dragleave','drop']) {
  document.addEventListener(eventName, event => {
    if (page !== 'overview' || dialog.open || !event.dataTransfer.types.includes('Files')) return;
    event.preventDefault();
    const panel = $('.intake');
    panel?.classList.toggle('over',eventName === 'dragover');
    if (eventName === 'drop' && event.dataTransfer.files.length) upload([...event.dataTransfer.files]);
  });
}
