(() => {
  if (typeof window.matchMedia !== 'function') return;
  const root = document.documentElement;
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const systemMode = () => preference.matches ? 'dark' : 'light';
  const scheme = '_scheme';
  const current = new URL(window.location.href);
  let edited = false;

  function renderSystemAppearance() {
    const mode = systemMode();
    if (!root.hasAttribute('data-follow-system-appearance') || edited ||
        root.dataset.pageAppearance === mode) return false;
    const target = new URL(window.location.href);
    if (target.searchParams.get(scheme) === mode) return false;
    target.searchParams.set(scheme, mode);
    root.style.visibility = 'hidden';
    window.setTimeout(() => root.style.removeProperty('visibility'), 2000);
    window.location.replace(target.href);
    return true;
  }

  if (renderSystemAppearance()) return;
  if (current.searchParams.has(scheme)) {
    current.searchParams.delete(scheme);
    window.history.replaceState(window.history.state, '', current);
  }
  function markEdited(event) {
    if (event.target.closest?.('form')) edited = true;
  }
  document.addEventListener('input', markEdited);
  document.addEventListener('change', markEdited);
  if (preference.addEventListener) preference.addEventListener('change', renderSystemAppearance);
  else preference.addListener(renderSystemAppearance);
})();
