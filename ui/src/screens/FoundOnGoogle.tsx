import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { api } from "../api";
import { Empty, ErrorNote, External, SearchInput } from "../components/bits";
import { Table, TableSkeleton } from "../components/Table";
import { ago, n, when } from "../format";
import { go } from "../router";

// Every job the latest web searches returned, and why each one is or isn't in your matches. Web search
// only finds companies; your settings decide which of their jobs you see, and this shows that decision.

type Kind = "match" | "filtered" | "unread";
type GoogleJob = { title: string; company: string; url: string; at: string; kind: Kind; why: string; key: string | null };
type Found = { jobs: GoogleJob[]; searches: number; since: string | null; enabled: boolean };

const KINDS: [Kind, string][] = [["match", "In your matches"], ["filtered", "Left out"], ["unread", "Not read"]];

export function FoundOnGoogle() {
  const [text, setText] = useState("");
  const [kind, setKind] = useState<Kind | null>(null);
  const found = useQuery({ queryKey: ["found-on-google"], queryFn: () => api<Found>("found-on-google"), staleTime: 60_000 });
  const all = found.data?.jobs ?? [];
  const rows = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((j) => (!kind || j.kind === kind)
      && words.every((w) => `${j.title} ${j.company} ${j.why}`.toLowerCase().includes(w)));
  }, [all, text, kind]);
  const columns = useMemo<ColumnDef<GoogleJob>[]>(() => [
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

  if (found.isPending) return <TableSkeleton label="Loading what Google found" />;
  if (found.error) return <ErrorNote error={found.error} />;
  if (!all.length) {
    return (
      <Empty title="No Google results yet"
        action={<button className="button" onClick={() => go("settings", { tab: "search" })}>Search settings</button>}>
        {found.data.enabled ? "Choose Search the web, then run. Every job it finds is listed here."
          : "Web search is off. Turn it on in Settings, Finding companies."}
      </Empty>
    );
  }
  return (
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
}
