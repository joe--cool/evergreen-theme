for (const form of document.querySelectorAll('[data-photo-form]')) {
  const photos = form.querySelector('[data-photos]');
  const camera = form.querySelector('[data-camera]');
  const output = form.querySelector('[data-file-list]');
  const cameraLabel = camera.closest('label');
  cameraLabel.hidden = !('DataTransfer' in window && 'ontouchstart' in window);

  function showFiles() {
    const names = Array.from(photos.files, (file) => file.name);
    output.textContent = names.length ? names.join(', ') : 'JPEG, PNG, or WebP.';
  }

  photos.addEventListener('change', showFiles);
  camera.addEventListener('change', () => {
    const selection = new DataTransfer();
    for (const file of [...photos.files, ...camera.files]) selection.items.add(file);
    photos.files = selection.files;
    camera.value = '';
    showFiles();
  });

  const submit = form.querySelector('button[type=submit], button:not([type])');
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    submit.disabled = false;
    showFiles();
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const beforeUpload = new Event('evergreen:before-upload', {cancelable: true});
    if (!document.dispatchEvent(beforeUpload)) {
      output.textContent = 'Save your edits before adding more images.';
      return;
    }
    const body = new FormData(form);
    submit.disabled = true;
    output.textContent = 'Processing your images…';
    try {
      const response = await fetch(form.action, {method: 'POST', body, headers: {Accept: 'application/json'}});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Could not process these images.');
      const destination = new URL(`/themes/${result.slug}`, window.location.origin);
      const appearance = new URL(form.action).searchParams.get('appearance');
      if (appearance) destination.searchParams.set('appearance', appearance);
      window.location.assign(destination);
    } catch (error) {
      output.textContent = error.message;
      submit.disabled = false;
    }
  });
}
