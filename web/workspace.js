const $ = selector => document.querySelector(selector);
const main = $('main');
const names = {broken_insulator:'Broken insulator', corrosion:'Corrosion', birds_nest:'Bird’s nest',
  missing_part:'Missing part', none:'No defect', unknown:'Unassessed', not_visible:'Not visible', unclear:'Unclear'};
const statuses = {pending:'Pending approval', approved:'Approved', in_progress:'In progress',
  closed:'Closed', handoff:'Handoff', fixed:'Fix confirmed', false_alarm:'False alarm'};
let data;
let stream, onDashboard, technicianId;
let timer, requestId = 0, appliedId = 0;
const esc = value => String(value).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const icon = (name, size=18) => `<svg aria-hidden="true" class="icon" width="${size}" height="${size}"><use href="/assets/icons.svg#${name}"/></svg>`;
const empty = (title, detail) => `<div class="empty"><strong>${title}</strong><p>${detail}</p></div>`;

const technicianURL = id => `/technician.html?as=${encodeURIComponent(id)}`;

function mountViewSwitch(roster, selected = '') {
  let select = $('#view-switch');
  if (!select) {
    select = document.createElement('select');
    select.id = 'view-switch';
    select.setAttribute('aria-label', 'Dashboard view');
    select.onchange = () => location.assign(select.value ? technicianURL(select.value) : '/office.html');
    $('header .account').prepend(select);
  }
  select.replaceChildren(new Option('Manager', ''),
    ...roster.map(t => new Option(`Technician · ${t.name}`, t.id)));
  select.value = selected;
}

async function api(path, body) {
  const headers = {};
  if (technicianId) headers['X-View-As'] = technicianId;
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
    if (technicianId ? state.role !== 'technician' || state.person_id !== technicianId : state.role !== 'manager') {
      throw Error('Dashboard identity changed. Reload the page to continue.');
    }
    appliedId = id;
    connection(stream?.readyState === 1 ? 'Live' : 'Polling');
    if (JSON.stringify(state) === JSON.stringify(data)) return;
    data = state;
    for (const event of state.events || []) window.phoneEvent(event);
    onDashboard();
  } catch (error) {
    if (id !== requestId) return;
    connection('Offline');
    if (!data) main.innerHTML = empty('Could not load the dashboard', '<a class="link" href="">Try again</a>');
    notify(error.message);
  }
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

function connection(label) {
  const status = $('#connection');
  status.textContent = label;
  status.className = label === 'Live' ? 'online' : 'connecting';
}

// Scope the snapshot, phone and event stream to this document, never to localStorage.
function connectDashboard(renderDashboard, person = null) {
  technicianId = person;
  window.sessionPerson = person || 'MANAGER';
  onDashboard = renderDashboard;
  const events = person ? `/events?as=${encodeURIComponent(person)}` : '/events';
  stream = window.EventSource ? new EventSource(events) : null;
  let pending;
  stream?.addEventListener('open', refresh);
  stream?.addEventListener('error', () => connection('Polling'));
  stream?.addEventListener('message', event => {
    const update = JSON.parse(event.data);
    window.phoneEvent(update);
    if (update.id <= (data?.events.at(-1)?.id || 0)) return;
    if (data && (update.type === 'pipeline' || update.type === 'fallback')) notify(update.message);
    clearTimeout(pending);
    pending = setTimeout(refresh, 80);
  });
  setInterval(() => {
    if (stream?.readyState !== 1 || data?.running || $('#connection').textContent === 'Offline') refresh();
  }, 4000);
  refresh();
}
