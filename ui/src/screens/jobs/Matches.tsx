import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { shortcutBlocked } from "../../components/focus";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, logOpen, send, type Job, type JobDetailsData, type JobEdit, type Meta, type Tailored } from "../../api";
import { ActiveFilterStrip, type FilterChip } from "../../components/ActiveFilterStrip";
import { Empty, ErrorNote, External, Icon, LineProgress, PillSelect, QuickView, SearchInput } from "../../components/bits";
import { BlockedAction } from "../../components/BlockedAction";
import { useClaudeConsent } from "../../components/ClaudeConsent";
import { LookingUp, MessageDialog, PickBar, RecruiterCell } from "../../components/Recruiter";
import { FitBadge, flagText, Flags, MatchCell, matchScore, WORKPLACES } from "../../components/Fit";
import { cleanRange, inRange, rangeLabel, ScoreRange } from "./ScoreRange";
import { toast, useLatestRun } from "../../live";
import { convertMany, convertOne, convertProgressLabel, useConvert } from "../../convert";
import { AppColumnDef, Table, TableSkeleton } from "../../components/Table";
import { ago, formatCompactPay, foundAt, foundShort, FOUND_GROUPS, foundGroup, fromRun, n, postedAge, when } from "../../format";
import { justInterested, loadPrefs, savePrefs, useEditJob, useJobs, useMeta, useSummary } from "../../queries";
import { columnsFor, DECIDE_COMPACT, fitColumns, useJobsGeometry } from "./layout";
import { go, useRoute } from "../../router";
import { useRunActions } from "../../components/RunControls";
import { APPLICATION_STATUSES, ApplicationStatus, isApplication } from "../../components/ApplicationStatus";
import { Kbd } from "../../components/ui/kbd";
import { useMediaQuery } from "../../hooks/use-media-query";
import { Menu, MenuCheckboxItem, MenuPopup, MenuTrigger } from "../../components/ui/menu";
import { Popover, PopoverPopup, PopoverTrigger } from "../../components/ui/popover";
import { SegmentedControl, SegmentedControlItem } from "../../components/ui/segmented-control";
import { searchText, searchWords, sharedMiss } from "../applications/filters";
import { byNextDate, nextLabel, useNextDates, type NextDate } from "./nextDate";
import { JobDetails, ScoreUnscored, useAi } from "./JobDetails";
import { openWebUrl } from "../../weblinks";

// ------------------------------------------------------------------ your matches

/** How the List is ordered, in words, under its count (Phase 2 UX completion). */
const ORDER_NOTES: Record<"match" | "found" | "fit" | "next", string> = {
  found: "Newest found first",
  match: "Highest match score first",
  fit: "Highest AI fit score first",
  next: "Follow-ups due first (most overdue first), then coming up (soonest first), then no date",
};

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

function matchQuality(score: number | null | undefined) {
  if (score == null) return "Weak";
  if (score >= 7) return "Strong";
  if (score >= 4.5) return "Good";
  if (score >= 1.5) return "Fair";
  return "Weak";
}

function hashFilters(params: URLSearchParams, defaults: Filters): Filters | null {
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
const FOUND_CHOICES: Record<string, string> = { recent: "Last 5 days", run: "Latest run", day: "Last 24 hours" };
/** Posted windows, in hours. */
const POSTED_HOURS: Record<string, number> = { day: 24, "3d": 72, week: 168, "2w": 336, month: 720 };
const POSTED_CHOICES: Record<string, string> = {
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
const FIT_CHOICES: Record<string, string> = { APPLY: "Apply", STRETCH: "Stretch", SKIP: "Skip", none: "Not scored" };
const ONLY: Record<string, (j: Job) => boolean> = {
  "With a pay range": (j) => Boolean(j.pay),
  "Where you know someone": (j) => j.connections > 0,
  "No work permit limits": (j) => (j.work_auth ?? []).every((a) => a.status === "meets"),
  "Within your years": (j) => !j.years_over,
  "Relocation help": (j) => j.relocation === true,
  "Fresh (not reposted)": (j) => !j.reposted && !j.long_open,
  "Opened, still marked New": (j) => Boolean(j.opened) && j.status === "New",
};

const typingTarget = (target: EventTarget | null) => {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
};

/** J/K move the row cursor without a prior click. A/S/O and / no-op while an input is focused. */
function useJobsKeyboard({ label, jobs, selected, onPeek, onEdit, search }: {
  label: string; jobs: Job[]; selected: string | null; onPeek: (key: string) => void;
  onEdit: (key: string, changes: JobEdit) => void; search: { current: HTMLInputElement | null };
}) {
  const latest = useRef({ label, jobs, selected, onPeek, onEdit });
  latest.current = { label, jobs, selected, onPeek, onEdit };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (shortcutBlocked(e) || typingTarget(e.target)) return; // B2: typing, IME, modifiers, menus, popovers, dialogs
      const target = e.target instanceof HTMLElement ? e.target : null;
      const now = latest.current;
      const table = document.querySelector(`table[aria-label="${CSS.escape(now.label)}"]`);
      const rows = table ? [...table.querySelectorAll<HTMLElement>("tbody tr[tabindex]")] : [];
      const active = target?.closest<HTMLElement>("tr[tabindex]") ?? null;
      const activeIndex = active ? rows.indexOf(active) : -1;
      if (e.key === "/") {
        e.preventDefault();
        search.current?.focus();
        return;
      }
      if (e.key === "p" || e.key === "P") {
        const key = justInterested();
        if (!key) return;
        e.preventDefault();
        go("applications", { view: "list", group: "interested", job: key });
        return;
      }
      if (e.key === "j" || e.key === "J" || e.key === "k" || e.key === "K") {
        if (!rows.length) return;
        e.preventDefault();
        const down = e.key === "j" || e.key === "J";
        const from = activeIndex >= 0 ? activeIndex : rows.findIndex((row) => row.getAttribute("data-key") === now.selected);
        const next = from < 0 ? (down ? 0 : rows.length - 1) : Math.max(0, Math.min(rows.length - 1, from + (down ? 1 : -1)));
        rows[next]?.focus();
        return;
      }
      const currentKey = active?.getAttribute("data-key") || now.selected;
      const job = now.jobs.find((item) => item.key === currentKey);
      if (!job) return;
      if (e.key === "Enter" || e.key === " ") {
        if (!active || (target !== active && target?.closest("a, button, input, select, textarea, label"))) return;
        e.preventDefault();
        now.onPeek(job.key);
        return;
      }
      // 08 §7 keys. I, A and S decide; pressing the same key again, or U, moves it back to review.
      const undecided = job.status === "New" || job.status === "Old";
      if (e.key === "i" || e.key === "I") {
        if (!undecided && job.status !== "Interested") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Interested" ? "New" : "Interested" });
        return;
      }
      if (e.key === "a" || e.key === "A") {
        if (!undecided && job.status !== "Interested" && job.status !== "Applied" && job.status !== "Skipped") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Applied" ? "New" : "Applied" });
        return;
      }
      if (e.key === "s" || e.key === "S") {
        if (!undecided && job.status !== "Interested" && job.status !== "Skipped") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Skipped" ? "New" : "Skipped" });
        return;
      }
      if (e.key === "u" || e.key === "U") {
        if (job.status !== "Interested" && job.status !== "Skipped" && job.status !== "Applied") return;
        e.preventDefault();
        now.onEdit(job.key, { status: "New" });
        return;
      }
      if (e.key === "o" || e.key === "O") {
        e.preventDefault();
        logOpen(job.key, "keyboard");
        openWebUrl(job.url);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [search]);
}

function filterChips(filters: Filters, defaults: Filters, set: (patch: Partial<Filters>) => void): FilterChip[] {
  const chips: FilterChip[] = [];
  const add = (id: string, label: string, patch: Partial<Filters>) => chips.push({ id, label, onRemove: () => set(patch) });
  if (filters.text && filters.text !== defaults.text) add("text", `Search: ${filters.text}`, { text: defaults.text });
  if (filters.found !== defaults.found) {
    add("found", `Found: ${filters.found ? (FOUND_CHOICES[filters.found] ?? filters.found) : "Any time"}`, { found: defaults.found });
  }
  if (filters.posted && filters.posted !== defaults.posted) {
    add("posted", `Posted: ${POSTED_CHOICES[filters.posted] ?? filters.posted}`, { posted: defaults.posted });
  }
  for (const region of filters.regions) {
    if (!defaults.regions.includes(region)) {
      add(`region-${region}`, `Region: ${region}`, { regions: filters.regions.filter((item) => item !== region) });
    }
  }
  if (filters.fit !== defaults.fit) add("fit", `Fit: ${FIT_CHOICES[filters.fit] ?? filters.fit}`, { fit: defaults.fit });
  if (filters.status !== defaults.status) add("status", `Status: ${filters.status}`, { status: defaults.status });
  if (filters.outreach !== defaults.outreach) add("outreach", `Outreach: ${filters.outreach}`, { outreach: defaults.outreach });
  if (filters.level !== defaults.level) add("level", `Level: ${filters.level}`, { level: defaults.level });
  if (filters.company !== defaults.company) add("company", `Company: ${filters.company}`, { company: defaults.company });
  if (filters.score !== defaults.score) add("score", `Match score: ${filters.score}`, { score: defaults.score });
  const range = rangeLabel(filters.scoreMin, filters.scoreMax);
  if (range) add("range", range, { scoreMin: null, scoreMax: null });
  if (filters.opened !== defaults.opened) add("opened", "Opened from Pathfinder", { opened: defaults.opened });
  if (filters.workplace !== defaults.workplace) {
    add("where", `Where: ${WORKPLACES[filters.workplace] ?? filters.workplace}`, { workplace: defaults.workplace });
  }
  if (filters.only !== defaults.only) add("only", `Only: ${filters.only}`, { only: defaults.only });
  if (filters.closed !== defaults.closed) add("closed", filters.closed ? "Closed: shown" : "Closed: hidden", { closed: defaults.closed });
  if (filters.repeats !== defaults.repeats) add("repeats", filters.repeats ? "Repeats: shown" : "Repeats: folded", { repeats: defaults.repeats });
  return chips;
}

export function Matches({ applied, view = "review", since }: {
  applied: boolean; view?: "review" | "interested" | "skipped"; since?: string | null;
}) {
  const interestedView = !applied && view === "interested";
  const skippedView = !applied && view === "skipped";
  const label = applied ? "Applied jobs" : interestedView ? "Interested" : skippedView ? "Skipped" : "To review";
  // R2-06: at 1100 px and below (and beside the job panel) Found and Region fold into Filters (n), so the toolbar keeps one row
  const narrowWindow = useMediaQuery("(max-width: 1100px)");
  const jobs = useJobs();
  const meta = useMeta();
  const route = useRoute();
  const picked = route.params.get("job");
  const foundParam = route.params.get("found");
  const summary = useSummary();
  const lastRun = useLatestRun(summary.data?.last_run ?? null);
  const defaults = applied ? { ...NO_FILTERS, closed: true, repeats: true } : { ...NO_FILTERS, found: "recent" };
  const preferences = applied ? "appliedFilters" : "jobFiltersV2";
  const [filters, setFilters] = useState<Filters>(() => {
    const fromHash = hashFilters(route.params, defaults);
    if (fromHash) return fromHash;
    const saved = loadPrefs(preferences, applied ? defaults : { ...loadPrefs("jobFilters", defaults), found: "recent",
      status: "", outreach: "", only: "" });
    return foundParam && foundParam in FOUND_CHOICES ? { ...defaults, found: foundParam } : { ...defaults, ...saved, ...cleanRange(saved) };
  });
  const [selected, setSelected] = useState<string | null>(picked);
  useEffect(() => { if (picked) setSelected(picked); }, [picked]);
  // A link to the latest run's matches works from this screen too. Stats bars use the other hash fields.
  useEffect(() => {
    const fromHash = hashFilters(route.params, defaults);
    if (fromHash) setFilters(fromHash);
    else if (foundParam && foundParam in FOUND_CHOICES) setFilters((f) => ({ ...f, found: foundParam }));
  }, [foundParam, route.params]);
  useEffect(() => {
    if (hashFilters(route.params, defaults)) return;
    savePrefs(preferences, filters);
  }, [preferences, filters, route.params]);
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  // Newest first unless you pick Best match, which is remembered.
  // A3: Applications remember their own order, and can sort by the next follow-up date.
  const orderKey = applied ? "applicationsOrder" : "jobOrder";
  const [order, setOrder] = useState<"match" | "found" | "fit" | "next">(() => {
    const by = loadPrefs(orderKey, { by: "found" }).by;
    return by === "match" || by === "fit" || (applied && by === "next") ? by : "found";
  });
  const orderBy = (by: "match" | "found" | "fit" | "next") => { setOrder(by); savePrefs(orderKey, { by }); };
  const next = useNextDates(applied);
  const { start, busy } = useRunActions();

  // Decided this visit: the row stays where it was, marked, so nothing jumps under the cursor (08 §6).
  const [decidedHere, setDecidedHere] = useState<Set<string>>(() => new Set());
  const cohort = useMemo(() => {
    const all = jobs.data ?? [];
    if (applied) return all.filter((j) => isApplication(j.status, j.applied, j.application_recorded) || j.key === picked);
    if (interestedView) return all.filter((j) => j.status === "Interested" || decidedHere.has(j.key) || j.key === picked);
    if (skippedView) return all.filter((j) => j.status === "Skipped" || decidedHere.has(j.key) || j.key === picked);
    return all.filter((j) => j.status === "New" || j.status === "Old" || !j.status || decidedHere.has(j.key) || j.key === picked);
  }, [jobs.data, applied, interestedView, skippedView, picked, decidedHere]);
  const { shown, hidden } = useMemo(() => {
    // Phase 2 UX completion: search, closed, repeats and the found window use the rule the Board uses
    // (screens/applications/filters.ts); the rest are the List's own filters.
    const words = searchWords(filters.text);
    const ctx = { keep: picked, lastRun, recentApplies: !interestedView && !skippedView, withStage: applied };
    // Each job has one first hiding reason so the totals reconcile even when filters overlap.
    const hidden = { closed: 0, repeats: 0, date: 0, status: 0, filters: 0 };
    const hide = (reason: keyof typeof hidden) => { hidden[reason]++; return false; };
    const shown = cohort.filter((j) => {
      const shared = sharedMiss(j, filters, ctx, []);
      if (shared) return hide(shared);
      if (filters.regions.length) {
        const place = !j.region || j.region === "Nominated" ? "Other places" : j.region;
        if (!filters.regions.includes(j.region) && !filters.regions.includes(place)) return hide("filters");
      }
      if (filters.level && (j.level || "Unlabelled") !== filters.level) return hide("filters");
      if (filters.company && j.company !== filters.company) return hide("filters");
      if (filters.score && matchQuality(j.rank?.score) !== filters.score) return hide("filters");
      if (!inRange(matchScore(j), filters.scoreMin, filters.scoreMax)) return hide("filters");
      if (filters.opened && !j.opened) return hide("filters");
      if (filters.posted && !postedWithin(j.posted, filters.posted)) return hide("filters");
      if (filters.status && j.status !== filters.status) return hide("status");
      if (filters.outreach && (j.outreach || "None") !== filters.outreach) return hide("filters");
      if (filters.fit && (j.fit?.verdict ?? "none") !== filters.fit) return hide("filters");
      if (filters.workplace && j.workplace !== filters.workplace) return hide("filters");
      if (filters.only && ONLY[filters.only] && !ONLY[filters.only](j)) return hide("filters");
      return !words.length || words.every((w) => searchText(j, ctx.withStage).includes(w)) || hide("filters");
    });
    return { shown, hidden };
  }, [cohort, filters, picked, lastRun, interestedView, skippedView, applied]);

  const applicationTotal = useMemo(
    () => cohort.filter((j) => isApplication(j.status || "New", j.applied, j.application_recorded)).length, [cohort]);

  // A posting you just opened shows as opened without waiting for the next refresh.
  const client = useQueryClient();
  useEffect(() => {
    const refresh = () => client.invalidateQueries({ queryKey: ["jobs"] });
    window.addEventListener("pf:opened", refresh);
    return () => window.removeEventListener("pf:opened", refresh);
  }, [client]);

  const editJob = useEditJob();
  const onEdit = editJob.mutate;
  const searchRef = useRef<HTMLInputElement>(null);
  const openJob = useCallback((key: string) => setSelected(key), []);
  const editStatus = useCallback((key: string, changes: JobEdit) => {
    if ("status" in changes) setDecidedHere((had) => (had.has(key) ? had : new Set(had).add(key)));
    onEdit({ key, changes });
  }, [onEdit]);
  useJobsKeyboard({
    label,
    jobs: jobs.data ?? [],
    selected,
    onPeek: openJob,
    onEdit: editStatus,
    search: searchRef,
  });
  const [picks, setPicks] = useState<string[]>([]); // ticked, to look up or write to together
  const [writing, setWriting] = useState<string | null>(null); // the match the Message window is about
  // Convert state lives in convert.ts so leaving Jobs (Settings, etc.) does not drop the run.
  const convertState = useConvert();
  const converting = convertState.key;
  const ai = useAi();
  const consent = useClaudeConsent();
  const convertBlocked = Boolean(ai.data && (!ai.data.resume_tex_found || !ai.data.key_set));
  const warnConvertSetup = useCallback(() => convertBlocked, [convertBlocked]);
  const openSavedResume = useCallback((saved: Pick<Tailored, "tex" | "pdf">, folder = false) => {
    const path = folder ? saved.tex : (saved.pdf || saved.tex);
    send("files/open", "POST", { path, folder })
      .catch((e) => toast(e instanceof Error ? e.message : folder ? "That folder didn't open." : "That file didn't open.", "bad"));
  }, []);
  const convertResume = useCallback(async (job: Job) => {
    if (warnConvertSetup()) return;
    if (!(await consent.ensure())) return;
    const pending = (convertState.key ? 1 : 0) + convertState.waiting;
    const already = job.key === convertState.key || convertState.queuedKeys.includes(job.key);
    if (!already && ai.data?.limit) {
      const left = Math.max(0, ai.data.limit - ai.data.used - pending);
      if (left < 1) {
        toast("No AI requests left this month. Raise the limit under Settings → Connections → Models.", "bad");
        return;
      }
    }
    await convertOne(job, {
      openSaved: openSavedResume,
      after: async () => {
        await client.invalidateQueries({ queryKey: ["jobs"] });
        client.invalidateQueries({ queryKey: ["ai"] });
        client.invalidateQueries({ queryKey: ["job-details", job.key] });
      },
    });
  }, [warnConvertSetup, consent, client, openSavedResume, convertState.key, convertState.waiting, convertState.queuedKeys, ai.data]);
  const convertPicked = useCallback(async (jobs: Job[]) => {
    if (!jobs.length) return;
    if (warnConvertSetup()) return;
    if (!(await consent.ensure())) return;
    const pending = (convertState.key ? 1 : 0) + convertState.waiting;
    const fresh = jobs.filter((job) => job.key !== convertState.key && !convertState.queuedKeys.includes(job.key));
    const left = ai.data ? Math.max(0, (ai.data.limit || 0) === 0 ? fresh.length : ai.data.limit - ai.data.used - pending) : fresh.length;
    if (ai.data?.limit && left < fresh.length) {
      toast(`Only ${left} AI request${left === 1 ? "" : "s"} left this month. Tick fewer jobs, or raise the limit under Settings → Connections → Models.`, "bad");
      return;
    }
    await convertMany(jobs, {
      openSaved: openSavedResume,
      after: async () => {
        await client.invalidateQueries({ queryKey: ["jobs"] });
        client.invalidateQueries({ queryKey: ["ai"] });
      },
    });
    setPicks([]);
  }, [warnConvertSetup, consent, ai.data, client, openSavedResume, convertState.key, convertState.waiting, convertState.queuedKeys]);
  const convertProgressLabelText = convertProgressLabel(convertState);
  const convertShare = convertState.batch
    ? Math.min(0.99, (convertState.batch.current - 1 + convertState.soft) / convertState.batch.total)
    : converting
      ? convertState.soft
      : null;
  // The Fit column is for Claude's fit check; it shows only once some job has one.
  const withFit = Boolean(jobs.data?.some((j) => j.fit));
  const openTailoredResume = useCallback(async (job: Job) => {
    try {
      const details = await api<JobDetailsData>(`jobs/details?key=${encodeURIComponent(job.key)}`);
      if (!details.tailored) {
        setSelected(job.key);
        toast("No tailored resume for this job yet.", "info");
        return;
      }
      // Resume column Open shows the tailored-resumes folder, not the .tex itself.
      openSavedResume(details.tailored, true);
      setSelected(job.key);
    } catch (e) {
      toast(e instanceof Error ? e.message : "That folder didn't open.", "bad");
    }
  }, [openSavedResume]);
  const [visibleCols, setVisibleCols] = useState<string[]>(() => loadPrefs("jobColumns", { cols: DEFAULT_JOB_COLUMNS }).cols);
  useEffect(() => savePrefs("jobColumns", { cols: visibleCols }), [visibleCols]);
  const columns = useMemo(
    () => jobColumns(meta.data, lastRun, editStatus, setWriting, withFit, picks, setPicks, {
      onConvert: convertResume,
      onOpen: openTailoredResume,
      onPeek: openJob,
      convertingKey: converting,
      queuedKeys: convertState.queuedKeys,
      ready: Boolean(ai.data?.key_set && ai.data?.resume_tex_found),
      missingTex: Boolean(ai.data && !ai.data.resume_tex_found),
      missingAi: Boolean(ai.data && !ai.data.key_set),
    }, order === "found", applied ? next : undefined),
    [meta.data, lastRun, editStatus, withFit, picks, convertResume, openTailoredResume, openJob, converting, convertState.queuedKeys, ai.data, order, applied, next],
  );
  const pickedJobs = useMemo(() => {
    const selectedKeys = new Set(picks);
    return shown.filter((j) => selectedKeys.has(j.key));
  }, [shown, picks]);
  const job = jobs.data?.find((j) => j.key === selected) ?? null;
  // UX-JOBS-001: columns leave the table in code, not by CSS, so a group row's colSpan never counts hidden columns.
  const geometry = useJobsGeometry(Boolean(job));
  const shownColumns = useMemo(() => {
    const chosen = columnsFor(geometry.layout, ["pick", ...visibleCols], geometry.contentWidth);
    // Role keeps its width: fixed columns compact or leave first, so a title is never cut mid-word.
    const { ids, compactDecide } = fitColumns(chosen, geometry.contentWidth);
    return columns.filter((column) => !column.id || ids.has(column.id)).map((column) => column.id === "decide" && compactDecide
      ? { ...column, size: DECIDE_COMPACT, cell: (c: { row: { original: Job } }) => (
        <ApplicationStatus title={c.row.original.title} status={c.row.original.status} choices={meta.data?.statuses}
          onChange={(status) => editStatus(c.row.original.key, { status })} />
      ) } as typeof column
      : column);
  }, [columns, geometry.layout, geometry.contentWidth, visibleCols, meta.data, editStatus]);
  const foldFilters = Boolean(job) || narrowWindow || geometry.layout === "compact";
  const about = jobs.data?.find((j) => j.key === writing) ?? null;
  const chips = filterChips(filters, defaults, set);
  const prune = useQuery({ queryKey: ["prune"], queryFn: () => api<{ count: number }>("jobs/prune") });
  async function undoPrune() {
    await send("jobs/undo-prune", "POST", {});
    await client.invalidateQueries({ queryKey: ["jobs"] });
    await client.invalidateQueries({ queryKey: ["summary"] });
    await client.invalidateQueries({ queryKey: ["prune"] });
    toast("Those matches are back.", "good");
  }
  const closeMessage = useCallback(() => setWriting(null), []);
  const close = () => {
    setSelected(null);
    if (!picked) return;
    if (route.screen === "applications") go("applications", interestedView ? { view: "list", group: "interested" } : { view: "list" });
    else go(applied ? "applied" : "jobs", interestedView ? { view: "interested" } : {});
  };

  return (
    <>
      {consent.dialog}
      <div className={`jobs-workspace ${job ? "has-inspector" : ""} ${geometry.sheet ? "is-sheet" : ""}`}
        data-layout={geometry.layout} data-panel={geometry.twoColumn ? "two" : "one"}
        style={geometry.panel ? { ["--panel-w" as string]: `${geometry.panel}px` } : undefined}>
      <div className="jobs-main is-laid-out" ref={geometry.list}>
      {!applied && <ScoreUnscored />}
      <div className="toolbar jobs-toolbar" role="search">
        <span className="search-with-key">
          <SearchInput inputRef={searchRef} value={filters.text} onChange={(text) => set({ text })} label={applied ? "Search applications" : interestedView ? "Search interested jobs" : "Search jobs to review"}
            placeholder="Title, company, place or stack" kbd={<Kbd>/</Kbd>} />
        </span>
        {!foldFilters && <>
          <PillSelect label="Found" value={filters.found} onChange={(found) => set({ found })} options={Object.keys(FOUND_CHOICES)}
            labels={FOUND_CHOICES} any="Any time" />
          <PillSelect label="Posted" value={filters.posted} onChange={(posted) => set({ posted })} options={Object.keys(POSTED_CHOICES)}
            labels={POSTED_CHOICES} any="Any time" />
          <RegionFilter regions={meta.data?.regions.map((r) => r.name) ?? []} value={filters.regions} onChange={(regions) => set({ regions })} />
        </>}
        <MoreFilters filters={filters} set={set} applied={applied} statuses={meta.data?.statuses ?? APPLICATION_STATUSES}
          outreach={meta.data?.outreach ?? []} compact={foldFilters ? { regions: meta.data?.regions.map((r) => r.name) ?? [], active: chips.length } : null} />
        <span className="toolbar-end">
          <SegmentedControl aria-label="Order" className="jobs-order">
            <SegmentedControlItem aria-pressed={order === "found"} data-pressed={order === "found" ? "" : undefined} onClick={() => orderBy("found")}>Newest</SegmentedControlItem>
            <SegmentedControlItem aria-pressed={order === "match"} data-pressed={order === "match" ? "" : undefined} onClick={() => orderBy("match")}>Best match</SegmentedControlItem>
            {withFit && <SegmentedControlItem aria-pressed={order === "fit"} data-pressed={order === "fit" ? "" : undefined} onClick={() => orderBy("fit")}>Fit</SegmentedControlItem>}
            {applied && <SegmentedControlItem aria-pressed={order === "next"} data-pressed={order === "next" ? "" : undefined} onClick={() => orderBy("next")}>Next date</SegmentedControlItem>}
          </SegmentedControl>
          <ColumnsMenu visible={visibleCols} withFit={withFit} onChange={setVisibleCols} />
        </span>
      </div>
      <ActiveFilterStrip chips={chips} onClear={() => setFilters(defaults)} />
      {!applied && prune.data?.count ? (
        <p className="notice info" role="status">
          Re-filter removed {n(prune.data.count)} unacted {prune.data.count === 1 ? "match" : "matches"} that no longer pass your settings.{" "}
          <button className="text-button" onClick={() => void undoPrune()}>Undo</button>
        </p>
      ) : null}
      {jobs.data && <LookingUp jobs={jobs.data} />}
      {jobs.data && <div className="jobs-meta">
        {applied ? (
          // Phase 2 UX completion: the same definition as the Board. M is every application record (P-09: repeats
          // count), N is what the filters leave; the order is named, so a sort is never silent.
          <span className="jobs-count-stack">
            <span className="num jobs-count">Showing {n(shown.length)} of {n(applicationTotal)} {applicationTotal === 1 ? "application" : "applications"}</span>
            <span className="jobs-order-note">{ORDER_NOTES[order]}</span>
          </span>
        ) : <span className="num jobs-count">Showing {n(shown.length)} of {n(cohort.length)}{filters.found === "recent" && !interestedView && !skippedView ? " (Last 5 days)" : ""}</span>}
        {/* R2-10: the count and the pick hint share one line; with jobs ticked the pick bar wraps to its own row */}
        <PickBar shown={shown} picked={pickedJobs} setPicked={setPicks}
          onConvertPicked={convertPicked} converting={Boolean(converting)} convertBlocked={convertBlocked}
          missingTex={Boolean(ai.data && !ai.data.resume_tex_found)} />
      </div>}
      {shown.length < cohort.length && (
        <div className="hidden-jobs" role="group" aria-label="Hidden jobs">
          <span className="hint">Hidden · {Object.entries(hidden).filter(([, count]) => count)
            .map(([key, count]) => n(count) + " " + ({ date: "by date", repeats: "folded repeats", filters: "by other filters",
              closed: "closed", status: "by status" }[key])).join(" · ")}</span>
          {hidden.date > 0 && <button type="button" className="text-button" onClick={() => set({ found: "" })}>Show any date</button>}
          {hidden.repeats > 0 && <button type="button" className="text-button" onClick={() => set({ repeats: true })}>Expand repeats</button>}
          <button type="button" className="text-button" onClick={() => setFilters({ ...NO_FILTERS, closed: true, repeats: true })}>
            Show all in this view
          </button>
        </div>
      )}
      {converting && convertProgressLabelText && (
        <div className="notice info convert-progress" role="status" aria-live="polite">
          <Icon name="info" size={20} />
          <div className="convert-progress-body">
            <span>
              {convertProgressLabelText}…
              {convertShare != null ? ` ${Math.round(convertShare * 100)}%.` : ""}
              {convertState.waiting ? ` ${convertState.waiting} more waiting.` : ""} About a minute each. Choose Tailor resume on another job to add it to the queue.
            </span>
            <LineProgress share={convertShare} label={convertProgressLabelText} />
          </div>
        </div>
      )}
      <ErrorNote error={jobs.error} onRetry={() => void jobs.refetch()} />
      {!jobs.data ? !jobs.error && <TableSkeleton label="Loading your matches" slow="The first time after an update takes longer, because every saved job description is read again." /> : shown.length === 0 ? (
        cohort.length ? (
          <Empty title="Nothing fits these filters"
            action={<button className="button" onClick={() => setFilters(defaults)}>Clear filters</button>}>
            Clear a filter, or turn on Show closed under More.
          </Empty>
        ) : interestedView ? (
          // Phase 2 UX: each view's empty state says what belongs here and how it gets here (no "Run now" for a decision list)
          <Empty title="Nothing marked Interested" action={<button className="button" onClick={() => go("jobs")}>Open To review</button>}>
            Press I on a job in To review, or choose Interested in its details. It waits here until you apply or skip it.
          </Empty>
        ) : skippedView ? (
          <Empty title="Nothing skipped" action={<button className="button" onClick={() => go("jobs")}>Open To review</button>}>
            Jobs you skip wait here, so you can move one back to review. Press S on a job, or choose Skip in its details.
          </Empty>
        ) : applied ? (
          <Empty title="No applications yet" action={<button className="button" onClick={() => go("jobs")}>Open To review</button>}>
            Press A on a job in To review, or choose Applied in its details. It moves here with the date you applied, and
            you can change that date.
          </Empty>
        ) : (
          <Empty title={summary.data?.last_run ? "No matches from the last run" : "No matches yet"}
            action={<button className="button primary" onClick={() => start("full")} disabled={busy}>Run now</button>}>
            {summary.data?.last_run
              ? `The last run saved ${n(summary.data.postings.open)} open ${summary.data.postings.open === 1 ? "posting" : "postings"}, with no jobs to review here. Check Close matches, Everything or Search setup.`
              : "Matches appear here after the first run."}
          </Empty>
        )
      ) : (
        <Table key={order} label={label} data={order === "next" ? byNextDate(shown, next) : shown} columns={shownColumns} rowKey={(j) => j.key} selected={selected}
          flexColumn="title"
          controls={job ? "job-details" : undefined} onOpen={(j) => setSelected(j.key)} initialSort={order === "next" ? [] : [{ id: order === "fit" && !withFit ? "match" : order, desc: true }]} paged keys="page"
          rowClass={(j) => `${j.open ? "" : "is-closed"} ${decidedHere.has(j.key) && j.status !== "New" && j.status !== "Old" ? "is-decided" : ""}`}
          groupOf={order === "next" ? (j) => {
            // A3: Follow-up due, then coming up, then no date; the header says how many and the row order says which first.
            const d = next.get(j.key);
            const id = d?.group ?? "none";
            const count = shown.filter((row) => (next.get(row.key)?.group ?? "none") === id).length;
            const label = id === "due" ? "Follow-up due" : id === "soon" ? "Coming up" : "No date yet";
            return { id, label, jewel: id === "due", detail: `${n(count)} ${count === 1 ? "application" : "applications"}` };
          } : order === "found" && since && !applied && !interestedView && !skippedView ? (j) => {
            // R4: New since your last check, then Earlier, still to review.
            const fresh = Boolean(j.found && Date.parse(j.found) > Date.parse(since));
            const id = fresh ? "since" : "earlier";
            const count = shown.filter((row) => Boolean(row.found && Date.parse(row.found) > Date.parse(since)) === fresh).length;
            const at = new Date(since).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
            return { id, label: fresh ? `New since ${at}` : "Earlier, still to review", jewel: fresh, detail: n(count) };
          } : order === "found" ? (j) => {
            const id = foundGroup(j.found, lastRun);
            const group = FOUND_GROUPS.find((item) => item.id === id)!;
            const count = shown.filter((row) => foundGroup(row.found, lastRun) === id).length;
            return { id, label: group.label, jewel: id === "run", detail: `${n(count)} ${count === 1 ? "job" : "jobs"}` };
          } : undefined} />
      )}
      </div>
      <QuickView id="job-details" size="wide" sheet={geometry.sheet} open={Boolean(job)} onClose={close} title={job?.title ?? ""}
        sub={job ? [job.company, job.region, job.posted ? `posted ${ago(job.posted)}` : `found ${ago(job.found)}`].join(" · ") : null}
        foot={job && <JobFoot job={job} meta={meta.data} onEdit={(changes) => editStatus(job.key, changes)}
          onConvert={() => void convertResume(job)} convertBlocked={convertBlocked}
          missingTex={Boolean(ai.data && !ai.data.resume_tex_found)} />}>
        {job && <JobDetails job={job} applied={applied} onEdit={(changes) => editStatus(job.key, changes)}
          onMessage={() => setWriting(job.key)} onTurnedOff={close} />}
      </QuickView>
      </div>
      {about && <MessageDialog key={about.key} job={about} onClose={closeMessage} />}
    </>
  );
}

/** Regions are several at once, so they get their own small menu of checkboxes. */
function RegionFilter({ regions, value, onChange }: { regions: string[]; value: string[]; onChange: (v: string[]) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger className={`button small jobs-filter ${value.length ? "is-set" : ""}`}>
        Region: {value.length === 0 ? "Any" : value.length === 1 ? value[0] : `${value.length} regions`}
      </PopoverTrigger>
      <PopoverPopup align="start">
        <div className="checks" role="group" aria-label="Regions">
          {regions.map((r) => (
            <label key={r} className="check">
              <input type="checkbox" checked={value.includes(r)}
                onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))} />
              {r}
            </label>
          ))}
        </div>
        {value.length > 0 && <button className="text-button" onClick={() => onChange([])}>Any region</button>}
      </PopoverPopup>
    </Popover>
  );
}

function MoreFilters({ filters, set, applied, statuses, outreach, compact }: {
  filters: Filters; set: (p: Partial<Filters>) => void; applied: boolean; statuses: string[]; outreach: string[];
  /** With the job panel open the toolbar is narrow: Found and Region move in here and the button reads "Filters (n)". */
  compact?: { regions: string[]; active: number } | null;
}) {
  const [open, setOpen] = useState(false);
  const label = compact ? `Filters${compact.active ? ` (${compact.active})` : ""}` : "More filters";
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger className={`button small jobs-filter ${compact?.active ? "is-set" : ""}`}
        aria-label={compact ? `Filters, ${compact.active} set` : "More filters"}>{label}</PopoverTrigger>
      <PopoverPopup align="start">
        <div className="more-filters" role="group" aria-label={compact ? "Filters" : "More filters"}>
          {compact && <>
            <label className="field-stack">Found
              <select aria-label="Found" value={filters.found} onChange={(e) => set({ found: e.target.value })}>
                <option value="">Any time</option>
                {Object.entries(FOUND_CHOICES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="field-stack">Posted
              <select aria-label="Posted" value={filters.posted} onChange={(e) => set({ posted: e.target.value })}>
                <option value="">Any time</option>
                {Object.entries(POSTED_CHOICES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            {compact.regions.length > 0 && (
              <fieldset className="field-stack more-filters-regions">
                <legend>Region</legend>
                {compact.regions.map((r) => (
                  <label key={r} className="check">
                    <input type="checkbox" checked={filters.regions.includes(r)}
                      onChange={(e) => set({ regions: e.target.checked ? [...filters.regions, r] : filters.regions.filter((x) => x !== r) })} />
                    {r}
                  </label>
                ))}
              </fieldset>
            )}
          </>}
          <label className="field-stack">Fit
            <select aria-label="Fit" value={filters.fit} onChange={(e) => set({ fit: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(FIT_CHOICES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <ScoreRange min={filters.scoreMin} max={filters.scoreMax} onChange={(scoreMin, scoreMax) => set({ scoreMin, scoreMax })} />
          <label className="field-stack">Status
            <select aria-label="Status" value={filters.status} onChange={(e) => set({ status: e.target.value })}>
              <option value="">Any</option>
              {statuses.filter((status) => status === "Skipped" || isApplication(status) === applied).map((status) => (
                <option key={status}>{status}</option>
              ))}
            </select>
          </label>
          <label className="field-stack">Outreach
            <select aria-label="Outreach" value={filters.outreach} onChange={(e) => set({ outreach: e.target.value })}>
              <option value="">Any</option>
              {["None", ...outreach].map((item) => <option key={item}>{item}</option>)}
            </select>
          </label>
          <label className="field-stack">Level
            <select aria-label="Level" value={filters.level} onChange={(e) => set({ level: e.target.value })}>
              <option value="">Any</option>
              {["Senior/Lead", "Mid", "Unlabelled"].map((o) => <option key={o}>{o}</option>)}
            </select>
          </label>
          <label className="field-stack">Where you work
            <select value={filters.workplace} onChange={(e) => set({ workplace: e.target.value })}>
              <option value="">Any</option>
              {Object.entries(WORKPLACES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label className="field-stack">Only
            <select value={filters.only} onChange={(e) => set({ only: e.target.value })}>
              <option value="">Any</option>
              {Object.keys(ONLY).map((o) => <option key={o}>{o}</option>)}
            </select>
          </label>
          <label className="switch">
            <input type="checkbox" checked={filters.closed} onChange={(e) => set({ closed: e.target.checked })} />
            Show closed postings
          </label>
          <label className="switch">
            <input type="checkbox" checked={filters.repeats} onChange={(e) => set({ repeats: e.target.checked })} />
            Show every posting of the same job
          </label>
        </div>
      </PopoverPopup>
    </Popover>
  );
}

const DEFAULT_JOB_COLUMNS = ["pick", "title", "match", "found", "decide", "do"];
const COLUMN_CHOICES: { id: string; label: string; fitOnly?: boolean }[] = [
  { id: "match", label: "Match" },
  { id: "fit", label: "Fit", fitOnly: true },
  { id: "found", label: "Found" },
  { id: "company", label: "Company" },
  { id: "pay", label: "Pay" },
  { id: "decide", label: "Decide" },
  { id: "status", label: "Status" },
  { id: "outreach", label: "Outreach" },
  { id: "do", label: "Resume · Recruiter" },
];

function ColumnsMenu({ visible, withFit, onChange }: { visible: string[]; withFit: boolean; onChange: (cols: string[]) => void }) {
  return (
    <Menu>
      <MenuTrigger className="button small">Columns</MenuTrigger>
      <MenuPopup align="end">
        {COLUMN_CHOICES.filter((item) => withFit || !item.fitOnly).map((item) => (
          <MenuCheckboxItem key={item.id} checked={visible.includes(item.id)}
            onCheckedChange={(checked) => onChange(checked ? [...visible, item.id] : visible.filter((id) => id !== item.id))}>
            {item.label}
          </MenuCheckboxItem>
        ))}
      </MenuPopup>
    </Menu>
  );
}

function StatusSelect({ job, meta, onEdit, reveal = true }: { job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; reveal?: boolean }) {
  return (
    <ApplicationStatus variant="triage" reveal={reveal} title={job.title} status={job.status} choices={meta?.statuses}
      onChange={(status) => onEdit({ status })} />
  );
}

function OutreachSelect({ job, meta, onEdit, quiet }: { job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; quiet?: boolean }) {
  return (
    <select className={quiet ? `inline-select ${job.outreach ? "" : "is-empty"}` : undefined} value={job.outreach}
      aria-label={`Outreach for ${job.title}`} onChange={(e) => onEdit({ outreach: e.target.value })}>
      <option value="">{quiet ? "None" : "No outreach"}</option>
      {(meta?.outreach ?? []).map((s) => <option key={s} value={s}>{s}</option>)}
    </select>
  );
}

type ConvertResume = {
  onConvert: (job: Job) => void;
  onOpen: (job: Job) => void;
  onPeek: (key: string) => void;
  convertingKey: string | null;
  queuedKeys: string[];
  ready: boolean;
  missingTex: boolean;
  missingAi: boolean;
};

function jobColumns(meta: Meta | undefined, lastRun: string | null, onEdit: (key: string, c: JobEdit) => void,
  onMessage: (key: string) => void, withFit: boolean, picks: string[], setPicks: (keys: string[]) => void,
  convert: ConvertResume, byDay = false, next?: Map<string, NextDate>): AppColumnDef<Job, any>[] { // eslint-disable-line @typescript-eslint/no-explicit-any
  return [
    {
      id: "pick", size: 40, enableSorting: false,
      header: ({ table }) => {
        const keys = table.getRowModel().rows.map((r) => r.original.key);
        const on = keys.filter((k) => picks.includes(k)).length;
        return (
          <label className="pick" title="Tick every job on this page">
            <input type="checkbox" aria-label="Tick every job on this page" checked={on > 0 && on === keys.length}
              ref={(box) => { if (box) box.indeterminate = on > 0 && on < keys.length; }}
              onChange={(e) => setPicks(e.target.checked ? [...new Set([...picks, ...keys])] : picks.filter((k) => !keys.includes(k)))} />
          </label>
        );
      },
      cell: (c) => {
        const { key, title, company } = c.row.original;
        return (
          <label className="pick">
            <input type="checkbox" aria-label={`Tick ${title} at ${company}`} checked={picks.includes(key)}
              onChange={(e) => setPicks(e.target.checked ? [...picks, key] : picks.filter((k) => k !== key))} />
          </label>
        );
      },
    },
    {
      id: "title", header: "Title", accessorFn: (j) => j.title.toLowerCase(), size: 280,
      cell: (c) => {
        const job = c.row.original;
        const latest = fromRun(job.found, lastRun);
        const pay = job.pay ? formatCompactPay(job.pay) : null;
        const place = job.locations[0] || job.region;
        // 08 §5.3: pay sits under the role in Compact and Medium, and in its own column from Wide.
        const payColumn = c.table.getAllLeafColumns().some((col) => col.id === "pay");
        return (
          <span className="cell-stack">
            <span className="cell-main wraps">
              {latest && <span className="jewel" aria-label="From your last run" />}
              <button type="button" className="job-title" onClick={(e) => { e.stopPropagation(); convert.onPeek(job.key); }}>{job.title}</button>
              {!job.open && <span className="row-state">Closed</span>}
              {job.open && job.availability === "unknown" && (
                // S02: no longer on its careers site's list, and nothing proves it closed
                <span className="row-state" title="Pathfinder couldn't confirm this posting is still listed">Not confirmed</span>
              )}
            </span>
            <span className="cell-sub job-sub" title={[job.company, place, pay ? `${pay.range}${pay.unit ? ` ${pay.unit}` : ""}` : "", flagText(job)].filter(Boolean).join(" · ")}>
              <span className="job-place">{[job.company, place].filter(Boolean).join(" · ")}</span>
              {pay && !payColumn && <span className="pay-inline"><span className="pay-range">{pay.range}</span>{pay.unit ? <> <span className="pay-unit">{pay.unit}</span></> : null}</span>}
              <Flags job={job} part="info" />
            </span>
            {/* A8: on Applications, each row says its next date, the same words the Next date groups use */}
            {next?.get(job.key) && <span className={`next-date is-${next.get(job.key)!.group}`}>{nextLabel(next.get(job.key))}</span>}
            <Flags job={job} part="warn" />
          </span>
        );
      },
    },
    {
      id: "company", header: "Company", accessorFn: (j) => j.company.toLowerCase(), size: 152,
      cell: (c) => (
        <span className="cell-stack" title={c.row.original.score ? `Company signal ${c.row.original.score}, a rough read of its funding facts` : undefined}>
          <span className="cell-main">{c.row.original.company}</span>
          <span className="cell-sub">{c.row.original.region}</span>
        </span>
      ),
    },
    {
      id: "match", header: "Match", accessorFn: (j) => j.rank?.score ?? -99, size: 89, sortDescFirst: true,
      cell: (c) => <MatchCell job={c.row.original} />,
    },
    ...(withFit ? [{
      id: "fit", header: "Fit", accessorFn: (j: Job) => j.fit?.score ?? -1, size: 124, sortDescFirst: true,
      cell: (c: { row: { original: Job } }) => <FitBadge fit={c.row.original.fit} />,
    }] : []),
    {
      id: "found", header: "Found", accessorFn: (j) => j.found ?? "", size: 120,
      cell: (c) => {
        const latest = fromRun(c.row.original.found, lastRun);
        const found = c.row.original.found;
        // Sorted by Newest, the day header above the rows already names the day, so the cell shows the time only (R2 02).
        const stamp = found && byDay ? foundShort(found)
          : found && foundAt(found) === "Yesterday" ? `Yesterday ${when(found).replace(/^yesterday /, "")}` : foundAt(found);
        return (
          <span className={`found-cell cell-stack ${latest ? "is-latest" : ""}`} title={`${latest ? "From your last run. " : ""}Found ${when(found)}`}>
            <span className="cell-main num found-full">{found ? stamp : ""}</span>
            <span className="cell-main num found-short">{found ? foundShort(found) : ""}</span>
            <span className="cell-sub found-posted">{postedAge(c.row.original.posted)}</span>
          </span>
        );
      },
    },
    {
      id: "pay", header: "Pay", accessorFn: (j) => j.pay?.max ?? -1, size: 148, sortDescFirst: true, meta: { num: true },
      cell: (c) => {
        const pay = c.row.original.pay;
        const compact = formatCompactPay(pay);
        return (
          <span className="cell-stack pay-cell" title={pay?.text || undefined}>
            <span className={`cell-main num pay-range ${pay ? "" : "is-missing"}`}>{compact.range}</span>
            {compact.unit ? <span className="cell-sub pay-unit">{compact.unit}</span> : null}
          </span>
        );
      },
    },
    {
      id: "board", header: "Board", accessorFn: (j) => j.provider ?? "", size: 110,
      cell: (c) => <span className="cell-main board-cell">{c.row.original.provider || ""}</span>,
    },
    {
      id: "posted", header: "Posted", accessorFn: (j) => j.posted ?? "", size: 96,
      cell: (c) => <span className="cell-main num">{c.row.original.posted ? ago(c.row.original.posted) : ""}</span>,
    },
    {
      id: "decide", header: "Decide", size: 320, enableSorting: false,
      cell: (c) => <StatusSelect job={c.row.original} meta={meta} onEdit={(ch) => onEdit(c.row.original.key, ch)} />,
    },
    {
      id: "status", header: "Status", accessorKey: "status", size: 188,
      cell: (c) => <StatusSelect job={c.row.original} meta={meta} onEdit={(ch) => onEdit(c.row.original.key, ch)} />,
    },
    {
      id: "outreach", header: "Outreach", accessorKey: "outreach", size: 124,
      cell: (c) => <OutreachSelect quiet job={c.row.original} meta={meta} onEdit={(ch) => onEdit(c.row.original.key, ch)} />,
    },
    {
      id: "do", header: () => <><span className="th-long">Resume · Recruiter</span><span className="th-short" aria-hidden="true">Do</span></>, size: 252, enableSorting: false,
      cell: (c) => {
        const job = c.row.original;
        const busy = convert.convertingKey === job.key;
        const queued = convert.queuedKeys.includes(job.key);
        const blocked = convert.missingTex || convert.missingAi;
        const convertLabel = busy ? "Tailoring" : queued ? "Queued" : job.tailored ? "Ready: Open PDF" : "Tailor resume";
        return (
          <span className="do-cell">
            {job.tailored && !busy && !blocked ? (
              <button type="button" className="text-button convert-resume"
                aria-label={`Ready: Open PDF for ${job.title}`}
                onClick={(e) => { e.stopPropagation(); convert.onOpen(job); }}>
                Ready: Open PDF
              </button>
            ) : (
              <BlockedAction
                blocked={blocked && !busy && !queued}
                className={`button small convert-resume ${blocked ? "needs-tex" : ""}`}
                label={convert.missingTex ? "Tailor resume needs your .tex resume" : "Tailor resume needs an active AI"}
                reason={convert.missingTex
                  ? "Pathfinder tailors your LaTeX resume to each job. Upload it once in Search setup."
                  : "Tailor resume needs an active AI. Set one under Settings, Connections."}
                actionLabel={convert.missingTex ? "Add resume" : "Add key"}
                onAction={() => go("settings", { tab: convert.missingTex ? "jobs" : "keys" })}
                onClick={() => convert.onConvert(job)}
              >
                <Icon name="folder" size={16} />
                {convertLabel}
              </BlockedAction>
            )}
            <RecruiterCell job={job} onMessage={() => onMessage(job.key)} />
          </span>
        );
      },
    },
  ];
}

/** The sheet's foot: the one thing to do next, anchored low, and where the application stands. */
/** D2: when you applied, for applications made outside Pathfinder. Follow-ups count from this date. */
export function AppliedDate({ job, onEdit }: { job: Job; onEdit: (c: JobEdit) => void }) {
  const value = (job.applied ?? "").slice(0, 10);
  const today = new Date().toISOString().slice(0, 10);
  return (
    <label className="applied-date">
      <span>Applied on</span>
      <input type="date" value={value} max={today} aria-describedby={`applied-hint-${job.key}`}
        onChange={(e) => { if (e.target.value && e.target.value !== value) onEdit({ applied: e.target.value }); }} />
      <span id={`applied-hint-${job.key}`} className="sr-only">Follow-ups count from this date.</span>
    </label>
  );
}

export function JobFoot({ job, meta, onEdit, onConvert, convertBlocked, missingTex }: {
  job: Job; meta?: Meta; onEdit: (c: JobEdit) => void; onConvert: () => void; convertBlocked: boolean; missingTex: boolean;
}) {
  // Phase 2 UX (A3): while a job waits for a decision the footer is the decision only; outreach and the tailored resume
  // belong to preparing an application, so they appear once the job is Interested or later (both stay in the panel body).
  const deciding = job.status === "New" || job.status === "Old";
  return (
    <>
      <External href={job.url} className="button primary" log={{ key: job.key, place: "job details" }}>Open the posting <Icon name="external" /></External>
      <StatusSelect reveal job={job} meta={meta} onEdit={onEdit} />
      {isApplication(job.status, job.applied, job.application_recorded) && job.applied && <AppliedDate job={job} onEdit={onEdit} />}
      {!deciding && <OutreachSelect job={job} meta={meta} onEdit={onEdit} />}
      {!deciding && <BlockedAction
        blocked={convertBlocked}
        className="button small"
        label={missingTex ? "Tailor resume needs your .tex resume" : "Tailor resume needs an active AI"}
        reason={missingTex
          ? "Pathfinder tailors your LaTeX resume to each job. Upload it once in Search setup."
          : "Tailor resume needs an active AI. Set one under Settings, Connections."}
        actionLabel={missingTex ? "Add resume" : "Add key"}
        onAction={() => (missingTex ? go("setup") : go("settings", { tab: "connections" }))}
        onClick={onConvert}
      >
        Tailor resume
      </BlockedAction>}
    </>
  );
}
