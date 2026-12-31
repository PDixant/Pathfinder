import { useEffect, useLayoutEffect, useState } from "react";
import type { Job } from "../../api";
import { fromRun, withinDay } from "../../format";
import { loadPrefs, savePrefs } from "../../queries";

/** The application rule (P-09), re-exported so the Board can count applications without the status control module. */
export { isApplication } from "../../components/ApplicationStatus";

/** Phase 2 UX completion: the filters that mean the same thing on the Applications List and the Board.
 *  Both views read and write them in `jw.appliedFilters` (the List's existing key), so a search or a closed-posting
 *  choice survives a view switch and a reload. The Board touches only these four fields; the List's other filters
 *  (region, level, fit, ...) stay the List's own. */
export type SharedFilters = { text: string; closed: boolean; repeats: boolean; found: string };

export const APPLICATION_FILTERS = "appliedFilters";
/** Applications show everything by default: closed postings, repeat postings, any time (P-09: every record counts). */
export const SHARED_DEFAULTS: SharedFilters = { text: "", closed: true, repeats: true, found: "" };
export const FOUND_WINDOWS: Record<string, string> = { recent: "Last 5 days", run: "Latest run", day: "Last 24 hours" };

const RECENT_DAYS = 5;

export function searchWords(text: string) {
  return text.toLowerCase().split(/\s+/).filter(Boolean);
}

/** The words a search looks in: the union of what the List and the Board searched before. Stage words only where
 *  the stage differs between rows (Applications), so "new" does not match every row on To review. */
export function searchText(j: Job, withStage: boolean) {
  return [j.title, j.company, ...(j.locations ?? []), j.region ?? "", j.level ?? "", ...(j.stack ?? []),
    withStage ? j.status || "New" : ""].join(" ").toLowerCase();
}

export type SharedContext = {
  /** the job open in the panel stays visible whatever the filters say */
  keep?: string | null;
  lastRun: string | null;
  /** "Last 5 days" applies (not on Interested and Skipped); jobs you worked on (notes, outreach, tailored) stay */
  recentApplies: boolean;
  withStage: boolean;
};

/** One rule for both views, applied before the List renders or cards go to lanes. Names the first filter that hides
 *  the job, or null when it passes, so the List can say how many each one hides. */
export function sharedMiss(j: Job, f: SharedFilters, ctx: SharedContext, words = searchWords(f.text)): "closed" | "repeats" | "date" | "filters" | null {
  const kept = ctx.keep != null && j.key === ctx.keep;
  if (!f.closed && !j.open && !kept) return "closed";
  if (!f.repeats && j.same_as && !kept) return "repeats";
  if (f.found === "recent" && ctx.recentApplies && !kept && !(j.notes || j.outreach || j.tailored)
    && j.found && Date.parse(j.found) < Date.now() - RECENT_DAYS * 86_400_000) return "date";
  if (f.found === "run" && !fromRun(j.found, ctx.lastRun)) return "date";
  if (f.found === "day" && !withinDay(j.found)) return "date";
  if (!words.length) return null;
  const hay = searchText(j, ctx.withStage);
  return words.every((w) => hay.includes(w)) ? null : "filters";
}

export function passesShared(j: Job, f: SharedFilters, ctx: SharedContext, words = searchWords(f.text)): boolean {
  return sharedMiss(j, f, ctx, words) === null;
}

export function sharedActive(f: SharedFilters) {
  return f.text.trim() !== "" || f.closed !== SHARED_DEFAULTS.closed || f.repeats !== SHARED_DEFAULTS.repeats
    || f.found !== SHARED_DEFAULTS.found;
}

/** List filters that have no meaning on the Board, by their List names, when one is set. */
const LIST_ONLY: Record<string, string> = {
  regions: "Region", level: "Level", status: "Stage", outreach: "Outreach", fit: "Fit", workplace: "Workplace",
  only: "Only", company: "Company", score: "Match", scoreMin: "Match", scoreMax: "Match", opened: "Opened",
};

export function listOnlyActive(): string[] {
  const saved = loadPrefs<Record<string, unknown>>(APPLICATION_FILTERS, {});
  return [...new Set(Object.entries(LIST_ONLY).filter(([key]) => {
    const v = saved[key];
    return Array.isArray(v) ? v.length > 0 : typeof v === "number" || Boolean(v); // a match limit of 0 is set
  }).map(([, name]) => name))];
}

/** The Board's copy of the shared filters, saved into the same entry as the List's without touching its other fields. */
function readShared(): SharedFilters {
  const saved = loadPrefs<Partial<SharedFilters>>(APPLICATION_FILTERS, {});
  return {
    text: typeof saved.text === "string" ? saved.text : SHARED_DEFAULTS.text,
    closed: typeof saved.closed === "boolean" ? saved.closed : SHARED_DEFAULTS.closed,
    repeats: typeof saved.repeats === "boolean" ? saved.repeats : SHARED_DEFAULTS.repeats,
    found: typeof saved.found === "string" && (saved.found === "" || saved.found in FOUND_WINDOWS) ? saved.found : SHARED_DEFAULTS.found,
  };
}

/** `view`: the Applications screen stays mounted while the List (its own component) changes the saved filters, so
 *  the Board reads them again whenever the view changes. */
export function useSharedFilters(view: string) {
  const [filters, setFilters] = useState<SharedFilters>(readShared);
  useLayoutEffect(() => {
    const fresh = readShared();
    setFilters((was) => (JSON.stringify(was) === JSON.stringify(fresh) ? was : fresh));
  }, [view]);
  useEffect(() => {
    savePrefs(APPLICATION_FILTERS, { ...loadPrefs<object>(APPLICATION_FILTERS, {}), ...filters });
  }, [filters]);
  const set = (patch: Partial<SharedFilters>) => setFilters((f) => ({ ...f, ...patch }));
  return { filters, set, reset: () => setFilters(SHARED_DEFAULTS) };
}
