import type { Job } from "../../api";

export type Filters = {
  text: string; regions: string[]; level: string; status: string; outreach: string; fit: string; workplace: string;
  only: string; closed: boolean; found: string; repeats: boolean; company: string; score: string; opened: boolean;
  /** Match score out of 100, both ends included. null: no limit. Both apply together with `score` (its word). */
  scoreMin: number | null; scoreMax: number | null;
  /** When the employer posted it (not when Pathfinder found it): a run weeks apart can still find old postings. */
  posted: string;
};
export const NO_FILTERS: Filters = {
  text: "", regions: [], level: "", status: "", outreach: "", fit: "", workplace: "", only: "", closed: false, found: "",
  repeats: false, company: "", score: "", scoreMin: null, scoreMax: null, opened: false, posted: "",
};

export function matchQuality(score: number | null | undefined) {
  if (score == null) return "Weak";
  if (score >= 7) return "Strong";
  if (score >= 4.5) return "Good";
  if (score >= 1.5) return "Fair";
  return "Weak";
}

export function hashFilters(params: URLSearchParams, defaults: Filters): Filters | null {
  const keys = ["company", "region", "level", "fit", "score", "status", "only", "opened", "found", "posted", "q"];
  if (!keys.some((key) => params.get(key))) return null;
  const next = { ...defaults, found: "", closed: true, repeats: true };
  const company = params.get("company");
  const region = params.get("region");
  const level = params.get("level");
  const fit = params.get("fit");
  const score = params.get("score");
  const status = params.get("status");
  const only = params.get("only");
  const found = params.get("found");
  const text = params.get("q");
  if (company) next.company = company;
  if (region) next.regions = [region];
  if (level) next.level = level;
  if (fit) next.fit = fit;
  if (score) next.score = score;
  if (status) next.status = status;
  if (only) next.only = only;
  if (found === "any") next.found = "";
  else if (found && found in FOUND_CHOICES) next.found = found;
  if (text) next.text = text;
  const posted = params.get("posted");
  if (posted && posted in POSTED_CHOICES) next.posted = posted;
  if (params.get("opened") === "1") next.opened = true;
  return next;
}
export const FOUND_CHOICES: Record<string, string> = { recent: "Last 5 days", run: "Latest run", day: "Last 24 hours" };
/** Posted windows, in hours. */
const POSTED_HOURS: Record<string, number> = { day: 24, "3d": 72, week: 168, "2w": 336, month: 720 };
export const POSTED_CHOICES: Record<string, string> = {
  day: "Last 24 hours", "3d": "Last 3 days", week: "Last 7 days", "2w": "Last 14 days", month: "Last 30 days",
};

/** Whether the employer posted the job within the window. A posting with no date is outside every window. A date with
 *  no time (2026-12-21) counts from the start of that local day, so "Last 24 hours" keeps today's and yesterday's. */
export function postedWithin(posted: string | null | undefined, window: string, now = Date.now()): boolean {
  const hours = POSTED_HOURS[window];
  if (!hours) return true;
  if (!posted) return false;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(posted);
  const at = dateOnly ? new Date(`${posted}T00:00:00`).getTime() : Date.parse(posted);
  if (Number.isNaN(at)) return false;
  return now - at <= hours * 3_600_000 + (dateOnly ? 86_400_000 : 0);
}
export const FIT_CHOICES: Record<string, string> = { APPLY: "Apply", STRETCH: "Stretch", SKIP: "Skip", none: "Not scored" };
export const ONLY: Record<string, (j: Job) => boolean> = {
  "With a pay range": (j) => Boolean(j.pay),
  "Where you know someone": (j) => j.connections > 0,
  "No work permit limits": (j) => (j.work_auth ?? []).every((a) => a.status === "meets"),
  "Within your years": (j) => !j.years_over,
  "Relocation help": (j) => j.relocation === true,
  "Fresh (not reposted)": (j) => !j.reposted && !j.long_open,
  "Opened, still marked New": (j) => Boolean(j.opened) && j.status === "New",
};

/** Count the full result once, then look up each visible row's header. Keep only a few group
 *  entries, never a copy of the rows. Rebuild on every table render for date-sensitive rules. */
export function countedGroups<Id extends string, Header>(
  jobs: Job[], classify: (job: Job) => Id, header: (id: Id, count: number) => Header,
) {
  const counts = new Map<Id, number>();
  for (const job of jobs) {
    const id = classify(job);
    counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  const headers = new Map<Id, Header>();
  for (const [id, count] of counts) headers.set(id, header(id, count));
  return (job: Job) => headers.get(classify(job)) ?? null;
}

/** Keep explicit nominations selectable as well as their shared display group. */
export function regionFilter(regions: readonly string[]) {
  const selected = new Set(regions);
  return (region: string) => !selected.size || selected.has(region)
    || ((!region || region === "Nominated") && selected.has("Other places"));
}

/** Update one row or an entire page while retaining off-page picks and selection order. */
export function updatePicks(current: ReadonlySet<string>, keys: readonly string[], checked: boolean) {
  const next = new Set(current);
  for (const key of keys) {
    if (checked) next.add(key);
    else next.delete(key);
  }
  return [...next];
}
