import { useQuery } from "@tanstack/react-query";
import { api, type AiStatus, type KeysData } from "../../api";
import { ErrorNote, Icon, Meter } from "../../components/bits";
import { Button } from "../../components/ui/button";
import { n } from "../../format";
import { useSummary } from "../../queries";

/** A1 (Figma E10): one row per connection, with what it unlocks and its state in words.
 *  States are only what Pathfinder knows: "Not set up", "Key saved" (a saved key is not proof the service works;
 *  Test under Keys and accounts checks it) and, for LaTeX, "Found on this computer" from the local check that
 *  already runs. Nothing here calls a provider. */
// Phase 2 UX completion: "loading" and "failed" replace the old catch-all "Unknown", so a failed read of this
// computer's settings is never shown as a state of the service. Nothing is guessed while either holds.
type State = "missing" | "saved" | "found" | "loading" | "failed";
const WORDS: Record<State, string> = {
  missing: "Not set up", saved: "Key saved, not checked here", found: "Found on this computer",
  loading: "Checking this computer", failed: "Couldn't read",
};
const ICONS: Record<State, string> = { missing: "dash", saved: "check", found: "check", loading: "info", failed: "alert" };

const PROVIDERS: Record<string, string> = { anthropic: "Claude (Anthropic)", gemini: "Gemini", openai: "OpenAI", ollama: "Ollama on this computer" };
const SEARCH: Record<string, string> = { serper: "Serper", brave: "Brave Search", serpapi: "SerpAPI" };

export function ConnectionRows({ onSetUp }: { onSetUp: () => void }) {
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api<KeysData>("keys") });
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api<AiStatus>("ai"), staleTime: 30_000 });
  const summary = useSummary();
  const byName = new Map((keys.data?.keys ?? []).map((k) => [k.name, k.set]));
  const searchProvider = keys.data?.search_provider ?? summary.data?.usage.search.provider ?? "serper";
  const searchKey = { serper: "SERPER_API_KEY", brave: "BRAVE_API_KEY", serpapi: "SERPAPI_API_KEY" }[searchProvider] ?? "SERPER_API_KEY";
  const known = Boolean(keys.data);
  const notYet = (q: { data?: unknown; isError: boolean }): State => (q.isError && !q.data ? "failed" : "loading");
  const keyState = (name: string): State => (!known ? notYet(keys) : byName.get(name) ? "saved" : "missing");
  const aiProvider = keys.data?.ai_provider ?? ai.data?.provider ?? "anthropic";
  const aiState: State = !ai.data ? notYet(ai) : ai.data.key_set ? (aiProvider === "ollama" ? "found" : "saved") : "missing";
  const failed = (keys.isError && !keys.data) || (ai.isError && !ai.data);
  // Try again reads this computer's settings again (/api/keys, /api/ai). It never contacts a provider.
  const retry = () => { if (keys.isError) void keys.refetch(); if (ai.isError) void ai.refetch(); };
  const rows: { id: string; name: string; via: string; unlocks: string; state: State; action?: string }[] = [
    { id: "search", name: "Web search", via: SEARCH[searchProvider] ?? searchProvider, unlocks: "finding new companies from web searches",
      state: keyState(searchKey), action: "keys" },
    { id: "people", name: "People lookup", via: "Hunter", unlocks: "finding a recruiter or hiring manager for a job",
      state: keyState("HUNTER_API_KEY"), action: "keys" },
    { id: "ai", name: "AI", via: PROVIDERS[aiProvider] ?? aiProvider, unlocks: "fit scores, tailored resumes and email drafts",
      state: aiState, action: "keys" },
    { id: "latex", name: "LaTeX", via: ai.data?.latex ? `${ai.data.latex} on this computer` : "xelatex or lualatex",
      unlocks: "turning a tailored .tex resume into a PDF", state: !ai.data ? notYet(ai) : ai.data.latex ? "found" : "missing" },
    { id: "gmail", name: "Gmail drafts", via: "Gmail app password", unlocks: "saving email drafts straight into Gmail (nothing is sent)",
      state: known && byName.get("GMAIL_ADDRESS") && byName.get("GMAIL_APP_PASSWORD") ? "saved" : keyState("GMAIL_APP_PASSWORD"), action: "keys" },
  ];
  return (
    <section className="card settings-section connection-rows" aria-labelledby="sec-status">
      <h2 id="sec-status">Connections</h2>
      <p className="hint section-lead">Pathfinder works without any of these. Each one adds something specific, and its state is
        shown here and where it is used. A saved key is checked only when you press Test under Keys and accounts.</p>
      {failed && (
        <div className="conn-failed" role="alert">
          <ErrorNote error={(keys.error ?? ai.error) as unknown} />
          <p className="hint">Pathfinder couldn't read your connection settings on this computer, so it shows no state rather
            than guess. Nothing was changed.</p>
          <Button type="button" variant="outline" size="sm" onClick={retry} disabled={keys.isFetching || ai.isFetching}>Try again</Button>
        </div>
      )}
      <ul className="conn-list">
        {rows.map((r) => (
          <li key={r.id} className={`conn-row is-${r.state}`}>
            <div className="conn-what">
              <strong>{r.name}</strong>
              <span className="quiet">{r.via}</span>
              <span className="conn-unlocks">Unlocks {r.unlocks}</span>
            </div>
            <span className={`conn-state is-${r.state}`}><Icon name={ICONS[r.state]} size={16} />{WORDS[r.state]}</span>
            {r.action && (
              <Button type="button" variant="outline" size="sm" onClick={onSetUp}
                aria-label={`${r.state === "missing" ? "Set up" : r.state === "loading" || r.state === "failed" ? "Open settings for" : "Change"} ${r.name}`}>
                {r.state === "missing" ? "Set up" : r.state === "loading" || r.state === "failed" ? "Open" : "Change"}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A6 (Figma E10 "Usage this month"): the monthly allowances Pathfinder already counts, in one place. */
export function UsageThisMonth() {
  const summary = useSummary();
  const ai = useQuery({ queryKey: ["ai"], queryFn: () => api<AiStatus>("ai"), staleTime: 30_000 });
  const u = summary.data?.usage;
  return (
    <section className="card settings-section" aria-labelledby="sec-usage">
      <h2 id="sec-usage">Usage this month</h2>
      <p className="hint section-lead">Counted on this computer{u?.month ? ` for ${u.month}` : ""}. Limits are yours to set; Pathfinder stops
        before it passes one.</p>
      {!u && !ai.data && (summary.isError || ai.isError) ? (
        <p className="quiet">Usage couldn't be read on this computer. It comes back when Settings can read it again.</p>
      ) : !u && !ai.data ? <p className="quiet">Loading usage…</p> : (
        <div className="usage-meters">
          {u && <Meter label={`Web searches (${SEARCH[u.search.provider] ?? u.search.provider})`} used={u.search.used} limit={u.search.limit}
            note={u.search.key_set ? undefined : "No search key yet, so nothing is counted."} />}
          {u && <Meter label="People lookups (Hunter credits)" used={u.hunter.used} limit={u.hunter.limit}
            note={u.hunter.key_set ? undefined : "No Hunter key yet, so nothing is counted."} />}
          {ai.data && <Meter label="AI requests" used={ai.data.used} limit={ai.data.limit || 0}
            note={ai.data.key_set ? undefined : "No AI set up yet, so nothing is counted."} />}
        </div>
      )}
      {u && <p className="hint">{n(u.search.used + u.hunter.used + (ai.data?.used ?? 0))} counted requests so far this month.</p>}
    </section>
  );
}
