/* Scale tall vertical Mermaid diagrams so they fit comfortably in one viewport.
 * MkDocs Material renders Mermaid SVGs inside a closed Shadow DOM, so light-DOM
 * CSS cannot target the inner <svg>; applying `zoom` on the host <div class="mermaid">
 * scales only tall diagrams while leaving compact horizontal diagrams untouched.
 */
(() => {
  const MAX_HEIGHT_PX = 520;
  const MIN_ZOOM = 0.58;

  function fitDiagram(el) {
    if (el.dataset.mermaidFitted === "1") return;
    const height = el.offsetHeight;
    if (!height) return;
    el.dataset.mermaidFitted = "1";
    if (height > MAX_HEIGHT_PX) {
      const scale = Math.max(MIN_ZOOM, MAX_HEIGHT_PX / height);
      el.style.zoom = scale.toFixed(3);
    }
  }

  function scan(root) {
    if (!root) return;
    if (root instanceof HTMLElement && root.matches("div.mermaid")) {
      requestAnimationFrame(() => fitDiagram(root));
      return;
    }
    if (root.querySelectorAll) {
      root.querySelectorAll("div.mermaid").forEach((el) => {
        requestAnimationFrame(() => fitDiagram(el));
      });
    }
  }

  function startObserver() {
    scan(document);
    const observer = new MutationObserver((mutations) => {
      for (const mutation of mutations) {
        for (const node of mutation.addedNodes) {
          if (node.nodeType === Node.ELEMENT_NODE) {
            scan(node);
          }
        }
      }
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startObserver, { once: true });
  } else {
    startObserver();
  }
})();
