import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send } from "../../api";
import { Empty, ErrorNote, External, Icon, QuickView } from "../../components/bits";
import { toast } from "../../live";
import { n } from "../../format";
import { useSummary } from "../../queries";
import { TableSkeleton } from "../../components/Table";
import { tidy } from "./text";
import { turnOffCompany } from "./JobDetails";

export type CloseMatch = {
  key: string; company: string; title: string; url: string; locations: string[]; region: string;
  why: string; kind: string; rank?: { score: number; reasons: [string, number][] } | null;
};

export function CloseMatches() {
  const client = useQueryClient();
  const summary = useSummary();
  const close = useQuery({ queryKey: ["close-matches"], queryFn: () => api<{ jobs: CloseMatch[] }>("close-matches") });
  const jobs = close.data?.jobs ?? [];
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const job = jobs.find((item) => item.key === selected) ?? null;
  function dropCloseMatch(key: string) {
    client.setQueryData<{ jobs: CloseMatch[] }>(["close-matches"], (old) =>
      old ? { jobs: old.jobs.filter((item) => item.key !== key) } : old);
  }
  function refreshAfterCloseMatch() {
    void client.invalidateQueries({ queryKey: ["close-matches"] });
    void client.invalidateQueries({ queryKey: ["jobs"] });
    void client.invalidateQueries({ queryKey: ["summary"] });
  }
  async function add(job: CloseMatch) {
    if (busy) return;
    setBusy(job.key);
    try {
      await send("close-matches/add", "POST", { key: job.key, why: `${job.kind}: ${job.why}` });
      dropCloseMatch(job.key);
      toast("Added. It's in To review now.", "good");
      setSelected(null);
      refreshAfterCloseMatch();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not add that job.", "bad");
    } finally {
      setBusy(null);
    }
  }
  async function skip(job: CloseMatch) {
    if (busy) return;
    setBusy(job.key);
    try {
      await send("close-matches/skip", "POST", { key: job.key });
      dropCloseMatch(job.key);
      setSelected(null);
      refreshAfterCloseMatch();
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not skip that job.", "bad");
    } finally {
      setBusy(null);
    }
  }
  async function turnOff(job: CloseMatch) {
    const ok = await turnOffCompany(job.company, client);
    if (!ok) return;
    client.setQueryData<{ jobs: CloseMatch[] }>(["close-matches"], (old) =>
      old ? { jobs: old.jobs.filter((item) => item.company !== job.company) } : old);
    setSelected(null);
  }
  // Phase 2 UX completion: the table skeleton every other list uses, and Try again on a failed read
  if (!close.data) return close.error
    ? <ErrorNote error={close.error} onRetry={() => void close.refetch()} />
    : <TableSkeleton label="Loading close matches" />;
  if (!jobs.length) {
    const ran = Boolean(summary.data?.last_run);
    const saved = summary.data?.postings.open ?? 0;
    return <Empty title="No close matches">
      {ran
        ? `The last run saved ${n(saved)} open ${saved === 1 ? "posting" : "postings"} and found no one-check misses from the last 7 days that would still score Good or Strong. Older misses stay out of this list. At most 30 show here.`
        : "Jobs from the last 7 days that miss by one check, and would score Good or Strong, show up here after a run. At most 30."}
    </Empty>;
  }
  return (
    <div className={`jobs-workspace ${job ? "has-inspector" : ""}`}>
      <div className="jobs-main close-matches">
        <p className="hint">These missed To review by one check. Add one to keep it, or mark Not for me.</p>
        <ul className="close-list">
          {jobs.map((item) => (
            <li key={item.key} className={item.key === selected ? "is-selected" : ""}>
              <div>
                <button type="button" className="job-title" onClick={() => setSelected(item.key)}>{item.title}</button>
                <span className="quiet"> {item.company} · {item.region || item.locations.join("; ")}</span>
                <p className="quiet">{item.why}</p>
              </div>
              <span>
                <button className="button" disabled={busy === item.key} onClick={() => void add(item)}>Add to To review</button>
                <button className="text-button" disabled={busy === item.key} onClick={() => void skip(item)}>Not for me</button>
                <button className="text-button" onClick={() => void turnOff(item)}>Turn off {item.company}</button>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <QuickView open={Boolean(job)} onClose={() => setSelected(null)} title={job?.title ?? ""}
        sub={job ? [job.company, job.region || job.locations.join("; ")].filter(Boolean).join(" · ") : null}
        foot={job && <>
          <External href={job.url} className="button primary" log={{ key: job.key, place: "close matches" }}>Open the posting <Icon name="external" /></External>
          <button className="button" disabled={busy === job.key} onClick={() => void add(job)}>Add to To review</button>
          <button className="text-button" disabled={busy === job.key} onClick={() => void skip(job)}>Not for me</button>
          <button className="text-button" onClick={() => void turnOff(job)}>Turn off {job.company}</button>
        </>}>
        {job && <CloseDetails job={job} />}
      </QuickView>
    </div>
  );
}

export function CloseDetails({ job }: { job: CloseMatch }) {
  const description = useQuery({
    queryKey: ["description", job.key],
    queryFn: () => api<{ text: string | null }>(`description?key=${encodeURIComponent(job.key)}`),
    staleTime: Infinity,
  });
  return (
    <div className="details details-split">
      <section className="sheet-section">
        <p className="eyebrow">Why it's here</p>
        <p>{job.kind}: {job.why}</p>
      </section>
      {job.rank && (
        <section className="sheet-section">
          <p className="eyebrow">Match</p>
          <p>{job.rank.score}</p>
        </section>
      )}
      <section className="sheet-section">
        <h3>About the job</h3>
        <dl className="facts">
          <div><dt>Location</dt><dd>{job.locations.join("; ") || "Not listed"}</dd></div>
          <div><dt>Region</dt><dd>{job.region || "Not listed"}</dd></div>
        </dl>
      </section>
      <section className="sheet-section">
        <h3>Description</h3>
        {description.isLoading && <p className="hint">Loading the description</p>}
        <ErrorNote error={description.error} />
        {description.data && (description.data.text
          ? <div className="reading">{tidy(description.data.text)}</div>
          : <p className="hint">The description wasn't downloaded. Open the posting to read it.</p>)}
      </section>
    </div>
  );
}
