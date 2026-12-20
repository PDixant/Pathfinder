import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, send } from "../api";
import { Empty, ErrorNote, External, SearchInput } from "../components/bits";
import { AppColumnDef, Table, TableSkeleton } from "../components/Table";
import { ago, n, plural, when } from "../format";
import { toast } from "../live";
import { go } from "../router";
import { useSummary } from "../queries";

// Every job the latest web searches returned, and why each one is or isn't in your matches. Web search
// only finds companies; your settings decide which of their jobs you see, and this shows that decision.

type Kind = "match" | "filtered" | "unread";
type GoogleJob = { title: string; company: string; url: string; at: string; kind: Kind; why: string; key: string | null };
type Found = { jobs: GoogleJob[]; searches: number; since: string | null; enabled: boolean };

const KINDS: [Kind, string][] = [["match", "In your matches"], ["filtered", "Left out"], ["unread", "Not read"]];

type GoogleCheck = { id: string; title: string; url: string; group: string };
type GoogleChecksData = { source: "saved" | "searches"; checks: GoogleCheck[] };

/** The searches saved in your settings, opened in the system browser. One click opens one; the
 *  ticks open several. Saved manual checks win; otherwise these are the career searches Pathfinder builds. */
function GoogleChecks() {
  const data = useQuery({ queryKey: ["google-checks"], queryFn: () => api<GoogleChecksData>("search/checks"), staleTime: 30_000 });
  const [picked, setPicked] = useState<string[]>([]);
  const [opening, setOpening] = useState(false);
  const checks = data.data?.checks ?? [];
  const saved = data.data?.source === "saved";
  const groups = useMemo(() => {
    const out: { name: string; items: GoogleCheck[] }[] = [];
    for (const check of checks) {
      const name = saved ? check.group : "";
      const last = out[out.length - 1];
      if (last && last.name === name) last.items.push(check);
      else out.push({ name, items: [check] });
    }
    return out;
  }, [checks, saved]);

  async function openIds(ids: string[]) {
    const unique = [...new Set(ids)].slice(0, 12);
    if (!unique.length || opening) return;
    setOpening(true);
    try {
      const result = await send<{ opened: number }>("search/open", "POST", { ids: unique });
      toast(result.opened === 1 ? "Opened in your browser." : `Opened ${plural(result.opened, "search", "searches")} in your browser.`, "good");
    } catch (e) {
      const message = e instanceof Error ? e.message : "Couldn't open your browser.";
      const url = unique.length === 1 ? checks.find((c) => c.id === unique[0])?.url : undefined;
      if (url && message.startsWith("Couldn't open your browser")) {
        window.open(url, "_blank", "noopener,noreferrer");
        toast("Opened in a new tab.", "good");
      } else toast(message, "bad");
    } finally {
      setOpening(false);
    }
  }

  const toggle = (id: string) => setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  return (
    <section className="google-checks" aria-labelledby="google-checks-title">
      <div className="card-head">
        <h2 id="google-checks-title">Check on Google</h2>
        {checks.length > 1 && (
          <span className="google-check-actions">
            <button type="button" className="button small" disabled={opening || !picked.length} onClick={() => openIds(picked)}>
              Open selected
            </button>
            <button type="button" className="button small" disabled={opening} onClick={() => openIds(checks.map((c) => c.id))}>
              Open all
            </button>
          </span>
        )}
      </div>
      {data.isPending && <p className="hint" role="status">Loading your searches…</p>}
      {data.error && <ErrorNote error={data.error} />}
      {data.data && !checks.length && (
        <p className="hint">No searches to open yet. Add job sites and titles under <button type="button" className="text-button" onClick={() => go("settings", { tab: "search" })}>Finding companies</button>.</p>
      )}
      {checks.length > 0 && (
        <p className="hint">
          {saved
            ? "Searches saved in your settings. Each one opens in your browser."
            : "The searches your settings build for finding companies. Each one opens in your browser. To keep a different list, add manual_checks in my_settings.toml."}
        </p>
      )}
      {groups.map((group, index) => (
        <div key={`${group.name}-${index}`} className="check-group">
          {group.name && <h3>{group.name}</h3>}
          <ul className="google-check-list">
            {group.items.map((check) => (
              <li key={check.id}>
                <label className="check">
                  <input type="checkbox" checked={picked.includes(check.id)} disabled={opening}
                    onChange={() => toggle(check.id)} aria-label={`Select ${check.title}`} />
                </label>
                <button type="button" className={saved ? "check-title" : "check-query"} disabled={opening}
                  onClick={() => openIds([check.id])}>{saved ? check.title : <code>{check.title}</code>}</button>
                <button type="button" className="text-button" disabled={opening} onClick={() => openIds([check.id])}>Open</button>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

export function FoundOnGoogle() {
  const [text, setText] = useState("");
  const [kind, setKind] = useState<Kind | null>(null);
  const found = useQuery({ queryKey: ["found-on-google"], queryFn: () => api<Found>("found-on-google"), staleTime: 60_000 });
  const summary = useSummary();
  const searchKey = Boolean(summary.data?.usage.search.key_set);
  const all = found.data?.jobs ?? [];
  const rows = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((j) => (!kind || j.kind === kind)
      && words.every((w) => `${j.title} ${j.company} ${j.why}`.toLowerCase().includes(w)));
  }, [all, text, kind]);
  const columns = useMemo<AppColumnDef<GoogleJob>[]>(() => [
    { id: "title", header: "Job", accessorKey: "title",
      cell: (c) => {
        const j = c.row.original;
        return (
          <span className="cell-stack">
            <span className="cell-main wraps">
              <External href={j.url} log={j.key ? { key: j.key, place: "found on google" } : undefined}>{j.title}</External>
            </span>
            {j.company && <span className="cell-sub">{j.company}</span>}
          </span>
        );
      } },
    { id: "why", header: "What happened", accessorKey: "why", size: 380,
      cell: (c) => {
        const j = c.row.original;
        return j.why === "In your matches" && j.key
          ? <button type="button" className="text-button" onClick={() => go("jobs", { job: j.key! })}>{j.why}</button>
          : <span className="google-why">{j.why}</span>;
      } },
    { id: "at", header: "Found", accessorKey: "at", size: 110, cell: (c) => <span title={when(c.row.original.at)}>{ago(c.row.original.at)}</span> },
  ], []);

  let body: ReactNode;
  if (found.isPending) body = <TableSkeleton label="Loading what Google found" />;
  else if (found.error) body = <ErrorNote error={found.error} />;
  else if (!all.length) {
    body = (
      <Empty title="No Google results yet"
        action={<button className="button" onClick={() => go("settings", { tab: searchKey ? "search" : "keys" })}>
          {searchKey ? "Search settings" : "Add a search key"}
        </button>}>
        {!searchKey ? "No search key is saved, so web search cannot run. Add one under Settings, Keys."
          : found.data.enabled ? "Choose Search the web, then run. Every job it finds is listed here."
          : "Web search is off. Turn it on in Settings, Finding companies."}
      </Empty>
    );
  } else body = (
    <>
      <div className="toolbar" role="search">
        <SearchInput value={text} onChange={setText} label="Search Google results" placeholder="Title, company or reason" />
        <div className="segmented" role="group" aria-label="What happened">
          <button aria-pressed={kind === null} onClick={() => setKind(null)}>All <span className="num">{n(all.length)}</span></button>
          {KINDS.map(([id, label]) => (
            <button key={id} aria-pressed={kind === id} onClick={() => setKind(id)}>
              {label} <span className="num">{n(all.filter((j) => j.kind === id).length)}</span>
            </button>
          ))}
        </div>
      </div>
      <p className="hint google-hint">
        Every job from your last {n(found.data.searches)} web {found.data.searches === 1 ? "search" : "searches"}, and what your settings did with it.
        To see more of them in your matches, <button type="button" className="text-button" onClick={() => go("settings")}>change your settings</button>.
      </p>
      {rows.length
        ? <Table label="Found on Google" data={rows} columns={columns} rowKey={(j) => j.key ?? j.url} paged />
        : <Empty small title="No results fit this search">Try fewer words, or show all of them.</Empty>}
    </>
  );
  return (
    <>
      <GoogleChecks />
      {body}
    </>
  );
}
