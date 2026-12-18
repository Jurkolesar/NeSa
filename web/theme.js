// Run before styles load so a saved light theme never paints a dark first frame.
(() => {
  const root = document.documentElement;
  const key = 'elostirion-theme';
  const chrome = document.querySelector('meta[name="theme-color"]');
  let toggle;

  function apply(value) {
    const light = value === 'light';
    root.dataset.theme = light ? 'light' : 'dark';
    chrome.content = light ? '#f9f8fe' : '#060508';
    if (!toggle) return;
    toggle.title = root.lang === 'sk'
      ? (light ? 'Prepnúť na tmavý režim' : 'Prepnúť na svetlý režim')
      : (light ? 'Switch to dark theme' : 'Switch to light theme');
    toggle.setAttribute('aria-label', toggle.title);
  }

  try { apply(localStorage.getItem(key)); }
  catch { apply('dark'); }

  document.addEventListener('DOMContentLoaded', () => {
    toggle = document.querySelector('.theme-toggle');
    toggle.innerHTML = `<svg aria-hidden="true" viewBox="0 0 24 24">
      <g class="sun"><circle cx="12" cy="12" r="4"/>
        <path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></g>
      <path class="moon" d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z"/>
    </svg>`;
    apply(root.dataset.theme);
    toggle.hidden = false;
    toggle.addEventListener('click', () => {
      apply(root.dataset.theme === 'light' ? 'dark' : 'light');
      try { localStorage.setItem(key, root.dataset.theme); }
      catch { /* Still allow switching when storage is disabled. */ }
    });
  });
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) apply(event.newValue);
  });
})();
