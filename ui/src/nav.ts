import type { Summary } from "./api";
import type { Screen } from "./router";

/** Sidebar and crumb labels. The places, then the footer. */
export const NAV = {
  jobs: "Jobs",
  applications: "Applications",
  analytics: "Analytics",
  companies: "Companies",
  setup: "Search setup",
  settings: "Settings",
  account: "Account",
  help: "Help",
  suggest: "Suggest a feature",
  support: "Support Pathfinder",
  how: "How Pathfinder works",
  yourMatches: "To review",
  closeMatches: "Close matches",
  allPostings: "Everything",
  outreach: "Outreach",
  watching: "Watching",
  findMore: "Find more",
  searches: "Searches",
  activity: "Activity",
} as const;

/** Rail state: chosen in the sidebar, or forced while the Jobs panel is open on a window under 1600 px. */
let railChosen = (() => { try { return localStorage.getItem("pf.rail") === "1"; } catch { return false; } })();
let railForced = false;
const railListeners = new Set<() => void>();
export const railState = () => railChosen || railForced;
export const onRailChange = (l: () => void) => { railListeners.add(l); return () => { railListeners.delete(l); }; };
export function setRailChosen(on: boolean) {
  railChosen = on;
  try { localStorage.setItem("pf.rail", on ? "1" : "0"); } catch { /* private window */ }
  railListeners.forEach((l) => l());
}
export function setRailForced(on: boolean) {
  if (railForced === on) return;
  railForced = on;
  railListeners.forEach((l) => l());
}
export const railIsChosen = () => railChosen;

/** The Jobs badge (08 §3.4 and the proposed default for open question 1): the number of jobs new since you last
 *  opened Jobs; a dot when only older jobs are undecided; nothing when the queue is empty. */
export function jobsBadge(summary: Summary | undefined): { count?: number; dot?: boolean; label?: string } {
  const jobs = summary?.jobs;
  if (!jobs) return {};
  const fresh = jobs.new_since_seen ?? 0;
  const toReview = jobs.to_review ?? yourMatchesCount(summary) ?? 0;
  if (fresh > 0) return { count: fresh, label: `${fresh} new since you last looked` };
  if (toReview > 0) return { dot: true, label: `${toReview} earlier jobs to review` };
  return {};
}

/** Jobs badge and Your matches tab. Same default table rows: Applied stays,
 *  closed and folded repeats stay out, Found is the last 5 days. */
export function yourMatchesCount(summary: Summary | undefined): number | undefined {
  if (!summary) return undefined;
  return summary.jobs.your_matches ?? summary.jobs.open_including_applications ?? summary.jobs.matches ?? summary.jobs.open;
}

export function crumbFor(screen: Screen, params: URLSearchParams): string {
  const view = params.get("view");
  const tab = params.get("tab");
  if (screen === "jobs") return `${NAV.jobs} / ${view === "close" ? NAV.closeMatches : view === "all" ? NAV.allPostings : view === "skipped" ? "Skipped" : NAV.yourMatches}`;
  if (screen === "applications") {
    if (view === "board") return `${NAV.applications} / Board`;
    if (view === "outreach") return `${NAV.applications} / ${NAV.outreach}`;
    return `${NAV.applications} / List`;
  }
  if (screen === "companies") {
    const name = tab === "find" ? NAV.findMore : tab === "searches" ? NAV.searches : tab === "activity" ? NAV.activity : NAV.watching;
    return `${NAV.companies} / ${name}`;
  }
  if (screen === "analytics") return NAV.analytics;
  if (screen === "setup") return NAV.setup;
  if (screen === "how") return `${NAV.help} / ${NAV.how}`;
  if (screen === "settings") return NAV.settings;
  if (screen === "account") return NAV.account;
  return NAV.jobs;
}
