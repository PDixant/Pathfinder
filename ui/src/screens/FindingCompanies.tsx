import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send } from "../api";
import { Confirm, External } from "../components/bits";
import { TimeSeriesChart } from "../components/charts/TimeSeriesChart";
import { n, when } from "../format";
import { toast } from "../live";
import { go } from "../router";

/** Where to look for a company yourself: its home page, or a web search when that isn't known. */
export function siteFor(c: { company: string; home_page: string }) {
  return c.home_page || `https://www.google.com/search?q=${encodeURIComponent(`${c.company} careers`)}`;
}

// Finding companies: how many new companies web search turned up each day, and what every search
// found on its last run. A drop shows at once, and a search that finds nothing can be removed with
// evidence (Settings, Finding companies, Remove).

type Day = { day: string; added: number; boards: number; queries: number; runs: number };
type Search = { query: string; mine: boolean; queries: number; boards: number; added: number };
type Hit = { url: string; title: string; board: string; outcome: "added" | "watched" | "repeat" | "not_board" | "hidden"; company?: string };
type Scored = {
  query: string; retired: string | null; retired_at: string | null; again_at?: string | null; runs: number; results: number; boards: number;
  new: number; overlap: number; matches: number; companies: string[]; last: { at: string; results: Hit[] } | null;
  queries: number; readable: number; open_matches: number; good: number; opened: number; applied: number;
  last_match: string | null; first_run: string | null;
};
type Missing = { company: string; region: string; reason: "no_page" | "no_jobs"; why: string; system: string;
  looked_up: string; careers_url: string; home_page: string };
type Discovery = {
  days: Day[];
  last: { at: string; provider: string; queries: number; boards: number; added: number; failed: string; searches: Search[] } | null;
  last_skip: { at: string; reason: "no_key" | "limit" | "no_searches" | "all_retired" } | null;
  enabled: boolean; used: number; limit: number;
  explore?: { enabled: boolean; per_run: number; checked: number; total: number; kept: number; last_run: string | null };
  searches?: Scored[]; judge_after?: number; remove_weak?: boolean; unsaved?: string[];
};

const OUTCOME: Record<Hit["outcome"], string> = {
  added: "Added", watched: "Already watched", repeat: "In an earlier search", not_board: "Not a job board", hidden: "Address hidden by Google",
};

const SKIP: Record<string, string> = {
  no_key: "The last search didn't run: there's no search key. Add one in Settings, Connections.",
  limit: "The last search didn't run: this month's search limit is used up. Raise it in Settings, Finding companies.",
  no_searches: "The last search didn't run: there are no searches to send. Pick job sites in Settings, Finding companies.",
  all_retired: "The last search didn't run: every search was taken out for not paying off. Each gets another chance by itself, or bring one back below.",
};

const plural = (count: number, one: string, many = `${one}s`) => `${n(count)} ${count === 1 ? one : many}`;
const day = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });

/** The query with its site: part shortened, so the titles it asks for are what you read first. */
function shortQuery(q: string) {
  const sites = [...q.matchAll(/site:([\w.-]+)/g)].map((m) => m[1].replace(/^(jobs|apply|boards)\./, "").split(".")[0]);
  const rest = q.replace(/\(?\s*site:[\w.-]+(\s+OR\s+site:[\w.-]+)*\s*\)?/, "").replace(/intitle:/g, "").replace(/"/g, "").trim();
  return { sites: sites.join(", "), rest };
}

type Site = { url: string; host: string; seen: string };

/** Search results that may be an employer's own careers site. Nothing is read from one until you add it. */
function PossibleSites() {
  const client = useQueryClient();
  const sites = useQuery({ queryKey: ["site-candidates"], queryFn: () => api<{ total: number; sites: Site[] }>("site-candidates"), staleTime: 60_000 });
  const [busy, setBusy] = useState(false);
  if (!sites.data?.total) return null;
  const act = async (site: Site, add: boolean) => {
    setBusy(true);
    try {
      const done = await send<{ message?: string }>(add ? "companies/add" : "site-candidates/dismiss", "POST", add ? { link: site.url } : { url: site.url });
      toast(done.message ?? "Dismissed.", "good");
      await Promise.all(["site-candidates", "companies"].map((key) => client.invalidateQueries({ queryKey: [key] })));
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't save.", "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="card finding possible-sites">
      <summary>Possible careers sites · {n(sites.data.total)}</summary>
      <p className="hint">Web search found these, but they aren't a job board Pathfinder knows. It hasn't opened any of them. Check a site first, then add it to have it read.</p>
      <ul className="close-list">
        {sites.data.sites.map((site) => (
          <li key={site.url}>
            <div><External href={site.url}>{site.host}</External><p className="quiet">{site.url}</p></div>
            <span className="finding-line-actions">
              <button type="button" className="button small" disabled={busy} aria-label={`Add ${site.host}`} onClick={() => void act(site, true)}>Add</button>
              <button type="button" className="text-button" disabled={busy} aria-label={`Dismiss ${site.host}`} onClick={() => void act(site, false)}>Dismiss</button>
            </span>
          </li>
        ))}
      </ul>
      {sites.data.total > sites.data.sites.length && <p className="hint">Showing the newest {n(sites.data.sites.length)}.</p>}
    </details>
  );
}

export function FindingCompanies() {
  return <><UnsavedCompanies /><FindingSummary /><PossibleSites /></>;
}

/** Companies that a run found or changed while the list couldn't be saved. They're read already, and go in by themselves. */
function UnsavedCompanies() {
  const d = useQuery({ queryKey: ["discovery"], queryFn: () => api<Discovery>("discovery"), staleTime: 60_000 });
  const waiting = d.data?.unsaved ?? [];
  if (!waiting.length) return null;
  const shown = waiting.slice(0, 5).join(", ");
  return <p className="notice info finding-skip">{plural(waiting.length, "company isn't", "companies aren't")} saved in your company list yet: {shown}{waiting.length > 5 ? ` and ${n(waiting.length - 5)} more` : ""}.
    {" "}The list couldn't be saved, often because it's open in another program. Close it there, and the next run tries again. Nothing is lost.</p>;
}

function FindingSummary() {
  const d = useQuery({ queryKey: ["discovery"], queryFn: () => api<Discovery>("discovery"), staleTime: 60_000 });
  const [open, setOpen] = useState(false);
  if (!d.data) return null;
  if (!d.data.enabled) return <><OtherSources data={d.data} /><MissingBoards card /></>;
  const { days, last, last_skip } = d.data;
  const total = days.reduce((s, x) => s + x.added, 0);
  const week = days.slice(-7).reduce((s, x) => s + x.added, 0);
  const searches = (d.data.searches ?? []).filter((s) => !s.retired);
  const retired = (d.data.searches ?? []).filter((s) => s.retired).length;
  const found = [...new Set((d.data.searches ?? []).flatMap((s) => s.companies))];
  const skipNewer = last_skip && (!last || last_skip.at > last.at);
  const copyList = async () => {
    try {
      await navigator.clipboard.writeText(found.join("\n"));
      toast(`Copied ${plural(found.length, "company", "companies")}.`, "good");
    } catch {
      toast("Couldn't copy. Use Save as spreadsheet instead.", "bad");
    }
  };
  const csvCell = (value: string) => {
    const text = String(value ?? "");
    const guarded = /^[\s\ufeff]*[=+\-@]/.test(text) || /[\t\r\n]/.test(text) ? `'${text}` : text;
    return /[",\n]/.test(guarded) ? `"${guarded.replace(/"/g, '""')}"` : guarded;
  };
  const saveList = () => {
    const csv = ["Company", ...found.map(csvCell)].join("\n");
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "new-companies.csv";
    a.click();
    URL.revokeObjectURL(url);
  };
  if (!open) {
    return (
      <section className="card finding finding-line" aria-labelledby="finding-title">
        <div className="finding-head">
          <div>
            <h2 id="finding-title">Finding new companies</h2>
            <p className="hint">{n(week)} new this week from {plural(searches.length || last?.queries || 0, "search", "searches")}
              {retired ? ` · ${plural(retired, "search", "searches")} taken out for not paying off` : ""}.</p>
          </div>
          <span className="finding-line-actions">
            <button type="button" className="text-button" onClick={() => void copyList()} disabled={!found.length}>Copy list</button>
            <button type="button" className="text-button" onClick={saveList} disabled={!found.length}>Save as spreadsheet</button>
            <button type="button" className="button small" onClick={() => setOpen(true)}>Show detail</button>
          </span>
        </div>
      </section>
    );
  }
  return (
    <section className="card finding" aria-labelledby="finding-title">
      <div className="finding-head">
        <div>
          <h2 id="finding-title">Finding new companies</h2>
          <p className="hint">{plural(total, "new company", "new companies")} from web search in the last 30 days.
            {" "}{n(d.data.used)} of {n(d.data.limit)} searches used this month.</p>
        </div>
        <span>
          <button className="text-button" onClick={() => go("settings", { tab: "search" })}>Change searches</button>
          {" "}
          <button type="button" className="text-button" onClick={() => setOpen(false)}>Hide detail</button>
        </span>
      </div>
      {skipNewer && <p className="notice info finding-skip">{SKIP[last_skip.reason]}</p>}
      <TimeSeriesChart label="New companies a day" unit="companies" first={days.length ? day(days[0].day) : undefined} last="Today"
        note="A solid baseline mark means a search ran and added no companies. A cross means no search was recorded."
        items={days.map(x => ({ key: x.day, value: x.runs || x.added ? x.added : null, zeroMarker: x.runs > 0 && x.added === 0,
          tip: x.runs || x.added ? <><strong>{plural(x.added, "new company", "new companies")}</strong> · {plural(x.boards, "job board")} in the results · {plural(x.queries, "search", "searches")}</> : <>No search recorded</>,
        }))} />
      {last?.failed && <p className="hint">The last search stopped early: {last.failed}</p>}
      <SearchScores data={d.data} />
      <OtherSources data={d.data} inside />
      <MissingBoards />
    </section>
  );
}

/** How each search is doing over all its runs, what it found last time, and the ones Pathfinder took out. */
function SearchScores({ data }: { data: Discovery }) {
  const client = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const all = data.searches ?? [];
  const running = all.filter((s) => !s.retired);
  const retired = all.filter((s) => s.retired);
  if (!all.length) return null;
  const judge = data.judge_after ?? 6;

  async function bringBack(query: string) {
    setBusy(query);
    try {
      await send("search/bring-back", "POST", { query });
      await client.invalidateQueries({ queryKey: ["discovery"] });
      client.invalidateQueries({ queryKey: ["search-queries"] });
      toast("That search runs again, and gets a fresh start.", "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't save. Try again.", "bad");
    } finally {
      setBusy(null);
    }
  }

  return (
    <details className="finding-last">
      <summary>How each search is doing ({n(running.length)} running{retired.length ? `, ${n(retired.length)} taken out` : ""})</summary>
      <SearchTotals searches={running} />
      <p className="hint">
        Each search, from the companies it added to the jobs you went for. <strong>Readable</strong>: companies Pathfinder
        can read jobs from. <strong>Good</strong>: matches scored Good or Strong. <strong>Opened</strong> and <strong>Applied</strong>:
        matches you opened from Pathfinder, and ones you marked Applied or later, so marking them keeps this honest.{" "}
        {data.remove_weak
          ? `A search with no new companies in ${judge} runs, or whose companies haven't had a job for you in ${judge * 2}, is taken out. Two weeks later it gets another chance with one web search, and comes back if that finds a new company. You can also bring it back below.`
          : "Searches aren't taken out automatically (Settings, Finding companies)."}
      </p>
      <div className="table-wrap">
        <table className="data compact search-scores">
          <thead><tr><th>Search</th><th className="num-col">Runs</th><th className="num-col">New companies</th>
            <th className="num-col">Readable</th><th className="num-col">Matches</th><th className="num-col">Good</th>
            <th className="num-col">Opened</th><th className="num-col">Applied</th><th><span className="sr-only">Results</span></th></tr></thead>
          <tbody>
            {[...running].sort((a, b) => b.good - a.good || b.matches - a.matches || b.new - a.new).map((s) => {
              const q = shortQuery(s.query);
              return (
                <ScoreRow key={s.query} s={s} open={open === s.query} onToggle={() => setOpen(open === s.query ? null : s.query)}>
                  <td title={s.query}><span className="finding-sites">{q.sites || "Yours"}</span> {q.rest}</td>
                  <td className="num-col">{n(s.runs)}</td>
                  <td className="num-col">{n(s.new)}</td>
                  <td className="num-col" title={s.new ? `${Math.round((s.readable / s.new) * 100)}% of the companies it added` : undefined}>{n(s.readable)}</td>
                  <td className="num-col">{n(s.matches)}</td>
                  <td className="num-col">{n(s.good)}</td>
                  <td className="num-col">{n(s.opened)}</td>
                  <td className="num-col">{n(s.applied)}</td>
                </ScoreRow>
              );
            })}
          </tbody>
        </table>
      </div>
      {retired.length > 0 && (
        <div className="retired-searches">
          <h3>Taken out for not paying off</h3>
          <ul>
            {retired.map((s) => (
              <li key={s.query}>
                <code>{s.query}</code>
                <span className="hint">{s.retired}{s.retired_at ? ` (${when(s.retired_at)})` : ""}.{s.again_at ? ` Another chance from ${new Date(s.again_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}.` : ""}</span>
                <button type="button" className="text-button" disabled={busy === s.query} onClick={() => bringBack(s.query)}>Bring back</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </details>
  );
}

/** Every running search together: what web search has brought you so far. */
function SearchTotals({ searches }: { searches: Scored[] }) {
  const sum = (k: keyof Scored) => searches.reduce((t, s) => t + (Number(s[k]) || 0), 0);
  const added = sum("new");
  if (!added) return null;
  const steps: [string, number][] = [["companies added", added], ["readable", sum("readable")], ["matches", sum("matches")],
    ["good matches", sum("good")], ["opened", sum("opened")], ["applied", sum("applied")]];
  return (
    <ol className="search-funnel" aria-label="What your searches have found">
      {steps.map(([label, value]) => <li key={label}><span className="num">{n(value)}</span> {label}</li>)}
    </ol>
  );
}

function ScoreRow({ s, open, onToggle, children }: { s: Scored; open: boolean; onToggle: () => void; children: React.ReactNode }) {
  const hits = s.last?.results ?? [];
  return (
    <>
      <tr className={s.runs && !s.new ? "is-empty" : undefined}>
        {children}
        <td>
          {hits.length > 0 && (
            <button type="button" className="text-button" aria-expanded={open} onClick={onToggle}>
              {open ? "Hide results" : "Results"}
            </button>
          )}
        </td>
      </tr>
      {open && (
        <tr className="search-results-row">
          <td colSpan={9}>
            <p className="hint">
              {s.queries ? `Used ${plural(s.queries, "web search", "web searches")} since you updated, ` : ""}
              {s.results ? `${Math.round((s.overlap / s.results) * 100)}% of its results were companies you already watch. ` : ""}
              {s.last_match ? `Its newest match came ${when(s.last_match)}. ` : "None of its companies has had a match yet. "}
              {hits.length} results on {when(s.last!.at)}{s.companies.length ? `. Companies it found lately: ${s.companies.join(", ")}` : ""}.
            </p>
            <ol className="search-results">
              {hits.map((h, i) => (
                <li key={i} className={`outcome-${h.outcome}`}>
                  <External href={h.url}>{h.title || h.url}</External>
                  <span className="search-outcome">{h.outcome === "added" && h.company ? `Added ${h.company}` : OUTCOME[h.outcome]}</span>
                </li>
              ))}
            </ol>
          </td>
        </tr>
      )}
    </>
  );
}

/** Companies Pathfinder still can't read jobs from, and why: to save as a spreadsheet, copy, or work
 *  through here by opening each one's home page and adding its careers page. */
export function MissingBoards({ card = false }: { card?: boolean }) {
  const list = useQuery({ queryKey: ["companies-missing"], queryFn: () => api<Missing[]>("companies/missing"), staleTime: 60_000 });
  const client = useQueryClient();
  const [saved, setSaved] = useState<string | null>(null);
  const rows = list.data ?? [];
  if (!rows.length) return null;
  const systems = rows.filter((m) => m.system).length;

  async function save() {
    try {
      const r = await send<{ file: string; count: number }>("companies/missing/save", "POST");
      setSaved(r.file);
      toast(`Saved ${plural(r.count, "company", "companies")} to ${r.file} in your Pathfinder folder.`, "good",
        { label: "Show the folder", run: () => { void send("folder/open", "POST"); } });
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't save. Try again.", "bad");
    }
  }

  async function removeAll() {
    try {
      const r = await send<{ count: number; file: string }>("companies/missing/remove", "POST");
      await client.invalidateQueries({ queryKey: ["companies-missing"] });
      await client.invalidateQueries({ queryKey: ["companies"] });
      toast(r.count ? `Removed ${plural(r.count, "company", "companies")}. They're kept in ${r.file}, so any of them can be added back.`
        : "Nothing to remove: each of these has a job in your tracker.", "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't work. Try again.", "bad");
    }
  }

  async function copy() {
    const cell = (v: string) => {
      const text = String(v ?? "");
      const guarded = /^[\s\ufeff]*[=+\-@]/.test(text) || /[\t\r\n]/.test(text) ? `'${text}` : text;
      return /[",\n]/.test(guarded) ? `"${guarded.replace(/"/g, '""')}"` : guarded;
    };
    const lines = [["Company", "Region", "Why", "Job system", "Careers page", "Home page"].join(","),
      ...rows.map((m) => [m.company, m.region, m.why, m.system, m.careers_url, m.home_page].map((v) => cell(v ?? "")).join(","))];
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      toast(`Copied ${plural(rows.length, "company", "companies")}. Paste them anywhere, like a spreadsheet or a chat.`, "good");
    } catch {
      toast("Couldn't copy. Use Save as spreadsheet instead.", "bad");
    }
  }

  const body = (
    <>
      <p className="hint">
        Pathfinder looks some of these up each run: the open company list first, then one web search each. A company that
        gets a board or a readable careers page leaves this list. <strong>Find job boards</strong> at the top of this page looks
        them all up now. To add one yourself, open its home page, find its careers page, then open the company below and
        paste it into <strong>Careers page</strong>.{systems ? ` ${plural(systems, "careers page")} ${systems === 1 ? "uses" : "use"} a job system Pathfinder can't read yet.` : ""}
      </p>
      <div className="missing-actions">
        <button type="button" className="button small" onClick={save}>Save as spreadsheet</button>
        <button type="button" className="button small" onClick={copy}>Copy list</button>
        {saved && <span className="hint">Saved as {saved} in your Pathfinder folder.</span>}
        <Confirm label="Remove these companies" yes={`Remove ${plural(rows.length, "company", "companies")}`} onYes={removeAll}
          question={`Take these ${plural(rows.length, "company", "companies")} out of your company list? Any with a job in your tracker stay. The rest are saved to companies_removed.csv first, so you can add them back.`} />
      </div>
      <div className="table-wrap">
        <table className="data compact missing-table">
          <thead><tr><th>Company</th><th>Why</th><th>Job system</th><th>Looked up</th><th>Home page</th></tr></thead>
          <tbody>
            {rows.map((m) => (
              <tr key={m.company}>
                <td><button type="button" className="text-button" onClick={() => go("companies", { c: m.company })}>{m.company}</button>
                  {m.region && <span className="cell-sub">{m.region}</span>}</td>
                <td>{m.why}</td>
                <td>{m.system}</td>
                <td>{m.looked_up ? day(m.looked_up) : "Not yet"}</td>
                <td>{m.home_page
                  ? <External href={m.home_page}>{m.home_page.replace(/^https:\/\//, "").replace(/\/$/, "")}</External>
                  : <External href={siteFor(m)}>Search the web</External>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
  const summary = `${plural(rows.length, "company", "companies")} with no job board Pathfinder can read`;
  if (card) {
    return (
      <section className="card finding" aria-labelledby="missing-title">
        <details className="finding-missing">
          <summary id="missing-title">{summary}</summary>
          {body}
        </details>
      </section>
    );
  }
  return <details className="finding-other finding-missing"><summary>{summary}</summary>{body}</details>;
}

/** How far through the open company list you are. */
function OtherSources({ data, inside = false }: { data: Discovery; inside?: boolean }) {
  const ex = data.explore;
  if (!ex?.enabled) return null;
  const body = (
    <p className="hint">
      {ex.total ? `${n(Math.min(ex.checked, ex.total))} of ${n(ex.total)} job boards checked, ` : "Not checked yet. "}
      {ex.total ? `${plural(ex.kept, "company", "companies")} with jobs for you added.` : `${n(ex.per_run)} boards are checked each run.`}
      {ex.last_run && ` Last checked ${when(ex.last_run)}.`}
    </p>
  );
  if (inside) return <div className="finding-other"><h3>Open company list</h3>{body}</div>;
  return (
    <section className="card finding" aria-labelledby="sources-title">
      <div className="finding-head">
        <h2 id="sources-title">Open company list</h2>
        <button className="text-button" onClick={() => go("settings", { tab: "search" })}>Change</button>
      </div>
      {body}
    </section>
  );
}
