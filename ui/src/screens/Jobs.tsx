import { useQuery } from "@tanstack/react-query";
import { api, type SettingsData } from "../api";
import { n } from "../format";
import { NAV, yourMatchesCount } from "../nav";
import { go } from "../router";
import { useSummary } from "../queries";
import { CloseMatches } from "./jobs/CloseMatches";
import { Matches } from "./jobs/Matches";
import { Postings } from "./jobs/Postings";
import { Tabs } from "../components/bits";

export { JobDetails } from "./jobs/JobDetails";
export { JobFoot } from "./jobs/Matches";
export { Postings } from "./jobs/Postings";

/** Jobs: your matches and close matches. Tracking and diagnostics live elsewhere. */
export function JobsScreen({ view }: { view: "jobs" | "close" }) {
  const summary = useSummary();
  const close = useQuery({ queryKey: ["close-matches"], queryFn: () => api<{ jobs: CloseMatch[] }>("close-matches") });
  return (
    <>
      <header className="page-head with-tabs">
        <h1>Jobs</h1>
        {summary.data && !summary.data.last_run
          ? <p className="page-meta jobs-windows">No runs yet. Check Search setup and your resume, then press Run now. The first check reads every watched company.</p>
          : <PostedWindows />}
        <JobsTabs view={view} yourMatches={summary.data ? n(yourMatchesCount(summary.data) ?? 0) : ""}
          closeMatches={close.data ? n(close.data.jobs.length) : ""} />
      </header>
      <hr className="character" style={{ marginBottom: 32 }} />
      {view === "close" ? <CloseMatches /> : <Matches applied={false} />}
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
function JobsTabs({ view, yourMatches, closeMatches }: { view: "jobs" | "close" | "all"; yourMatches: string; closeMatches: string }) {
  return (
    <Tabs label="Jobs views" active={view} onPick={(id) => go("jobs", id === "jobs" ? {} : { view: id })} items={[
      { id: "jobs", label: "Your matches", count: yourMatches },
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
