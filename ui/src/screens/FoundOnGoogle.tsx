import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { Empty, ErrorNote, External, SearchInput } from "../components/bits";
import { Checkbox } from "../components/ui/checkbox";
import { ago, n, when } from "../format";
import { go } from "../router";
import { useSummary } from "../queries";
import {
  checkLabel, checkQuery, openGoogleChecks, openedLabel, type GoogleCheck, type GoogleChecksData,
} from "../googleChecks";

// Every job the latest web searches returned, and why each one is or isn't in your matches. Web search
// only finds companies; your settings decide which of their jobs you see, and this shows that decision.

type Kind = "match" | "filtered" | "unread";
type GoogleJob = { title: string; company: string; url: string; at: string; kind: Kind; why: string; key: string | null };
type Found = { jobs: GoogleJob[]; searches: number; since: string | null; enabled: boolean };

const KINDS: [Kind, string][] = [["match", "In your matches"], ["filtered", "Left out"], ["unread", "Not read"]];
const KIND_LABEL: Record<Kind, string> = { match: "In your matches", filtered: "Left out", unread: "Not read" };

function GoogleChecks() {
  const client = useQueryClient();
  const data = useQuery({ queryKey: ["google-checks"], queryFn: () => api<GoogleChecksData>("search/checks"), staleTime: 30_000 });
  const [picked, setPicked] = useState<string[]>([]);
  const [opening, setOpening] = useState(false);
  const [shownQuery, setShownQuery] = useState<string | null>(null);
  const checks = data.data?.checks ?? [];
  const groups = useMemo(() => {
    const out: { name: string; items: GoogleCheck[] }[] = [];
    for (const check of checks) {
      const name = check.group || "";
      const last = out[out.length - 1];
      if (last && last.name === name) last.items.push(check);
      else out.push({ name, items: [check] });
    }
    return out;
  }, [checks]);

  async function openIds(ids: string[]) {
    if (!ids.length || opening) return;
    setOpening(true);
    try {
      await openGoogleChecks(ids, checks);
      await client.invalidateQueries({ queryKey: ["google-checks"] });
    } finally {
      setOpening(false);
    }
  }

  const toggle = (id: string) => setPicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  const openLabel = picked.length ? `Open ${picked.length} ticked` : "Open all";

  return (
    <section className="card google-checks" aria-labelledby="google-checks-title">
      <div className="google-checks-head">
        <span className="today-step-num" aria-hidden="true">2</span>
        <h2 id="google-checks-title">Check on Google</h2>
        <p className="hint">Works without a search key: each one opens in your browser</p>
        <span className="google-check-actions">
          <button type="button" className="button primary small" disabled={opening || !checks.length}
            onClick={() => openIds(picked.length ? picked : checks.map((c) => c.id))}>
            {openLabel}
          </button>
          <button type="button" className="text-button" onClick={() => go("settings", { tab: "search" })}>Change searches</button>
          <button type="button" className="text-button" onClick={() => go("settings", { tab: "search", focus: "builder" })}>Search builder</button>
        </span>
      </div>
      {data.isPending && <p className="hint" role="status">Loading your searches…</p>}
      {data.error && <ErrorNote error={data.error} />}
      {data.data && !checks.length && (
        <p className="hint">No searches to open yet. Add job sites and titles under <button type="button" className="text-button" onClick={() => go("settings", { tab: "search" })}>Finding companies</button>.</p>
      )}
      <div className={`google-check-groups ${groups.length > 1 ? "is-split" : ""}`}>
        {groups.map((group, index) => (
          <div key={`${group.name}-${index}`} className="check-group">
            {group.name && <h3>{group.name}</h3>}
            <ul className="google-check-list">
              {group.items.map((check) => (
                <li key={check.id}>
                  <Checkbox checked={picked.includes(check.id)} disabled={opening}
                    onCheckedChange={() => toggle(check.id)} aria-label={`Select ${checkLabel(check)}`} />
                  <div className="google-check-copy">
                    <button type="button" className="check-title" disabled={opening} onClick={() => openIds([check.id])}>
                      {checkLabel(check)}
                    </button>
                    {shownQuery === check.id && <code className="check-query">{checkQuery(check)}</code>}
                  </div>
                  <span className="quiet">{openedLabel(check.last_opened)}</span>
                  <button type="button" className="text-button" onClick={() => setShownQuery((cur) => cur === check.id ? null : check.id)}>
                    {shownQuery === check.id ? "Hide query" : "Query"}
                  </button>
                  <button type="button" className="text-button" disabled={opening} onClick={() => openIds([check.id])}>Open</button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

export function FoundOnGoogle() {
  const [text, setText] = useState("");
  const [kind, setKind] = useState<Kind | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const found = useQuery({ queryKey: ["found-on-google"], queryFn: () => api<Found>("found-on-google"), staleTime: 60_000 });
  const summary = useSummary();
  const searchKey = Boolean(summary.data?.usage.search.key_set);
  const all = found.data?.jobs ?? [];
  const rows = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((j) => (!kind || j.kind === kind)
      && words.every((w) => `${j.title} ${j.company} ${j.why}`.toLowerCase().includes(w)));
  }, [all, text, kind]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target instanceof HTMLElement ? e.target : null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
      e.preventDefault();
      search.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  let body: ReactNode;
  if (found.isPending) body = <p className="hint" role="status">Loading what Google found</p>;
  else if (found.error) body = <ErrorNote error={found.error} />;
  else if (!all.length) {
    body = (
      <Empty title={!searchKey ? "Add a search key" : "No Google results yet"}
        action={<button className="button" onClick={() => go("settings", { tab: searchKey ? "search" : "keys" })}>
          {searchKey ? "Search settings" : "Add a search key"}
        </button>}>
        {!searchKey ? "No search key is saved, so web search cannot run. Check on Google still works without one."
          : found.data.enabled ? "Choose Search the web, then run. Every job it finds is listed here."
          : "Web search is off. Turn it on in Settings, Finding companies."}
      </Empty>
    );
  } else body = (
    <>
      <div className="google-results-head">
        <h2 id="google-results-title">Web search results</h2>
        <p className="hint">
          {n(all.length)} from {n(found.data.searches)} {found.data.searches === 1 ? "search" : "searches"}
          {found.data.since ? ` at ${when(found.data.since)}` : ""}
        </p>
        <div className="google-results-search" role="search">
          <SearchInput value={text} onChange={setText} label="Search Google results" placeholder="Title, company or reason" inputRef={search} />
        </div>
      </div>
      {!searchKey && (
        <p className="hint">No search key is saved, so new web searches are off. <button type="button" className="text-button" onClick={() => go("settings", { tab: "keys" })}>Add a search key</button></p>
      )}
      <div className="google-kind-chips" role="group" aria-label="What happened">
        <button type="button" className={kind === null ? "chip is-on" : "chip"} aria-pressed={kind === null} onClick={() => setKind(null)}>
          All {n(all.length)}
        </button>
        {KINDS.map(([id, label]) => (
          <button key={id} type="button" className={kind === id ? "chip is-on" : "chip"} aria-pressed={kind === id} onClick={() => setKind(id)}>
            {label} {n(all.filter((j) => j.kind === id).length)}
          </button>
        ))}
      </div>
      {rows.length ? (
        <ul className="google-result-list">
          {rows.map((j) => (
            <li key={j.key ?? j.url}>
              <div className="google-result-copy">
                <External href={j.url} log={j.key ? { key: j.key, place: "found on google" } : undefined}>{j.title}</External>
                <span className="cell-sub">{[j.company, j.at ? `found ${ago(j.at)}` : ""].filter(Boolean).join(" · ")}</span>
              </div>
              <span className={`google-kind kind-${j.kind}`}>{KIND_LABEL[j.kind]}</span>
              {j.why === "In your matches" && j.key
                ? <button type="button" className="text-button" onClick={() => go("jobs", { job: j.key! })}>{j.why}</button>
                : <span className="google-why">{j.why}</span>}
            </li>
          ))}
        </ul>
      ) : (
        <Empty small title="No results fit this search"
          action={<button type="button" className="button" onClick={() => { setText(""); setKind(null); }}>Clear search</button>}>
          Try fewer words, or show all of them.
        </Empty>
      )}
    </>
  );

  return (
    <>
      <header className="page-head google-page-head">
        <h1>Found on Google</h1>
        <p className="page-meta google-step-note">Step 2 of the morning, after Your matches</p>
      </header>
      <GoogleChecks />
      <section className="google-results" aria-labelledby="google-results-title">
        {/* R2-20: the visible heading labels the section once results show; this copy only stands in before that */}
        {!all.length && <h2 id="google-results-title" className="sr-only">Web search results</h2>}
        {body}
      </section>
    </>
  );
}
