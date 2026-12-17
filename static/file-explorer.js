const rootSelector = "[data-file-explorer]";
const initialRoot = document.querySelector(rootSelector);

if (initialRoot) {
  let currentRoot = initialRoot;
  let renderedUrl = new URL(location.href);
  let pending;
  let editor;
  const enhancedRoots = new WeakSet();

  function showStatus(message, visible = false) {
    const status = currentRoot.querySelector("[data-file-status]");
    status.toggleAttribute("data-visible", visible);
    status.textContent = message;
  }

  async function enhanceCode(root) {
    const host = root.querySelector("[data-file-editor]");
    if (!host || enhancedRoots.has(root)) return;
    const canMount = () => currentRoot === root && !host.closest("[data-file-disclosure]:not([open])");
    if (!canMount()) return;
    enhancedRoots.add(root);
    const fallback = host.querySelector("pre");
    const source = fallback.querySelector("code").textContent;
    try {
      const {mountReadOnlyEditor} = await import("./explorer-editor/editor.js");
      if (!canMount()) {
        enhancedRoots.delete(root);
        return;
      }
      const view = await mountReadOnlyEditor(host, source, host.dataset.language, host.dataset.filename, canMount);
      if (!canMount()) {
        view?.destroy();
        enhancedRoots.delete(root);
        return;
      }
      if (view) {
        editor = view;
        fallback.hidden = true;
      }
    } catch {
      // The entire file is already readable and selectable in the native element.
      if (!canMount()) {
        enhancedRoots.delete(root);
        return;
      }
    }
    root.querySelector("[data-file-copy]").hidden = false;
  }

  function updateModeLinks(url, root) {
    for (const link of document.querySelectorAll("[data-explorer-mode]")) {
      const modeUrl = new URL(link.href);
      const format = url.searchParams.has("format") ? root.dataset.selectedFormat : "";
      if (format) modeUrl.searchParams.set("format", format);
      else modeUrl.searchParams.delete("format");
      const file = url.searchParams.has("file") ? root.dataset.selectedFile : null;
      if (file) modeUrl.searchParams.set("file", file);
      else modeUrl.searchParams.delete("file");
      link.href = modeUrl.href;
    }
  }

  function replaceRoot(replacement, url) {
    const previousEditor = editor;
    editor = undefined;
    currentRoot.replaceWith(replacement);
    currentRoot = replacement;
    previousEditor?.destroy();
    renderedUrl = url;
    updateModeLinks(url, replacement);
  }

  async function switchFiles(url, updateHistory, restoreFocus, disclosure) {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    currentRoot.setAttribute("aria-busy", "true");
    currentRoot.dataset.pendingFileUrl = url.href;
    showStatus("");
    try {
      const response = await fetch(url, {
        signal: controller.signal,
        cache: "no-store",
        redirect: "error",
        headers: {
          "X-Evergreen-View": "files",
          "X-Evergreen-System-Appearance": document.documentElement.dataset.pageAppearance,
        },
      });
      if (!response.ok) throw new Error("File preview unavailable");
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      const replacement = html.querySelector(rootSelector);
      if (!replacement) throw new Error("Missing file preview");
      if (controller !== pending || disclosure?.open === false) return;
      replaceRoot(replacement, url);
      if (updateHistory && url.href !== location.href) history.replaceState(history.state, "", url);
      if (restoreFocus) {
        const currentLink = [...replacement.querySelectorAll("[data-file-choice]")]
          .find((link) => link.href === url.href);
        (currentLink || replacement.querySelector("[data-file-choice][aria-current='true']"))?.focus({preventScroll: true});
      }
      requestAnimationFrame(() => {
        if (currentRoot === replacement) {
          const selected = replacement.querySelector("[data-file-editor], .file-explorer-image");
          showStatus(selected ? (selected.dataset.filename || "Wallpaper") + " ready." : "");
        }
      });
      void enhanceCode(replacement);
    } catch (error) {
      if (controller !== pending || error.name === "AbortError" || disclosure?.open === false) return;
      showStatus("Could not open that file. Try again.", true);
      if (!updateHistory) history.replaceState(null, "", renderedUrl);
    } finally {
      if (controller === pending) {
        currentRoot.removeAttribute("aria-busy");
        delete currentRoot.dataset.pendingFileUrl;
        pending = undefined;
      }
    }
  }

  async function copyCode(button) {
    const root = currentRoot;
    const host = root.querySelector("[data-file-editor]");
    const fallback = host.querySelector("pre");
    try {
      await navigator.clipboard.writeText(fallback.querySelector("code").textContent);
      if (currentRoot === root) showStatus("Copied code.", true);
    } catch {
      if (currentRoot !== root) return;
      if (editor) {
        editor.focus();
        editor.dispatch({selection: {anchor: 0, head: editor.state.doc.length}, scrollIntoView: false});
      } else {
        fallback.focus({preventScroll: true});
        const range = document.createRange();
        range.selectNodeContents(fallback);
        const selection = getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
      }
      showStatus("Code selected. Use your device’s copy command.", true);
    }
  }

  document.addEventListener("click", (event) => {
    const copy = event.target.closest("[data-file-copy]");
    if (copy && currentRoot.contains(copy)) {
      void copyCode(copy);
      return;
    }
    const link = event.target.closest("a[data-file-choice]");
    if (!link || !currentRoot.contains(link) || event.defaultPrevented ||
        event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
        link.target && link.target !== "_self") return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || url.pathname !== location.pathname) return;
    event.preventDefault();
    if (link.getAttribute("aria-current") === "true" && url.search === renderedUrl.search) return;
    void switchFiles(url, true, true, link.closest("[data-file-disclosure]"));
  });

  document.addEventListener("evergreen:appearance", ({detail: {page, url}}) => {
    const replacement = page.querySelector(rootSelector);
    if (!replacement) return;
    pending?.abort();
    pending = undefined;
    const disclosure = currentRoot.querySelector("[data-file-disclosure]");
    const nextDisclosure = replacement.querySelector("[data-file-disclosure]");
    if (disclosure && nextDisclosure) nextDisclosure.open = disclosure.open;
    const retainFocus = currentRoot.contains(document.activeElement);
    replaceRoot(replacement, url);
    if (retainFocus) {
      const focused = replacement.querySelector('[data-file-choice][aria-current="true"]');
      (focused || nextDisclosure?.querySelector('summary'))?.focus({preventScroll: true});
    }
    void enhanceCode(replacement);
  });

  window.addEventListener("popstate", () => {
    const url = new URL(location.href);
    if (url.pathname !== renderedUrl.pathname) return;
    if (url.search !== renderedUrl.search) void switchFiles(url, false, true);
    else if (pending) {
      pending.abort();
      pending = undefined;
      currentRoot.removeAttribute("aria-busy");
      delete currentRoot.dataset.pendingFileUrl;
    }
  });

  document.addEventListener("toggle", (event) => {
    const disclosure = event.target;
    if (disclosure.matches("[data-file-disclosure][open]") && currentRoot.contains(disclosure)) {
      void enhanceCode(currentRoot);
    }
  }, true);

  void enhanceCode(currentRoot);
}
