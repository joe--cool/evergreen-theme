const libraryFilters = document.querySelector('.library-filters');

for (const group of libraryFilters.querySelectorAll('[data-filter-label]')) {
  const summary = group.querySelector('summary');
  const preview = summary.querySelector('.library-filter-preview');
  const clear = group.querySelector('[data-facet-clear]');
  const options = Array.from(group.querySelectorAll('input[type="checkbox"]'), (input) => {
    const label = input.labels[0];
    return {
      input,
      name: label.textContent.trim(),
      swatch: label.querySelector('.library-key'),
    };
  });

  function updatePreview() {
    const selected = options.filter(({input}) => input.checked);
    const names = selected.map(({name}) => name).join(', ') || 'Any';
    const pending = options.some(({input}) => input.checked !== input.defaultChecked);
    summary.setAttribute('aria-label', group.dataset.filterLabel + ': ' + names + (pending ? ' (pending)' : ''));
    preview.replaceChildren(...selected.map(({swatch}) => swatch.cloneNode()));
    if (selected.length < 2) preview.append(names);
    clear.setAttribute('aria-disabled', String(!selected.length));
  }

  clear.hidden = false;
  clear.addEventListener('click', () => {
    for (const {input} of options) input.checked = false;
    updatePreview();
  });
  updatePreview();
  group.addEventListener('change', updatePreview);
  libraryFilters.addEventListener('reset', () => requestAnimationFrame(updatePreview));
}
