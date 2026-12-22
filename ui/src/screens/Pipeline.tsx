import { useEffect, useLayoutEffect, useMemo, useState, type DragEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Job, type Pipeline as PipelineData } from "../api";
import { Empty, ErrorNote, External, Icon, PillSelect, QuickView, SearchInput, Skeleton, StatTile, useTip } from "../components/bits";
import { useLatestRun } from "../live";
import { useSummary } from "../queries";
import { Popover, PopoverPopup, PopoverTrigger } from "../components/ui/popover";
import { FOUND_WINDOWS, SHARED_DEFAULTS, isApplication, listOnlyActive, passesShared, searchWords, sharedActive, useSharedFilters } from "./applications/filters";
import { FitBadge } from "../components/Fit";
import { MessageDialog } from "../components/Recruiter";
import { Menu, MenuItem, MenuPopup, MenuTrigger } from "../components/ui/menu";
import { day, n, plural } from "../format";
import { toast } from "../live";
import { useEditJob, useJobs, useMeta } from "../queries";
import { go, useRoute } from "../router";
import { ApplicationsTabs, applicationsParams, type ApplicationsView } from "../components/PlaceTabs";
import { AppliedJobs, JobDetails } from "./Jobs";
import { Matches } from "./jobs/Matches";

function matchesQuery(job: { title: string; company: string; region?: string; level?: string; status?: string }, text: string) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = `${job.title} ${job.company} ${job.region ?? ""} ${job.level ?? ""} ${job.status ?? ""}`.toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** Stages on the board. New stays in Jobs, so it is not a lane. */
const FALLBACK_LANES = ["Applied", "Interviewing", "Offer", "Rejected", "Skipped"];
/** A3 (08 Task 6): a lane shows its first BATCH cards, most urgent first, then "Show N more" in steps of BATCH.
 *  Nothing is dropped: the lane count is always the full count, and moves work on any card. */
const BATCH = 8;
const FOLLOW_CAP = 3;
const HELP: Record<string, string> = {
  Applied: "Waiting to hear back.",
  Interviewing: "In conversation.",
  Offer: "An offer is open.",
  Rejected: "They passed.",
  Skipped: "Not for you.",
};

export function usePipeline() {
  return useQuery({ queryKey: ["pipeline"], queryFn: ({ signal }) => api<PipelineData>("pipeline", { signal }) });
}

const since = (iso: string | null | undefined) =>
  iso ? Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000)) : null;

export function Pipeline() {
  const jobs = useJobs();
  const meta = useMeta();
  const stats = usePipeline();
  const edit = useEditJob();
  const route = useRoute();
  const viewFromRoute = (): "board" | "followups" | "list" | "interested" => {
    if (route.params.get("group") === "needs-you") return "followups";
    if (route.params.get("group") === "interested") return "interested";
    if (route.params.get("view") === "board") return "board";
    return "list"; // A4: Applications opens on List
  };
  const [view, setView] = useState<"board" | "followups" | "list" | "interested">(viewFromRoute);
  // Phase 2 UX completion: search, closed, repeats and found are the List's saved filters too (screens/applications/filters.ts)
  const shared = useSharedFilters(view);
  const text = shared.filters.text;
  const setText = (next: string) => shared.set({ text: next });
  const active = sharedActive(shared.filters);
  const summary = useSummary();
  const lastRun = useLatestRun(summary.data?.last_run ?? null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const [shownIn, setShownIn] = useState<Record<string, number>>({});
  const [picked, setPicked] = useState<string | null>(route.params.get("job"));
  const [writing, setWriting] = useState<string | null>(null);
  useLayoutEffect(() => {
    setView(viewFromRoute());
    const job = route.params.get("job");
    if (job) setPicked(job);
  }, [route.screen, route.params]);
  const pickView = (next: ApplicationsView) => {
    if (next === "list" || next === "board" || next === "followups" || next === "interested") setView(next);
    go("applications", applicationsParams(next));
  };
  const lanes = useMemo(
    () => (meta.data?.statuses ?? ["New", ...FALLBACK_LANES]).filter((status) => status !== "New" && status !== "Old"),
    [meta.data?.statuses],
  );

  const p = stats.data;
  const due = useMemo(() => new Map((p?.follow_ups ?? []).map((f) => [f.key, f])), [p]);
  // Every card the board holds before any filter, per lane: the "of M" in the counts.
  const totals = useMemo(() => {
    const out: Record<string, number> = {};
    for (const j of jobs.data ?? []) {
      const s = j.status || "New";
      if (s === "New" && !j.open) continue;
      out[s] = (out[s] ?? 0) + 1;
    }
    return out;
  }, [jobs.data]);
  const columns = useMemo(() => {
    const out: Record<string, Job[]> = Object.fromEntries(lanes.map((s) => [s, []]));
    out.New = [];
    const words = searchWords(shared.filters.text);
    const ctx = { keep: picked, lastRun, recentApplies: true, withStage: true };
    for (const j of jobs.data ?? []) {
      // the same rule as the List, applied before a card goes to its lane
      if (!passesShared(j, shared.filters, ctx, words)) continue;
      const s = j.status || "New";
      if (s === "New" && !j.open) continue; // closed before you acted on it
      (out[s] ??= []).push(j);
    }
    for (const s of lanes) {
      out[s]?.sort((a, b) => (Number(due.has(b.key)) - Number(due.has(a.key)))
        || ((due.get(b.key)?.days ?? 0) - (due.get(a.key)?.days ?? 0))
        || (b.applied ?? b.found ?? "").localeCompare(a.applied ?? a.found ?? "") || a.key.localeCompare(b.key));
    }
    return out;
  }, [jobs.data, lanes, shared.filters, due, picked, lastRun]);
  // A filter change starts every lane at its first batch again, so a lane never shows a stale "Show more" split.
  useEffect(() => setShownIn({}), [shared.filters]);

  const boardCount = useMemo(
    () => lanes.reduce((sum, status) => sum + (columns[status]?.length ?? 0), 0),
    [columns, lanes],
  );
  const boardTotal = lanes.reduce((sum, status) => sum + (totals[status] ?? 0), 0);
  const boardApplications = useMemo(
    () => lanes.reduce((sum, status) => sum + (columns[status] ?? []).filter((j) => isApplication(j.status || "New", j.applied, j.application_recorded)).length, 0),
    [columns, lanes],
  );
  const listOnly = useMemo(() => (view === "board" ? listOnlyActive() : []), [view, shared.filters]);

  const move = (key: string, status: string) => {
    const job = jobs.data?.find((j) => j.key === key);
    if (job && job.status !== status) edit.mutate({ key, changes: { status } });
  };
  const drop = (status: string) => (e: DragEvent) => {
    e.preventDefault();
    const key = e.dataTransfer.getData("text/plain") || dragging;
    if (key) move(key, status);
    setDragging(null);
    setOver(null);
  };

  const dueCount = p?.follow_up_count ?? p?.follow_ups.length ?? 0;
  // R2-02: a job posted several times counts once, as on Jobs, Today and Stats (counts.py). The New lane kept repeats,
  // so the board said 40 where the folded number is 14.
  const fresh = (columns.New ?? []).filter((j) => !j.same_as).length;
  const moveChoices = ["New", ...lanes];
  const job = jobs.data?.find((j) => j.key === picked) ?? null;
  const about = jobs.data?.find((j) => j.key === writing) ?? null;
  return (
    <div className="applications">
      <header className="page-head with-tabs">
        <h1>Applications</h1>
        <p className="lede">{view === "board"
          ? "Every job you acted on, by stage, Interested and Skipped included; the List shows applications only. Drag a card or use Move to."
          : view === "interested" ? "Jobs you chose to prepare. Mark one Applied when you send it, and set the date if you applied somewhere else."
          : view === "followups" ? "Applications waiting on you: follow-ups that are due."
          : "Every application. Open one to change its stage or the date you applied."}</p>
        <ApplicationsTabs view={view} pick={pickView} counts={{
          followups: p ? n(dueCount) : "",
          // every application record, the List's own population (P-09), not a status subset
          list: jobs.data ? n(jobs.data.filter((j) => isApplication(j.status || "New", j.applied, j.application_recorded)).length) : "",
        }} />
      </header>
      <hr className="character" />
      {(view === "board" || view === "followups") && (
        <div className="toolbar board-toolbar" role="search">
          <SearchInput value={text} onChange={setText} label="Search applications"
            placeholder="Title, company, place or stack" />
          {view === "board" && <>
            {/* Phase 2 UX completion: the List's closed, repeat and found filters, same words, same saved values */}
            <PillSelect label="Found" value={shared.filters.found} onChange={(found) => shared.set({ found })}
              options={Object.keys(FOUND_WINDOWS)} labels={FOUND_WINDOWS} any="Any time" />
            <BoardMoreFilters closed={shared.filters.closed} repeats={shared.filters.repeats}
              onChange={(patch) => shared.set(patch)} />
            {active && <button type="button" className="text-button" onClick={shared.reset}>Clear filters</button>}
          </>}
          {view === "followups" && p && text.trim() && (
            <span className="toolbar-end">
              <span className="num">Showing {n(p.follow_ups.filter((f) => matchesQuery(f, text)).length)} of {n(p.follow_ups.length)} follow-ups</span>
            </span>
          )}
        </div>
      )}
      {view === "board" && jobs.data && (
        <div className="board-meta">
          {/* the same "Showing N of M" as the List; M is every card the board holds, and the applications among the
              shown cards are named, because the board also holds Interested and Skipped jobs */}
          <span className="num jobs-count">
            Showing {n(boardCount)} of {n(boardTotal)} {boardTotal === 1 ? "job" : "jobs"} on the board, {n(boardApplications)} of them {boardApplications === 1 ? "an application" : "applications"}
          </span>
          <span className="jobs-order-note">Columns are stages. In each, follow-ups due first (most overdue first), then the latest applied or found date.</span>
          {listOnly.length > 0 && (
            <span className="jobs-order-note">List filters for {listOnly.join(", ")} don't apply on the Board.</span>
          )}
        </div>
      )}
      <ErrorNote error={jobs.error ?? stats.error} onRetry={() => { if (jobs.error) void jobs.refetch(); if (stats.error) void stats.refetch(); }} />
      {view === "interested" ? (
        <>
          <Matches applied={false} view="interested" />
        </>
      ) : view === "list" ? <AppliedJobs /> : view === "board" ? (
        <div className={`jobs-workspace ${job ? "has-inspector" : ""}`}>
        {/* The panel comes first in the tab order so its Close and actions are reachable before 50+ cards (D3);
            CSS order keeps it on the right. */}
        {/* R2-07: opening a card moves focus into the panel and Escape returns it to the card, as on Companies */}
        <QuickView takeFocus open={Boolean(job)} onClose={() => setPicked(null)} title={job?.title ?? ""}
          sub={job ? [job.company, job.region].filter(Boolean).join(" · ") : null}
          foot={job && <>
            <External href={job.url} className="button primary" log={{ key: job.key, place: "pipeline" }}>Open the posting <Icon name="external" /></External>
            <MoveTo title={job.title} status={job.status || "New"} choices={moveChoices} onChange={(next) => move(job.key, next)} />
          </>}>
          {job && <JobDetails job={job} onEdit={(changes) => edit.mutate({ key: job.key, changes })} onMessage={() => setWriting(job.key)} />}
        </QuickView>
        <div className="jobs-main">
          {p ? <Stats p={p} /> : stats.isPending ? <Skeleton height={96} style={{ marginBottom: 48 }} /> : null}
          {fresh > 0 && !active && (
            <p className="board-new">
              <button type="button" className="text-button" onClick={() => go("jobs")}>
                {plural(fresh, "open match", "open matches")} still New
              </button>
              <span>Review them in Jobs. They stay off this board.</span>
            </p>
          )}
          {jobs.data && active && boardCount === 0 && boardTotal > 0 ? (
            <Empty small title="Nothing on the board fits these filters"
              action={<button type="button" className="button" onClick={shared.reset}>Clear filters</button>}>
              {boardTotal === 1 ? "The one job on the board is" : `All ${n(boardTotal)} jobs on the board are`} hidden by the search or filters above.
            </Empty>
          ) : jobs.data && boardTotal === 0 ? (
            <Empty title="No applications on the board yet"
              action={<button className="button primary" onClick={() => go("jobs")}>See matches</button>}>
              Mark a match Interested or Applied and it lands here. Follow-ups appear after an application or email has waited with no reply.
            </Empty>
          ) : (
            <div className="board" role="list" aria-label="Applications by status">
              {lanes.map((status) => {
                const list = columns[status] ?? [];
                const limit = shownIn[status] ?? BATCH;
                const more = Math.max(0, list.length - limit);
                const empty = list.length === 0;
                return (
                  <div key={status} role="listitem" aria-labelledby={`col-${status}`}
                    className={`board-col${empty ? " is-empty" : ""}${over === status ? " is-over" : ""}`}
                    onDragOver={(e) => { e.preventDefault(); setOver(status); }}
                    onDragLeave={() => setOver((o) => (o === status ? null : o))}
                    onDrop={drop(status)}>
                    <header className="col-head">
                      <h2 id={`col-${status}`}>{status}</h2>
                      {active && list.length !== (totals[status] ?? 0) ? (
                        <span className="num" aria-label={`${n(list.length)} of ${n(totals[status] ?? 0)} shown`}>{n(list.length)} <span className="quiet">of {n(totals[status] ?? 0)}</span></span>
                      ) : <span className="num">{n(list.length)}</span>}
                    </header>
                    <p className="col-help">{HELP[status] ?? " "}</p>
                    <ul className="cards" id={`cards-${status}`}>
                      {list.slice(0, limit).map((j) => (
                        <li key={j.key} className={`pcard ${dragging === j.key ? "is-dragging" : ""}${picked === j.key ? " is-selected" : ""}`} draggable
                          title="Drag to another column, or use Move to"
                          onDragStart={(e) => {
                            if ((e.target as HTMLElement).closest(".move-to")) {
                              e.preventDefault();
                              return;
                            }
                            e.dataTransfer.setData("text/plain", j.key);
                            setDragging(j.key);
                          }}
                          onDragEnd={() => { setDragging(null); setOver(null); }}>
                          <span className="pcard-grip" aria-hidden="true" />
                          <button type="button" className="job-title" onClick={() => setPicked(j.key)}>{j.title}</button>
                          <span className="pcard-company">{j.company}</span>
                          <div className="pcard-foot">
                            {j.fit && <FitBadge fit={j.fit} />}
                            <span>{cardAge(j)}</span>
                          </div>
                          {due.has(j.key) && (
                            <span className="pcard-due" title="No reply yet: a short, polite follow-up often gets one">
                              Follow up: {due.get(j.key)!.days} days, no reply
                            </span>
                          )}
                          <MoveTo title={j.title} status={j.status || "New"} choices={moveChoices}
                            onChange={(next) => move(j.key, next)} />
                        </li>
                      ))}
                    </ul>
                    {(more > 0 || limit > BATCH) && (
                      <div className="lane-more">
                        {more > 0 && (
                          <button type="button" className="text-button" aria-controls={`cards-${status}`}
                            onClick={() => setShownIn((was) => ({ ...was, [status]: limit + BATCH }))}>
                            Show {n(Math.min(BATCH, more))} more <span className="quiet">of {n(more)}</span>
                          </button>
                        )}
                        {limit > BATCH && (
                          <button type="button" className="text-button" aria-controls={`cards-${status}`}
                            onClick={() => setShownIn((was) => ({ ...was, [status]: BATCH }))}>
                            Show fewer
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
          {p && dueCount > 0 && !active && (
            <FollowUps p={p} mode="preview" onShowAll={() => pickView("followups")} />
          )}
        </div>
        </div>
      ) : p ? <FollowUps p={p} mode="all" query={text} /> : stats.isPending ? <Skeleton height={160} /> : null}
      {about && <MessageDialog key={about.key} job={about} onClose={() => setWriting(null)} />}
    </div>
  );
}

function cardAge(j: Job) {
  if (j.status === "New" || j.status === "Old" || !j.status) return j.posted ? `posted ${day(j.posted)}` : `found ${day(j.found)}`;
  if (j.application_recorded && !j.applied) return "applied, date unknown";
  const d = since(j.applied);
  return d == null ? "" : d === 0 ? "applied today" : `applied ${plural(d, "day")} ago`;
}

/** The List's "More filters" for the two choices that mean the same on the Board, in the List's words. */
function BoardMoreFilters({ closed, repeats, onChange }: {
  closed: boolean; repeats: boolean; onChange: (patch: { closed?: boolean; repeats?: boolean }) => void;
}) {
  const [open, setOpen] = useState(false);
  const set = Number(closed !== SHARED_DEFAULTS.closed) + Number(repeats !== SHARED_DEFAULTS.repeats);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger className={`button small jobs-filter ${set ? "is-set" : ""}`}
        aria-label={set ? `More filters, ${set} set` : "More filters"}>{set ? `More filters (${set})` : "More filters"}</PopoverTrigger>
      <PopoverPopup align="start">
        <div className="more-filters" role="group" aria-label="More filters">
          <label className="switch">
            <input type="checkbox" checked={closed} onChange={(e) => onChange({ closed: e.target.checked })} />
            Show closed postings
          </label>
          <label className="switch">
            <input type="checkbox" checked={repeats} onChange={(e) => onChange({ repeats: e.target.checked })} />
            Show every posting of the same job
          </label>
        </div>
      </PopoverPopup>
    </Popover>
  );
}

/** Same destinations as a drag, plus New, without taking the Jobs status control. */
function MoveTo({ title, status, choices, onChange }: {
  title: string; status: string; choices: string[]; onChange: (status: string) => void;
}) {
  const options = choices.filter((choice) => choice !== status);
  return (
    <span className="move-to">
      <Menu>
        <MenuTrigger className="text-button" draggable={false} aria-label={`Move to: ${title}, now ${status}`}>
          Move to
        </MenuTrigger>
        <MenuPopup align="start" aria-label={`Move ${title} to`}>
          {options.map((choice) => (
            <MenuItem key={choice} onClick={() => onChange(choice)}>{choice}</MenuItem>
          ))}
        </MenuPopup>
      </Menu>
    </span>
  );
}

/** Low and wide: four numbers in the serif, then applications per week. Past weeks are steel; this week is paint. */
function Stats({ p }: { p: PipelineData }) {
  const tip = useTip();
  const max = Math.max(1, ...p.applied_weeks.map((w) => w.applied));
  const week = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
  const interviewing = p.by_status.Interviewing ?? 0;
  const shortlisted = p.fit.APPLY ?? 0;
  return (
    <section className="stats" aria-label="Your numbers">
      {/* R2-02: "Shortlisted" is the earlier, tested name for open matches whose AI fit verdict is Apply; the note now says so */}
      <Stat label="Shortlisted" value={n(shortlisted)} note="open, AI fit says Apply" quiet={shortlisted === 0} />
      <Stat label="Applied" value={n(p.applied_total)} quiet={p.applied_total === 0}
        note={p.undated_applications ? `${n(p.undated_applications)} imported without a date` : "every posting you applied to"} />
      <Stat label="Heard back" value={p.response_rate == null ? "None" : `${p.response_rate}%`} quiet={!p.response_rate}
        note={`${plural(p.heard_back, "reply", "replies")} so far`} />
      <Stat label="Interviewing" value={n(interviewing)} note="right now" quiet={interviewing === 0} />
      <figure className="weeks">
        <figcaption className="eyebrow">Dated applications per week</figcaption>
        <div className="week-bars" onMouseLeave={tip.hide}>
          {p.applied_weeks.map((w, index) => {
            const current = index === p.applied_weeks.length - 1;
            return (
              <div key={w.week} className={current ? "week is-current" : "week"}
                onMouseMove={(e) => tip.show(e, <><strong>{plural(w.applied, "application")}</strong>Week of {week(w.week)}</>)}>
                {w.applied > 0 && <div className="week-bar" style={{ height: `${(w.applied / max) * 100}%` }} />}
              </div>
            );
          })}
        </div>
        <div className="week-axis" aria-hidden="true">
          <span>{week(p.applied_weeks[0].week)}</span>
          <span>This week, {n(p.applied_weeks[p.applied_weeks.length - 1].applied)}</span>
        </div>
        <table className="sr-only">
          <caption>Dated applications per week</caption>
          <tbody>{p.applied_weeks.map((w) => <tr key={w.week}><th>{week(w.week)}</th><td>{w.applied}</td></tr>)}</tbody>
        </table>
        {tip.node}
      </figure>
    </section>
  );
}

function Stat({ label, value, note, quiet }: { label: string; value: string; note: string; quiet?: boolean }) {
  return <StatTile label={label} value={value} note={note} quiet={quiet} />;
}

function FollowUps({ p, mode, onShowAll, query = "" }: {
  p: PipelineData; mode: "preview" | "all"; onShowAll?: () => void; query?: string;
}) {
  const client = useQueryClient();
  const dueCount = p.follow_up_count ?? p.follow_ups.length;
  const filtered = p.follow_ups.filter((f) => matchesQuery(f, query));
  const shown = mode === "preview" ? filtered.slice(0, FOLLOW_CAP) : filtered;
  const hidden = filtered.length - shown.length;
  const waiting = p.waiting ?? [];
  const waitApps = waiting.filter((f) => f.kind === "application").length;
  const waitMail = waiting.filter((f) => f.kind === "email").length;
  const done = (key: string, kind: "application" | "email") => send(`jobs/followed-up?key=${encodeURIComponent(key)}&kind=${kind}`, "POST")
    .then(() => client.invalidateQueries({ queryKey: ["pipeline"] }))
    .catch((e) => toast(e instanceof Error ? e.message : "That didn't save.", "bad"));
  if (dueCount === 0 && mode === "all") {
    return (
      <>
        <Empty title="Nothing is due a follow-up"
          action={<button className="button" onClick={() => go("applied")}>See applications</button>}>
          A follow-up shows here after an application or email has waited with no reply. Mark a match Applied, or send outreach, and this list fills in when the wait is up.
        </Empty>
        {waiting.length > 0 && <Waiting waiting={waiting} days={p.follow_up_after_days} apps={waitApps} mail={waitMail} />}
      </>
    );
  }
  if (shown.length === 0) {
    return query.trim()
      ? <Empty small title="No follow-ups fit this search">Try part of a title or company, or clear the search.</Empty>
      : (
        <Empty title="Nothing is due a follow-up"
          action={<button className="button" onClick={() => go("applied")}>See applications</button>}>
          A follow-up shows here after an application or email has waited with no reply.
        </Empty>
      );
  }
  return (
    <>
    <section className={`card follow-ups${mode === "preview" ? " is-preview" : ""}`} aria-labelledby="follow-title">
      <header className="card-head">
        <h2 id="follow-title">Time to follow up</h2>
        {hidden > 0 && onShowAll && (
          <button type="button" className="text-button" onClick={onShowAll}>Show all</button>
        )}
      </header>
      <p className="hint">A short note often gets a reply. Draft it in Outreach, then check it off here. Pathfinder never sends mail.</p>
      <ul className="rows">
        {shown.map((f) => (
          <li key={f.key + f.kind} className="row">
            <span className="row-main">
              <span className="row-title">{f.kind === "email" ? `Email to ${f.company}` : f.title}{" "}
                <span className="quiet" style={{ fontWeight: 400 }}>{f.kind === "email" ? f.title : f.company}</span></span>
              <span className="row-sub">
                {f.kind === "application"
                  ? `Applied ${plural(f.days, "day")} ago, no reply`
                  : `Emailed ${plural(f.days, "day")} ago, no reply`}
              </span>
            </span>
            <span className="follow-actions">
              <span className="badge">{f.kind === "email" ? "Email" : "Application"}</span>
              <button type="button" className="button small primary" onClick={() => go("outreach", { c: f.company })}>Draft follow-up</button>
              {f.kind === "application" ? (
                <button type="button" className="text-button" onClick={() => done(f.key, "application")}>Check done</button>
              ) : (
                <button type="button" className="text-button" onClick={() => done(f.key, "email")}>Mark done</button>
              )}
            </span>
          </li>
        ))}
      </ul>
      {mode === "all" && (
        <p className="hint">All {n(dueCount)} due {dueCount === 1 ? "is" : "are"} shown.</p>
      )}
    </section>
    {mode === "all" && waiting.length > 0 && <Waiting waiting={waiting} days={p.follow_up_after_days} apps={waitApps} mail={waitMail} />}
    </>
  );
}

function Waiting({ waiting, days, apps, mail }: { waiting: { key: string }[]; days: number; apps: number; mail: number }) {
  const bits = [
    apps ? plural(apps, "application") : "",
    mail ? plural(mail, "email") : "",
  ].filter(Boolean);
  return (
    <section className="card waiting-follow" aria-labelledby="waiting-title">
      <h2 id="waiting-title">Waiting, not due yet</h2>
      <p className="hint">{bits.join(" and ")}. They show here after {plural(days, "day")}. {n(waiting.length)} in all.</p>
    </section>
  );
}
