import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, type PostingDetails, type PostingPage } from "../../api";
import { ActiveFilterStrip, type FilterChip } from "../../components/ActiveFilterStrip";
import { Empty, ErrorNote, External, Icon, QuickView, SearchInput } from "../../components/bits";
import { AppColumnDef, Pager, Table, TableSkeleton, usePageSize } from "../../components/Table";
import { day, plural, when } from "../../format";
import { useSummary } from "../../queries";
import { go } from "../../router";
import { SegmentedControl, SegmentedControlItem } from "../../components/ui/segmented-control";

export function Postings() {
  const summary = useSummary();
  const [q, setQ] = useState("");
  const [where, setWhere] = useState("");
  const [status, setStatus] = useState("open");
  const [span, setSpan] = useState<"recent" | "all">("recent");
  const [page, setPage] = useState(1);
  const [picked, setPicked] = useState<string | null>(null);
  const [debounced, setDebounced] = useState({ q: "", where: "" });
  useEffect(() => {
    const t = window.setTimeout(() => { setDebounced({ q, where }); setPage(1); }, 250);
    return () => window.clearTimeout(t);
  }, [q, where]);
  const [size, setSize] = usePageSize();
  const postings = useQuery({
    queryKey: ["postings", debounced, status, page, size, span],
    queryFn: () => api<PostingPage>(`postings?${new URLSearchParams({
      q: debounced.q, where: debounced.where, status, page: String(page), size: String(size), days: span === "recent" ? "5" : "0",
    })}`),
    placeholderData: keepPreviousData,
  });
  const data = postings.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / size)) : 1;
  const postingChips: FilterChip[] = [];
  if (q) postingChips.push({ id: "q", label: `Title: ${q}`, onRemove: () => setQ("") });
  if (where) postingChips.push({ id: "where", label: `Location: ${where}`, onRemove: () => setWhere("") });
  if (status !== "open") postingChips.push({
    id: "status", label: `Status: ${status === "closed" ? "Closed" : "All"}`,
    onRemove: () => { setStatus("open"); setPage(1); },
  });
  if (span !== "recent") postingChips.push({
    id: "span", label: "First seen: Any time", onRemove: () => { setSpan("recent"); setPage(1); },
  });
  const clearPostings = () => { setQ(""); setWhere(""); setStatus("open"); setSpan("recent"); setPage(1); };

  const columns = useMemo<AppColumnDef<PostingPage["rows"][number], any>[]>(() => [ // eslint-disable-line @typescript-eslint/no-explicit-any
    { id: "seen", header: "First seen", size: 104, meta: { panelHide: "narrow" },
      cell: (c) => <span className="quiet num" title={when(c.row.original.first_seen)}>{day(c.row.original.first_seen)}</span> },
    { id: "posted", header: "Posted", size: 96, meta: { panelHide: true }, cell: (c) => <span className="quiet num">{day(c.row.original.posted)}</span> },
    { id: "company", header: "Company", size: 180, meta: { panelHide: true, narrowHide: true }, cell: (c) => <span className="cell-main">{c.row.original.company}</span> },
    { id: "title", header: "Title",
      cell: (c) => <span className="cell-stack">
        <button type="button" className="job-title" onClick={(e) => { e.stopPropagation(); setPicked(c.row.original.key); }}>{c.row.original.title}</button>
        <span className="cell-sub">{c.row.original.company} · {c.row.original.locations.join("; ") || "No location"}</span>
      </span> },
    { id: "miss", header: "First miss", size: 240, cell: (c) => <span className="quiet">{c.row.original.tracked ? "Tracked" : c.row.original.match ? "Fits current rules" : (c.row.original.first_miss || "")}</span> },
    { id: "tracked", header: "Tracker", size: 104, meta: { panelHide: true }, cell: (c) => (c.row.original.tracked ? <span className="badge">Tracked</span> : null) },
  ], []);
  const selected = data?.rows.find((row) => row.key === picked) ?? null;
  const details = useQuery({
    queryKey: ["posting-details", picked],
    queryFn: () => api<PostingDetails>(`postings/details?key=${encodeURIComponent(picked!)}`),
    enabled: Boolean(picked),
  });

  return (
    <>
      <div className="toolbar" role="search">
        <SearchInput value={q} onChange={setQ} label="Search all saved postings" placeholder="Title or company" />
        <SearchInput value={where} onChange={setWhere} label="Location" placeholder="Location, such as Vancouver" />
        <SegmentedControl aria-label="Which postings">
          {([["open", "Open"], ["closed", "Closed"], ["all", "All"]] as const).map(([v, label]) => (
            <SegmentedControlItem key={v} aria-pressed={status === v} data-pressed={status === v ? "" : undefined}
              onClick={() => { setStatus(v); setPage(1); }}>{label}</SegmentedControlItem>
          ))}
        </SegmentedControl>
        <SegmentedControl aria-label="First seen">
          {([["recent", "Last 5 days"], ["all", "Any time"]] as const).map(([v, label]) => (
            <SegmentedControlItem key={v} aria-pressed={span === v} data-pressed={span === v ? "" : undefined}
              onClick={() => { setSpan(v); setPage(1); }}>{label}</SegmentedControlItem>
          ))}
        </SegmentedControl>
        <span className="toolbar-end">{data && <span className="num">{plural(data.total, "posting")}, newest first</span>}</span>
      </div>
      <ActiveFilterStrip chips={postingChips} onClear={clearPostings} />
      <p className="hint" style={{ marginBottom: 16 }}>Shows postings first seen in the last five days by default.
        Choose Any time to see older saved postings. Applications stay in Applications.</p>
      <ErrorNote error={postings.error} onRetry={() => void postings.refetch()} />
      {!data ? !postings.error && <TableSkeleton label="Loading saved postings" /> : data.rows.length ? (
        <div className={`jobs-workspace ${selected ? "has-inspector" : ""}`}>
          <div className="jobs-main">
            <Table label="All saved postings" data={data.rows} columns={columns} rowKey={(p) => p.key} sortable={false}
              selected={picked} onOpen={(p) => setPicked(p.key)} />
          </div>
          <QuickView open={Boolean(selected)} onClose={() => setPicked(null)} title={selected ? `${selected.title} · ${selected.company}` : ""}
            sub={selected ? selected.locations.join("; ") : null}
            foot={selected && <>
              <External href={selected.url} className="button primary" log={{ key: selected.key, place: "all postings" }}>Open the posting <Icon name="external" /></External>
              <button type="button" className="text-button" onClick={() => go("settings", { tab: "jobs" })}>Edit places</button>
            </>}>
            {selected && <PostingWhy details={details.data} loading={details.isLoading} error={details.error} />}
          </QuickView>
        </div>
      ) : (
        <Empty small title={!q && !where && status === "open" && span === "recent" && summary.data && !summary.data.postings.open
          ? (summary.data.last_run ? "No open postings saved" : "No saved postings yet")
          : "No saved postings fit this search"}>
          {!q && !where && status === "open" && span === "recent" && summary.data && !summary.data.postings.open
            ? (summary.data.last_run
              ? "The last run did not keep any open postings. Run again, or check Companies for boards that could not be read."
              : "Saved postings appear here after a run reads the company boards.")
            : "Try fewer words, a nearby place, or Any time."}
        </Empty>
      )}
      {data && (
        <Pager page={page} pages={pages} total={data.total} size={size} onPage={setPage}
          onSize={(s) => { setSize(s); setPage(1); }} />
      )}
    </>
  );
}

export function PostingWhy({ details, loading, error }: { details?: PostingDetails; loading: boolean; error: unknown }) {
  return (
    <div className="details">
      <section className="sheet-section" aria-labelledby="why-not-title">
        <h3 id="why-not-title">{details?.match || details?.tracked ? "Why this posting" : "Why this is not a match"}</h3>
        {loading && <p className="hint">Checking this posting against your settings</p>}
        <ErrorNote error={error} />
        {details?.tracked && (
          <p className="hint">This posting is already in your tracker. The checks below are against today's settings.</p>
        )}
        {details && !details.tracked && details.match && (
          <p className="hint">This posting fits today's settings.</p>
        )}
        {details && (
          <ul className="posting-checks">
            {details.checks.map((check) => (
              <li key={check.text} className={check.ok ? "is-pass" : "is-miss"}>
                <span className="badge">{check.ok ? "Pass" : "Miss"}</span> {check.text}
              </li>
            ))}
          </ul>
        )}
        <p className="hint">Read only. To see review options for saved open roles, go to Jobs → Close matches.</p>
      </section>
    </div>
  );
}
