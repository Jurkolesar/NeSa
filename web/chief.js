let chiefDraft = '';
let chiefPending = null;
let chiefFocus = false;

const chiefLabels = {
  propose: 'Proposal',
  ring: 'Call',
  reserve: 'Reservation',
  order_part: 'Part order',
  book: 'Outage'
};

function chiefPage() {
  const messages = data.chief || [];
  const lines = messages.map(message => {
    const label = message.role === 'office' ? 'Office' : 'Chief technician';
    const action = message.role === 'chief' ? chiefLabels[message.action] : '';
    return `<article class="chief-line ${message.role === 'office' ? 'office' : 'chief'}">
      <small>${label}${action ? ` · ${esc(action)}` : ''}</small>
      <p>${esc(message.text)}</p></article>`;
  }).join('');
  const pending = chiefPending ? `<article class="chief-line office"><small>Office</small><p>${esc(chiefPending)}</p></article>
    <article class="chief-line chief"><small>Chief technician</small><p>Writing…</p></article>` : '';
  const emptyThread = !messages.length && !chiefPending ? `<p class="muted chief-empty">Ask what is on the board, who should go, or which part to order. The chief uses this workspace and does not approve the climb.</p>` : '';
  return `<section class="panel chief-panel">
    <div class="section-head"><h2>${icon('headset')}Chief technician</h2>
      <span class="muted">${data.paid_enabled ? 'Live board' : 'Reading the board only'}</span></div>
    <div class="chief-prompts">
      <button type="button" data-chief="What is on the board?">What is on the board?</button>
      <button type="button" data-chief="Who should take the open work?">Who should go?</button>
      <button type="button" data-chief="Order the part">Order the part</button>
    </div>
    <div class="chief-thread" role="log">${emptyThread}${lines}${pending}</div>
    <form id="chief">
      <label>Message to the chief
        <textarea name="message" required maxlength="2000" placeholder="Order the insulator, or propose a technician">${esc(chiefDraft)}</textarea>
      </label>
      <button class="primary" ${chiefPending ? 'disabled' : ''}>Send</button>
    </form>
  </section>`;
}

function chiefMounted() {
  if (page !== 'chief') return;
  const thread = document.querySelector('.chief-thread');
  if (thread) thread.scrollTop = thread.scrollHeight;
  if (chiefFocus) {
    document.querySelector('#chief textarea')?.focus();
    chiefFocus = false;
  }
}

async function chiefSend(form) {
  const message = form.elements.message.value.trim();
  if (!message || chiefPending) return;
  chiefDraft = '';
  chiefPending = message;
  chiefFocus = true;
  render();
  try {
    const result = await api('chief', {message});
    chiefPending = null;
    if (result.call_id) notify('Dispatch call is ringing');
    await refresh();
  } catch (error) {
    chiefPending = null;
    chiefDraft = message;
    chiefFocus = true;
    render();
    notify(error.message);
  }
}

document.addEventListener('input', event => {
  if (event.target.matches('#chief textarea')) chiefDraft = event.target.value;
});

document.addEventListener('keydown', event => {
  if (event.key !== 'Enter' || event.shiftKey || !event.target.matches('#chief textarea')) return;
  event.preventDefault();
  event.target.form.requestSubmit();
});

document.addEventListener('submit', event => {
  if (!event.target.matches('#chief')) return;
  event.preventDefault();
  chiefSend(event.target);
});

document.addEventListener('click', event => {
  const button = event.target.closest('[data-chief]');
  if (!button || chiefPending) return;
  const form = document.querySelector('#chief');
  if (!form) return;
  form.elements.message.value = button.dataset.chief;
  chiefDraft = button.dataset.chief;
  form.requestSubmit();
});
