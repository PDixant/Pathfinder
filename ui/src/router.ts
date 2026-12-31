import { useSyncExternalStore } from "react";

/** The places in the sidebar (Dec 2026 redesign; Analytics is its own place again) plus the footer. Older names still parse and are redirected by canonical(). */
export type Place = "jobs" | "applications" | "analytics" | "companies" | "setup" | "settings" | "account" | "how";
type Legacy = "dashboard" | "applied" | "postings" | "google" | "close" | "pipeline" | "outreach" | "activity";
export type Screen = Place | Legacy;
const SCREENS: Screen[] = ["jobs", "applications", "analytics", "companies", "setup", "settings", "account", "how",
  "dashboard", "applied", "postings", "google", "close", "pipeline", "outreach", "activity"];

export type Route = { screen: Place; params: URLSearchParams };

/** Old hashes and old go() targets land on the new places (08 §4, 03 §4 with Companies keeping #/companies).
 *  Every other parameter is carried over, so deep links such as ?job=, ?c= and ?found= keep working. */
export function canonical(screen: Screen, params: URLSearchParams): Route {
  const p = new URLSearchParams(params);
  const to = (place: Place, extra: Record<string, string> = {}, drop: string[] = []) => {
    for (const k of drop) p.delete(k);
    for (const [k, v] of Object.entries(extra)) p.set(k, v);
    return { screen: place, params: p };
  };
  switch (screen) {
    case "dashboard": return to("jobs");
    case "jobs":
      if (p.get("view") === "interested") return to("applications", { view: "list", group: "interested" });
      return { screen, params: p };
    case "close": return to("jobs", { view: "close" });
    case "postings": return to("jobs", { view: "all" });
    case "google": return to("companies", { tab: "searches" });
    case "activity": return to("companies", { tab: "activity" });
    case "outreach": return to("applications", { view: "outreach" });
    case "applied": return to("applications", { view: "list" });
    case "pipeline": {
      const view = p.get("view");
      if (view === "followups") return to("applications", { view: "list", group: "needs-you" });
      return to("applications", { view: view === "list" ? "list" : "board" });
    }
    case "settings": {
      const tab = p.get("tab") ?? p.get("section");
      // A2: ?tab=<category>&section=<section-id> opens a section; Settings validates both against its inventory.
      // Legacy: ?section=<category> alone still names a category, and the old Keys and Claude tabs open their sections.
      if (tab === "jobs") return to("setup", {}, p.get("tab") === "jobs" ? ["tab"] : ["tab", "section"]);
      if (tab === "keys" || tab === "claude") return to("settings", { tab: "connections", section: tab === "keys" ? "sec-keys" : "sec-claude" });
      return to("settings");
    }
    case "applications": {
      if (p.get("view") === "stats") return to("analytics", {}, ["view"]); // it was an Applications tab in 1.10.0
      // A4: List first, then whichever of List and Board you used last.
      if (!p.get("view") && !p.get("group")) {
        let last = "list";
        try { last = localStorage.getItem("pf.applicationsView") === "board" ? "board" : "list"; } catch { /* private window */ }
        return to("applications", { view: last });
      }
      return { screen, params: p };
    }
    default: return { screen, params: p };
  }
}

function parse(): Route {
  const [path, query = ""] = window.location.hash.replace(/^#\/?/, "").split("?");
  const screen: Screen = (SCREENS as string[]).includes(path) ? (path as Screen) : "jobs";
  const next = canonical(screen, new URLSearchParams(query));
  const hash = hashFor(next);
  if (hash !== window.location.hash && window.location.hash !== "") {
    window.history.replaceState(window.history.state, "", hash); // the old address is not kept in history
  }
  return next;
}

function hashFor(route: Route) {
  const query = route.params.toString();
  return `#/${route.screen}${query ? `?${query}` : ""}`;
}

let current = parse();
const listeners = new Set<() => void>();
let leaveGuard: ((next: Route) => boolean) | null = null;
let skipGuard = false;

function sameRoute(a: Route, b: Route) {
  return a.screen === b.screen && a.params.toString() === b.params.toString();
}

function applyRoute(next: Route) {
  current = next;
  listeners.forEach((l) => l());
}

/** Settings sets this while a draft is unsaved. Return false to stay on the current screen. */
export function setLeaveGuard(guard: ((next: Route) => boolean) | null) {
  leaveGuard = guard;
}

window.addEventListener("hashchange", () => {
  const next = parse();
  if (!skipGuard && leaveGuard && !sameRoute(current, next) && !leaveGuard(next)) {
    skipGuard = true;
    window.location.hash = hashFor(current);
    return;
  }
  skipGuard = false;
  applyRoute(next);
});

export function useRoute(): Route {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => current,
  );
}

export function go(screen: Screen, params: Record<string, string> = {}) {
  const next = canonical(screen, new URLSearchParams(params));
  if (sameRoute(current, next)) return;
  if (leaveGuard && !leaveGuard(next)) return;
  skipGuard = true;
  window.location.hash = hashFor(next);
}
