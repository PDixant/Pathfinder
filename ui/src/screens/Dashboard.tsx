import { useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type AiStatus, type Job, type TodayJob } from "../api";
import { CompanyStatus } from "../components/BoardMap";
import { Empty, ErrorNote, Icon, Meter, Skeleton } from "../components/bits";
import { FitBadge, matchWord, payText } from "../components/Fit";
import { fromRun, n, plural, withinDay } from "../format";
import { checkLabel, openGoogleChecks, type GoogleChecksData } from "../googleChecks";
import { useLive, useLatestRun } from "../live";
import { yourMatchesCount } from "../nav";
import { useCompanies, useEditJob, useJobs, useSummary, useTodayJobs } from "../queries";
import { go } from "../router";
import { useRunActions } from "../components/RunControls";
import { usePipeline } from "./Pipeline";

function greeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function clock(iso: string | null | undefined) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
}

export function Dashboard() {
  const summary = useSummary();
  const jobs = useTodayJobs();
  const full = useJobs();
  const client = useQueryClient();
  const here = Boolean(jobs.data);
  useEffect(() => {
    if (here) client.prefetchQuery({ queryKey: ["jobs"], queryFn: () => api<Job[]>("jobs"), staleTime: 60_000 });
  }, [here, client]);
  const companies = useCompanies();
  const live = useLive();
  const pipeline = usePipeline();
  const checks = useQuery({ queryKey: ["google-checks"], queryFn: () => api<GoogleChecksData>("search/checks"), staleTime: 30_000 });
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api<AiStatus>("ai"), staleTime: 30_000 });
  const s = summary.data;
  const lastRun = useLatestRun(s?.last_run ?? null);
  const during = Boolean(lastRun) && lastRun !== s?.last_run;
  const byKey = useMemo(() => new Map((full.data ?? []).map((job) => [job.key, job])), [full.data]);
  const { latestRun, earlier, latest } = useMemo(() => {
    const open = (jobs.data ?? []).filter((j) => j.open && (j.status || "New") !== "Old");
    const byFound = [...open].sort((a, b) => (b.found ?? "").localeCompare(a.found ?? ""));
    const latestRun = lastRun ? byFound.filter((j) => fromRun(j.found, lastRun)) : [];
    const earlier = byFound.filter((j) => withinDay(j.found) && !latestRun.includes(j));
    return { latestRun, earlier, latest: byFound.slice(0, 8) };
  }, [jobs.data, lastRun]);
  const newMatches = latestRun.length ? latestRun : earlier.length ? earlier : latest;
  const discovery = useQuery({ queryKey: ["discovery"], queryFn: () => api<{ last_skip: { at: string; reason: string } | null }>("discovery"), staleTime: 60_000 });
  const quiet = lastRun && !latestRun.length ? quietReason(lastRun, companies.data ?? [], discovery.data?.last_skip ?? null) : "";
  const due = pipeline.data?.follow_ups ?? [];
  const waiting = pipeline.data?.by_status.Applied ?? 0;
  const savedSearches = checks.data?.checks.length ?? 0;
  const running = live.run?.status === "running";
  const status = companies.data ? (
    <div className="dash-companies" id="board-map">
      <CompanyStatus companies={companies.data} lastRun={s?.last_run ?? null}
        onPickResult={(r) => go("companies", { result: r })}
        onPickCompany={(c) => go("companies", { c })} />
    </div>
  ) : <Skeleton height={180} style={{ borderRadius: 12 }} />;

  const lede = [
    `decide on ${plural(latestRun.length || newMatches.length, "new match", "new matches")}`,
    "check Google",
    due.length ? `send ${plural(due.length, "follow-up")}` : "follow up",
  ].join(", ");

  return (
    <div className={`dashboard ${running ? "is-running" : ""}`}>
      <header className="today-head">
        <h1>{greeting()}</h1>
        <p className="today-lede">Three steps today: {lede}.</p>
        {!lastRun && (
          <p className="today-lede">No runs yet. Check Which jobs and your resume, then press Run now. The first check reads every watched company.</p>
        )}
        {lastRun && !latestRun.length && quiet && <p className="hint">{quiet}</p>}
      </header>
      <ErrorNote error={summary.error} />
      {running && status}

      <div className="dash-grid today-grid">
        <div className="today-steps">
          <NewMatchesStep jobs={newMatches} earlier={latestRun.length ? earlier : []} byKey={byKey}
            loading={!jobs.data && !jobs.error} error={jobs.error} lastRun={lastRun} during={during}
            total={yourMatchesCount(s) ?? newMatches.length} />
          <GoogleStep checks={checks.data?.checks ?? []} saved={savedSearches} loading={checks.isPending} />
          <FollowStep due={due} waiting={waiting} />
        </div>
        <div className="side-stack">
          <LastCheck summary={s} latestCount={latestRun.length} companies={companies.data ?? []} />
          <NextUp jobs={jobs.data ?? []} />
          <AtAGlance summary={s} />
          <ThisMonth summary={s} ai={ai.data} />
        </div>
      </div>

      {!running && status}
    </div>
  );
}

function quietReason(lastRun: string, companies: { enabled: boolean; result: string }[],
  skip: { at: string; reason: string } | null): string {
  const reasons: string[] = [];
  if (skip && skip.at >= new Date(Date.parse(lastRun) - 6 * 3600_000).toISOString()) {
    reasons.push({ no_key: "Web search didn't run: no search key.", limit: "Web search didn't run: this month's limit is used up." }[skip.reason] ?? "");
  }
  const watched = companies.filter((c) => c.enabled);
  const unread = watched.filter((c) => ["ERROR", "RETRY"].includes(c.result)).length;
  if (watched.length && unread / watched.length > 0.1) reasons.push(`${n(unread)} companies couldn't be read this time; they're tried again next run.`);
  const day = new Date(lastRun).getDay();
  if (!reasons.length && (day === 0 || day === 6)) reasons.push("Fewer jobs are posted on weekends.");
  return reasons.filter(Boolean).join(" ");
}

function NewMatchesStep({ jobs, earlier, byKey, loading, error, lastRun, during, total }: {
  jobs: TodayJob[]; earlier: TodayJob[]; byKey: Map<string, Job>; loading: boolean; error: unknown;
  lastRun: string | null; during: boolean; total: number;
}) {
  const shown = jobs.slice(0, 6);
  return (
    <section className="card today-step" aria-labelledby="today-step-1">
      <header className="today-step-head">
        <span className="today-step-num" aria-hidden="true">1</span>
        <h2 id="today-step-1">New matches</h2>
        {lastRun && <span className="quiet">{n(jobs.length)} since {clock(lastRun)}</span>}
        <button type="button" className="text-button" onClick={() => go("jobs")}>All {n(total)} in Jobs</button>
      </header>
      {loading ? <Skeleton height={120} /> : error ? <ErrorNote error={error} /> : shown.length ? (
        <MatchRows jobs={shown} byKey={byKey} />
      ) : (
        <Empty small title="No open matches yet"
          action={<RunNow />}>
          They appear here after a run finds postings that fit your settings.
        </Empty>
      )}
      {jobs.length > shown.length && (
        <button type="button" className="text-button today-more" onClick={() => go("jobs", { found: during ? "run" : "day" })}>
          {plural(jobs.length - shown.length, "more")} in Jobs
        </button>
      )}
      {earlier.length > 0 && (
        <div className="today-earlier">
          <h3 className="group-label"><span>Earlier in the last day</span><span className="num">{n(earlier.length)}</span></h3>
          <MatchRows jobs={earlier.slice(0, 4)} byKey={byKey} />
        </div>
      )}
      {shown.length > 0 && <p className="hint">These matches are still New. Open one to decide, or skip it from the list.</p>}
    </section>
  );
}

function RunNow() {
  const { start, busy } = useRunActions();
  return <button className="button primary" onClick={() => start("full")} disabled={busy}>Run now</button>;
}

function MatchRows({ jobs, byKey }: { jobs: TodayJob[]; byKey: Map<string, Job> }) {
  const edit = useEditJob();
  return (
    <ul className="today-match-list">
      {jobs.map((job) => {
        const full = byKey.get(job.key);
        const pay = full?.pay ? payText(full.pay) : "";
        const rank = full?.rank ? matchWord(full.rank.score) : null;
        return (
          <li key={job.key}>
            <button type="button" className="today-match" onClick={() => go("jobs", { job: job.key })}>
              <span className="row-main">
                <span className="row-title">{job.title}</span>
                <span className="row-sub">{[job.company, job.region, pay].filter(Boolean).join(" · ")}</span>
              </span>
              {rank ? <span className={`match-word ${rank.tone}`}>{rank.label}</span> : job.fit ? <FitBadge fit={job.fit} score={false} /> : null}
            </button>
            <button type="button" className="button small" onClick={() => go("jobs", { job: job.key })}>Look</button>
            {(job.status || "New") === "New" && (
              <button type="button" className="text-button" onClick={() => edit.mutate({ key: job.key, changes: { status: "Skipped" } })}>
                Skip
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function GoogleStep({ checks, saved, loading }: { checks: GoogleChecksData["checks"]; saved: number; loading: boolean }) {
  const client = useQueryClient();
  const [opening, setOpening] = useState(false);
  const chips = checks.slice(0, 3);
  const extra = Math.max(0, checks.length - chips.length);

  async function openAll() {
    if (!checks.length || opening) return;
    setOpening(true);
    try {
      await openGoogleChecks(checks.map((c) => c.id), checks);
      await client.invalidateQueries({ queryKey: ["google-checks"] });
    } finally {
      setOpening(false);
    }
  }

  return (
    <section className="card today-step" aria-labelledby="today-step-2">
      <header className="today-step-head">
        <span className="today-step-num" aria-hidden="true">2</span>
        <h2 id="today-step-2">Next: check Google</h2>
        <span className="quiet">{loading ? "Loading searches" : plural(saved, "saved search", "saved searches")}</span>
        <button type="button" className="button small" disabled={opening || !checks.length} onClick={() => void openAll()}>Open all</button>
        <button type="button" className="text-button" onClick={() => go("google")}>Results</button>
      </header>
      {chips.length > 0 && (
        <div className="today-search-chips">
          {chips.map((check) => (
            <button key={check.id} type="button" className="chip" title={checkLabel(check)} onClick={() => go("google")}>
              {check.group ? `${checkLabel(check).split(" jobs")[0]} · ${check.group}` : checkLabel(check)}
            </button>
          ))}
          {extra > 0 && <button type="button" className="chip" onClick={() => go("google")}>+{extra} more</button>}
        </div>
      )}
    </section>
  );
}

function FollowStep({ due, waiting }: { due: { key: string; company: string; title: string; kind: "application" | "email"; days: number }[]; waiting: number }) {
  return (
    <section className="card today-step" aria-labelledby="today-step-3">
      <header className="today-step-head">
        <span className="today-step-num" aria-hidden="true">3</span>
        <h2 id="today-step-3">Follow up</h2>
        {due.length > 0 && <span className="quiet">{n(due.length)} due</span>}
        <button type="button" className="text-button" onClick={() => go("pipeline", { view: "followups" })}>Open Follow-ups</button>
      </header>
      {due.length ? (
        <ul className="today-follow-list">
          {due.slice(0, 4).map((item) => (
            <li key={item.key}>
              <span className="row-main">
                <span className="row-title">{item.kind === "email" ? `Email to ${item.company}` : `${item.title} · ${item.company}`}</span>
                <span className="row-sub">no reply in {plural(item.days, "day")}</span>
              </span>
              <button type="button" className="button small" onClick={() => go("outreach", { c: item.company })}>Draft follow-up</button>
            </li>
          ))}
        </ul>
      ) : waiting > 0 ? (
        <button type="button" className="row" onClick={() => go("applied")}>
          <span className="row-main">
            <span className="row-title">{plural(waiting, "application")} waiting</span>
            <span className="row-sub">Open the list and update where each one stands</span>
          </span>
          <Icon name="right" />
        </button>
      ) : (
        <p className="hint">Nothing is due a follow-up.</p>
      )}
      {due.length > 0 && waiting > 0 && (
        <button type="button" className="text-button today-more" onClick={() => go("applied")}>
          {plural(waiting, "application")} waiting
        </button>
      )}
    </section>
  );
}

function LastCheck({ summary, latestCount, companies }: {
  summary: ReturnType<typeof useSummary>["data"]; latestCount: number; companies: { enabled: boolean; result: string }[];
}) {
  const at = summary?.last_check ?? summary?.last_run ?? null;
  const watched = companies.filter((c) => c.enabled);
  const unread = watched.filter((c) => ["ERROR", "RETRY"].includes(c.result)).length;
  const read = Math.max(0, watched.length - unread);
  return (
    <section className="card" aria-labelledby="last-check-title">
      <header className="card-head"><h2 id="last-check-title">Last check</h2></header>
      {at ? (
        <>
          <p className="today-check-line">
            {clock(at)}
            {watched.length ? ` · ${n(read)} boards read` : ""}
            {unread ? ` · ${n(unread)} could not be read` : ""}
            {` · ${plural(latestCount, "new match", "new matches")}`}
          </p>
          <button type="button" className="text-button" onClick={() => document.getElementById("board-map")?.scrollIntoView({ behavior: "smooth", block: "start" })}>
            See this run
          </button>
        </>
      ) : <p className="hint">No check yet. Press Run now when you are ready.</p>}
    </section>
  );
}

function AtAGlance({ summary }: { summary: ReturnType<typeof useSummary>["data"] }) {
  return (
    <section className="card" aria-labelledby="glance-title">
      <header className="card-head"><h2 id="glance-title">At a glance</h2></header>
      {summary ? (
        <dl className="today-glance">
          <div><dt>Companies watched</dt><dd>{n(summary.companies.enabled)}</dd></div>
          <div><dt>Postings saved</dt><dd>{n(summary.postings.open)}</dd></div>
          <div><dt>Open matches</dt><dd>{n(yourMatchesCount(summary) ?? 0)}</dd></div>
          <div><dt>Matches found, last 24 h</dt><dd>{n(summary.jobs.new_24h)}</dd></div>
        </dl>
      ) : <Skeleton height={80} />}
    </section>
  );
}

function ThisMonth({ summary, ai }: { summary: ReturnType<typeof useSummary>["data"]; ai: AiStatus | undefined }) {
  return (
    <section className="card" aria-labelledby="month-title">
      <header className="card-head"><h2 id="month-title">This month</h2></header>
      {summary ? (
        <>
          <Meter label="Hunter credits" used={summary.usage.hunter.used} limit={summary.usage.hunter.limit}
            note={summary.usage.hunter.key_set ? undefined : "No Hunter key yet."} />
          <Meter label="Web searches" used={summary.usage.search.used} limit={summary.usage.search.limit}
            note={summary.usage.search.key_set ? undefined : "No search key, so finding new companies is off."} />
          {ai && ai.limit > 0 && (
            <Meter label="Claude requests" used={ai.used} limit={ai.limit}
              note={ai.key_set ? undefined : "No Claude key yet."} />
          )}
        </>
      ) : <Skeleton height={160} />}
    </section>
  );
}

/** What to do next: follow-ups, applications waiting, and matches you haven't acted on. */
function NextUp({ jobs }: { jobs: TodayJob[] }) {
  const pipeline = usePipeline();
  const unacted = jobs.filter((j) => j.open && (j.status || "New") === "New");
  const scored = unacted.filter((j) => j.fit?.verdict === "APPLY")
    .sort((a, b) => (b.fit?.score ?? 0) - (a.fit?.score ?? 0));
  const rest = unacted.filter((j) => j.fit?.verdict !== "APPLY")
    .sort((a, b) => (b.found ?? "").localeCompare(a.found ?? ""));
  const best = [...scored, ...rest].slice(0, 4);
  const due = pipeline.data?.follow_ups ?? [];
  const waiting = pipeline.data?.by_status.Applied ?? 0;
  if (!best.length && !due.length && !waiting) return null;
  return (
    <section className="card" aria-labelledby="todo-title">
      <header className="card-head"><h2 id="todo-title">Next up</h2></header>
      <ul className="rows">
        {due.length > 0 && (
          <li>
            <button className="row" onClick={() => go("pipeline", { view: "followups" })}>
              <span className="row-main"><span className="row-title">{plural(due.length, "follow-up")} due</span>
                <span className="row-sub">Applications and emails waiting on you</span></span>
              <Icon name="right" />
            </button>
          </li>
        )}
        {waiting > 0 && due.length === 0 && (
          <li>
            <button className="row" onClick={() => go("applied")}>
              <span className="row-main"><span className="row-title">{plural(waiting, "application")} waiting</span>
                <span className="row-sub">Open the list and update where each one stands</span></span>
              <Icon name="right" />
            </button>
          </li>
        )}
        {best.map((j) => (
          <li key={j.key}>
            <button className="row" onClick={() => go("jobs", { job: j.key })}>
              <span className="row-main"><span className="row-title">{j.title}</span><span className="row-sub">{j.company}</span></span>
              <span className="row-end">{j.fit?.score != null ? <span className="num secondary">{j.fit.score}</span> : null}</span>
            </button>
          </li>
        ))}
      </ul>
      {best.length > 0 && <p className="hint" style={{ marginTop: 16 }}>These matches are still New. Open one to decide, or skip it from the list.</p>}
    </section>
  );
}
