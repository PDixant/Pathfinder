import { useId, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Empty, ErrorNote, StatTile, useTip } from "../components/bits";
import { useRunActions } from "../components/RunControls";
import { TableSkeleton } from "../components/Table";
import { SegmentedControl, SegmentedControlItem } from "../components/ui/segmented-control";
import { day, n, when } from "../format";
import { go } from "../router";
import { usePipeline } from "./Pipeline";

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
type Column = { key: string; value: number; good?: number; tip: ReactNode; /** row name in the numbers table */ name?: string };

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

/** Unlabelled is a leftover bucket, so it never sits between real levels. */
function unlabelledLast(items: Bar[]): Bar[] {
  const tail = items.filter((b) => b.label === "Unlabelled");
  return tail.length ? [...items.filter((b) => b.label !== "Unlabelled"), ...tail] : items;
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
        <p className="lede">This is a snapshot of the tracker right now. It is not a stored history of past cohorts.</p>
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
                opened stay in the funnel and in Your usage. Every number comes from the tracker; none are estimated. */}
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
                tip: <><strong>{n(x.value)} new {x.value === 1 ? "match" : "matches"}</strong>{day(x.day)}: {n(x.good)} Good or Strong</> }))}
                first={day(d.days[0])} last="Today" label="New matches a day" />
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
            <Card title="From match to offer" note="Opened counts only postings opened from Pathfinder, logged since Dec 9. Applied and later come from the status you set, so marking jobs keeps this right.">
              <HBars items={d.funnel} onPick={(label) => {
                if (label === "Applied") go("applied");
                else if (label === "Opened") go("jobs", { opened: "1", found: "any" });
                else if (label === "Interviewing" || label === "Offer") go("jobs", { status: label, found: "any" });
                else go("jobs", { found: "any" });
              }} />
            </Card>
            <Card title={`Postings you opened a day, last ${span} days`}>
              <Columns items={d.opened_by_day.map((x) => ({ key: x.day, value: x.value,
                tip: <><strong>{n(x.value)} opened</strong>{day(x.day)}</> }))} first={day(d.days[0])} last="Today" label="Postings opened a day" />
            </Card>
          </div>

          <h2 className="an-section">Runs and job boards</h2>
          <div className="an-grid">
            <Card title={`Postings first seen a day, last ${span} days`} note="Every posting on every board, matched or not.">
              <Columns items={d.postings_by_day.map((x) => ({ key: x.day, value: x.value,
                tip: <><strong>{n(x.value)} postings</strong>{day(x.day)}</> }))} first={day(d.days[0])} last="Today" label="Postings first seen a day" />
            </Card>
            <Card title="Companies by what happened on the last run" note={`${n(d.totals.watched)} companies watched.`}>
              <HBars items={d.results} onPick={(label) => {
                const result = Object.entries({
                  Read: "OK", "Paused, read next run": "RETRY", "Careers page unreadable": "NO JOBS READ",
                  "No board found": "NOT FOUND", "Same board as another": "SAME BOARD", "You check it yourself": "MANUAL",
                  Error: "ERROR", "Waiting to be found": "PENDING",
                }).find(([name]) => name === label)?.[1];
                go("companies", result ? { result } : {});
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
              <Columns
                items={data.events_by_day.map((x) => ({
                  key: x.day, value: x.value,
                  tip: <><strong>{n(x.value)} {x.value === 1 ? "event" : "events"}</strong>{day(x.day)}</>,
                }))}
                first={first} last={last} label={`Events a day, last ${shown} days`}
              />
            </Card>
            <Card title={`Postings opened a day, last ${shown} days`}>
              <Columns
                items={data.opens_by_day.map((x) => ({
                  key: x.day, value: x.value,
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

function toneFor(label: string, tones: boolean): string {
  if (label === "Unlabelled") return "is-other";
  if (!tones) return "is-count";
  if (label === "Strong") return "is-strong";
  if (label === "Good") return "is-tier";
  if (label === "Fair") return "is-fair";
  if (label === "Weak") return "is-weak";
  return "is-count";
}

/**
 * Horizontal bars. Yield charts draw Good or Strong over the total.
 * A chart titled for Good or Strong scales to that count, so a large weak company stays short.
 * A bar opens Jobs or Companies filtered when onPick is set.
 */
function HBars({ items, withGood = false, scale = "value", tones = false, unlabelledLast: pin = false, onPick }: {
  items: Bar[]; withGood?: boolean; scale?: "value" | "good"; tones?: boolean; unlabelledLast?: boolean;
  onPick?: (label: string) => void;
}) {
  const tip = useTip();
  const rows = pin ? unlabelledLast(items) : items;
  const measure = (b: Bar) => (scale === "good" ? b.good ?? 0 : b.value);
  const max = Math.max(1, ...rows.map(measure));
  const total = rows.reduce((sum, b) => sum + b.value, 0);
  if (!rows.some((b) => b.value || (b.good ?? 0) > 0)) return <p className="hint">Nothing yet.</p>;
  const widthOf = (amount: number) => (amount > 0 ? `max(2px, ${(amount / max) * 100}%)` : "0%");
  return (
    <>
      {withGood && (
        <p className="an-legend">
          <span><i className="an-swatch is-yield" aria-hidden="true" /> Good or Strong</span>
          {scale === "value"
            ? <span><i className="an-swatch is-total" aria-hidden="true" /> All open</span>
            : <span>Bar length is Good or Strong</span>}
        </p>
      )}
      <ul className="hbars" onMouseLeave={tip.hide}>
        {rows.map((b) => {
          const good = b.good ?? 0;
          const yieldPct = withGood ? share(good, b.value) : null;
          const part = tones ? share(b.value, total) : null;
          return (
            <li key={b.label} onMouseMove={(e) => tip.show(e, <><strong>{b.label}</strong>{withGood
              ? <>{n(good)} Good or Strong of {n(b.value)}{yieldPct ? ` (${yieldPct})` : ""}</>
              : <>{n(b.value)}{part ? ` (${part})` : ""}</>}</>)}>
              {onPick ? (
                <button type="button" className="hbar-label text-button" title={b.label} onClick={() => onPick(b.label)}>{b.label}</button>
              ) : (
                <span className="hbar-label" title={b.label}>{b.label}</span>
              )}
              <span className="hbar-track">
                {withGood && scale === "value" && <span className="hbar-fill is-total" style={{ width: widthOf(b.value) }} />}
                <span className={`hbar-fill ${withGood ? "is-yield" : toneFor(b.label, tones)}`}
                  style={{ width: widthOf(withGood ? good : b.value) }} />
              </span>
              <span className="hbar-value num">{withGood
                ? <>{n(good)}<span className="quiet"> / {n(b.value)}{yieldPct ? ` (${yieldPct})` : ""}</span></>
                : <>{n(b.value)}{part && <span className="quiet"> ({part})</span>}</>}</span>
            </li>
          );
        })}
      </ul>
      {tip.node}
    </>
  );
}

/** Columns over time, one per day or per run, with a hover note and a table for screen readers. */
function Columns({ items, first, last, label }: { items: Column[]; first: string; last: string; label: string }) {
  const tip = useTip();
  const max = Math.max(1, ...items.map((x) => x.value));
  const yieldDays = items.some((x) => x.good !== undefined);
  // B5: the per-column numbers were only in a hover note (and a hidden table). One table, shown on request,
  // so keyboard and touch users can read them too; screen readers always have it.
  const [numbers, setNumbers] = useState(false);
  const tableId = useId();
  return (
    <figure className="weeks an-columns">
      <figcaption className="sr-only">{label}</figcaption>
      {yieldDays && (
        <p className="an-legend">
          <span><i className="an-swatch is-yield" aria-hidden="true" /> Good or Strong</span>
          <span><i className="an-swatch is-total" aria-hidden="true" /> All new</span>
        </p>
      )}
      <span className="an-max num" aria-hidden="true">{n(max)}</span>
      <div className="week-bars days" onMouseLeave={tip.hide} style={{ gridTemplateColumns: `repeat(${items.length}, 1fr)` }}>
        {items.map((x) => (
          <div key={x.key} className="week" onMouseMove={(e) => tip.show(e, x.tip)}>
            {x.value > 0 && (
              <div className={`week-bar ${x.good !== undefined ? "is-yield" : ""}`} style={{ height: `${(x.value / max) * 100}%` }}>
                {x.good ? <span className="week-good" style={{ height: `${Math.min(100, (x.good / x.value) * 100)}%` }} /> : null}
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="week-axis" aria-hidden="true"><span>{first}</span><span>{last}</span></div>
      <button type="button" className="text-button an-numbers-toggle" aria-expanded={numbers} aria-controls={tableId}
        onClick={() => setNumbers((v) => !v)}>{numbers ? "Hide the numbers" : "Show the numbers"}</button>
      <table id={tableId} className={numbers ? "an-numbers" : "sr-only"}><caption className={numbers ? "sr-only" : undefined}>{label}</caption>
        <tbody>{items.map((x) => <tr key={x.key}><th scope="row">{x.name ?? x.key}</th><td className="num">{n(x.value)}{x.good !== undefined ? `, ${n(x.good)} Good or Strong` : ""}</td></tr>)}</tbody></table>
      {tip.node}
    </figure>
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
      <Columns items={runs.map((r) => ({ key: r.at, name: when(r.at), value: pick(r), tip: <><strong>{n(pick(r))} {unit}</strong>{detail(r)}</> }))}
        first={first} last={last} label={title} />
    </Card>
  );
  return (
    <>
      {chart("New matches each run", `Your last ${runs.length} runs.`, (r) => r.new_matches, "new matches")}
      {chart("New postings each run", undefined, (r) => r.new_postings, "new postings")}
      {chart("Minutes each run", undefined, (r) => Math.round(r.minutes), "minutes")}
      {chart("Boards paused each run", "Job sites that asked Pathfinder to slow down. They're read on the next run.", (r) => r.paused, "boards paused")}
    </>
  );
}
