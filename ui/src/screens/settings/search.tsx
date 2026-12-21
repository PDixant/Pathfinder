import { useEffect, useState } from "react";
import { Button } from "../../components/ui/button";
import { Badge } from "../../components/ui/badge";
import { Card, CardPanel } from "../../components/ui/card";
import { searchSentence } from "../../lib/listParse";
import { toast } from "../../live";
import { n } from "../../format";
import { go } from "../../router";
import { tidy, type SearchPreview } from "./catalog";
import { copyText } from "./fields";
import { scrollToElement } from "../../motion";

export function editYourSearch(query: string) {
  window.setTimeout(() => {
    const box = document.getElementById("f-my_queries") as HTMLTextAreaElement | null;
    if (!box) return;
    scrollToElement(box, { block: "center" });
    box.focus({ preventScroll: true });
    const lines = box.value.split("\n");
    let at = 0;
    for (const line of lines) {
      if (tidy(line) === query) {
        box.setSelectionRange(at, at + line.length);
        return;
      }
      at += line.length + 1;
    }
    box.setSelectionRange(box.value.length, box.value.length);
  }, 60);  // after the copy lands in the box
}

/** Exactly what each web search sends, as you edit. Any search can be edited or removed; a built one
 *  you edit becomes yours, and a removed built one waits under Removed searches until you bring it back. */
const SEARCHES_PER_PAGE = 5;

export function SearchList({ data, unsaved, onEdit, onRemove, onRestore, onBringBack }: {
  data: SearchPreview | undefined; unsaved: boolean;
  onEdit: (query: string, mine: boolean) => void;
  onRemove: (query: string, mine: boolean) => void;
  onRestore: (query: string | null) => void;
  onBringBack: (query: string) => void;
}) {
  const [page, setPage] = useState(1);
  const running = data ? data.searches.filter((q) => !q.removed) : [];
  const pages = Math.max(1, Math.ceil(running.length / SEARCHES_PER_PAGE));
  useEffect(() => { if (page > pages) setPage(pages); }, [page, pages]);  // after a removal empties the last page
  if (!data) return null;
  const removed = data.searches.filter((q) => q.removed && !q.retired);
  const retired = data.searches.filter((q) => q.retired);
  const count = running.length;
  const at = (Math.min(page, pages) - 1) * SEARCHES_PER_PAGE;
  const shown = running.slice(at, at + SEARCHES_PER_PAGE);
  return (
    <Card className="search-list" id="search-list">
      <CardPanel>
      <div className="search-list-head">
        <h3>{unsaved ? "Searches with your unsaved changes" : "Your searches"}</h3>
        <span className="hint">{n(running.filter((q) => !q.mine).length)} built · {n(running.filter((q) => q.mine).length)} yours · {n(retired.length)} taken out</span>
        <Button type="button" variant="ghost" size="sm" disabled={!count} onClick={async () => {
          try {
            await copyText(running.map((q) => q.query).join("\n"));
            toast("Copied every search.", "good");
          } catch {
            toast("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.", "bad");
          }
        }}>Copy all</Button>
        {(removed.length > 0 || retired.length > 0) && (
          <Button type="button" variant="ghost" size="sm" onClick={() => {
            if (removed.length) onRestore(null);
            retired.forEach((q) => onBringBack(q.query));
          }}>Bring all back</Button>
        )}
      </div>
      {count > 0 && <p className="hint"><Button type="button" variant="link" size="sm" onClick={() => go("google")}>Check them on Google</Button></p>}
      <p className="hint">
        {count
          ? `${count} ${count === 1 ? "search" : "searches"}, each reading ${data.all_results ? "pages until nothing new turns up" : `up to ${data.pages_per_query} result ${data.pages_per_query === 1 ? "page" : "pages"}`}: up to ${data.queries} queries a run.`
          : "Nothing to search: pick at least one job site, bring back a removed search, or add searches of your own."}
      </p>
      <ol>
        {shown.map((q) => (
          <li key={q.query}>
            <span className="search-sentence" title={q.query}>{searchSentence(q.query)}</span>
            <details className="search-exact"><summary>Exact query</summary><code>{q.query}</code></details>
            {data.too_long.includes(q.query) && <span className="hint" style={{ flexBasis: "100%", order: 1 }}>Too long: the search service ignores the end of it.</span>}
            <span className="search-actions">
              <Badge variant={q.mine ? "secondary" : "outline"}>{q.mine ? "yours" : "built"}</Badge>
              <Button type="button" variant="ghost" size="sm" onClick={() => onEdit(q.query, q.mine)}
                title={q.mine ? "Change it in Your own searches" : "Copies it into Your own searches to change, and takes the built one out so it doesn't run twice"}>
                Edit
              </Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => onRemove(q.query, q.mine)}
                aria-label={`Remove search: ${q.query}`}>
                Remove
              </Button>
            </span>
          </li>
        ))}
      </ol>
      {pages > 1 && (
        <div className="pager search-pager">
          <Button type="button" variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="num">{n(at + 1)}–{n(at + shown.length)} of {n(count)}</span>
          <Button type="button" variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
      {removed.length > 0 && (
        <details className="removed-searches">
          <summary>Removed searches ({removed.length})</summary>
          <p className="hint">These don't run. They stay off while their wording matches; change your titles, places or sites and the new searches built from them run.</p>
          <ol>
            {removed.map((q) => (
              <li key={q.query}>
                <span className="search-sentence" title={q.query}>{searchSentence(q.query)}</span>
                <span className="search-actions">
                  <Button type="button" variant="ghost" size="sm" onClick={() => onRestore(q.query)}>Bring back</Button>
                </span>
              </li>
            ))}
          </ol>
          {removed.length > 1 && <Button type="button" variant="ghost" size="sm" onClick={() => onRestore(null)}>Bring all back</Button>}
        </details>
      )}
      {retired.length > 0 && (
        <details className="removed-searches" open>
          <summary>Taken out for not paying off ({retired.length})</summary>
          <p className="hint">Pathfinder took these out because they stopped finding companies with jobs for you. Bringing one back runs it again right away, with a fresh start.</p>
          <ol>
            {retired.map((q) => (
              <li key={q.query}>
                <span className="search-sentence" title={q.query}>{searchSentence(q.query)}</span>
                <span className="hint retired-why">{q.retired}.</span>
                <span className="search-actions">
                  <Button type="button" variant="ghost" size="sm" onClick={() => onBringBack(q.query)}>Bring back</Button>
                </span>
              </li>
            ))}
          </ol>
        </details>
      )}
      <p className="hint">Removing or editing a search takes effect when you save.</p>
      </CardPanel>
    </Card>
  );
}

const HELP_SITES: [string, string][] = [
  ["Ashby", "jobs.ashbyhq.com"], ["Greenhouse", "greenhouse.io"], ["Lever", "jobs.lever.co"],
  ["Workable", "apply.workable.com"], ["SmartRecruiters", "jobs.smartrecruiters.com"], ["Workday", "myworkdayjobs.com"],
  ["Gem", "jobs.gem.com"], ["Rippling", "ats.rippling.com"], ["Breezy HR", "breezy.hr"], ["BambooHR", "bamboohr.com"],
];

/** A short guide to writing your own search, under the box you type them in. */
export function QueryHelp() {
  return (
    <details className="query-help">
      <summary>How to write a search</summary>
      <p>Each line is one web search, sent exactly as you type it. Pathfinder keeps only the results that link to a job board, then starts watching each company it finds.</p>
      <table className="query-help-table">
        <thead><tr><th scope="col">Write</th><th scope="col">What it does</th></tr></thead>
        <tbody>
          <tr><td><code>site:jobs.lever.co</code></td><td>Only results from that job board. Start every search with one.</td></tr>
          <tr><td><code>"Full Stack"</code></td><td>These exact words, together.</td></tr>
          <tr><td><code>intitle:"Frontend"</code></td><td>The words must be in the page title, which is usually the job title.</td></tr>
          <tr><td><code>"Toronto" OR "Remote"</code></td><td>Either one. OR must be in capitals.</td></tr>
          <tr><td><code>( … )</code></td><td>Groups OR choices, so they don't mix with the rest.</td></tr>
          <tr><td><code>-intitle:Staff</code></td><td>Leave out results with this word in the title. Without <code>intitle:</code> it hides any page that mentions the word, so use that rarely.</td></tr>
        </tbody>
      </table>
      <p>Put together:</p>
      <pre><code>{'site:jobs.ashbyhq.com (intitle:"Frontend" OR intitle:"React") ("Vancouver" OR "Remote") -intitle:Staff'}</code></pre>
      <p>Job boards you can use with <code>site:</code></p>
      <ul className="query-help-sites">
        {HELP_SITES.map(([name, host]) => <li key={host}>{name}: <code>{host}</code></li>)}
      </ul>
      <ul className="query-help-tips">
        <li>Keep a search to 32 words, not counting OR. Google accepts longer ones but ignores the rest without telling you.</li>
        <li>Each search uses up to one query per result page it reads (Result pages, below), so every search you add counts toward your monthly limit.</li>
        <li>The easiest start: press Edit on a built search below and change it.</li>
      </ul>
    </details>
  );
}
