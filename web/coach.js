// Short next-step hints for first-time users and judges. Reads the dashboard data
// that app.js keeps in `data`, shows one bubble, and updates as the flow moves on.
(() => {
  'use strict';
  const KEY = 'elo-coach-off';
  let off = false;
  try { off = localStorage.getItem(KEY) === '1'; } catch {}

  const bubble = document.createElement('aside');
  bubble.className = 'coach';
  bubble.setAttribute('role', 'status');
  bubble.innerHTML = '<p></p><button type="button" aria-label="Hide hints">✕</button>';
  bubble.querySelector('button').addEventListener('click', () => {
    off = true;
    try { localStorage.setItem(KEY, '1'); } catch {}
    bubble.hidden = true;
  });

  function hint() {
    if (typeof data === 'undefined' || !data) return '';
    const orders = data.orders || [];
    const has = s => orders.some(o => s.includes(o.status));
    if (data.role === 'technician') {
      const mine = orders.filter(o => o.technician_id === data.person_id);
      if (!mine.length) return 'Nothing assigned to you yet. The manager assigns a job, then the dispatcher calls you here.';
      if (mine.some(o => o.status === 'approved' && o.dispatch?.dispatch !== 'accepted'))
        return 'The dispatcher will call you here. Answer and say “Yes, I’ll take it.”';
      if (mine.some(o => ['approved', 'in_progress'].includes(o.status)))
        return 'Tap “Call the agent” and point the back camera at the damaged part. Say “done” after each step.';
      return 'Job finished. Switch to Manager in the top-right menu and open Reports.';
    }
    if (!data.findings?.length) return 'Step 1: click “Upload photos or video”, pick a tower and tick paid inspection.';
    if (has(['pending'])) return 'Step 2: open a detection and click “Call me about this”. Say “Give it to Eva”, then “Yes”.';
    if (orders.some(o => o.status === 'approved' && o.dispatch?.dispatch !== 'accepted'))
      return 'Step 3: in the top-right menu choose the technician. The dispatcher calls them in about 15 seconds.';
    if (has(['in_progress']) || orders.some(o => o.dispatch?.dispatch === 'accepted' && o.status === 'approved'))
      return 'Step 4: as the technician, tap “Call the agent” and follow the steps.';
    if (has(['fixed', 'closed'])) return 'Step 5: open Reports to see the repair report.';
    return 'Upload a drone photo to start a new job.';
  }

  function update() {
    if (off) return;
    const text = hint();
    if (!bubble.isConnected && document.body) document.body.append(bubble);
    bubble.hidden = !text;
    const p = bubble.querySelector('p');
    if (text && p.textContent !== text) p.textContent = text;
  }
  setInterval(update, 1500);
  addEventListener('DOMContentLoaded', () => {
    update();
    // Re-check whenever the dashboard redraws, so the hint follows the flow at once.
    const main = document.querySelector('main');
    if (main) new MutationObserver(() => queueMicrotask(update)).observe(main, {childList: true});
  });
})();
