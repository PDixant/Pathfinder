/** Shared focus helpers for layers that cannot be portalled into a Base UI Dialog (they live inside the page layout),
 *  such as the narrow Jobs sheet (B1). Dialogs that can be portalled use components/Modal.tsx instead. */

const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]):not([type='hidden']), select:not([disabled]), "
  + "textarea:not([disabled]), summary, [tabindex]:not([tabindex='-1']), [contenteditable='true']";

/** Every focusable element inside `root` that is visible. */
export function focusables(root: HTMLElement): HTMLElement[] {
  return [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.getClientRects().length > 0 && !el.closest("[inert]"));
}

/** Make everything outside `keep` inert (no focus, no pointer, hidden from assistive technology), walking up to <body>.
 *  Live regions (toasts) and anything already inert are left alone. Returns a function that undoes exactly this. */
export function inertOutside(keep: HTMLElement): () => void {
  const changed: HTMLElement[] = [];
  let node: HTMLElement | null = keep;
  while (node && node !== document.body) {
    const parent: HTMLElement | null = node.parentElement;
    if (!parent) break;
    for (const sibling of parent.children) {
      if (!(sibling instanceof HTMLElement) || sibling === node || sibling.inert) continue;
      if (sibling.classList.contains("toasts") || sibling.matches("script, style, [aria-live]")) continue;
      sibling.inert = true;
      changed.push(sibling);
    }
    node = parent;
  }
  return () => { for (const el of changed) el.inert = false; };
}

/** Keep Tab and Shift+Tab inside `root`. Returns the keydown handler to attach while the layer is modal. */
export function trapTab(root: HTMLElement) {
  return (e: KeyboardEvent) => {
    if (e.key !== "Tab" || e.defaultPrevented) return;
    const items = focusables(root);
    if (!items.length) { e.preventDefault(); root.focus({ preventScroll: true }); return; }
    const first = items[0], last = items[items.length - 1];
    const active = document.activeElement as HTMLElement | null;
    const inside = Boolean(active && root.contains(active));
    if (e.shiftKey && (!inside || active === first || active === root)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (!inside || active === last)) { e.preventDefault(); first.focus(); }
  };
}
