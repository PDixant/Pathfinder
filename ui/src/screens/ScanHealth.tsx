import { useQuery } from "@tanstack/react-query";
import { api, type Company, type SourceHealth } from "../api";
import { ErrorNote } from "../components/bits";
import { n, when } from "../format";

const explanations: Record<string, string> = {
  complete: "Full list read.",
  empty_verified: "The full list was verified empty.",
  partial: "Only part of the list was read. Some jobs may be missing.",
  scoped: "The search covered a subset of this board. Other listings may exist.",
  blocked: "The site blocked access. Check the employer’s careers page directly.",
  rate_limited: "The site asked for a pause. Wait for a later run.",
  deferred: "Deferred until a later run.",
  retryable: "The read failed. Try checking again later.",
  failed: "The read failed. Check the board link or try again later.",
  cancelled: "The scan stopped before the list was complete.",
  unsupported: "This site needs a different reader. Check the careers page directly.",
  malformed: "The response was unreadable. Check the board link.",
  not_found: "The source was not found. Verify its link.",
  unresolved: "No verified source yet. Check the link.",
  manual: "Check this source directly.",
  snoozed: "Temporarily paused. Check now to retry early.",
  off: "Watching is off.",
};

export function verified(source: SourceHealth) {
  return source.coverage === "complete" || source.coverage === "empty_verified";
}

export function openCount(source: SourceHealth) {
  if (source.open == null) return "Unknown";
  if (verified(source)) return n(source.open);
  return source.open ? `${n(source.open)} seen` : "Unknown";
}

function report(value: number | null | undefined) {
  return value == null ? "Unknown" : n(value);
}

function Reading({ source }: { source: SourceHealth }) {
  const m = source.metrics;
  return (
    <>
      <p>{explanations[source.coverage ?? ""] ?? "Coverage unverified."}</p>
      <dl className="facts">
        <div><dt>Last attempt</dt><dd>{when(source.checked) || "Not recorded"}</dd></div>
        <div><dt>Last full read</dt><dd>{when(source.last_complete) || "Not recorded"}</dd></div>
        {m && <>
          <div><dt>Pages read</dt><dd>{report(m.pages)}</dd></div>
          <div><dt>Records received</dt><dd>{report(m.raw)}{m.expected != null ? ` of ${n(m.expected)} expected` : ""}</dd></div>
          <div><dt>Invalid / duplicate</dt><dd>{report(m.invalid)} / {report(m.duplicates)}</dd></div>
        </>}
      </dl>
      {m?.continuation && <p className="hint">More pages remain for a later run.</p>}
    </>
  );
}

export function SourceDetails({ company }: { company: Company }) {
  return (
    <section className="sheet-section" aria-label="Source coverage">
      <h3>Source coverage</h3>
      {company.snoozed_until && Date.parse(company.snoozed_until) > Date.now() &&
        <p>Paused until {when(company.snoozed_until)}. Check now to retry early.</p>}
      <Reading source={company} />
      {company.sources?.map((s, i) => (
        <details key={i}>
          <summary>Source {i + 1} · {s.provider || "Unknown"} · {openCount(s)}</summary>
          <Reading source={s} />
        </details>
      ))}
      {!verified(company) && <p className="hint">Availability is unverified. Jobs saved earlier may still appear.</p>}
    </section>
  );
}

type Ledger = {
  planned: number; attempted: number; skipped: number; partial: number; unknown_raw: number;
  raw: number; invalid: number; normalized: number; duplicates: number;
  new: number; updated: number; pending_details: number; evicted: number;
  closed: number; reopened: number; tracked: number; outcomes?: Record<string, number>;
};

export function ScanLedger() {
  const ledger = useQuery({ queryKey: ["scan-ledger"], queryFn: ({ signal }) => api<Ledger | null>("scan-ledger", { signal }) });
  const row = ledger.data;
  if (ledger.error) return <ErrorNote error={ledger.error} />;
  if (!row || row.planned == null) return null;
  return (
    <details className="scan-ledger">
      <summary>Last scan · {report(row.attempted)} of {report(row.planned)} planned checks attempted</summary>
      <dl className="facts">
        <div><dt>Checks</dt><dd>{report(row.skipped)} skipped · {report(row.partial)} partial</dd></div>
        <div><dt>Source records</dt><dd>{report(row.raw)} received · {report(row.invalid)} invalid · {report(row.duplicates)} duplicates · {report(row.normalized)} normalized</dd></div>
        <div><dt>Storage</dt><dd>{report(row.new)} new · {report(row.updated)} updated · {report(row.closed)} closed · {report(row.reopened)} reopened</dd></div>
        <div><dt>Descriptions</dt><dd>{report(row.pending_details)} pending · {report(row.evicted)} evicted</dd></div>
        <div><dt>Tracked</dt><dd>{report(row.tracked)}</dd></div>
        {row.outcomes && <div><dt>Evaluations</dt><dd>{Object.entries(row.outcomes).map(([key, count]) => `${n(count)} ${key}`).join(" · ")}</dd></div>}
      </dl>
      {!!row.unknown_raw && <p>Raw counts unavailable for {n(row.unknown_raw)} checks. Received totals are incomplete.</p>}
      <p className="hint">These stages count different events. A posting can appear in several stages. Jobs shows current results after your filters.</p>
    </details>
  );
}
