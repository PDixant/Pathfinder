import { useId, useLayoutEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { createPortal } from "react-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Job, type Pipeline as PipelineData } from "../api";
import { Empty, ErrorNote, External, SearchInput, Skeleton, Tabs, useTip } from "../components/bits";
import { FitBadge } from "../components/Fit";
import { day, n, plural } from "../format";
import { toast } from "../live";
import { useEditJob, useJobs, useMeta } from "../queries";
import { go, useRoute } from "../router";
import { AppliedJobs } from "./Jobs";

function matchesQuery(job: { title: string; company: string; region?: string; level?: string; status?: string }, text: string) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = `${job.title} ${job.company} ${job.region ?? ""} ${job.level ?? ""} ${job.status ?? ""}`.toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** Stages on the board. New stays in Jobs, so it is not a lane. */
const FALLBACK_LANES = ["Applied", "Interviewing", "Offer", "Rejected", "Skipped"];
const APPLIED_LANES = new Set(["Applied", "Interviewing", "Offer", "Rejected"]);
const LIMIT: Record<string, number> = { Skipped: 12, Rejected: 12 };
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
  const viewFromRoute = (): "board" | "followups" | "list" => {
    if (route.screen === "applied" || route.params.get("view") === "list") return "list";
    if (route.params.get("view") === "followups") return "followups";
    if (route.params.get("view") === "board") return "board";
    return "board";
  };
  const [view, setView] = useState<"board" | "followups" | "list">(viewFromRoute);
  const [text, setText] = useState("");
  const [dragging, setDragging] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  useLayoutEffect(() => {
    setView(viewFromRoute());
  }, [route.screen, route.params]);
  const pickView = (next: "board" | "followups" | "list") => {
    setView(next);
    if (next === "list") go("applied");
    else go("pipeline", next === "followups" ? { view: "followups" } : next === "board" ? { view: "board" } : {});
  };
  const lanes = useMemo(
    () => (meta.data?.statuses ?? ["New", ...FALLBACK_LANES]).filter((status) => status !== "New" && status !== "Old"),
    [meta.data?.statuses],
  );

  const columns = useMemo(() => {
    const out: Record<string, Job[]> = Object.fromEntries(lanes.map((s) => [s, []]));
    out.New = [];
    for (const j of jobs.data ?? []) {
      if (!matchesQuery(j, text)) continue;
      const s = j.status || "New";
      if (s === "New" && !j.open) continue; // closed before you acted on it
      (out[s] ??= []).push(j);
    }
    for (const s of lanes) {
      out[s]?.sort((a, b) => (b.applied ?? b.found ?? "").localeCompare(a.applied ?? a.found ?? ""));
    }
    return out;
  }, [jobs.data, lanes, text]);

  const boardCount = useMemo(
    () => lanes.reduce((sum, status) => sum + (columns[status]?.length ?? 0), 0),
    [columns, lanes],
  );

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

  const p = stats.data;
  const due = new Map((p?.follow_ups ?? []).map((f) => [f.key, f]));
  const fresh = columns.New?.length ?? 0;
  const moveChoices = ["New", ...lanes];
  return (
    <div className="applications">
      <header className="page-head with-tabs">
        <h1>Applications</h1>
        <p className="lede">Where each application stands. Drag a card to another column, or use Move to.</p>
        <Tabs label="Applications views" active={view} onPick={pickView} items={[
          { id: "followups", label: "Follow-ups", count: p ? n(p.follow_ups.length) : "" },
          { id: "board", label: "Board" },
          { id: "list", label: "List", count: jobs.data ? n(jobs.data.filter((j) => ["Applied", "Interviewing", "Offer", "Rejected"].includes(j.status || "")).length) : "" },
        ]} />
      </header>
      <hr className="character" />
      {view !== "list" && (
        <div className="toolbar" role="search">
          <SearchInput value={text} onChange={setText} label="Search applications"
            placeholder="Title, company, place or status" />
          {jobs.data && text.trim() && (
            <span className="toolbar-end">
              <span className="num">{n(view === "board" ? boardCount : (p?.follow_ups.filter((f) => matchesQuery(f, text)).length ?? 0))} matching</span>
            </span>
          )}
        </div>
      )}
      <ErrorNote error={jobs.error ?? stats.error} />
      {view === "list" ? <AppliedJobs /> : view === "board" ? (
        <>
          {p ? <Stats p={p} /> : stats.isPending ? <Skeleton height={96} style={{ marginBottom: 48 }} /> : null}
          {fresh > 0 && !text.trim() && (
            <p className="board-new">
              <button type="button" className="text-button" onClick={() => go("jobs")}>
                {plural(fresh, "open match", "open matches")} still New
              </button>
              <span>Review them in Jobs. They stay off this board.</span>
            </p>
          )}
          {jobs.data && text.trim() && boardCount === 0 ? (
            <Empty small title="No applications fit this search">Try part of a title or company, or clear the search.</Empty>
          ) : jobs.data && boardCount === 0 && !text.trim() ? (
            <Empty title="No applications on the board yet"
              action={<button className="button primary" onClick={() => go("jobs")}>See matches</button>}>
              Mark a match Applied and it lands here. Follow-ups appear after an application or email has waited with no reply.
            </Empty>
          ) : (
            <div className="board" role="list" aria-label="Applications by status">
              {lanes.map((status) => {
                const list = columns[status] ?? [];
                const limit = LIMIT[status] ?? Infinity;
                const empty = list.length === 0;
                return (
                  <section key={status} role="listitem" aria-labelledby={`col-${status}`}
                    className={`board-col${empty ? " is-empty" : ""}${over === status ? " is-over" : ""}`}
                    onDragOver={(e) => { e.preventDefault(); setOver(status); }}
                    onDragLeave={() => setOver((o) => (o === status ? null : o))}
                    onDrop={drop(status)}>
                    <header className="col-head">
                      <h2 id={`col-${status}`}>{status}</h2>
                      <span className="num">{n(list.length)}</span>
                    </header>
                    <p className="col-help">{HELP[status] ?? " "}</p>
                    <ul className="cards">
                      {list.slice(0, limit).map((j) => (
                        <li key={j.key} className={`pcard ${dragging === j.key ? "is-dragging" : ""}`} draggable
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
                          <External href={j.url} log={{ key: j.key, place: "pipeline" }}>{j.title}</External>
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
                    {list.length > limit && (
                      <button type="button" className="text-button" style={{ marginTop: 12, marginLeft: 4 }}
                        onClick={() => go(APPLIED_LANES.has(status) ? "applied" : "jobs")}>
                        {plural(list.length - limit, "more")} in {APPLIED_LANES.has(status) ? "List" : "Jobs"}
                      </button>
                    )}
                  </section>
                );
              })}
            </div>
          )}
          {p && p.follow_ups.length > 0 && !text.trim() && (
            <FollowUps p={p} mode="preview" onShowAll={() => pickView("followups")} />
          )}
        </>
      ) : p ? <FollowUps p={p} mode="all" query={text} /> : stats.isPending ? <Skeleton height={160} /> : null}
    </div>
  );
}

function cardAge(j: Job) {
  if (j.status === "New" || j.status === "Old" || !j.status) return j.posted ? `posted ${day(j.posted)}` : `found ${day(j.found)}`;
  if (j.application_recorded && !j.applied) return "applied, date unknown";
  const d = since(j.applied);
  return d == null ? "" : d === 0 ? "applied today" : `applied ${plural(d, "day")} ago`;
}

/** Same destinations as a drag, plus New, without taking the Jobs status control. */
function MoveTo({ title, status, choices, onChange }: {
  title: string; status: string; choices: string[]; onChange: (status: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const label = useId();
  const options = choices.filter((choice) => choice !== status);

  useLayoutEffect(() => {
    if (!open || !trigger.current || !panel.current) return;
    const anchor = trigger.current;
    const list = panel.current;
    // Place once when opened. Closing on scroll detaches the menu during click/scroll-into-view.
    const bounds = anchor.getBoundingClientRect();
    const left = Math.max(8, Math.min(bounds.left, window.innerWidth - list.offsetWidth - 8));
    const below = bounds.bottom + 5;
    const top = below + list.offsetHeight <= window.innerHeight - 8 ? below : Math.max(8, bounds.top - list.offsetHeight - 5);
    list.style.left = `${left}px`;
    list.style.top = `${top}px`;
    list.querySelector("button")?.focus({ preventScroll: true });
    const closeOutside = (event: PointerEvent) => {
      if (!list.contains(event.target as Node) && !anchor.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", closeOutside);
    return () => {
      window.removeEventListener("pointerdown", closeOutside);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  };
  return (
    <span className="move-to">
      <button ref={trigger} type="button" className="text-button" draggable={false}
        aria-haspopup="menu" aria-expanded={open} aria-controls={open ? label : undefined}
        aria-label={`Move ${title} from ${status}`}
        onClick={() => setOpen((value) => !value)}>
        Move to
      </button>
      {open && createPortal(
        <div ref={panel} id={label} className="move-to-menu" role="menu" aria-label={`Move ${title} to`}
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              e.stopPropagation();
              close();
            } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
              e.preventDefault();
              const items = [...e.currentTarget.querySelectorAll("button")];
              const index = items.indexOf(e.target as HTMLButtonElement);
              items[(index + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
            }
          }}>
          {options.map((choice) => (
            <button key={choice} type="button" className="menu-item" role="menuitem"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                close();
                onChange(choice);
              }}>{choice}</button>
          ))}
        </div>, document.body)}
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
      <Stat label="Applied" value={n(p.applied_total)} quiet={p.applied_total === 0}
        note={p.undated_applications ? `${n(p.undated_applications)} imported without a date` : "in total"} />
      <Stat label="Heard back" value={p.response_rate == null ? "None" : `${p.response_rate}%`} quiet={!p.response_rate}
        note={`${plural(p.heard_back, "reply", "replies")} so far`} />
      <Stat label="Interviewing" value={n(interviewing)} note="right now" quiet={interviewing === 0} />
      <Stat label="Shortlisted" value={n(shortlisted)} note="open matches" quiet={shortlisted === 0} />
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
  return (
    <div className={quiet ? "stat is-zero" : "stat"}>
      <span className="eyebrow">{label}</span>
      <span className="t-display-m">{value}</span>
      <small>{note}</small>
    </div>
  );
}

function FollowUps({ p, mode, onShowAll, query = "" }: {
  p: PipelineData; mode: "preview" | "all"; onShowAll?: () => void; query?: string;
}) {
  const client = useQueryClient();
  const filtered = p.follow_ups.filter((f) => matchesQuery(f, query));
  const shown = mode === "preview" ? filtered.slice(0, FOLLOW_CAP) : filtered;
  const hidden = filtered.length - shown.length;
  const done = (key: string) => send(`jobs/followed-up?key=${encodeURIComponent(key)}`, "POST")
    .then(() => client.invalidateQueries({ queryKey: ["pipeline"] }))
    .catch((e) => toast(e instanceof Error ? e.message : "That didn't save.", "bad"));
  if (p.follow_ups.length === 0) {
    return (
      <Empty title="Nothing is due a follow-up"
        action={<button className="button" onClick={() => go("applied")}>See applications</button>}>
        A follow-up shows here after an application or email has waited with no reply. Mark a match Applied, or send outreach, and this list fills in when the wait is up.
      </Empty>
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
    <section className={`card follow-ups${mode === "preview" ? " is-preview" : ""}`} aria-labelledby="follow-title">
      <header className="card-head">
        <h2 id="follow-title">Time to follow up</h2>
        {hidden > 0 && onShowAll && (
          <button type="button" className="text-button" onClick={onShowAll}>Show all</button>
        )}
      </header>
      <p className="hint">A short note often gets a reply. Draft it in Outreach, then check it off here.</p>
      <ul className="rows">
        {shown.map((f) => (
          <li key={f.key + f.kind} className="row">
            <span className="row-main">
              <span className="row-title">{f.company} <span className="quiet" style={{ fontWeight: 400 }}>{f.title}</span></span>
              <span className="row-sub">
                {f.kind === "application"
                  ? `Applied ${plural(f.days, "day")} ago, no reply`
                  : `Emailed ${plural(f.days, "day")} ago, no reply`}
              </span>
            </span>
            <span className="follow-actions">
              <button type="button" className="button small primary" onClick={() => go("outreach", { c: f.company })}>Draft follow-up</button>
              {f.kind === "application" && (
                <button type="button" className="text-button" onClick={() => done(f.key)}>Check done</button>
              )}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
