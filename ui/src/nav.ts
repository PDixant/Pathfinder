import type { Summary } from "./api";
import type { Screen } from "./router";

/** Sidebar and crumb labels. Look-back names live here so a rename is one line. */
export const NAV = {
  today: "Today",
  jobs: "Jobs",
  google: "Found on Google",
  applications: "Applications",
  outreach: "Outreach",
  companies: "Companies",
  settings: "Settings",
  lookBack: "Look back",
  postings: "All saved postings",
  stats: "Stats",
  statsAnalytics: "Analytics",
  statsActivity: "Run log",
  how: "How Pathfinder works",
  yourMatches: "Your matches",
  closeMatches: "Close matches",
} as const;

/** Jobs badge and Your matches tab. Same default table rows: Applied stays,
 *  closed and folded repeats stay out, Found is the last 5 days. */
export function yourMatchesCount(summary: Summary | undefined): number | undefined {
  if (!summary) return undefined;
  return summary.jobs.your_matches ?? summary.jobs.open_including_applications ?? summary.jobs.matches ?? summary.jobs.open;
}

export function crumbFor(screen: Screen, params: URLSearchParams): string {
  if (screen === "jobs") return `${NAV.jobs} / ${NAV.yourMatches}`;
  if (screen === "close") return `${NAV.jobs} / ${NAV.closeMatches}`;
  if (screen === "google") return NAV.google;
  if (screen === "postings") return NAV.postings;
  if (screen === "analytics") return `${NAV.stats} / ${NAV.statsAnalytics}`;
  if (screen === "activity") return `${NAV.stats} / ${NAV.statsActivity}`;
  if (screen === "pipeline" || screen === "applied") {
    if (screen === "applied" || params.get("view") === "list") return `${NAV.applications} / List`;
    if (params.get("view") === "followups") return `${NAV.applications} / Follow-ups`;
    return `${NAV.applications} / Board`;
  }
  if (screen === "how") return `Help / ${NAV.how}`; // R2-26: the crumb names the Help menu it came from
  if (screen === "dashboard") return NAV.today;
  if (screen === "outreach") return NAV.outreach;
  if (screen === "companies") return NAV.companies;
  if (screen === "settings") return NAV.settings;
  return NAV.today;
}
