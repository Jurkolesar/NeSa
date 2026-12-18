// The phone page receives calls through backend/ringing.py.
async function callDialog() {
  modal('New call','<p class="detail-body" role="status">Loading contacts…</p>');
  const loading = $('dialog [role=status]');
  const {people} = await api('people');
  if (!dialog.open || !loading.isConnected) return;
  const crew = people.filter(p => p.id !== 'MANAGER');
  const manager = people.find(p => p.id === 'MANAGER');
  const ready = crew.length && data.orders.length;
  modal('New call',`<form id="ring" class="detail-body resource-form">
    <label>Agent<select name="kind">
      <option value="dispatch" ${ready ? '' : 'disabled'}>Dispatcher brief (voice)</option>
      <option value="field" ${ready ? '' : 'disabled'}>Field assistant (video)</option>
      <option value="manager" ${manager ? '' : 'disabled'}>Manager briefing (voice)</option>
    </select></label>
    ${ready ? '' : '<p class="muted">Technician calls require a registered technician and a work order.</p>'}
    <label>Recipient<select name="person_id" required></select></label>
    <label>Work order<select name="work_order_id" required>
      <option value="">Select a work order</option>
      ${data.orders.map(o => `<option value="${esc(o.id)}" ${o.id === $('#call-order')?.value ? 'selected' : ''}>
        ${esc(o.tower_id)} · ${esc(shortOrder(o.id))} · ${names[o.defect]} · ${statuses[o.status]}</option>`).join('')}
    </select></label>
    <label>Note for the agent (optional)<input name="reason"></label>
    <div class="actions"><a class="link" href="/worker.html" target="_blank" rel="noopener">Open phone page ${icon('arrow-right',16)}</a>
      <button class="primary">${icon('phone-call',16)}Ring</button></div>
  </form>`);
  const {kind,person_id,work_order_id} = $('#ring').elements;
  kind.onchange = () => {
    const briefing = kind.value === 'manager';
    work_order_id.disabled = work_order_id.parentElement.hidden = briefing;
    const contacts = briefing ? [manager] : crew;
    person_id.replaceChildren(...contacts.map(p => new Option(p.name,p.id)));
  };
  kind.onchange();
}

async function ringPerson(form) {
  const payload = Object.fromEntries(new FormData(form));
  payload.reason = payload.reason.trim() || undefined;
  const call = await api('ring',payload);
  if (form.isConnected && dialog.open) dialog.close();
  notify(`${call.caller} is ringing ${call.person_name}. They answer on the phone page.`);
}
