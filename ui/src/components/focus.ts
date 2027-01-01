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
    // A dialog opened from this layer (Message, a consent question) is on top and keeps Tab to itself.
    if ([...document.querySelectorAll("[aria-modal='true']")].some((d) => d !== root && !root.contains(d) && !d.contains(root))) return;
    const items = focusables(root);
    if (!items.length) { e.preventDefault(); root.focus({ preventScroll: true }); return; }
    const first = items[0], last = items[items.length - 1];
    const active = document.activeElement as HTMLElement | null;
    const inside = Boolean(active && root.contains(active));
    if (e.shiftKey && (!inside || active === first || active === root)) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && (!inside || active === last)) { e.preventDefault(); first.focus(); }
  };
}

/** An answer that arrives late can redraw the control that has focus: Find recruiter, for one, is another element once
 *  the page knows that no Hunter key is set up. The browser then drops focus to the page. Give it to the same control in its
 *  new form (same words), or to `root` when there is none, never to a neighbour that does something else. */
export function keepFocusInside(root: HTMLElement): () => void {
  let held: HTMLElement | null = null;
  const words = (el: HTMLElement) => (el.textContent ?? "").trim();
  const onIn = (e: FocusEvent) => { held = e.target as HTMLElement; };
  // Leaving on purpose (a click beside the controls) is not a loss. A removed control is no longer connected by then.
  const onOut = (e: FocusEvent) => {
    const left = e.target as HTMLElement;
    window.setTimeout(() => { if (held === left && left.isConnected && document.activeElement !== left) held = null; });
  };
  const watch = new MutationObserver(() => {
    if (!held || held.isConnected) return;
    const lost = held;
    held = null;
    if (document.activeElement && document.activeElement !== document.body) return;
    const same = words(lost) ? focusables(root).find((el) => el.tagName === lost.tagName && words(el) === words(lost)) : null;
    (same ?? root).focus({ preventScroll: true });
  });
  if (document.activeElement instanceof HTMLElement && root.contains(document.activeElement)) held = document.activeElement;
  root.addEventListener("focusin", onIn);
  root.addEventListener("focusout", onOut);
  watch.observe(root, { childList: true, subtree: true });
  return () => {
    watch.disconnect();
    root.removeEventListener("focusin", onIn);
    root.removeEventListener("focusout", onOut);
  };
}

/** B2: one guard for single-key shortcuts. A shortcut does nothing when the person is typing (text fields, selects,
 *  contenteditable, IME composition), holds a modifier, repeats a key, another handler already took the key, or an
 *  overlay is open (a modal dialog, a menu, a listbox, a popover). Escape is not routed through here: each layer
 *  handles its own Escape. */
export function shortcutBlocked(e: KeyboardEvent): boolean {
  if (e.defaultPrevented || e.isComposing || e.keyCode === 229) return true;
  if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return true;
  const target = e.target instanceof HTMLElement ? e.target : null;
  if (target) {
    if (target.isContentEditable || target.closest("[contenteditable='true'], [contenteditable='']")) return true;
    const tag = target.tagName;
    if (tag === "TEXTAREA" || tag === "SELECT") return true;
    if (tag === "INPUT") {
      const type = (target as HTMLInputElement).type;
      if (!["checkbox", "radio", "button", "submit", "reset", "range", "color", "file"].includes(type)) return true;
    }
    if (target.closest("[role='dialog'], [role='alertdialog'], [role='menu'], [role='listbox'], .popover, .application-status-popover")) return true;
  }
  if (document.querySelector("[aria-modal='true'], [role='menu'], .application-status-popover")) return true;
  return false;
}
