import { useQuery } from "@tanstack/react-query";
import { api, type SettingsData } from "../api";
import { n } from "../format";
import { NAV, yourMatchesCount } from "../nav";
import { go } from "../router";
import { useSummary } from "../queries";
import { CloseMatches } from "./jobs/CloseMatches";
import { Matches } from "./jobs/Matches";
import { Postings } from "./jobs/Postings";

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
        <PostedWindows />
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
      <header className="page-head">
        <h1>{NAV.postings}</h1>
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

function JobsTabs({ view, yourMatches, closeMatches }: { view: "jobs" | "close"; yourMatches: string; closeMatches: string }) {
  return (
    <nav className="jobs-tabs" aria-label="Jobs views">
      <button type="button" className={view === "jobs" ? "button small is-on" : "button small"}
        aria-current={view === "jobs" ? "page" : undefined} onClick={() => go("jobs")}>
        Your matches{yourMatches !== "" && <span className="num">{yourMatches}</span>}
      </button>
      <button type="button" className={view === "close" ? "button small is-on" : "button small"}
        aria-current={view === "close" ? "page" : undefined} onClick={() => go("close")}>
        Close matches{closeMatches !== "" && <span className="num">{closeMatches}</span>}
      </button>
    </nav>
  );
}

function PostedWindows() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<SettingsData>("settings"), staleTime: 10_000 });
  const hours = settings.data?.sections.flatMap((section) => section.fields).find((field) => field.key === "max_age_hours")?.value;
  const posted = typeof hours === "number" ? hours : 48;
  // R2-04: the old line ended "Found filter: days" with no number. The Found filter is the toolbar chip; this line
  // names only the Settings rule (Posted within), in the same words Settings uses.
  return <p className="jobs-windows">Posted within {posted} hours</p>;
}
