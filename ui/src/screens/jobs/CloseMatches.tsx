import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send } from "../../api";
import { Empty, ErrorNote, External, Icon, QuickView } from "../../components/bits";
import { toast } from "../../live";
import { n } from "../../format";
import { useSummary } from "../../queries";
import { tidy } from "./text";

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
  const job = jobs.find((item) => item.key === selected) ?? null;
  async function add(job: CloseMatch) {
    await send("close-matches/add", "POST", { key: job.key, why: `${job.kind}: ${job.why}` });
    await client.invalidateQueries({ queryKey: ["close-matches"] });
    await client.invalidateQueries({ queryKey: ["jobs"] });
    await client.invalidateQueries({ queryKey: ["summary"] });
    toast("Added to Your matches.", "good");
    setSelected(null);
  }
  async function skip(job: CloseMatch) {
    await send("close-matches/skip", "POST", { key: job.key });
    await client.invalidateQueries({ queryKey: ["close-matches"] });
    setSelected(null);
  }
  if (!close.data) return close.error ? <ErrorNote error={close.error} /> : <p className="quiet">Loading close matches</p>;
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
        <p className="hint">These missed Your matches by one check. Add one to keep it, or mark Not for me.</p>
        <ul className="close-list">
          {jobs.map((item) => (
            <li key={item.key} className={item.key === selected ? "is-selected" : ""}>
              <div>
                <button type="button" className="job-title" onClick={() => setSelected(item.key)}>{item.title}</button>
                <span className="quiet"> {item.company} · {item.region || item.locations.join("; ")}</span>
                <p className="quiet">{item.why}</p>
              </div>
              <span>
                <button className="button" onClick={() => void add(item)}>Add to Your matches</button>
                <button className="text-button" onClick={() => void skip(item)}>Not for me</button>
              </span>
            </li>
          ))}
        </ul>
      </div>
      <QuickView open={Boolean(job)} onClose={() => setSelected(null)} title={job?.title ?? ""}
        sub={job ? [job.company, job.region || job.locations.join("; ")].filter(Boolean).join(" · ") : null}
        foot={job && <>
          <External href={job.url} className="button primary" log={{ key: job.key, place: "close matches" }}>Open the posting <Icon name="external" /></External>
          <button className="button" onClick={() => void add(job)}>Add to Your matches</button>
          <button className="text-button" onClick={() => void skip(job)}>Not for me</button>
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
