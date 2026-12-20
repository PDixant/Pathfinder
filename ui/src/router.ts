import { useSyncExternalStore } from "react";

export type Screen = "dashboard" | "jobs" | "applied" | "postings" | "google" | "close" | "pipeline" | "outreach" | "companies" | "analytics" | "activity" | "settings" | "how";
const SCREENS: Screen[] = ["dashboard", "jobs", "applied", "postings", "google", "close", "pipeline", "outreach", "companies", "analytics", "activity", "settings", "how"];

export type Route = { screen: Screen; params: URLSearchParams };

function parse(): Route {
  const [path, query = ""] = window.location.hash.replace(/^#\/?/, "").split("?");
  const screen = (SCREENS as string[]).includes(path) ? (path as Screen) : "dashboard";
  return { screen, params: new URLSearchParams(query) };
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
    const query = current.params.toString();
    window.location.hash = `#/${current.screen}${query ? `?${query}` : ""}`;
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
  const query = new URLSearchParams(params).toString();
  const next = { screen, params: new URLSearchParams(params) };
  if (sameRoute(current, next)) return;
  if (leaveGuard && !leaveGuard(next)) return;
  skipGuard = true;
  window.location.hash = `#/${screen}${query ? `?${query}` : ""}`;
}
