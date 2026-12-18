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

// Judges' walkthrough. A real sequence, so the steps are numbered.
const GUIDE_STEPS = [
  ['Upload a drone photo', 'Click <b>Upload photos or video</b>, pick a tower such as T-001 and tick paid inspection. Grok marks the defect and ranks it by risk.'],
  ['Answer the manager call', 'This dashboard rings and the agent briefs you on the defect. Say <b>“Give it to Eva”</b>, then <b>“Yes”</b>. You can also open any detection and click <b>Call me about this</b>.'],
  ['Become the technician', 'In the top-right menu choose <b>Technician · Eva Nováková</b>. About 15 seconds later the dispatcher calls with the brief: where, what, which part. Say you take the job.'],
  ['Call the agent', 'Tap <b>Call the agent</b> and point the camera at the damaged part. It says what it sees and gives the repair steps one at a time. Say <b>“done”</b> after each.'],
  ['Read the report', 'Switch back to <b>Manager</b> and open <b>Reports</b>. The call became a repair report.'],
];

function guide() {
  try { if (localStorage.getItem('elo-guide-closed')) return ''; } catch {}
  return `<section class="panel judge-guide" aria-labelledby="guide-title">
    <div class="section-head"><h2 id="guide-title">Try the whole flow in five steps</h2>
      <button class="secondary compact" data-action="close-guide">Hide</button></div>
    <p class="muted">Allow microphone and camera when the browser asks. Calls work best on a phone for the technician and a laptop for the manager, both signed in with the same login.</p>
    <ol class="guide-steps">${GUIDE_STEPS.map(([title, text]) => `<li><b>${title}</b><span>${text}</span></li>`).join('')}</ol>
  </section>`;
}

function overview() {
  const latest = data.findings.filter(hasPhoto).slice(-5).reverse();
  const last = (data.chief || []).findLast(message => message.role === 'chief');
  const strip = `<a class="panel chief-strip" href="#chief"><span class="tile">${icon('headset',20)}</span>
    <div><b>Chief technician</b><p>${last ? esc(last.text) : 'Propose a crew, place the dispatch call, and order the part on the work order.'}</p></div>
    ${icon('chevron-right',16)}</a>`;
  return `${data.role !== 'technician' ? guide() : ''}${intake()}${stats()}${strip}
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
