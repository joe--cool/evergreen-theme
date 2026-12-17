const siteHeader = document.querySelector('.site-header');
const appearanceToggle = document.querySelector('[data-appearance-toggle]');

if (siteHeader && appearanceToggle) {
  const root = document.documentElement;
  const initialTarget = new URL(appearanceToggle.href);

  function updateHeaderOffset() {
    const height = siteHeader.getBoundingClientRect().height;
    root.style.setProperty('--header-height', `${height}px`);
    const viewportHeight = window.visualViewport?.height ?? window.innerHeight;
    root.toggleAttribute('data-short-header-viewport', viewportHeight < Math.max(390, height * 5));
  }

  function preserveAnchor() {
    const destination = new URL(appearanceToggle.href);
    destination.hash = window.location.hash || initialTarget.hash;
    appearanceToggle.href = destination.href;
  }

  if ('ResizeObserver' in window) new ResizeObserver(updateHeaderOffset).observe(siteHeader);
  window.visualViewport?.addEventListener('resize', updateHeaderOffset);
  window.addEventListener('hashchange', preserveAnchor);
  window.addEventListener('popstate', preserveAnchor);
  for (const event of ['focus', 'pointerdown', 'contextmenu']) {
    appearanceToggle.addEventListener(event, preserveAnchor);
  }
  updateHeaderOffset();
  preserveAnchor();
}

if (appearanceToggle && !document.querySelector('[data-public-theme]')) {
  const root = document.documentElement;
  const status = document.querySelector('[data-appearance-error]');
  const parameter = new URL(appearanceToggle.href).searchParams.has('appearance') ? 'appearance' : 'mode';
  let pending;
  let followedSystem = root.hasAttribute('data-follow-system-appearance');
  let preference = Promise.resolve();

  function setToggle(mode) {
    const label = `Switch to ${mode} mode`;
    const destination = new URL(appearanceToggle.href);
    destination.searchParams.set(parameter, mode);
    appearanceToggle.href = destination.href;
    appearanceToggle.dataset.nextMode = mode;
    appearanceToggle.setAttribute('aria-label', label);
    appearanceToggle.title = label;
    for (const icon of appearanceToggle.querySelectorAll('[data-appearance-icon]')) {
      icon.toggleAttribute('hidden', icon.dataset.appearanceIcon !== mode);
    }
  }

  function targetFor(mode) {
    // Prefer the last chosen file even if its own request has not rendered yet.
    const files = document.querySelector('[data-file-explorer]');
    const disclosure = files?.querySelector('[data-file-disclosure]');
    const pendingFile = disclosure?.open === false ? '' : files?.dataset.pendingFileUrl;
    const url = new URL(pendingFile || location.href);
    url.searchParams.set(parameter, mode);
    const editor = document.querySelector('[data-editor]');
    if (editor) url.searchParams.set('mode', editor.dataset.previewMode);
    url.searchParams.delete('remember_appearance');
    url.searchParams.delete('_scheme');
    url.hash = location.hash;
    return url;
  }

  function refreshRegions(page) {
    for (const current of document.querySelectorAll('[data-appearance-refresh]')) {
      const next = page.querySelector(`[data-appearance-refresh="${current.dataset.appearanceRefresh}"]`);
      if (!next) continue;
      // Design details and form-like examples keep their local open and selected state.
      const controls = next.querySelectorAll('details, select, input[type="radio"]');
      current.querySelectorAll('details, select, input[type="radio"]').forEach((node, index) => {
        const replacement = controls[index];
        if (!replacement || node.tagName !== replacement.tagName) return;
        if (node.matches('details')) replacement.open = node.open;
        else if (node.matches('select')) replacement.selectedIndex = node.selectedIndex;
        else replacement.checked = node.checked;
      });
      current.replaceWith(next);
    }
    for (const attribute of ['href', 'action']) {
      const marker = attribute === 'href' ? 'appearance-link' : 'appearance-action';
      for (const current of document.querySelectorAll(`[data-${marker}]`)) {
        const next = page.querySelector(`[data-${marker}="${current.getAttribute(`data-${marker}`)}"]`);
        if (next) current.setAttribute(attribute, next.getAttribute(attribute));
      }
    }
    const field = document.querySelector('[data-appearance-field]');
    const nextField = page.querySelector('[data-appearance-field]');
    if (field && nextField) {
      field.value = nextField.value;
      field.disabled = nextField.disabled;
    }
  }

  function render(page, mode, url) {
    const scroll = {left: window.scrollX, top: window.scrollY, behavior: 'instant'};
    const target = page.querySelector('[data-appearance-toggle]');
    if (target) appearanceToggle.href = target.getAttribute('href');
    document.body.style.cssText = page.body.style.cssText;
    document.body.dataset.appearance = mode;
    root.dataset.pageAppearance = mode;
    followedSystem = false;
    document.querySelector('meta[name="theme-color"]').content = page.querySelector('meta[name="theme-color"]').content;
    if (!document.querySelector('[data-editor]')) {
      document.querySelector('.brand-tree').replaceWith(page.querySelector('.brand-tree'));
      document.querySelector('[data-theme-icon]').href = page.querySelector('[data-theme-icon]').getAttribute('href');
    }
    refreshRegions(page);
    history.replaceState(history.state, '', url);
    document.dispatchEvent(new CustomEvent('evergreen:appearance', {detail: {page, url}}));
    window.scrollTo(scroll);
  }

  async function switchAppearance(mode) {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    root.removeAttribute('data-follow-system-appearance');
    status.hidden = true;
    appearanceToggle.setAttribute('aria-busy', 'true');
    setToggle(mode === 'light' ? 'dark' : 'light');
    try {
      let url = targetFor(mode);
      for (;;) {
        const response = await fetch(url, {signal: controller.signal, cache: 'no-store', redirect: 'error'});
        if (!response.ok) throw new Error('Appearance unavailable');
        const page = new DOMParser().parseFromString(await response.text(), 'text/html');
        if (pending !== controller) return;
        if (page.documentElement.dataset.pageAppearance !== mode) throw new Error('Appearance response mismatch');
        const current = targetFor(mode);
        if (url.search !== current.search) {
          url = current;
          continue;
        }
        render(page, mode, current);
        const action = new URL(current);
        action.searchParams.set('remember_appearance', '1');
        preference = preference.then(() => fetch(action, {
          cache: 'no-store', headers: {'X-Evergreen-Appearance': 'store'},
        })).catch(() => {});
        break;
      }
    } catch {
      if (pending === controller) {
        status.hidden = false;
        root.toggleAttribute('data-follow-system-appearance', followedSystem);
        setToggle(root.dataset.pageAppearance === 'light' ? 'dark' : 'light');
      }
    } finally {
      if (pending === controller) {
        pending = undefined;
        appearanceToggle.removeAttribute('aria-busy');
      }
    }
  }

  appearanceToggle.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    void switchAppearance(appearanceToggle.dataset.nextMode);
  });
  window.addEventListener('pagehide', () => {
    if (!pending) return;
    pending.abort();
    pending = undefined;
    root.toggleAttribute('data-follow-system-appearance', followedSystem);
    appearanceToggle.removeAttribute('aria-busy');
    setToggle(root.dataset.pageAppearance === 'light' ? 'dark' : 'light');
  });
}
