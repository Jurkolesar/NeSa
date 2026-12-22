// Click-by-click tour. Starts at step 1, outlines the one thing to click next with a
// tiny label beside it, and moves on only when that thing is clicked.
(() => {
  'use strict';
  const STEP = 'elo-tour2-step';  // new keys: everyone starts again at step 1
  const OFF = 'elo-tour2-off';
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
  const set = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const q = s => document.querySelector(s);
  const ringing = () => q('[data-phone="accept"]');

  // [label, target, event that completes the step, label and target while waiting]
  const STEPS = [
    ['1 · Upload a drone photo', () => q('[data-action="upload"]'), 'click'],
    ['2 · Use our sample photo', () => q('#use-sample'), 'click'],
    ['3 · Pick a tower', () => q('#upload select[name="tower_id"]'), 'change'],
    ['4 · Start inspection', () => q('#upload .actions .primary'), 'click'],
    ['5 · Answer the manager call', ringing, 'click',
      ['Grok is inspecting · the agent will call you', () => q('.progress') || q('main h1')]],
    ['6 · After the call, switch to the technician', () => q('#view-switch'), 'change'],
    ['7 · Answer the dispatcher', ringing, 'click',
      ['The dispatcher calls you here', () => q('.crew-board h1') || q('main h1')]],
    ['8 · Call the agent', () => q('.crew-call'), 'click',
      ['Wait until the job is yours', () => q('.crew-board h1') || q('main h1')]],
    ['9 · Done · back to Manager', () => q('#view-switch'), 'change'],
    ['10 · See the report', () => q('nav a[href="#reports"]'), 'click'],
  ];

  function pendingDetection() {
    if (typeof data === 'undefined' || !data) return null;
    const pending = new Set((data.orders || []).filter(o => o.status === 'pending')
      .map(o => o.id.replace('WO-', 'F-')));
    return [...document.querySelectorAll('[data-action="detail"]')].find(el => pending.has(el.dataset.id));
  }

  // office.html?tour restarts the tour at step 1.
  if (new URLSearchParams(location.search).has('tour')) { set(STEP, '0'); set(OFF, ''); }
  let index = Math.min(Number(get(STEP, '0')) || 0, STEPS.length);
  const crew = document.body.classList.contains('crew');
  if (crew && (index < 6 || index > 8)) return;
  let off = get(OFF, '') === '1';
  let target = null, armed = null;

  const tip = document.createElement('div');
  tip.className = 'coach-tip';
  tip.innerHTML = '<span></span><button type="button" aria-label="Hide hints">✕</button>';
  tip.querySelector('button').addEventListener('click', () => { off = true; set(OFF, '1'); clear(); });

  function clear() {
    target?.classList.remove('coach-target');
    if (target && armed) target.removeEventListener(armed, advance, true);
    target = armed = null;
    tip.remove();
  }

  function advance() {
    index += 1;
    set(STEP, String(index));
    if (index >= STEPS.length) { set(OFF, '1'); off = true; }
    // Let the click do its work first, then point at the next thing.
    setTimeout(update, 300);
  }

  function place() {
    if (!target || !tip.isConnected) return;
    const r = target.getBoundingClientRect();
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let top = r.bottom + 10;
    if (top + h > innerHeight - 8) top = r.top - h - 10;
    tip.style.top = `${Math.max(8, top)}px`;
    tip.style.left = `${Math.max(8, Math.min(r.left + r.width / 2 - w / 2, innerWidth - w - 8))}px`;
  }

  function update() {
    if (crew && !q('#view-switch')) return clear();
    if (off || index >= STEPS.length) return clear();
    let [label, find, event, wait] = STEPS[index];
    let el = find();
    if (!el && wait) { [label, find] = wait; el = find(); event = null; }
    if (!el || el.offsetParent === null) return clear();
    if (el !== target || armed !== event) {
      clear();
      target = el;
      target.classList.add('coach-target');
      if (event) { target.addEventListener(event, advance, {capture: true, once: true}); armed = event; }
    }
    const host = el.closest('dialog') || document.body;
    if (tip.parentNode !== host) host.append(tip);
    const span = tip.querySelector('span');
    if (span.textContent !== label) span.textContent = label;
    place();
  }

  setInterval(update, 800);
  addEventListener('scroll', place, true);
  addEventListener('resize', place);
  function restart() {
    clear();
    index = 0;
    off = false;
    set(STEP, '0');
    set(OFF, '');
    if (q('dialog[open]')) q('dialog[open]').close();
    location.hash = '';
    setTimeout(update, 200);
  }

  addEventListener('DOMContentLoaded', () => {
    // A small header button that puts the tour back on step 1 at any time.
    const slot = q('header .account');
    if (!crew && slot && !q('#tour-restart')) {
      const b = document.createElement('button');
      b.id = 'tour-restart';
      b.type = 'button';
      b.className = 'tour-restart';
      b.textContent = 'Restart tour';
      b.addEventListener('click', restart);
      slot.prepend(b);
    }
    update();
    const main = q('main');
    if (main) new MutationObserver(() => queueMicrotask(update)).observe(main, {childList: true});
  });
})();
