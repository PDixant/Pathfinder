import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type SettingsData, type Summary } from "../api";
import { n } from "../format";
import { NAV, yourMatchesCount } from "../nav";
import { go } from "../router";
import { useJobs, useSummary } from "../queries";
import { CloseMatches } from "./jobs/CloseMatches";
import { Matches } from "./jobs/Matches";
import { Postings } from "./jobs/Postings";
import { Tabs } from "../components/bits";

export { JobDetails } from "./jobs/JobDetails";
export { JobFoot } from "./jobs/Matches";
export { Postings } from "./jobs/Postings";

/** Opening Jobs records the time (D3). The time before it stays for this visit, so "new since" still means something. */
function useLastSeen() {
  const client = useQueryClient();
  const [previous, setPrevious] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    send<{ previous: string | null; now: string }>("jobs/seen", "POST", {})
      .then((r) => { if (live) setPrevious(r.previous); client.invalidateQueries({ queryKey: ["summary"] }); })
      .catch(() => { if (live) setPrevious(null); });
    return () => { live = false; };
  }, [client]);
  return previous;
}

/** Jobs: To review, Interested, Close matches, All saved postings (Dec 2026 redesign). */
export function JobsScreen({ view }: { view: "jobs" | "close" | "interested" }) {
  const summary = useSummary();
  const previous = useLastSeen();
  const close = useQuery({ queryKey: ["close-matches"], queryFn: () => api<{ jobs: CloseMatch[] }>("close-matches") });
  return (
    <>
      <header className="page-head with-tabs">
        <h1>Jobs</h1>
        {summary.data && !summary.data.last_run
          ? <p className="page-meta jobs-windows">No runs yet. Check Search setup and your resume, then press Run now. The first check reads every watched company.</p>
          : <PostedWindows />}
        <JobsTabs view={view} yourMatches={summary.data ? n(summary.data.jobs.to_review ?? yourMatchesCount(summary.data) ?? 0) : ""}
          interested={summary.data?.jobs.interested ? n(summary.data.jobs.interested) : ""}
          closeMatches={close.data ? n(close.data.jobs.length) : ""} />
      </header>
      <hr className="character" style={{ marginBottom: 24 }} />
      {view === "jobs" && summary.data?.last_run && <SinceStrip summary={summary.data} previous={previous} />}
      {view === "close" ? <CloseMatches /> : <Matches applied={false} view={view === "interested" ? "interested" : "review"} />}
    </>
  );
}

export function AppliedJobs() {
  return <Matches applied />;
}

export function PostingsScreen() {
  return (
    <>
      <header className="page-head with-tabs">
        <h1>{NAV.jobs}</h1>
        <JobsTabs view="all" yourMatches="" closeMatches="" />
      </header>
      <hr className="character" style={{ marginBottom: 32 }} />
      <Postings />
    </>
  );
}

type CloseMatch = {
  key: string; company: string; title: string; url: string; locations: string[]; region: string;
  why: string; kind: string; rank?: { score: number; reasons: [string, number][] } | null;
};

/** R2-12: the same underline tabs as Applications and Stats (R2 02 draws Jobs with underline tabs). */
function JobsTabs({ view, yourMatches, interested = "", closeMatches }: {
  view: "jobs" | "close" | "all" | "interested"; yourMatches: string; interested?: string; closeMatches: string;
}) {
  return (
    <Tabs label="Jobs views" active={view} onPick={(id) => go("jobs", id === "jobs" ? {} : { view: id })} items={[
      { id: "jobs", label: NAV.yourMatches, count: yourMatches },
      { id: "interested", label: "Interested", count: interested },
      { id: "close", label: "Close matches", count: closeMatches },
      { id: "all", label: NAV.allPostings },
    ]} />
  );
}

function PostedWindows() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<SettingsData>("settings"), staleTime: 10_000 });
  const hours = settings.data?.sections.flatMap((section) => section.fields).find((field) => field.key === "max_age_hours")?.value;
  const posted = typeof hours === "number" ? hours : 48;
  // R2-04: the old line ended "Found filter: days" with no number. The Found filter is the toolbar chip; this line
  // names only the Settings rule (Posted within), in the same words Settings uses.
  return <p className="page-meta jobs-windows">Posted within {posted} hours</p>;
}

/** 08 §6: one line under the header. What is new since you last looked, then what waits elsewhere.
 *  When nothing new is left it becomes one of the two end-of-review states. */
function SinceStrip({ summary, previous }: { summary: Summary; previous: string | null | undefined }) {
  const jobs = summary.jobs;
  const all = useJobs();
  // Counted against the visit before this one; it falls as you decide, which is what ends the review.
  const since = previous ? Date.parse(previous) : NaN;
  const undecided = (all.data ?? []).filter((j) => j.open && !j.same_as && (j.status === "New" || j.status === "Old" || !j.status));
  const fresh = Number.isNaN(since) ? 0 : undecided.filter((j) => j.found && Date.parse(j.found) > since).length;
  const toReview = all.data ? undecided.length : jobs.to_review ?? 0;
  const interested = jobs.interested ?? 0;
  const needsYou = jobs.needs_you ?? 0;
  const issues = summary.companies.issues ?? 0;
  const elsewhere = [
    interested ? <button key="i" type="button" className="text-button" onClick={() => go("jobs", { view: "interested" })}>{n(interested)} interested</button> : null,
    needsYou ? <button key="a" type="button" className="text-button" onClick={() => go("applications", { view: "list", group: "needs-you" })}>{n(needsYou)} {needsYou === 1 ? "application needs" : "applications need"} you</button> : null,
    issues ? <button key="c" type="button" className="text-button" onClick={() => go("companies", { problems: "1" })}>{n(issues)} {issues === 1 ? "company" : "companies"} could not be read</button> : null,
  ].filter(Boolean);
  const join = (parts: React.ReactNode[]) => parts.flatMap((part, i) => (i ? [<span key={`s${i}`} aria-hidden="true"> · </span>, part] : [part]));
  if (toReview === 0) {
    return (
      <section className="since-strip is-done" aria-label="Review status">
        <p className="since-title">Nothing to review</p>
        <p className="since-detail">Every job found so far has a decision. The next run adds new ones here.{elsewhere.length ? " " : ""}{join(elsewhere)}</p>
      </section>
    );
  }
  if (fresh === 0 && previous) {
    return (
      <section className="since-strip is-done" aria-label="Review status">
        <p className="since-title">You are through everything new</p>
        <p className="since-detail">{n(toReview)} earlier {toReview === 1 ? "job is" : "jobs are"} still undecided below.{elsewhere.length ? " " : ""}{join(elsewhere)}</p>
      </section>
    );
  }
  return (
    <section className="since-strip" aria-label="Review status">
      <p className="since-detail">
        {join([
          <span key="n"><strong className="num">{n(fresh || toReview)}</strong> {fresh ? "new since you last looked" : "to review"}</span>,
          ...elsewhere,
        ])}
      </p>
    </section>
  );
}
