import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send } from "../../api";
import { Confirm, Empty, ErrorNote, External, Icon, QuickView } from "../../components/bits";
import { toast } from "../../live";
import { day, n } from "../../format";
import { loadPrefs, savePrefs } from "../../queries";
import { TableSkeleton } from "../../components/Table";
import { outOf100 } from "../../components/Fit";
import { tidy } from "./text";
import { turnOffCompany } from "./JobDetails";

const outcomes = {
  review: "Review", pending: "Pending", eligible: "Eligible", tracked: "Tracked", excluded: "Excluded",
};
type Outcome = keyof typeof outcomes;
type Candidate = {
  key: string; company: string; title: string; url: string; locations: string[]; provider: string;
  posted: string | null; first_seen: string | null; outcome: Outcome; older: boolean; hard: boolean; skipped?: boolean;
  reasons: { code: string; text: string }[]; missing: string[]; confidence: string; action: string; score: number | null;
};
type Inventory = {
  jobs: Candidate[]; total_open: number; total: number; counts: Partial<Record<Outcome, number>>;
  hidden_disabled: number; hidden_skipped: number; unchecked?: number; next_offset: number | null;
};
type Decision = "add" | "skip" | "undo" | "off";
const pageSize = 25;

function reason(job: Candidate) {
  return job.reasons.map(r => r.text).join(" · ") || ({
    eligible: "Fits your current preferences.", tracked: "Already in your tracker.",
    review: "Check the posting against your preferences.", pending: "Waiting for more information.",
    excluded: "Excluded by your settings or a previous decision.",
  })[job.outcome];
}

export function CloseMatches() {
  const client = useQueryClient();
  const [outcome, setOutcome] = useState<Outcome>(() => {
    const saved = loadPrefs("inventory", { outcome: "review" as Outcome }).outcome;
    return Object.hasOwn(outcomes, saved) ? saved : "review";
  });
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inventory = useQuery({
    queryKey: ["review-inventory", outcome, offset],
    queryFn: ({ signal }) => api<Inventory>(`review-inventory?outcome=${outcome}&limit=${pageSize}&offset=${offset}`, { signal }),
    staleTime: 10_000,
    placeholderData: (previous) => previous,
    // Each request sorts more of the backlog left by a settings change or an update.
    refetchInterval: (query) => (query.state.data?.unchecked ? 3_000 : false),
  });
  // The last answer keeps the group counts steady while another page loads; its jobs are never shown as this page's.
  const counts = inventory.data?.counts;
  const data = inventory.isPlaceholderData ? undefined : inventory.data;
  const jobs = data?.jobs ?? [];
  const job = jobs.find(item => item.key === selected);
  // A live result can shrink after skipping, adding or refiltering the last candidate.
  useEffect(() => {
    if (data && offset && !data.jobs.length) {
      setOffset(Math.max(0, Math.floor(((data.total ?? 0) - 1) / pageSize) * pageSize));
    }
    if (data && selected && !job) setSelected(null);
  }, [data, offset, selected, job]);

  function changePage(next: number, group = outcome) {
    setSelected(null);
    setOffset(next);
    setOutcome(group);
    savePrefs("inventory", { outcome: group });
  }

  async function decide(item: Candidate, decision: Decision) {
    if (busy || (decision === "undo" ? !item.skipped : item.hard || !["eligible", "review", "pending"].includes(item.outcome))) return;
    setBusy(true);
    try {
      if (decision === "off") {
        if (!await turnOffCompany(item.company, client)) return;
      } else {
        await send(`close-matches/${decision === "add" ? "add" : "skip"}`, "POST", decision === "add"
          ? { key: item.key, why: reason(item), confirm: true } : { key: item.key, undo: decision === "undo" });
        toast({ add: "Added. It's in To review now.", skip: "Moved to Excluded.", undo: "Brought back." }[decision], "good");
      }
      setSelected(null);
      await Promise.all(["review-inventory", "jobs", "summary", "postings", "posting-details"].map(
        key => client.invalidateQueries({ queryKey: [key] })));
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not save that decision.", "bad");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`jobs-workspace ${job ? "has-inspector" : ""}`}>
      <section className="jobs-main close-matches" aria-label="Saved candidates">
        <p className="hint">These missed To review, or are waiting for details. Open postings of any age are here, with the reason each one missed. Pending means evidence is missing. Verify availability on the employer’s site.</p>
        <div className="toolbar" role="group" aria-label="Review outcome">
          {(Object.keys(outcomes) as Outcome[]).map(value => (
            <button type="button" className={`button small ${value === outcome ? "primary" : ""}`} key={value}
              aria-pressed={value === outcome} onClick={() => changePage(0, value)}>
              {outcomes[value]}{counts && ` (${n(counts[value] ?? 0)})`}
            </button>
          ))}
        </div>
        <ErrorNote error={inventory.error} onRetry={() => void inventory.refetch()} />
        {!data && !inventory.error && <TableSkeleton label="Loading close matches" />}
        {data && <>
          <div className="toolbar">
            <span role="status" className="num">{outcomes[outcome]} · {jobs.length ? `${n(offset + 1)}–${n(offset + jobs.length)}` : "0"} of {n(data.total ?? 0)}</span>
            <button type="button" className="button small" disabled={offset === 0}
              onClick={() => changePage(Math.max(0, offset - pageSize))}>Previous</button>
            <button type="button" className="button small" disabled={data.next_offset == null}
              onClick={() => changePage(data.next_offset ?? offset)}>Next</button>
          </div>
          <p className="hint">Live inventory · {n(data.total_open)} saved open postings across all groups. Counts and pages can change during a scan.</p>
          {!!data.unchecked && <p className="hint">{n(data.unchecked)} saved postings are still being sorted with your current settings. They aren't in these counts yet.</p>}
          {(!!data.hidden_disabled || !!data.hidden_skipped) && <p className="hint">
            Hidden from suggestions · {n(data.hidden_disabled)} from disabled companies · {n(data.hidden_skipped)} dismissed.
          </p>}
          {!jobs.length ? <Empty small title={`No jobs in ${outcomes[outcome]}`}>Choose a different group or check again after a scan.</Empty> : (
            <ul className="close-list">
              {jobs.map(item => (
                <li key={item.key} className={item.key === selected ? "is-selected" : ""}>
                  <div>
                    <button type="button" className="job-title" onClick={() => setSelected(item.key)}
                      aria-expanded={item.key === selected}>{item.title || "Unverified job title"}</button>
                    <p>{item.company} · {item.locations.join("; ") || "Location unknown"}</p>
                    <p className="quiet">{reason(item)}</p>
                  </div>
                  <span className="quiet">{item.older ? "Older · " : ""}{item.posted ? `Posted ${day(item.posted)}` : `First seen ${day(item.first_seen)}`}</span>
                </li>
              ))}
            </ul>
          )}
        </>}
      </section>
      <QuickView takeFocus open={Boolean(job)} onClose={() => setSelected(null)} title={job?.title || "Unverified job title"}
        sub={job?.company} foot={job?.url && (
          <External href={job.url} className="button primary" log={{ key: job.key, place: "close matches" }}>Open the posting <Icon name="external" /></External>
        )}>
        {job && <CandidateDetails key={job.key} job={job} busy={busy || inventory.isError} decide={decide} />}
      </QuickView>
    </div>
  );
}

function CandidateDetails({ job, busy, decide }: {
  job: Candidate; busy: boolean; decide: (item: Candidate, decision: Decision) => Promise<void>;
}) {
  const [confirm, setConfirm] = useState(false);
  const description = useQuery({
    queryKey: ["description", job.key],
    queryFn: () => api<{ text: string | null }>(`description?key=${encodeURIComponent(job.key)}`),
  });
  return (
    <div className="details details-split">
      <section className="sheet-section">
        <h3>{outcomes[job.outcome]}</h3>
        <p>{reason(job)}</p>
        {job.missing?.length > 0 && <p>Missing · {job.missing.join(", ")}</p>}
        {job.action && <p>{job.action}</p>}
        {job.skipped && <button className="button" disabled={busy} onClick={() => void decide(job, "undo")}>Bring it back</button>}
        {!job.hard && (job.outcome === "review" || job.outcome === "eligible" || job.outcome === "pending") && <>
          {confirm ? <div role="group" aria-label="Confirm addition">
            <p>{job.outcome === "pending" ? "Details are missing. Add this job manually without confirming its eligibility?" : "Keep this job even if it misses your preferences?"} Your search rules stay the same.</p>
            <button className="button primary" disabled={busy} onClick={() => void decide(job, "add")}>Confirm addition</button>
            <button className="text-button" onClick={() => setConfirm(false)}>Cancel</button>
          </div> : <div className="file-actions">
            <button className="button" disabled={busy} onClick={() => setConfirm(true)}>Add to To review</button>
            <button className="text-button" disabled={busy} onClick={() => void decide(job, "skip")}>Not for me</button>
            <Confirm label={`Turn off ${job.company}`} question="Stop watching this company and hide its jobs?"
              yes="Turn off" disabled={busy} onYes={() => void decide(job, "off")} />
          </div>}
        </>}
      </section>
      <section className="sheet-section">
        <h3>About the job</h3>
        <dl className="facts">
          <div><dt>Location</dt><dd>{job.locations.join("; ") || "Not listed"}</dd></div>
          <div><dt>Source</dt><dd>{job.provider}</dd></div>
          <div><dt>First seen</dt><dd>{day(job.first_seen)}</dd></div>
          {job.confidence && <div><dt>Confidence</dt><dd>{job.confidence}</dd></div>}
          {job.score != null && <div><dt>Match score</dt><dd>{outOf100(job.score)} out of 100</dd></div>}
        </dl>
      </section>
      <section className="sheet-section">
        <h3>Description</h3>
        {description.isLoading && <p className="hint">Loading the description</p>}
        <ErrorNote error={description.error} />
        {description.data && (description.data.text
          ? <div className="reading">{tidy(description.data.text)}</div>
          : <p className="hint">Description unavailable. Check the employer’s site.</p>)}
      </section>
    </div>
  );
}
