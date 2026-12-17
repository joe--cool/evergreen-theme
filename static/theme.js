const dataElement = document.querySelector('#theme-data');
const theme = JSON.parse(dataElement.textContent);
const preview = document.querySelector('[data-preview]');
const brandTree = document.querySelector('.brand-tree');
const favicon = document.querySelector('[data-theme-icon]');
const publicPage = document.querySelector('[data-public-theme]');
const pageChrome = publicPage && JSON.parse(document.querySelector('#theme-chrome').textContent);
const publicToggle = publicPage && document.querySelector('[data-appearance-toggle]');
const editor = document.querySelector('[data-editor]');
const artworkPicker = editor?.querySelector('[data-artwork-picker]');
const roles = Object.keys(theme.dark);
const initialMode = publicPage?.dataset.appearance ?? editor?.dataset.previewMode ?? 'dark';
let mode = initialMode;

function title(role) {
  return role[0].toUpperCase() + role.slice(1);
}

function renderAppearance() {
  for (const [role, color] of Object.entries(theme[mode])) {
    (publicPage ?? preview).style.setProperty(`--p-${role}`, color);
    brandTree.style.setProperty(`--p-${role}`, color);
    artworkPicker?.style.setProperty(`--p-${role}`, color);
  }
  preview.dataset.appearance = mode;
  if (artworkPicker) artworkPicker.dataset.appearance = mode;
  favicon.href = `data:image/svg+xml,${encodeURIComponent(new XMLSerializer().serializeToString(brandTree))}`;
  if (publicPage) {
    for (const [role, color] of Object.entries(pageChrome[mode])) {
      publicPage.style.setProperty(`--chrome-${role}`, color);
    }
    publicPage.dataset.appearance = mode;
    document.documentElement.dataset.pageAppearance = mode;
    document.querySelector('meta[name="theme-color"]').content = theme[mode].background;
    const next = mode === 'dark' ? 'light' : 'dark';
    const url = new URL(publicToggle.href);
    const label = `Switch to ${next} mode`;
    url.searchParams.set('mode', next);
    publicToggle.href = url.href;
    publicToggle.dataset.nextMode = next;
    publicToggle.setAttribute('aria-label', label);
    publicToggle.title = label;
    for (const icon of publicToggle.querySelectorAll('[data-appearance-icon]')) {
      icon.toggleAttribute('hidden', icon.dataset.appearanceIcon !== next);
    }
  }
  if (editor) editor.dataset.previewMode = mode;
  for (const control of document.querySelectorAll('[data-mode]')) {
    control.setAttribute('aria-pressed', String(control.dataset.mode === mode));
  }
  for (const link of document.querySelectorAll('[data-theme-mode]')) {
    const url = new URL(link.href);
    url.searchParams.set('mode', mode);
    link.href = url.pathname + url.search + url.hash;
  }
  for (const entry of document.querySelectorAll('[data-swatch-role]')) {
    const color = theme[mode][entry.dataset.swatchRole];
    entry.querySelector('i').style.background = color;
    entry.querySelector('code').textContent = color;
  }
}

if (publicToggle) {
  let pendingPreference = Promise.resolve();
  publicToggle.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    mode = publicToggle.dataset.nextMode;
    const action = new URL(publicToggle.href);
    const selected = new URL(action);
    selected.searchParams.delete('remember_appearance');
    selected.hash = location.hash;
    document.documentElement.removeAttribute('data-follow-system-appearance');
    window.history.replaceState(window.history.state, '', selected);
    pendingPreference = pendingPreference.then(() => fetch(action, {
      cache: 'no-store',
      headers: {'X-Evergreen-Appearance': 'store'},
    })).catch(() => {});
    renderAppearance();
  });
  window.addEventListener('popstate', () => {
    const requested = new URLSearchParams(window.location.search).get('mode');
    mode = requested === 'light' || requested === 'dark' ? requested : initialMode;
    renderAppearance();
  });
}

for (const control of document.querySelectorAll('[data-mode]')) {
  control.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    mode = control.dataset.mode;
    const url = new URL(window.location.href);
    url.searchParams.set('mode', mode);
    window.history.replaceState(window.history.state, '', url);
    renderAppearance();
    editor?.dispatchEvent(new Event('appearance'));
  });
}

if (editor) {
  const form = document.querySelector('#theme-settings');
  const status = editor.querySelector('[data-status]');
  const grid = editor.querySelector('[data-palette]');
  const feedback = editor.querySelector('[data-contrast]');
  const origin = editor.querySelector('[data-origin]');
  const palettePanel = grid.closest('section');
  palettePanel.querySelector('[data-studio-js-note]').hidden = true;
  const paletteOptions = palettePanel.querySelector('[data-palette-options]');
  const sampleStatus = editor.querySelector('[data-sample-status]');
  const image = editor.querySelector('[data-sampling-image]');
  const select = editor.querySelector('[data-image-select]');
  const save = editor.querySelector('[data-save]');
  const publicationControl = form.querySelector('[data-publication-control]');
  const publication = form.elements.publication_action;
  const publicationLabels = JSON.parse(editor.dataset.publicationLabels);
  const publicationStates = JSON.parse(editor.dataset.publicationStates);
  const libraryAccents = Array.from(form.querySelectorAll('select[name="library_accents"]'));
  const librarySwatches = Array.from(form.querySelectorAll('[data-library-swatch]'));
  const libraryPrimary = form.querySelector('[data-library-primary]');
  const fields = new Map();
  const hex = /^#[0-9a-f]{6}$/i;
  const directSamples = {dark: new Map(), light: new Map()};
  let active = 'accent';
  let recipe = theme.suggestions.find(matchesDraft);
  let appliedRecipe;
  let dirty = false;

  function matchesDraft(suggestion) {
    return suggestion && ['dark', 'light'].every((appearance) =>
      roles.every((role) => theme[appearance][role] === suggestion[appearance][role]));
  }

  function renderRecipeChoices() {
    const selected = matchesDraft(recipe) && theme.suggestions.includes(recipe)
      ? recipe
      : theme.suggestions.find(matchesDraft);
    for (const button of paletteOptions.querySelectorAll('[data-suggestion]')) {
      button.hidden = false;
      button.setAttribute('aria-pressed', String(theme.suggestions[Number(button.dataset.suggestion)] === selected));
    }
    const swatches = paletteOptions.querySelector('[data-studio-samples]');
    if (swatches) swatches.hidden = false;
  }

  function renderContrast() {
    const colors = theme[mode];
    const isBackground = ['background', 'surface'].includes(active);
    const colorRole = isBackground ? 'foreground' : active;
    const backgroundRole = isBackground ? active : (
      contrast(colors[colorRole], colors.background) <= contrast(colors[colorRole], colors.surface)
        ? 'background' : 'surface'
    );
    const actual = contrast(colors[colorRole], colors[backgroundRole]);
    feedback.textContent = `${title(colorRole)} on ${backgroundRole} · ${actual.toFixed(2)}:1 · ${actual >= 4.5 ? 'Meets' : 'Below'} the 4.5:1 target for normal text`;
  }

  function renderLibraryAccents() {
    libraryPrimary.style.setProperty('--accent-swatch', theme[mode].accent);
    for (const [index, select] of libraryAccents.entries()) {
      const swatch = librarySwatches[index];
      swatch.hidden = !select.value;
      if (select.value) {
        swatch.style.setProperty('--accent-swatch', theme[mode][select.value]);
      }
      for (const option of select.options) {
        option.disabled = Boolean(option.value && libraryAccents.some(
          (other) => other !== select && other.value === option.value
        ));
      }
    }
  }

  function renderActive() {
    renderLibraryAccents();
    for (const [role, field] of fields) field.row.setAttribute('aria-current', String(role === active));
    renderContrast();
    renderRecipeChoices();
    const source = recipe?.role_sources?.[mode]?.[active] ?? recipe?.sources?.[active];
    const provenance = recipe?.role_provenance?.[mode]?.[active] ?? recipe?.provenance?.[active];
    const sampled = directSamples[mode].get(active);
    const roleLabel = title(active);
    if (sampled) {
      origin.textContent = `${roleLabel} · Sampled source color (${sampled}).`;
    } else if (!recipe || theme[mode][active] !== recipe[mode][active]) {
      origin.textContent = '';
    } else if (provenance === 'tonal substitute') {
      origin.textContent = `${roleLabel} · Tone from ${source}. No matching source hue.`;
    } else if (provenance === 'sampled') {
      origin.textContent = `${roleLabel} · Matches sampled color ${source}.`;
    } else if (provenance === 'regional sample' || provenance === 'regional adaptation') {
      const label = provenance === 'regional sample' ? 'Matches a photo region' : 'Adapted from a photo region';
      origin.textContent = `${roleLabel} · ${label} (${source}).`;
    } else if (provenance === 'generated') {
      origin.textContent = `${roleLabel} · Generated for this role.`;
    } else if (source) {
      const label = provenance === 'adapted' ? 'Adapted from' : 'Earlier source swatch';
      origin.textContent = `${roleLabel} · ${label} ${source}.`;
    } else {
      origin.textContent = '';
    }
  }

  function updateColor(role, color, sampled = false) {
    if (!hex.test(color)) return;
    dirty = true;
    active = role;
    theme[mode][role] = color.toLowerCase();
    if (sampled) directSamples[mode].set(role, color);
    else directSamples[mode].delete(role);
    renderAppearance();
    renderActive();
  }

  function refreshInputs() {
    for (const [role, {picker, input}] of fields) {
      picker.value = input.value = theme[mode][role];
    }
    renderActive();
  }

  for (const role of roles) {
    const row = document.createElement('div');
    row.className = 'role-row';
    const target = document.createElement('button');
    target.type = 'button';
    target.className = 'text-button';
    target.textContent = title(role);
    target.setAttribute('aria-label', `Set sampling target to ${role}`);
    target.addEventListener('click', () => {
      active = role;
      renderActive();
    });
    const picker = document.createElement('input');
    picker.type = 'color';
    picker.setAttribute('aria-label', `${title(role)} color picker`);
    const input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 7;
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.setAttribute('aria-label', `${title(role)} hex color`);
    picker.addEventListener('input', () => {
      input.value = picker.value;
      updateColor(role, picker.value);
    });
    input.addEventListener('change', () => {
      if (hex.test(input.value)) {
        updateColor(role, input.value);
      } else {
        status.textContent = 'Enter a six-digit hex color such as #365746.';
      }
      input.value = picker.value = theme[mode][role];
    });
    row.append(target, picker, input);
    grid.append(row);
    fields.set(role, {row, picker, input});
  }

  function applySample(color) {
    updateColor(active, color, true);
    refreshInputs();
    sampleStatus.textContent = `${color} applied to ${active} in ${mode} mode.`;
  }

  palettePanel.addEventListener('click', (event) => {
    const button = event.target.closest('[data-suggestion], [data-sample]');
    if (!button) return;
    if (button.dataset.sample) {
      applySample(button.dataset.sample);
      return;
    }
    const suggestion = theme.suggestions[Number(button.dataset.suggestion)];
    recipe = suggestion;
    appliedRecipe = suggestion;
    theme.dark = {...suggestion.dark};
    theme.light = {...suggestion.light};
    directSamples.dark.clear();
    directSamples.light.clear();
    dirty = true;
    status.textContent = `${suggestion.name} applied to light and dark. Save to keep these colors.`;
    refreshInputs();
    renderAppearance();
  });

  select.addEventListener('change', () => { image.src = select.value; });
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1;
  const pixels = canvas.getContext('2d', {willReadFrequently: true});
  image?.addEventListener('click', (event) => {
    if (!pixels || !image.complete || !image.naturalWidth) return;
    const box = image.getBoundingClientRect();
    const scale = Math.min(box.width / image.naturalWidth, box.height / image.naturalHeight);
    const x = Math.floor((event.clientX - box.left - (box.width - image.naturalWidth * scale) / 2) / scale);
    const y = Math.floor((event.clientY - box.top - (box.height - image.naturalHeight * scale) / 2) / scale);
    if (x < 0 || y < 0 || x >= image.naturalWidth || y >= image.naturalHeight) return;
    pixels.drawImage(image, x, y, 1, 1, 0, 0, 1, 1);
    const rgb = pixels.getImageData(0, 0, 1, 1).data;
    applySample('#' + Array.from(rgb.slice(0, 3), (value) => value.toString(16).padStart(2, '0')).join(''));
  });

  const artwork = form.elements.art;
  artwork.addEventListener('change', () => {
    const selection = Array.from(editor.querySelectorAll('[data-art-option]'))
      .find((option) => option.dataset.artOption === artwork.value);
    if (selection) {
      const currentScene = preview.querySelector('#studio-artwork-scene');
      const scene = selection.content.firstElementChild.cloneNode(true);
      scene.id = currentScene.id;
      currentScene.replaceWith(scene);
      dirty = true;
    }
  });

  form.addEventListener('input', () => {
    dirty = true;
    renderLibraryAccents();
    preview.querySelector('[data-preview-title]').textContent = form.elements.name.value;
  });
  editor.addEventListener('appearance', refreshInputs);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    save.disabled = true;
    status.textContent = 'Saving…';
    const photos = Array.from(form.querySelectorAll('[data-photo]'), (row) => ({
      slug: row.dataset.photo,
      wallpaper: row.querySelector('[data-wallpaper]').checked,
      attribution: row.querySelector('[data-attribution]').value,
    }));
    try {
      const response = await fetch(`/themes/${theme.slug}`, {
        method: 'PATCH',
        headers: {'Content-Type': 'application/json', 'X-CSRF-Token': document.querySelector('meta[name=csrf-token]').content},
        body: JSON.stringify({
          name: form.elements.name.value, description: form.elements.description.value,
          art: form.elements.art.value,
          library_accents: libraryAccents.map((select) => select.value).filter(Boolean),
          ...(publication.value ? {publication_action: publication.value} : {}),
          domain: form.elements.domain.value, photos, dark: theme.dark, light: theme.light,
          ...(theme.source_analysis?.version >= 3 && matchesDraft(appliedRecipe) && theme.suggestions.includes(appliedRecipe)
            ? {palette_recipe: appliedRecipe.name} : {}),
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Could not save theme.');
      appliedRecipe = undefined;
      editor.querySelector('h1').textContent = result.name;
      const visibility = publicationStates[result.publication_status];
      for (const label of editor.querySelectorAll('[data-visibility]')) label.textContent = visibility;
      publication.replaceChildren(new Option('Keep current visibility', ''), ...result.publication_actions.map(
        (action) => new Option(publicationLabels[action], action),
      ));
      publicationControl.hidden = !result.publication_actions.length;
      preview.querySelector('[data-preview-title]').textContent = result.name;
      document.title = result.name + ' · Evergreen Theme Studio';
      status.textContent = {
        draft: 'Saved as a private draft.',
        pending: 'Saved and pending administrator approval.',
        published: 'Saved. Your theme is public.',
      }[result.publication_status];
      dirty = false;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  });
  document.addEventListener('evergreen:before-upload', (event) => {
    if (dirty) event.preventDefault();
  });
  window.addEventListener('beforeunload', (event) => {
    if (dirty) event.preventDefault();
  });
  refreshInputs();
}
renderAppearance();
