import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { send } from "../api";
import { External, Icon } from "../components/bits";
import { n } from "../format";
import { toast } from "../live";
import { Chips } from "./Settings";

// The search builder: pick job boards, titles and places, and get searches that fit Google's limit,
// with what they cost and what would waste them. The server writes them, so they match the built ones.

type Want = { sites: string[]; titles: string[]; places: string[]; mention: string[]; skip_titles: string[]; skip_words: string[] };
type Built = {
  searches: { query: string; words: number; fits: boolean; url: string }[]; tips: { tone: "info" | "good" | "bad"; text: string }[];
  queries_per_run: number; queries_per_month: number; limit: number;
};

const BOARDS: [string, string][] = [
  ["ashby", "Ashby"], ["greenhouse", "Greenhouse"], ["lever", "Lever"], ["workday", "Workday"], ["workable", "Workable"],
  ["smartrecruiters", "SmartRecruiters"], ["gem", "Gem"], ["rippling", "Rippling"], ["breezy", "Breezy HR"], ["bamboohr", "BambooHR"],
];
const EMPTY: Want = { sites: ["ashby", "greenhouse"], titles: [], places: [], mention: [], skip_titles: [], skip_words: [] };
const plural = (count: number, one: string, many: string) => `${n(count)} ${count === 1 ? one : many}`;

export function SearchBuilder({ start, own, onAdd }: {
  start: () => Pick<Want, "sites" | "titles" | "places">; own: string[]; onAdd: (queries: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const [want, setWant] = useState<Want>(EMPTY);
  const [asked, setAsked] = useState<Want>(EMPTY);
  useEffect(() => {
    const timer = window.setTimeout(() => setAsked(want), 250);
    return () => window.clearTimeout(timer);
  }, [want]);
  const built = useQuery({
    queryKey: ["search-build", asked], queryFn: () => send<Built>("search/build", "POST", asked),
    enabled: open, placeholderData: (old) => old,
  });
  const change = (patch: Partial<Want>) => setWant((w) => ({ ...w, ...patch }));
  const data = built.data;
  const fresh = (data?.searches ?? []).filter((s) => !own.includes(s.query));
  const blocked = !data?.searches.length || !want.titles.length || data.searches.some((s) => !s.fits);

  function add() {
    onAdd(fresh.map((s) => s.query));
    toast(`Added ${plural(fresh.length, "search", "searches")} to Your own searches. Save your settings to use ${fresh.length === 1 ? "it" : "them"}.`, "good");
  }

  return (
    <details className="query-help search-builder" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Search builder</summary>
      <p>Pick what you want and Pathfinder writes the searches, split so Google reads every word.</p>
      <div className="builder-start">
        <button type="button" className="button small" onClick={() => change(start())}>Fill in from my settings</button>
        <button type="button" className="text-button" onClick={() => setWant(EMPTY)}>Clear</button>
      </div>

      <fieldset className="builder-field">
        <legend>Job boards</legend>
        <div className="choice-group">
          {BOARDS.map(([id, name]) => (
            <label key={id} className="check">
              <input type="checkbox" checked={want.sites.includes(id)}
                onChange={(e) => change({ sites: e.target.checked ? [...want.sites, id] : want.sites.filter((x) => x !== id) })} />{name}
            </label>
          ))}
        </div>
      </fieldset>
      <Part title="Job titles" note="Any of these, in the title. Whole titles work best: Software Engineer, UX Engineer.">
        <Chips value={want.titles} onChange={(titles) => change({ titles })} label="job titles" /></Part>
      <Part title="Places" note="Any of these, anywhere in the posting. Canada covers most Canadian cities.">
        <Chips value={want.places} onChange={(places) => change({ places })} label="places" /></Part>
      <details className="builder-more">
        <summary>Narrow it down</summary>
        <Part title="Must mention" note="Any of these words. Leave it empty unless you get too many results.">
          <Chips value={want.mention} onChange={(mention) => change({ mention })} label="words to mention" /></Part>
        <Part title="Leave out of titles" note="Staff, Principal, Intern. Your settings already skip these, so this only saves room in the results.">
          <Chips value={want.skip_titles} onChange={(skip_titles) => change({ skip_titles })} label="words to leave out of titles" /></Part>
        <Part title="Leave out everywhere" note="Hides any page that mentions the word at all. Rarely worth it.">
          <Chips value={want.skip_words} onChange={(skip_words) => change({ skip_words })} label="words to leave out everywhere" /></Part>
      </details>

      <div className="builder-result" aria-live="polite">
        {built.error && <p>{built.error instanceof Error ? built.error.message : "That didn't work. Try again."}</p>}
        {data && (
          <>
            <ul className="builder-tips">
              {data.tips.map((t) => (
                <li key={t.text} className={`tone-${t.tone}`}><Icon name={t.tone === "good" ? "check" : t.tone === "bad" ? "alert" : "info"} />{t.text}</li>
              ))}
            </ul>
            {data.searches.length > 0 && (
              <>
                <h4>{plural(data.searches.length, "search", "searches")}, up to {plural(data.queries_per_run, "query", "queries")} a run</h4>
                <ol className="builder-searches">
                  {data.searches.map((s) => (
                    <li key={s.query}>
                      <code>{s.query}</code>
                      <span className="builder-meta">
                        <span className={s.fits ? undefined : "is-over"}>{plural(s.words, "word", "words")}{s.fits ? "" : ", too long"}</span>
                        <External href={s.url}>Try in Google</External>
                      </span>
                    </li>
                  ))}
                </ol>
                <button type="button" className="button primary" disabled={blocked || !fresh.length} onClick={add}>
                  {fresh.length || blocked ? "Add to your own searches" : "Already added"}
                </button>
              </>
            )}
          </>
        )}
      </div>
    </details>
  );
}

function Part({ title, note, children }: { title: string; note: string; children: React.ReactNode }) {
  return (
    <div className="builder-field">
      <span className="builder-title">{title}</span>
      <small>{note}</small>
      {children}
    </div>
  );
}
