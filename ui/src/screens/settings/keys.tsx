import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type KeysData, type KeyStatus, type ScheduleStatus } from "../../api";
import { Confirm, ErrorNote, External, Icon } from "../../components/bits";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { Switch } from "../../components/ui/switch";
import { toast } from "../../live";
import { Select, SelectItem, SelectPopup, SelectTrigger, SelectValue } from "../../components/ui/select";


const SOURCE_TEXT: Record<string, string> = {
  "password store": "Saved in your computer's password store",
  ".env": "From the .env file",
  environment: "From a system environment variable",
};

const KEY_NOTES: Record<string, string> = {
  SERPER_API_KEY: "Finds new companies with web search. 2,500 free searches when you sign up at serper.dev.",
  BRAVE_API_KEY: "Finds new companies with Brave's web search. About 1,000 free searches a month.",
  SERPAPI_API_KEY: "Finds new companies with Google results. 250 free searches a month.",
  HUNTER_API_KEY: "Finds recruiters' email addresses for Outreach. 50 free credits a month at hunter.io.",
  ANTHROPIC_API_KEY: "Claude: fit scores, tailored resumes and email drafts. Paid per use; set your monthly limit under Connections, Models.",
  GEMINI_API_KEY: "Google Gemini from aistudio.google.com/apikey. Save it, then Set active to use Gemini for Tailor resume and fit scores (free tier available).",
  OPENAI_API_KEY: "OpenAI or OpenAI-compatible (OpenRouter, Groq, …). Save it, then Set active to use that provider for Tailor resume and fit scores.",
  GMAIL_ADDRESS: "Only for saving email drafts straight into Gmail. Nothing is ever sent for you.",
  GMAIL_APP_PASSWORD: "A Gmail app password (not your normal one), for saving drafts into Gmail.",
  NTFY_TOPIC: "Phone alerts through the free ntfy app. Anyone who knows the topic name can read the alerts, so make it long and random.",
};

type AiProvider = "anthropic" | "gemini" | "openai" | "ollama";

const AI_TRAY: { provider: Exclude<AiProvider, "ollama">; key: string; short: string }[] = [
  { provider: "anthropic", key: "ANTHROPIC_API_KEY", short: "Claude" },
  { provider: "gemini", key: "GEMINI_API_KEY", short: "Gemini" },
  { provider: "openai", key: "OPENAI_API_KEY", short: "OpenAI" },
];
const AI_KEY_NAMES = AI_TRAY.map((a) => a.key);
const AI_SHORT: Record<AiProvider, string> = {
  anthropic: "Claude", gemini: "Gemini", openai: "OpenAI", ollama: "Ollama",
};

export function Keys() {
  const client = useQueryClient();
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api<KeysData>("keys") });
  const data = keys.data;
  const searchKey = { serper: "SERPER_API_KEY", brave: "BRAVE_API_KEY", serpapi: "SERPAPI_API_KEY" }[data?.search_provider ?? "serper"];
  const byName = new Map((data?.keys ?? []).map((k) => [k.name, k]));
  const other = data?.keys.filter((k) => !AI_KEY_NAMES.includes(k.name)
    && (!k.name.endsWith("_API_KEY") || ["HUNTER_API_KEY", searchKey].includes(k.name) || k.set));
  const active = data?.ai_provider ?? "anthropic";
  const [busyActive, setBusyActive] = useState(false);
  const [ollamaTest, setOllamaTest] = useState<{ ok: boolean; message: string } | null>(null);
  const [ollamaBusy, setOllamaBusy] = useState(false);
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);
  const [ollamaModel, setOllamaModel] = useState("");

  const setActive = async (provider: AiProvider) => {
    setBusyActive(true);
    try {
      const out = await send<{ ai_provider: string; model?: string; ollama_models?: string[] }>(
        "ai/provider", "PUT", { provider },
      );
      if (out.ollama_models) setOllamaModels(out.ollama_models);
      if (out.model) setOllamaModel(out.model);
      await client.invalidateQueries({ queryKey: ["keys"] });
      client.invalidateQueries({ queryKey: ["settings"] });
      client.invalidateQueries({ queryKey: ["ai"] });
      toast(
        out.model
          ? `${AI_SHORT[provider]} is active. Model set to ${out.model}.`
          : `${AI_SHORT[provider]} is active.`,
        "good",
      );
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't go through. Try again.", "bad");
    } finally {
      setBusyActive(false);
    }
  };

  const testOllama = async () => {
    setOllamaBusy(true);
    try {
      const out = await send<{ ok: boolean; message: string; model?: string; models?: string[]; saved_model?: string }>(
        "ai/ollama/test", "POST",
      );
      setOllamaTest(out);
      if (out.models) setOllamaModels(out.models);
      if (out.model) setOllamaModel(out.model);
      if (out.saved_model) {
        client.invalidateQueries({ queryKey: ["settings"] });
        client.invalidateQueries({ queryKey: ["ai"] });
      }
    } catch (e) {
      setOllamaTest({ ok: false, message: e instanceof Error ? e.message : "Could not reach Ollama." });
    } finally {
      setOllamaBusy(false);
    }
  };

  const pickOllamaModel = async (tag: string) => {
    setOllamaModel(tag);
    try {
      await send("settings", "PUT", { changes: { ai: { model: tag, active_ai: "ollama" } } });
      await client.invalidateQueries({ queryKey: ["settings"] });
      client.invalidateQueries({ queryKey: ["ai"] });
      client.invalidateQueries({ queryKey: ["keys"] });
      toast(`Model set to ${tag}.`, "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't save that model.", "bad");
    }
  };

  return (
    <section className="card settings-section" aria-labelledby="sec-keys">
      <h2 id="sec-keys">Keys and accounts</h2>
      <p className="hint">
        {data?.store
          ? `Keys are saved in ${data.store_name ?? "your computer's password store"}, not in a file, and taken out of .env.`
          : "This computer has no password store Pathfinder can use. A key can still go in .env, a plain text file only your account can read; you'll be asked first."}{" "}
        Every key has Remove. The command line reads keys from the same place.
      </p>
      <ErrorNote error={keys.error} />

      <div className="ai-key-tray" role="group" aria-labelledby="ai-tray-title">
        <div className="ai-key-tray-head">
          <h3 id="ai-tray-title">AI providers</h3>
          <p className="hint">
            Prefer to tailor resumes for free? Install{" "}
            <External href="https://ollama.com">Ollama</External>, pull any tool-capable model, and Set active below: no API key, and nothing leaves this computer.
            Or save a cloud key and Set active. Fit scores and Tailor resume use the active provider.
          </p>
        </div>
        {AI_TRAY.map((slot) => {
          const k = byName.get(slot.key);
          if (!k) return null;
          return (
            <KeyRow
              key={k.name}
              k={k}
              active={active === slot.provider && k.set}
              selected={active === slot.provider && !k.set}
              onSetActive={k.set ? () => setActive(slot.provider) : undefined}
              setActiveBusy={busyActive}
              setActiveLabel={`Set active (${slot.short})`}
            />
          );
        })}
        <div className={`key-row ${active === "ollama" ? "is-active-ai" : ""}`}>
          <div className="field-label">
            <span>
              Ollama (local), free
              {active === "ollama" ? <span className="ai-active-pill">Active</span> : null}
            </span>
            <small className="key-note">
              Unlimited local resume tailoring and fit scores with no cloud bill.{" "}
              <External href="https://ollama.com/download">Install Ollama</External>
              {" · "}
              <External href="https://github.com/ollama/ollama/blob/main/docs/README.md">Getting started</External>
              {" · "}
              <External href="https://ollama.com/search?c=tools">Models with tools</External>
              {" · "}
              <External href="https://github.com/ollama/ollama/blob/main/docs/api.md">API docs</External>
              . Set active picks a tag you already pulled and writes it under{" "}
              <strong>AI and email → Model</strong>. Or choose one below after Test. Default base URL{" "}
              <code>http://127.0.0.1:11434/v1</code>.
            </small>
            <small className="key-state on">
              <Icon name="check" size={14} />
              No API key. Runs on this computer.
            </small>
          </div>
          <div className="field-control" style={{ width: "100%" }}>
            <div className="key-controls" style={{ width: "100%" }}>
              <External href="https://ollama.com/download" className="button">Install</External>
              <Button type="button" variant="outline" onClick={testOllama} disabled={ollamaBusy || busyActive}>
                Test
              </Button>
              {active !== "ollama" && (
                <Button type="button" onClick={() => setActive("ollama")} disabled={busyActive}>
                  Set active (Ollama)
                </Button>
              )}
            </div>
            {ollamaModels.length > 0 && (
              <label className="field" style={{ marginTop: 10, width: "100%" }}>
                <span className="field-label"><span>Pulled models</span></span>
                <Select
                  value={ollamaModel && ollamaModels.includes(ollamaModel) ? ollamaModel : ollamaModels[0]}
                  onValueChange={(tag) => tag && pickOllamaModel(String(tag))}
                  disabled={ollamaBusy || busyActive}
                >
                  <SelectTrigger aria-label="Ollama model for Tailor resume"><SelectValue /></SelectTrigger>
                  <SelectPopup>
                    {ollamaModels.map((tag) => <SelectItem key={tag} value={tag}>{tag}</SelectItem>)}
                  </SelectPopup>
                </Select>
              </label>
            )}
            {ollamaTest && (
              <p className={ollamaTest.ok ? "key-result ok" : "key-result bad"} role="status">
                <Icon name={ollamaTest.ok ? "check" : "alert"} />
                {ollamaTest.message}
              </p>
            )}
          </div>
        </div>
      </div>

      {other?.map((k) => <KeyRow key={k.name} k={k} />)}
    </section>
  );
}

export function KeyRow({ k, active, selected, onSetActive, setActiveBusy, setActiveLabel }: {
  k: KeyStatus;
  active?: boolean;
  selected?: boolean;
  onSetActive?: () => void;
  setActiveBusy?: boolean;
  setActiveLabel?: string;
}) {
  const client = useQueryClient();
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api<KeysData>("keys") });
  const [value, setValue] = useState("");
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [askPlain, setAskPlain] = useState(false);
  const secret = k.name !== "GMAIL_ADDRESS";
  const noStore = keys.data ? !keys.data.store : false;

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't go through. Try again.", "bad");
    } finally {
      setBusy(false);
    }
  }
  const save = (plainFileOk = false) => act(async () => {
    if (noStore && !plainFileOk) {
      setAskPlain(true);
      return;
    }
    await send(`keys/${k.name}`, "PUT", { value, plain_file_ok: plainFileOk });
    setAskPlain(false);
    setValue("");
    setResult(null);
    await client.invalidateQueries({ queryKey: ["keys"] });
    client.invalidateQueries({ queryKey: ["summary"] });
    client.invalidateQueries({ queryKey: ["settings"] });
    client.invalidateQueries({ queryKey: ["ai"] });
    toast(`${k.label} saved.`, "good");
  });
  const test = () => act(async () => setResult(await send<{ ok: boolean; message: string }>(`keys/${k.name}/test`, "POST")));
  const remove = () => act(async () => {
    const out = await send<{ keys: KeyStatus[]; was_environment?: boolean }>(`keys/${k.name}`, "DELETE");
    setResult(null);
    await client.invalidateQueries({ queryKey: ["keys"] });
    client.invalidateQueries({ queryKey: ["settings"] });
    client.invalidateQueries({ queryKey: ["ai"] });
    toast(
      out.was_environment
        ? `${k.label} cleared for this session. If your system environment still sets it, it may come back next start.`
        : `${k.label} removed.`,
      "info",
    );
  });

  return (
    <div className={`key-row ${active ? "is-active-ai" : ""}`}>
      <div className="field-label">
        <span>
          {k.label}
          {active ? <span className="ai-active-pill">Active</span> : null}
          {selected ? <span className="quiet"> Selected, needs a key</span> : null}
        </span>
        {KEY_NOTES[k.name] && <small className="key-note">{KEY_NOTES[k.name]}</small>}
        <small className={k.set ? "key-state on" : "key-state"}>
          <Icon name={k.set ? "check" : "dash"} size={14} />
          {k.set ? `${SOURCE_TEXT[k.source ?? ""] ?? "Set"}: ${k.preview}` : "Not set"}
        </small>
      </div>
      <div className="field-control" style={{ width: "100%" }}>
        <form className="key-controls" style={{ width: "100%" }} onSubmit={(e) => { e.preventDefault(); save(); }}>
          <Input type={secret ? "password" : "email"} value={value} onChange={(e) => setValue(e.target.value)}
            placeholder={k.set ? "Paste a new value to replace it" : "Paste it here"} autoComplete="off" aria-label={k.label} />
          <Button type="submit" variant="outline" disabled={!value.trim() || busy}>Save</Button>
          {k.set && k.name !== "GMAIL_ADDRESS" && <Button type="button" variant="outline" onClick={test} disabled={busy}>Test</Button>}
          {k.set && onSetActive && !active && (
            <Button type="button" onClick={onSetActive} disabled={busy || setActiveBusy}>
              {setActiveLabel || "Set active"}
            </Button>
          )}
          {k.set && (
            <Confirm
              button
              label="Remove"
              disabled={busy}
              yes="Remove it"
              onYes={remove}
              question={k.source === "environment"
                ? `Clear ${k.label} for this session? If your system environment still sets it, it may come back next start.`
                : `Remove your ${k.label} from this computer? You'd have to paste it again to use it.`}
            />
          )}
        </form>
      </div>
      {askPlain && (
        <div className="confirm" role="group" aria-label="Save in a plain file?" style={{ marginTop: 12, gridColumn: "1 / -1" }}>
          <p>This computer has no password store, so the key would go in <code>.env</code>, a plain text file only your account can read. It's never shared in git. Save it there?</p>
          <Button type="button" variant="outline" size="sm" onClick={() => save(true)} disabled={busy}>Save in .env</Button>
          <Button type="button" variant="ghost" size="sm" onClick={() => setAskPlain(false)}>Don't save</Button>
        </div>
      )}
      {result && (
        <p className={result.ok ? "key-result ok" : "key-result bad"}><Icon name={result.ok ? "check" : "alert"} />{result.message}</p>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ running in the background

export function Background() {
  const client = useQueryClient();
  const schedule = useQuery({ queryKey: ["schedule"], queryFn: () => api<ScheduleStatus>("schedule") });
  const tasks = useQuery({ queryKey: ["old-tasks"], queryFn: () => api<{ tasks: { name: string; path: string; state: string }[] }>("system/old-tasks") });
  const s = schedule.data;
  const live = tasks.data?.tasks.filter((t) => t.state !== "Disabled") ?? [];
  async function act(fn: () => Promise<unknown>, done: string) {
    try {
      await fn();
      toast(done, "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't go through. Try again.", "bad");
    }
    client.invalidateQueries({ queryKey: ["schedule"] });
    client.invalidateQueries({ queryKey: ["old-tasks"] });
  }
  if (!s) return null;
  return (
    <section className="card settings-section" aria-labelledby="sec-background">
      <h2 id="sec-background">Running in the background</h2>
      <p className="hint">
        {s.tray
          ? "Closing the window keeps Pathfinder running in the tray (Windows) or the menu bar (macOS), so automatic runs happen. Quit it from that icon."
          : "Pathfinder runs only while its window is open. Closing the window quits it, so automatic runs happen only while it's open."}
      </p>
      {s.startup_supported && (
        <div className="field">
          <div className="field-label"><span>Start when you sign in</span>
            <small>Opens a window at sign-in, or starts in the Windows tray when enabled and available.</small></div>
          <div className="field-control">
            <Switch aria-label="Start when you sign in" checked={s.startup}
              onCheckedChange={(checked) => act(() => send("startup", "POST", { on: Boolean(checked) }), checked ? "Pathfinder starts when you sign in." : "Pathfinder no longer starts on its own.")} />
          </div>
        </div>
      )}
      <div className="field">
        <div className="field-label"><span>Pause automatic runs</span><small>Until you turn this off again</small></div>
        <div className="field-control">
          <Switch aria-label="Pause automatic runs" checked={s.paused}
            onCheckedChange={(checked) => act(() => send("schedule/pause", "POST", { paused: Boolean(checked) }), checked ? "Automatic runs paused." : "Automatic runs are back on.")} />
        </div>
      </div>
      {live.length > 0 && (
        <div className="old-tasks">
          <p><strong>Your old Windows scheduled task still runs Pathfinder.</strong> The app runs on its own schedule now,
            so turn the old task off and runs won't double up. You can turn it back on in Task Scheduler.</p>
          {live.map((t) => (
            <div key={t.path + t.name} className="old-task">
              <span>{t.name} <span className="quiet">({t.state})</span></span>
              <Button type="button" variant="outline" size="sm" onClick={() => act(() => send("system/old-tasks/disable", "POST", { name: t.name, path: t.path }), `Turned off ${t.name}.`)}>Turn it off</Button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
