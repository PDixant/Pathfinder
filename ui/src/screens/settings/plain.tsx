import { useState, type ReactNode } from "react";
import type { PlainCheck, PlainSummary } from "../../api";
import { Icon } from "../../components/bits";
import { Button } from "../../components/ui/button";
import { Skeleton } from "../../components/ui/skeleton";
import { n } from "../../format";
import { same } from "./catalog";

// ------------------------------------------------------------------ in plain words

const SHOWN = 6;

/** Words, the first few, with the rest one click away. */
export function Words({ words, empty = "None" }: { words: string[]; empty?: string }) {
  const [all, setAll] = useState(false);
  if (!words.length) return <span className="quiet">{empty}</span>;
  const shown = all ? words : words.slice(0, SHOWN);
  return (
    <>
      {shown.join(", ")}
      {words.length > SHOWN && (
        <Button type="button" variant="link" size="sm" className="more" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `and ${n(words.length - SHOWN)} more`}
        </Button>
      )}
    </>
  );
}

export function CheckValue({ c }: { c: PlainCheck }) {
  const [places, setPlaces] = useState(false);
  if (c.groups) {
    return (
      <>
        <p className="plain-value">
          {c.groups.map((g) => g.name).join(", ") || <span className="quiet">No regions, so nothing matches</span>}
          {c.groups.length > 0 && (
            <Button type="button" variant="link" size="sm" className="more" onClick={() => setPlaces(!places)}>{places ? "Hide places" : "Show places"}</Button>
          )}
        </p>
        {places && c.groups.map((g) => (
          <p key={g.name} className="plain-group"><b>{g.name}:</b> <span className="secondary">{g.words.join(", ")}</span></p>
        ))}
        {c.except && c.except.length > 0 && <p className="plain-note">Not if it's only in <Words words={c.except} /></p>}
        {c.note && <p className="plain-note">{c.note}</p>}
      </>
    );
  }
  return (
    <>
      <p className="plain-value">{c.words ? <Words words={c.words} /> : c.text}</p>
      {c.note && <p className="plain-note">{c.note}</p>}
    </>
  );
}

export function OnOff({ on, children, bad }: { on: boolean; children: ReactNode; bad?: boolean }) {
  return (
    <span className={`plain-state ${bad ? "bad" : on ? "on" : "off"}`}>
      <Icon name={bad ? "alert" : on ? "check" : "dash"} />{children}
    </span>
  );
}

/** What your settings do, in short sentences: the checks a job must pass, how new companies are
 *  found, and what else is on. With unsaved changes it shows the result of them, and marks what moved. */
export function PlainWords({ summary, saved, dirty, problem, onSearches }: {
  summary?: PlainSummary; saved?: PlainSummary; dirty: boolean; problem: string | null; onSearches: () => void;
}) {
  if (!summary) return <aside className="card plain"><Skeleton className="h-80 w-full" /></aside>;
  const moved = (a: unknown, b: unknown) => dirty && !same(a, b);
  const was = (cid: string) => saved?.checks.find((c) => c.id === cid);
  const s = summary.search;
  return (
    <aside className="card plain" aria-labelledby="plain-title">
      <h2 id="plain-title" className="t-title-m">In plain words</h2>
      {problem ? (
        <p className="error-note" role="alert"><Icon name="alert" />{problem} Fix this and the summary comes back.</p>
      ) : (
        <p className="plain-lead">
          {dirty ? "With your unsaved changes, a" : "A"} job goes into your tracker when it passes all {summary.checks.length} of these checks.
        </p>
      )}
      <ul className="plain-checks" aria-label="Checks a job must pass">
        {summary.checks.map((c) => {
          const changed = moved(c, was(c.id));
          return (
            <li key={c.id} className={`plain-check ${changed ? "is-changed" : ""}`}>
              <p className="plain-label"><span>{c.label}</span>{changed && <span className="changed">Changed</span>}</p>
              <CheckValue c={c} />
            </li>
          );
        })}
      </ul>

      <div className={`plain-block plain-check ${moved(s, saved?.search) ? "is-changed" : ""}`} style={{ paddingBottom: 0 }}>
        <h3>Finding new companies</h3>
        {s.on ? (
          <>
            <p className="plain-value"><OnOff on>On, {s.per_day} a day through {s.provider}</OnOff></p>
            {!s.key && <p className="plain-value" style={{ marginTop: 4 }}><OnOff on={false} bad>No {s.provider} key yet. Add it in Connections, under Keys and accounts.</OnOff></p>}
            <p className="plain-note">
              {s.searches ? `${n(s.searches)} ${s.searches === 1 ? "search" : "searches"} a run, up to ${n(s.queries)} queries. ` : "Nothing to search yet. Pick a job site or add searches of your own. "}
              At most {n(s.monthly_limit)} a month, each looking back over {s.look_back}.{" "}
              New companies are {s.watch_new ? "watched right away" : "added turned off, for you to review"}.
            </p>
            {s.searches > 0 && <Button type="button" variant="link" size="sm" style={{ marginTop: 8 }} onClick={onSearches}>See every search</Button>}
          </>
        ) : (
          <p className="plain-value"><OnOff on={false}>Off. Turn it on under Finding companies.</OnOff></p>
        )}
      </div>

      <div className="plain-block">
        <h3>Also</h3>
        <dl className="plain-extras">
          {summary.extras.map((x) => (
            <div key={x.id}><dt>{x.label}</dt><dd><OnOff on={x.on}>{x.text}</OnOff></dd></div>
          ))}
        </dl>
      </div>
      <p className="plain-files">Your tracker is <code>{summary.files.tracker}</code> and your company list is <code>{summary.files.companies}</code>.</p>
    </aside>
  );
}
