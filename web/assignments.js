// Keep in-flight actions visible across dashboard refreshes. Only IDs captured
// in the clicked button are approved, even if new proposals arrive mid-batch.
const assignmentBusy = new Set();
const assignmentSent = new Set();
const assignmentErrors = new Map();

function assignmentState(proposal) {
  const {proposal_id: id, work_order_id: oid, technician_id: tech} = proposal;
  const order = data.orders.find(o => o.id === oid);
  if (assignmentBusy.has(id)) return {label: 'Odosielam…'};
  if (proposal.status === 'pending' && order?.status === 'pending') {
    return {label: 'Čaká na schválenie', action: 'Schváliť a odoslať'};
  }
  if (proposal.status !== 'approved' || !order) return {label: 'Návrh už nie je aktuálny'};
  if (order.dispatch?.technician_id === tech) {
    return {label: order.dispatch.dispatch === 'accepted' ? 'Technik prijal' : 'Technik odmietol'};
  }
  if (order.status !== 'approved' || order.technician_id !== tech || order.dispatch) {
    return {label: 'Príkaz sa zmenil'};
  }
  const sent = proposal.call_id || assignmentSent.has(id) || data.events?.some(event =>
    event.type === 'incoming_call' && event.kind === 'dispatch' &&
    event.work_order_id === oid && event.person_id === tech);
  return sent ? {label: 'Hovor odoslaný'} : {label: 'Schválené', action: 'Odoslať hovor'};
}

function assignmentPanel() {
  const proposals = data.proposals || [];
  const pending = [];
  const disabled = data.calls_enabled === false || data.running || assignmentBusy.size;
  const rows = proposals.map(p => {
    const tech = data.technicians.find(t => t.id === p.technician_id);
    const id = p.proposal_id;
    const {label, action} = assignmentState(p);
    if (action && p.status === 'pending') pending.push(id);
    return `<li>
      <div><b>${esc(p.work_order_id)} · ${esc(tech?.name || p.technician_id)}</b>
        ${p.reason ? `<p>${esc(p.reason)}</p>` : ''}
        <small>${esc(p.technician_id)} · ${label}</small>
        ${action && assignmentErrors.has(id) ? `<p role="alert">${esc(assignmentErrors.get(id))}</p>` : ''}
      </div>
      ${action ? `<button type="button" class="secondary" data-assignment="${esc(id)}"
        ${disabled ? 'disabled' : ''}>${action}</button>` : ''}</li>`;
  }).join('');
  return `<section class="panel assignments" lang="sk">
    <div class="section-head"><h2>Návrhy od hlasového agenta</h2>
      ${pending.length > 1 ? `<button type="button" class="primary" data-assignment="${esc(pending.join(' '))}"
        ${disabled ? 'disabled' : ''}>Schváliť a odoslať všetky (${pending.length})</button>` : ''}
    </div>
    ${rows ? `<ul aria-live="polite">${rows}</ul>` : '<p>Zatiaľ žiadne návrhy.</p>'}
    ${rows && data.calls_enabled === false ? '<p>Hovory nie sú nakonfigurované.</p>' : ''}
  </section>`;
}

async function sendAssignment(id) {
  // Recheck the approved assignment on retries too, before ringing a worker.
  const proposal = await api('approve_assignment', {proposal_id: id});
  if (proposal.status !== 'approved' || proposal.proposal_id !== id) {
    throw Error('Návrh nebol schválený.');
  }
  if (!proposal.call_id) {
    const response = await fetch('/calls', {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Idempotency-Key': `dispatch-${id}`},
      body: JSON.stringify({
        kind: 'dispatch', work_order_id: proposal.work_order_id, person_id: proposal.technician_id
      })
    });
    if (!response.ok) throw Error(`Hovor sa nepodarilo odoslať (${response.status}). Skúste znova.`);
  }
  assignmentSent.add(id);
}

document.addEventListener('click', async event => {
  const button = event.target.closest('button[data-assignment]');
  if (!button || button.disabled || assignmentBusy.size) return;
  const ids = button.dataset.assignment.split(' ');
  for (const id of ids) {
    assignmentBusy.add(id);
    assignmentErrors.delete(id);
  }
  render();
  for (const id of ids) {
    try {
      await sendAssignment(id);
    } catch (error) {
      assignmentErrors.set(id, error.message);
    } finally {
      assignmentBusy.delete(id);
    }
  }
  await refresh();
  render();
});
