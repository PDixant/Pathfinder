import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send } from "../../api";
import { ErrorNote } from "../../components/bits";
import { Button } from "../../components/ui/button";
import { Radio, RadioGroup } from "../../components/ui/radio-group";
import { Switch } from "../../components/ui/switch";
import { toast } from "../../live";
import { applyDensity, applyPaint, applyTheme, currentChoice, currentDensity, currentPaint, type DensityChoice, type PaintChoice, type ThemeChoice } from "../../theme";


const THEME_CHOICES: { id: ThemeChoice; label: string; note: string }[] = [
  { id: "system", label: "Match my computer", note: "Light or dark, whichever your computer is set to, and it changes when your computer does." },
  { id: "light", label: "Light", note: "Always light, whatever your computer is set to." },
  { id: "dark", label: "Dark", note: "Always dark, whatever your computer is set to." },
];

type PaintOption = { id: PaintChoice; label: string; note: string };
/** Pathfinder's own design languages, by Dixant Patel. */
const PAINT_CHOICES: PaintOption[] = [
  { id: "screen", label: "Kanso", note: "Warm paper and ink, with a colour that changes by screen: blue for finding jobs, green for your applications, ink in Settings." },
  { id: "sandhya", label: "Sandhyā", note: "Twilight, drawn from photographs, with its own typeface. Light is Ekānta: cool mist and ember, soft and slow. Dark is Sūkṣma: warm night and amber, square and exact." },
  { id: "dhruva", label: "Dhruva", note: "The fixed point. Geometry and type stay the same day and night; only the light changes. Light is Prabhāta: clear stone and emerald. Dark is Niśā: deep mineral green, with a bronze focus ring." },
  { id: "ujas", label: "Ujās", note: "Measured light. True greys and one leaf green. Light is Savār, the morning; dark is Rāt, the night, metered again rather than inverted." },
];
/** Made by other designers for Pathfinder, credited to them. */
const COMMUNITY_CHOICES: PaintOption[] = [
  { id: "utthana", label: "Utthāna", note: "Rising up, by Mridul Sharma for EmotionallyElevated. Light is Prasāda: warm paper and one purple light. Dark is Āvega: midnight blue and lilac." },
];

type TelemetryStatus = {
  local_logging: boolean;
  share_weekly: boolean;
  install_id_set: boolean;
  install_id_preview: string;
  prompt_dismissed: boolean;
  job_opens_counted: number;
  cloud_upload_ready: boolean;
  schema_version: number;
  should_prompt?: boolean;
};

export function PrivacyUsage() {
  const client = useQueryClient();
  const status = useQuery({ queryKey: ["telemetry"], queryFn: () => api<TelemetryStatus>("telemetry") });
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const previewBox = useRef<HTMLElement>(null);
  const data = status.data;
  useEffect(() => {
    if (preview) previewBox.current?.scrollIntoView({ block: "nearest" });
  }, [preview]);

  async function act(fn: () => Promise<unknown>, ok?: string) {
    setBusy(true);
    try {
      await fn();
      if (ok) toast(ok, "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't go through. Try again.", "bad");
    } finally {
      setBusy(false);
    }
  }

  const save = (change: Partial<{ local_logging: boolean; share_weekly: boolean; dismiss_prompt: boolean }>) =>
    act(async () => {
      client.setQueryData(["telemetry"], await send<TelemetryStatus>("telemetry", "PUT", change));
    });

  const showPreview = () => act(async () => {
    const data = await api<Record<string, unknown>>("telemetry/preview");
    setPreview(JSON.stringify(data, null, 2));
  });

  const exportJson = () => act(async () => {
    const data = await api<Record<string, unknown>>("telemetry/export");
    const text = JSON.stringify(data, null, 2);
    await navigator.clipboard.writeText(text);
    setPreview(text);
    toast("Weekly summary copied. Nothing was uploaded.", "good");
  }, undefined);

  const clearHistory = () => act(async () => {
    await send("telemetry/clear", "POST");
    setPreview(null);
    await client.invalidateQueries({ queryKey: ["telemetry"] });
    await client.invalidateQueries({ queryKey: ["telemetry-usage"] });
  }, "Local usage history cleared.");

  const resetId = () => act(async () => {
    client.setQueryData(["telemetry"], await send<TelemetryStatus>("telemetry/reset-install-id", "POST"));
  }, "Install id reset.");

  return (
    <section className="card settings-section" aria-labelledby="sec-privacy">
      <h2 id="sec-privacy">Privacy and usage</h2>
      <p className="hint">
        Pathfinder can keep a short, allowlisted log of product events on this computer so Analytics can grow.
        Résumé text, about-me notes, job descriptions, company names, URLs and keys are never stored in it.
        Pathfinder does not upload usage events. The weekly-summary switch only stores a local preference.
      </p>
      <ErrorNote error={status.error} />

      <div className="field">
        <div className="field-label">
          <span>Keep a local usage log</span>
          <small>On by default. Powers in-app Analytics. Stays on this computer.</small>
        </div>
        <div className="field-control">
          <Switch aria-label="Keep a local usage log" checked={data?.local_logging !== false} disabled={busy || !data}
            onCheckedChange={(checked) => save({ local_logging: Boolean(checked) })} />
        </div>
      </div>

      <div className="field">
        <div className="field-label">
          <span>Share weekly summary</span>
          <small>Off by default. Turning this on does not upload anything. Preview stays on this computer.</small>
        </div>
        <div className="field-control">
          <Switch aria-label="Share weekly summary" checked={Boolean(data?.share_weekly)} disabled={busy || !data}
            onCheckedChange={(checked) => save({ share_weekly: Boolean(checked) })} />
        </div>
      </div>

      <div className="field">
        <div className="field-label">
          <span>Install id</span>
          <small>
            {data?.install_id_set
              ? `${data.install_id_preview}, anonymous; reset anytime.`
              : "Not set yet. Created if the weekly-summary preference is turned on. Nothing is uploaded."}
          </small>
        </div>
        <div className="field-control">
          <Button type="button" variant="outline" size="sm" onClick={resetId} disabled={busy || !data?.install_id_set}>
            Reset install id
          </Button>
        </div>
      </div>

      <div className="field">
        <div className="field-label">
          <span>This week&apos;s summary</span>
          <small>Inspect or copy the exact JSON. Nothing is uploaded from these buttons.</small>
        </div>
        <div className="field-control" style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
          <Button type="button" variant="outline" size="sm" onClick={showPreview} disabled={busy}>Preview</Button>
          <Button type="button" variant="outline" size="sm" onClick={exportJson} disabled={busy}>Export / copy</Button>
          <Button type="button" variant="ghost" size="sm" onClick={clearHistory} disabled={busy}>Clear history</Button>
        </div>
      </div>

      {preview && (
        <section ref={previewBox} aria-labelledby="privacy-preview-title" style={{ marginTop: 16 }}>
          <h3 id="privacy-preview-title">This week's JSON</h3>
          <p className="hint">This is the exact summary. It does not include résumé or job text.</p>
          <pre style={{ marginTop: 8, maxHeight: 320, overflow: "auto", fontSize: 12, fontFamily: "var(--font-mono)", whiteSpace: "pre-wrap" }}>
            {preview}
          </pre>
        </section>
      )}
    </section>
  );
}

export type AppearanceChoice = { theme: ThemeChoice; paint: PaintChoice };

export function Appearance() {
  const client = useQueryClient();
  const appearance = useQuery({ queryKey: ["appearance"], queryFn: () => api<AppearanceChoice>("appearance") });
  const theme = appearance.data?.theme ?? currentChoice();
  const paint = appearance.data?.paint ?? currentPaint();
  async function save(change: Partial<AppearanceChoice>) {
    // shown at once; saving follows
    if (change.theme) applyTheme(change.theme);
    if (change.paint) applyPaint(change.paint);
    try {
      client.setQueryData(["appearance"], await send<AppearanceChoice>("appearance", "PUT", change));
    } catch (e) {
      toast(e instanceof Error ? e.message : "That didn't save. Try again.", "bad");
      applyTheme(theme);
      applyPaint(paint);
    }
  }
  return (
    <section className="card settings-section" aria-labelledby="sec-appearance">
      <h2 id="sec-appearance">Appearance</h2>
      <p className="hint">Saved on this computer, and used every time Pathfinder opens.</p>

      <h3 className="theme-group" id="appearance-mode">Light or dark</h3>
      <RadioGroup className="theme-choices" aria-labelledby="appearance-mode" value={theme}
        onValueChange={(next) => next && save({ theme: next as ThemeChoice })}>
        {THEME_CHOICES.map((c) => (
          <label key={c.id} className={`theme-choice ${theme === c.id ? "is-on" : ""}`}>
            <Radio value={c.id} />
            <span className={`theme-swatch is-${c.id}`} aria-hidden="true" />
            <span className="theme-text">
              <span className="theme-label">{c.label}</span>
              <span className="hint">{c.note}</span>
            </span>
          </label>
        ))}
      </RadioGroup>

      <h3 className="theme-group" id="appearance-density">Density</h3>
      <p className="hint">Comfortable is the desktop workbench. Compact shortens rows and the space above titles so more of a long list stays on screen. Reading screens keep a calm measure either way.</p>
      <DensityChoices />

      <h3 className="theme-group" id="appearance-paint">Theme</h3>
      <p className="hint">The whole look: page, cards, text and accent. Each has a light and a dark version, set above.</p>
      <RadioGroup className="theme-choices" aria-labelledby="appearance-paint" value={paint}
        onValueChange={(next) => next && save({ paint: next as PaintChoice })}>
        {PAINT_CHOICES.map((c) => <PaintRow key={c.id} choice={c} on={paint === c.id} />)}
      </RadioGroup>
      {/* A second group with the same value: picking one here clears the one above, and the reverse. */}
      <div className="theme-subgroup">
        <h4 className="theme-group" id="appearance-community">Community themes</h4>
        <p className="hint">Made for Pathfinder by other designers, and credited to them.</p>
      </div>
      <RadioGroup className="theme-choices" aria-labelledby="appearance-community" value={paint}
        onValueChange={(next) => next && save({ paint: next as PaintChoice })}>
        {COMMUNITY_CHOICES.map((c) => <PaintRow key={c.id} choice={c} on={paint === c.id} />)}
      </RadioGroup>
    </section>
  );
}


function PaintRow({ choice, on }: { choice: PaintOption; on: boolean }) {
  return (
    <label className={`theme-choice ${on ? "is-on" : ""}`}>
      <Radio value={choice.id} />
      <span className={`theme-preview is-${choice.id}`} aria-hidden="true" />
      <span className="theme-text">
        <span className="theme-label">{choice.label}</span>
        <span className="hint">{choice.note}</span>
      </span>
    </label>
  );
}


export function DensityChoices() {
  const [density, setDensity] = useState<DensityChoice>(currentDensity);
  const choices: { id: DensityChoice; label: string; note: string }[] = [
    { id: "comfortable", label: "Comfortable", note: "Taller rows and a little air above each title." },
    { id: "compact", label: "Compact", note: "Shorter rows for triage on a large monitor." },
  ];
  return (
    <RadioGroup className="theme-choices" aria-labelledby="appearance-density" value={density}
      onValueChange={(next) => { if (!next) return; applyDensity(next as DensityChoice); setDensity(next as DensityChoice); }}>
      {choices.map((c) => (
        <label key={c.id} className={`theme-choice is-plain ${density === c.id ? "is-on" : ""}`}>
          <Radio value={c.id} />
          <span className="theme-text">
            <span className="theme-label">{c.label}</span>
            <span className="hint">{c.note}</span>
          </span>
        </label>
      ))}
    </RadioGroup>
  );
}
