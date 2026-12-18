// Manager / technician switch in the header corner. Same login: the office session
// asks the server to act as the chosen technician (X-View-As, or ?as= for the event stream).
(() => {
  'use strict';
  const KEY = 'elo-view';
  let view = '';
  try { view = localStorage.getItem(KEY) || ''; } catch {}
  const plainFetch = window.fetch.bind(window);

  if (view) {
    window.fetch = (input, init = {}) => {
      const url = new URL(typeof input === 'string' ? input : input.url, location.href);
      if (url.origin !== location.origin) return plainFetch(input, init);
      const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
      headers.set('X-View-As', view);
      return plainFetch(input, { ...init, headers });
    };
    const Native = window.EventSource;
    if (Native) {
      window.EventSource = class extends Native {
        constructor(url, options) {
          const u = new URL(url, location.href);
          if (u.origin === location.origin) u.searchParams.set('as', view);
          super(u.href, options);
        }
      };
    }
  }
  document.documentElement.classList.toggle('as-technician', Boolean(view));

  async function mount() {
    const slot = document.querySelector('header .account');
    if (!slot || document.getElementById('view-switch')) return;
    const select = document.createElement('select');
    select.id = 'view-switch';
    select.setAttribute('aria-label', 'Dashboard view');
    select.innerHTML = '<option value="">Manager</option>';
    try {
      // The office dashboard carries the roster; /technicians is for the voice agents' key.
      const r = await plainFetch('/dashboard');
      const { technicians = [] } = await r.json();
      for (const t of technicians) {
        const o = document.createElement('option');
        o.value = t.id;
        o.textContent = `Technician · ${t.name}`;
        select.append(o);
      }
    } catch {}
    select.value = view;
    if (select.value !== view) select.value = '';
    select.addEventListener('change', () => {
      try { select.value ? localStorage.setItem(KEY, select.value) : localStorage.removeItem(KEY); } catch {}
      location.hash = '';
      location.reload();
    });
    slot.prepend(select);
  }
  document.readyState === 'loading' ? addEventListener('DOMContentLoaded', mount) : mount();
})();
