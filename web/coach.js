// Click-by-click tour. Starts at step 1, outlines the one thing to click next with a
// tiny label beside it, and moves on only when that thing is clicked.
(() => {
  'use strict';
  const STEP = 'elo-tour-step';   // new keys: everyone starts again at step 1
  const OFF = 'elo-tour-off';
  const get = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
  const set = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const q = s => document.querySelector(s);

  // [label, how to find the target, event that completes the step]
  const STEPS = [
    ['1 · Upload a drone photo', () => q('[data-action="upload"]'), 'click'],
    ['2 · Open a detection', () => pendingDetection() || q('[data-action="detail"]'), 'click'],
    ['3 · Call me about this', () => q('dialog[open] [data-action="call-manager"]'), 'click'],
    ['4 · Switch to the technician', () => q('#view-switch'), 'change'],
    ['5 · Call the agent', () => q('.crew-call'), 'click'],
    ['6 · Back to Manager', () => q('#view-switch'), 'change'],
    ['7 · See the report', () => q('nav a[href="#reports"]'), 'click'],
  ];
  // Shown on step 5 until the dispatcher call has been accepted.
  const WAIT = ['Wait here · the dispatcher calls you', () => q('.crew-board h1')];

  function pendingDetection() {
    if (typeof data === 'undefined' || !data) return null;
    const pending = new Set((data.orders || []).filter(o => o.status === 'pending')
      .map(o => o.id.replace('WO-', 'F-')));
    return [...document.querySelectorAll('[data-action="detail"]')].find(el => pending.has(el.dataset.id));
  }

  // office.html?tour restarts the tour at step 1.
  if (new URLSearchParams(location.search).has('tour')) { set(STEP, '0'); set(OFF, ''); }
  let index = Math.min(Number(get(STEP, '0')) || 0, STEPS.length);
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
    if (off || index >= STEPS.length) return clear();
    let [label, find, event] = STEPS[index];
    let el = find();
    if (index === 4 && !el) { [label, find] = WAIT; el = find(); event = null; }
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
  addEventListener('DOMContentLoaded', () => {
    update();
    const main = q('main');
    if (main) new MutationObserver(() => queueMicrotask(update)).observe(main, {childList: true});
  });
})();
