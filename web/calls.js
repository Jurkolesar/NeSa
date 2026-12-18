// Office "Call" panel: ring a technician or the manager; a Mazed agent joins the call.
// The person answers on /worker.html (phone) — see backend/ringing.py.
{
  const KINDS = [
    ['dispatch', 'Dispatcher brief (voice)'],
    ['field', 'Field assistant (video)'],
    ['manager', 'Manager briefing (voice)'],
  ];
  const el = (tag, props = {}, kids = []) => {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...kids);
    return node;
  };

  const css = document.createElement('style');
  css.textContent = `
  .callfab{position:fixed;right:max(16px,2vw);bottom:max(16px,2vw);z-index:40;min-height:48px;padding:0 22px;border-radius:999px;border:0;background:#9b6bff;color:#fff;font:600 16px/1 inherit;box-shadow:0 8px 24px #0006;cursor:pointer}
  .callpanel{position:fixed;right:max(16px,2vw);bottom:calc(max(16px,2vw) + 60px);z-index:40;width:min(360px,calc(100vw - 32px));background:#15111d;color:#f4f1fa;border:1px solid #2a2238;border-radius:16px;padding:18px;display:grid;gap:12px;box-shadow:0 16px 40px #0008}
  .callpanel[hidden]{display:none}
  .callpanel label{display:grid;gap:4px;font-size:14px;color:#a79fb8}
  .callpanel select,.callpanel input{font:inherit;font-size:16px;color:inherit;background:#0e0b14;border:1px solid #2a2238;border-radius:10px;padding:10px;min-height:44px}
  .callpanel button{min-height:44px;border-radius:999px;border:0;background:#9b6bff;color:#fff;font:600 16px/1 inherit;cursor:pointer}
  .callpanel p{margin:0;font-size:14px;color:#a79fb8}
  .callpanel a{color:#c6aaff}
  .callpanel [role=status]{color:#f4f1fa}
  @media(min-width:641px){
    body:has(.assignments) .callpanel{position:static;margin:16px auto}
  }
  @media(max-width:640px){
    .callpanel{position:static;width:auto;margin:16px;scroll-margin-top:96px}
    .callpanel select,.callpanel input{min-width:0;width:100%}
    .callpanel label{min-width:0}
  }`;
  document.head.append(css);

  const fab = el('button', { className: 'callfab', type: 'button', textContent: 'Call' });
  const panel = el('div', { className: 'callpanel', id:'quick-call', hidden: true });
  fab.setAttribute('aria-controls',panel.id);
  const toggle = open => {
    panel.hidden = !open;
    fab.setAttribute('aria-expanded', String(open));
    fab.textContent = open ? 'Close' : 'Call';
    if (open && getComputedStyle(panel).position==='static') panel.scrollIntoView();
  };
  toggle(false);
  const who = el('select', { id: 'call-who' });
  const kind = el('select', { id: 'call-kind' });
  const order = el('select', { id: 'quick-call-order' });
  const reason = el('input', { id: 'call-reason', placeholder: 'Optional note for the agent' });
  const go = el('button', { type: 'button', textContent: 'Ring' });
  const status = el('p', { role: 'status' });
  panel.append(
    el('strong', { textContent: 'Call with a Mazed agent' }),
    el('label', {}, ['Who', who]),
    el('label', {}, ['Agent', kind]),
    el('label', {}, ['Work order', order]),
    el('label', {}, ['Note', reason]),
    go, status,
    el('p', {}, ['Send a private technician invitation first in ', el('a', { href: '#calls', textContent: 'Field calls', onclick:()=>toggle(false) })]),
  );
  for (const [v, t] of KINDS) kind.append(el('option', { value: v, textContent: t }));

  async function api(path, body) {
    const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Request failed (' + r.status + ')');
    return data;
  }

  async function fill() {
    const [{ people }, dash] = await Promise.all([api('/people'), api('/dashboard')]);
    const keep = [who.value, order.value];
    who.replaceChildren(...people.map(p => el('option', { value: p.id, textContent: p.name })));
    order.replaceChildren(el('option', { value: '', textContent: 'None (manager briefing)' }),
      ...dash.orders.map(o => el('option', { value: o.id, textContent: `${o.id} · ${o.tower_id} · ${o.defect} · ${o.status}` })));
    if (keep[0]) who.value = keep[0];
    if (keep[1]) order.value = keep[1];
  }

  kind.addEventListener('change', () => {
    if (kind.value === 'manager') { who.value = 'MANAGER'; order.value = ''; }
    else if (who.value==='MANAGER') who.selectedIndex = 0;
  });

  fab.addEventListener('click', async () => {
    toggle(panel.hidden);
    if (!panel.hidden) { status.textContent = ''; try { await fill(); } catch (e) { status.textContent = e.message; } }
  });

  go.addEventListener('click', async () => {
    go.disabled = true; status.textContent = 'Ringing…';
    try {
      const body = { kind: kind.value, person_id: who.value };
      if (order.value) body.work_order_id = order.value;
      if (reason.value.trim()) body.reason = reason.value.trim();
      const call = await api('/ring', body);
      status.textContent = `${call.caller} is ringing ${call.person_name}.`;
    } catch (e) { status.textContent = e.message; }
    go.disabled = false;
  });

  addEventListener('hashchange', () => toggle(false));
  addEventListener('DOMContentLoaded', () => {
    document.body.append(fab);
    document.querySelector('main').before(panel);
  });
}
