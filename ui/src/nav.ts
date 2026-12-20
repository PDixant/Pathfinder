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
  statsActivity: "Activity",
  how: "How Pathfinder works",
  yourMatches: "Your matches",
  closeMatches: "Close matches",
} as const;

/** Jobs badge and Your matches tab. Applied rows stay on that table, so this uses
 *  open_including_applications. The default table also keeps Last 5 days and folds
 *  repeats, and no summary field is that filtered row count. */
export function yourMatchesCount(summary: Summary | undefined): number | undefined {
  if (!summary) return undefined;
  return summary.jobs.open_including_applications ?? summary.jobs.matches ?? summary.jobs.open;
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
  if (screen === "how") return NAV.how;
  if (screen === "dashboard") return NAV.today;
  if (screen === "outreach") return NAV.outreach;
  if (screen === "companies") return NAV.companies;
  if (screen === "settings") return NAV.settings;
  return NAV.today;
}
