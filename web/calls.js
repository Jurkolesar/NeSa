// The phone page receives calls through backend/ringing.py.
async function callDialog() {
  modal('New call','<p class="detail-body" role="status">Loading contacts…</p>');
  const loading = dialog.querySelector('[role=status]');
  const {people} = await api('people').catch(error => {
    loading.textContent = error.message;
    return {};
  });
  if (!people || !dialog.open || !loading.isConnected) return;
  const crew = people.filter(p => p.id !== 'MANAGER');
  const manager = people.find(p => p.id === 'MANAGER');
  const active = data.orders.filter(o => !o.weather_stop && ['approved','in_progress'].includes(o.status));
  const dispatch = active.filter(o => o.status === 'approved' && o.dispatch?.dispatch !== 'accepted');
  const field = active.filter(o => o.technician_id && (data.demo || o.dispatch?.dispatch === 'accepted'));
  const selected = $('#call-order')?.value;
  modal('New call',`<form id="ring" class="detail-body resource-form">
    <label>Agent<select name="kind">
      <option value="dispatch" ${crew.length && dispatch.length ? '' : 'disabled'}>Dispatcher brief (voice)</option>
      <option value="field" ${field.length ? '' : 'disabled'}>Field assistant (video)</option>
      <option value="manager" ${manager ? '' : 'disabled'}>Manager briefing (voice)</option>
    </select></label>
    ${crew.length && active.length ? '' : '<p class="muted">Technician calls require a registered technician and an approved order.</p>'}
    <label>Work order<select name="work_order_id" required></select></label>
    <label>Recipient<select name="person_id" required></select></label>
    <label>Note for the agent (optional)<input name="reason"></label>
    <div class="actions"><a class="link" href="#calls" data-action="close">Technician invitations ${icon('arrow-right',16)}</a>
      <button class="primary">${icon('phone-call',16)}Ring</button></div>
  </form>`);
  const {kind,person_id,work_order_id} = $('#ring').elements;
  work_order_id.onchange = () => {
    const order = active.find(o => o.id === work_order_id.value);
    const assigned = kind.value === 'field' || (order?.proposal && !order.dispatch);
    const contacts = kind.value === 'manager' ? [manager] :
      assigned ? crew.filter(p => p.id === order?.technician_id) : crew;
    person_id.replaceChildren(...contacts.map(p => new Option(p.name,p.id)));
    $('#ring button').disabled = !contacts.length;
  };
  kind.onchange = () => {
    const briefing = kind.value === 'manager';
    work_order_id.disabled = work_order_id.parentElement.hidden = briefing;
    const orders = briefing ? [] : kind.value === 'field' ? field : dispatch;
    work_order_id.replaceChildren(...orders.map(o => new Option(
      `${o.tower_id} · ${shortOrder(o.id)} · ${names[o.defect]}`,o.id,false,o.id === selected)));
    work_order_id.onchange();
  };
  kind.onchange();
}

async function ringPerson(form) {
  const payload = Object.fromEntries(new FormData(form));
  payload.reason = payload.reason.trim() || undefined;
  const call = await api('ring',payload);
  if (form.isConnected && dialog.open) dialog.close();
  notify(`${call.caller} is ringing ${call.person_name}.`);
}
