import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Empty, ErrorNote, StatTile } from "../components/bits";
import { useRunActions } from "../components/RunControls";
import { TableSkeleton } from "../components/Table";
import { SegmentedControl, SegmentedControlItem } from "../components/ui/segmented-control";
import { n, when } from "../format";
import { chartDay as day } from "../components/charts/chart-data";
import { go } from "../router";
import { usePipeline } from "./Pipeline";
import { TimeSeriesChart as Columns } from "../components/charts/TimeSeriesChart";
import { RankedBarChart as HBars } from "../components/charts/RankedBarChart";

type Bar = { label: string; value: number; good?: number };
type Run = { at: string; label: string; minutes: number; new_postings: number; new_matches: number; boards_read: number;
  paused: number; requests: number; companies_added: number };
type Data = {
  days: string[];
  totals: { open_matches: number; good: number; opened: number; applied: number; watched: number };
  matches_by_day: { day: string; value: number; good: number }[];
  opened_by_day: { day: string; value: number }[];
  postings_by_day: { day: string; value: number }[];
  quality: Bar[]; regions: Bar[]; levels: Bar[]; companies: Bar[]; sources: Bar[]; funnel: Bar[]; results: Bar[];
  runs: Run[];
  growth?: Growth;
};
/** null: an older run that didn't save this number yet. */
type GrowthRun = { at: string; added: number; watched: number | null; requests: number | null; searches: number | null; boards_seen: number | null; boards_known: number | null };
type Growth = {
  steps: Bar[]; not_read: Bar[]; runs: GrowthRun[]; companies: number; boards: number; unsaved: string[];
  efficiency: { runs: number; added: number; requests: number; requests_per_company: number | null; known_share: number | null };
};
type Usage = {
  local_logging: boolean;
  iso_week: string;
  has_events: boolean;
  days: string[];
  span_days?: number;
  totals: {
    sessions: number; active_days: number; opens: number; screen_views: number;
    status_changes: number; scans: number; events: number;
  };
  events_by_day: { day: string; value: number }[];
  opens_by_day: { day: string; value: number }[];
  screens: Bar[];
  opens_by_screen: Bar[];
  actions: Bar[];
  session_durations: Bar[];
};

const SPANS = [14, 30, 90] as const;

/** A percent when `whole` is a real population. Empty when there is nothing to divide by. */
function share(part: number, whole: number): string | null {
  if (!(whole > 0)) return null;
  const pct = Math.round((part / whole) * 1000) / 10;
  return `${Number.isInteger(pct) ? String(pct) : pct.toFixed(1)}%`;
}

function ratioOf(part: number, whole: number, phrase: string): string | null {
  const pct = share(part, whole);
  return pct ? `${pct} ${phrase}` : null;
}

/** Analytics: what your matches look like, what you did with them, and how runs and job boards are doing. */
export function Analytics() {
  const [span, setSpan] = useState<number>(30);
  const q = useQuery({ queryKey: ["analytics", span], queryFn: () => api<Data>(`analytics?days=${span}`), staleTime: 60_000 });
  const usage = useQuery({
    queryKey: ["telemetry-usage", span],
    queryFn: () => api<Usage>(`telemetry/usage?days=${span}`),
    staleTime: 60_000,
  });
  const d = q.data;
  const pipeline = usePipeline();
  const p = pipeline.data;
  return (
    <>
      <div className="an-head">
        <p className="lede">The day range applies to daily trends and local usage. Open matches, application totals and last-run results are current or all-time counts, not historical cohorts.</p>
        <span className="an-range">
          <span className="an-range-label" aria-hidden="true">Days shown</span>
          <SegmentedControl aria-label="Days shown">
            {SPANS.map((s) => (
              <SegmentedControlItem key={s} aria-pressed={span === s} data-pressed={span === s ? "" : undefined} onClick={() => setSpan(s)}>{s} days</SegmentedControlItem>
            ))}
          </SegmentedControl>
        </span>
      </div>
      {/* Phase 2 UX completion: a failed read says so with Try again, instead of an error above an endless skeleton */}
      <ErrorNote error={q.error} onRetry={() => void q.refetch()} />
      <ErrorNote error={usage.error} onRetry={() => void usage.refetch()} />
      {!d ? !q.error && <TableSkeleton label="Working out your charts" /> : (
        <>
          <div className="an-tiles">
            {/* R2 16: matches, applications, replies and follow-ups. Good or Strong rides on Open matches; postings
                opened stay in the activity counts and in Your usage. Every number comes from the tracker; none are estimated. */}
            <Tile label="Open matches" value={d.totals.open_matches} ratio={[`${n(d.totals.good)} Good or Strong`, ratioOf(d.totals.good, d.totals.open_matches, "of open")].filter(Boolean).join(", ")} />
            {/* P-09: every application record, repeat postings included, the same number as the Board */}
            <Tile label="Applied" value={d.totals.applied} ratio="every posting you applied to" />
            {p && <Tile label="Heard back" value={p.heard_back}
              ratio={p.response_rate == null ? null : `${p.response_rate}% of applications`} />}
            {p && <Tile label="Follow-ups due" value={p.follow_ups.length} ratio={p.follow_ups.length ? null : "None today"} />}
          </div>

          <h2 className="an-section">Matches found</h2>
          <div className="an-grid">
            <Card title={`New matches a day, last ${span} days`} wide>
              <Columns items={d.matches_by_day.map((x) => ({ key: x.day, value: x.value, good: x.good,
                current: x.day === d.days[d.days.length - 1], tip: <><strong>{n(x.value)} new {x.value === 1 ? "match" : "matches"}</strong>{day(x.day)}: {n(x.good)} Good or Strong</> }))}
                daily unit="matches" first={day(d.days[0])} last="Today" label="New matches a day" />
            </Card>
            <Card title="Open matches by Match score"><HBars items={d.quality} tones onPick={(label) => go("jobs", { score: label, found: "any" })} /></Card>
            <Card title="Open matches by place"><HBars items={d.regions} withGood onPick={(label) => go("jobs", { region: label, found: "any" })} /></Card>
            <Card title="Open matches by level"><HBars items={d.levels} unlabelledLast onPick={(label) => go("jobs", { level: label, found: "any" })} /></Card>
            <Card title="Where open matches come from" note="Which list each match's company came from.">
              <HBars items={d.sources} withGood />
            </Card>
            <Card title="Companies with the most Good or Strong matches" wide>
              <HBars items={d.companies} withGood scale="good" onPick={(label) => go("jobs", { company: label, found: "any" })} />
            </Card>
          </div>

          <h2 className="an-section">What you did</h2>
          <div className="an-grid">
            <Card title="Tracker activity and current stages" note="These counts cover different populations and are not a conversion funnel. Opens have been logged since Dec 9.">
              <TrackerCounts items={d.funnel} onPick={(label) => {
                if (label === "Applied") go("applied");
                else if (label === "Opened") go("jobs", { opened: "1", found: "any" });
                else if (label === "Interviewing" || label === "Offer") go("jobs", { status: label, found: "any" });
                else go("jobs", { found: "any" });
              }} />
            </Card>
            <Card title={`Postings you opened a day, last ${span} days`} note="Counts of opening events, including repeat opens.">
              <Columns daily unit="open events" items={d.opened_by_day.map((x) => ({ key: x.day, value: x.value, current: x.day === d.days[d.days.length - 1],
                tip: <><strong>{n(x.value)} opened</strong>{day(x.day)}</> }))} first={day(d.days[0])} last="Today" label="Postings opened a day" />
            </Card>
          </div>

          {d.growth && <CompanyGrowth growth={d.growth} />}

          <h2 className="an-section">Runs and job boards</h2>
          <div className="an-grid">
            <Card title={`Postings first seen a day, last ${span} days`} note="Every posting on every board, matched or not.">
              <Columns daily unit="postings" items={d.postings_by_day.map((x) => ({ key: x.day, value: x.value, current: x.day === d.days[d.days.length - 1],
                tip: <><strong>{n(x.value)} postings</strong>{day(x.day)}</> }))} first={day(d.days[0])} last="Today" label="Postings first seen a day" />
            </Card>
            <Card title="Companies by what happened on the last run" note={`${n(d.totals.watched)} companies watched.`}>
              <HBars items={d.results} canPick={label => label !== "Not read yet"} onPick={(label) => {
                const result = Object.entries({
                  Read: "OK", "Paused, read next run": "RETRY", "Careers page unreadable": "NO JOBS READ",
                  "No board found": "NOT FOUND", "Same board as another": "SAME BOARD", "You check it yourself": "MANUAL",
                  Error: "ERROR", "Waiting to be found": "PENDING",
                }).find(([name]) => name === label)?.[1];
                if (result) go("companies", { result });
              }} />
            </Card>
            <RunCharts runs={d.runs} />
          </div>
          <p className="hint an-foot">How each web search is doing, from companies added to jobs applied for, is under{" "}
            <button className="text-button" onClick={() => go("companies")}>Companies, Finding new companies</button>.</p>
          <UsageWeek data={usage.data} loading={usage.isLoading} span={span} />
        </>
      )}
    </>
  );
}

/** Allowlisted product events for the selected Analytics span. Local only, never résumé or job text. */
function UsageWeek({ data, loading, span }: { data?: Usage; loading: boolean; span: number }) {
  if (loading && !data) {
    return (
      <>
        <h2 className="an-section">Usage, last {span} days</h2>
        <TableSkeleton label={`Working out the last ${span} days`} />
      </>
    );
  }
  if (!data) return null;

  const shown = data.span_days ?? span;
  const first = data.days[0] ? day(data.days[0]) : "";
  const last = data.days.length ? day(data.days[data.days.length - 1]) : "";
  const note = data.local_logging
    ? `Last ${shown} days. Counts stay on this computer. Preview or export a weekly summary under Settings › Privacy and usage.`
    : "Local usage logging is off. Turn it on under Settings › Privacy and usage to fill these charts. Nothing leaves this computer either way.";

  return (
    <>
      <h2 className="an-section">Usage, last {shown} days</h2>
      <p className="hint" style={{ marginTop: -8, marginBottom: 16 }}>{note}</p>
      {!data.local_logging || !data.has_events ? (
        <p className="hint" style={{ marginBottom: 32 }}>
          {data.local_logging
            ? `No allowlisted events recorded yet in the last ${shown} days. Open jobs, switch screens, or run a scan and come back.`
            : null}
          {" "}
          <button type="button" className="text-button" onClick={() => go("settings", { tab: "privacy" })}>
            Privacy and usage
          </button>
        </p>
      ) : (
        <>
          <div className="an-tiles">
            <Tile label="Sessions" value={data.totals.sessions} />
            <Tile label="Active days" value={data.totals.active_days} ratio={ratioOf(data.totals.active_days, shown, `of ${shown} days`)} />
            <Tile label="Postings opened" value={data.totals.opens} />
            <Tile label="Screen views" value={data.totals.screen_views} />
          </div>
          <div className="an-grid" style={{ marginBottom: 32 }}>
            <Card title={`Events a day, last ${shown} days`} wide>
              <Columns daily unit="events"
                items={data.events_by_day.map((x) => ({
                  key: x.day, value: x.value, current: x.day === data.days[data.days.length - 1],
                  tip: <><strong>{n(x.value)} {x.value === 1 ? "event" : "events"}</strong>{day(x.day)}</>,
                }))}
                first={first} last={last} label={`Events a day, last ${shown} days`}
              />
            </Card>
            <Card title={`Postings opened a day, last ${shown} days`}>
              <Columns daily unit="open events"
                items={data.opens_by_day.map((x) => ({
                  key: x.day, value: x.value, current: x.day === data.days[data.days.length - 1],
                  tip: <><strong>{n(x.value)} opened</strong>{day(x.day)}</>,
                }))}
                first={first} last={last} label={`Postings opened a day, last ${shown} days`}
              />
            </Card>
            <Card title="Screens viewed" note="Allowlisted screen names only.">
              <HBars items={data.screens} />
            </Card>
            <Card title="Where you opened postings from">
              <HBars items={data.opens_by_screen} />
            </Card>
            <Card title="What you used" note="Feature counts from allowlisted events. No résumé, company, or URL text.">
              <HBars items={data.actions} />
            </Card>
            <Card title="Session length">
              <HBars items={data.session_durations} />
            </Card>
          </div>
        </>
      )}
    </>
  );
}

function Tile({ label, value, ratio }: { label: string; value: number; ratio?: string | null }) {
  return <StatTile label={label} value={n(value)} note={ratio} />;
}

function Card({ title, note, wide, children }: { title: string; note?: string; wide?: boolean; children: ReactNode }) {
  return (
    <section className={`card an-card ${wide ? "wide" : ""}`}>
      <h3>{title}</h3>
      {note && <p className="hint">{note}</p>}
      {children}
    </section>
  );
}

/** These are independent counters, not a conversion sequence. */
function TrackerCounts({ items, onPick }: { items: Bar[]; onPick: (label: string) => void }) {
  const groups = [
    { title: "Distinct tracked jobs", names: ["Matches", "Opened"] },
    { title: "All application records (includes repeats)", names: ["Applied"] },
    { title: "Current distinct job stages", names: ["Interviewing", "Offer"] },
  ];
  return <div className="chart-independent">{groups.map(group => <section className="chart-independent-group" key={group.title}>
    <h4>{group.title}</h4><ul>{items.filter(b => group.names.includes(b.label)).map(b => <li key={b.label}>
      <button type="button" className="text-button" onClick={() => onPick(b.label)}>{b.label === "Interviewing" ? "Interviewing (including offers)" : b.label}</button>
      <span className="num">{n(b.value)}</span>
    </li>)}</ul></section>)}</div>;
}

/** Companies that runs found for you, from found to useful, and what finding them took. */
function CompanyGrowth({ growth }: { growth: Growth }) {
  const { steps, not_read, runs, efficiency: e, unsaved } = growth;
  const name = (at: string) => Number.isNaN(Date.parse(at)) ? at : new Date(at).toLocaleString();
  const columns = (title: string, note: string, unit: string, pick: (r: GrowthRun) => number | null) => (
    <Card title={title} note={note}>
      <Columns label={title} unit={unit} first={day(runs[0].at)} last="Latest" note="One column per finished run, in run order."
        items={runs.map((r) => {
          const value = pick(r);
          return { key: r.at, name: name(r.at), tick: day(r.at), value, zeroMarker: value === 0,
            tip: value == null ? <>Not recorded for this run</> : <><strong>{n(value)} {unit}</strong>{when(r.at)}</> };
        })} />
    </Card>
  );
  return (
    <>
      <h2 className="an-section">Companies found for you</h2>
      <div className="an-grid">
        <Card title="From found to useful" note={`Companies from web search and the open company list, as they are now.${unsaved.length ? ` ${n(unsaved.length)} can't be saved yet: close your company list if it's open in another program.` : ""}`}>
          <HBars items={steps} />
        </Card>
        <Card title="Watched, but not read at the moment" note={`Your list has ${n(growth.companies)} companies with ${n(growth.boards)} job boards.`}>
          {not_read.length ? <HBars items={not_read} /> : <p className="hint">Every company you watch is being read.</p>}
        </Card>
        {runs.length > 0 && <>
          {columns("Companies added each run", "No column means that nothing new fit, which is normal.", "companies added", (r) => r.added)}
          {columns("Companies watched after each run", "Recorded from this version on.", "companies watched", (r) => r.watched)}
        </>}
      </div>
      {e.runs > 0 && <p className="hint an-foot">
        In the last {e.runs === 1 ? "run" : `${n(e.runs)} runs`}, finding companies took {n(e.requests)} requests and added {n(e.added)}
        {e.requests_per_company != null ? `, about ${n(e.requests_per_company)} requests for each` : ""}.
        {e.known_share != null ? ` ${e.known_share}% of the job boards in the search results were yours already.` : ""}</p>}
    </>
  );
}

function NoRunsYet() {
  const { start, busy } = useRunActions();
  return (
    <Card title="Runs" wide>
      <Empty small title="No runs yet"
        action={<button type="button" className="button primary" disabled={busy} onClick={() => start("full")}>Run now</button>}>
        New matches per run, run time and job-board slow-downs appear here after the first run finishes.
      </Empty>
    </Card>
  );
}

/** The last runs: what each found, how long it took, and how often job sites asked it to slow down. */
function RunCharts({ runs }: { runs: Run[] }) {
  // Phase 2 UX completion: with no runs the three run charts used to vanish; say why and offer the first run.
  if (!runs.length) return <NoRunsYet />;
  const first = day(runs[0].at), last = "Latest";
  const detail = (r: Run) => `${when(r.at)}: ${n(r.boards_read)} boards, ${n(r.requests)} requests, ${r.minutes} min`;
  const chart = (title: string, note: string | undefined, pick: (r: Run) => number, unit: string) => (
    <Card title={title} note={note}>
      <Columns items={runs.map((r) => ({ key: r.at, name: Number.isNaN(Date.parse(r.at)) ? r.at : new Date(r.at).toLocaleString(), tick: day(r.at), value: pick(r), tip: <><strong>{n(pick(r))} {unit}</strong>{detail(r)}</> }))}
        first={first} last={last} label={title} unit={unit} note="One column per finished run, in run order." />
    </Card>
  );
  return (
    <>
      {chart("New matches each run", `Your last ${runs.length} runs.`, (r) => r.new_matches, "new matches")}
      {chart("New postings each run", undefined, (r) => r.new_postings, "new postings")}
      {chart("Minutes each run", undefined, (r) => r.minutes, "minutes")}
      {chart("Boards paused each run", "Job sites that asked Pathfinder to slow down. They're read on the next run.", (r) => r.paused, "boards paused")}
    </>
  );
}
