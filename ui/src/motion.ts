/** Phase 2 P0-2 (A-04, M-06): motion-safe scrolling.
 *  The preference is read at the moment of the scroll, so changing it while the app is open applies at once.
 *  "navigate": a deliberate jump to another section; smooth unless the person asked for reduced motion.
 *  "instant": fast review, paging and focus correction; never animated. */
export type ScrollIntent = "navigate" | "instant";

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function scrollBehavior(intent: ScrollIntent = "navigate"): ScrollBehavior {
  // "auto" is instant here: the app's scroll containers no longer set scroll-behavior: smooth in CSS.
  return intent === "navigate" && !prefersReducedMotion() ? "smooth" : "auto";
}

export function scrollToElement(el: Element | null | undefined,
  { block = "start", intent = "navigate" }: { block?: ScrollLogicalPosition; intent?: ScrollIntent } = {}) {
  el?.scrollIntoView({ block, behavior: scrollBehavior(intent) });
}

export function scrollToId(id: string, options?: { block?: ScrollLogicalPosition; intent?: ScrollIntent }) {
  if (typeof document === "undefined") return;
  scrollToElement(document.getElementById(id), options);
}
