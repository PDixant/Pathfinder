import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type RegionValue, type SettingsData } from "../api";
import { ListField } from "./ListField";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { ResumeUpload } from "../screens/ResumeUpload";
import { useRunActions } from "./RunControls";
import { External, Logo } from "./bits";
import { APP_NAME, AUTHOR, REPO_URL } from "../brand";
import { n } from "../format";
import { toast } from "../live";

type Draft = {
  titles: string[]; skip_titles: string[]; must_mention: string[]; region: RegionValue[]; times: string[];
};

const STEPS = ["Welcome", "Roles and places", "Resume, optional"]; // Phase 2 UX: Figma E11 step names

function SimplePlaces({ value, onChange }: { value: RegionValue[]; onChange: (v: RegionValue[]) => void }) {
  const update = (i: number, patch: Partial<RegionValue>) => onChange(value.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <div className="regions">
      {value.map((r, i) => (
        <div key={i} className="region-card">
          <div className="region-top">
            <Input className="region-name" value={r.name} onChange={(e) => update(i, { name: e.target.value })}
              aria-label="Place group name" placeholder="Place group, such as Vancouver" />
            <Button type="button" variant="ghost" size="sm" onClick={() => onChange(value.filter((_, j) => j !== i))}>Remove</Button>
          </div>
          <ListField value={r.match} onChange={(match) => update(i, { match })} label={`places for ${r.name || "this group"}`} />
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" style={{ alignSelf: "flex-start" }}
        onClick={() => onChange([...value, { name: "", color: "", match: [] }])}>
        Add a place
      </Button>
      <p className="hint">Name the cities, regions, or countries you want. Remote jobs also count. Colours and exact-code rules are in Search setup.</p>
    </div>
  );
}

/** First run: the few choices that make Pathfinder yours, then save. The first scan is optional. */
export function Welcome({ companies, onDone }: { companies: number; onDone: () => void }) {
  const client = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<SettingsData>("settings") });
  const { start } = useRunActions();
  const overlay = useRef<HTMLDivElement>(null);
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => { overlay.current?.scrollTo(0, 0); }, [step]);
  // R2-01: a real modal. Everything else in the shell is inert while Welcome is open (no Tab, no clicks, hidden from
  // screen readers); toasts stay live. Focus starts in the dialog and is not left behind on the page when it closes.
  useEffect(() => {
    const dialog = overlay.current;
    const shell = dialog?.parentElement;
    if (!dialog || !shell) return;
    const others = [...shell.children].filter((el): el is HTMLElement =>
      el instanceof HTMLElement && el !== dialog && !el.classList.contains("toasts") && !el.inert);
    others.forEach((el) => { el.inert = true; });
    // Start on the first control of the step, not the author link in the brand
    const first = [...dialog.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")]
      .find((el) => !el.closest(".welcome-brand"));
    first?.focus({ preventScroll: true });
    return () => { others.forEach((el) => { el.inert = false; }); };
  }, [draft !== null]); // the dialog renders once the settings draft is ready

  if (settings.data && !draft) {
    const v = (section: string, key: string) =>
      settings.data!.sections.find((s) => s.id === section)?.fields.find((f) => f.key === key)?.value;
    setDraft({
      titles: v("jobs", "titles") as string[], skip_titles: v("jobs", "skip_titles") as string[],
      must_mention: v("jobs", "must_mention") as string[], region: v("places", "region") as RegionValue[],
      times: v("schedule", "times") as string[],
    });
  }
  if (!draft) return null;
  const set = (patch: Partial<Draft>) => setDraft({ ...draft, ...patch });
  const canSave = Boolean(draft.titles.length && draft.region.length);

  async function persist() {
    await send("settings", "PUT", { changes: {
      jobs: { titles: draft!.titles, skip_titles: draft!.skip_titles, must_mention: draft!.must_mention },
      places: { region: draft!.region }, schedule: { times: draft!.times, enabled: true } } });
    await send("setup/done", "POST");
    client.invalidateQueries();
  }

  async function skip() {
    setSaving(true);
    try {
      await persist();
      onDone();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Your choices weren't saved. Try again.", "bad");
    } finally {
      setSaving(false);
    }
  }

  async function finish(run: boolean) {
    setSaving(true);
    try {
      await persist();
      onDone();
      if (run) {
        await start("full");
        toast("Your first run has started. It reads every company once, so it takes a while.", "good");
      } else {
        toast("Your choices are saved. Press Run now when you want the first check.", "good");
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "Your choices weren't saved. Try again.", "bad");
    } finally {
      setSaving(false);
    }
  }

  const page = [
    <>
      <h2>Find fresh jobs before everyone else</h2>
      <p>Pathfinder reads the job boards of {n(companies)} companies straight from the source, several times a day,
        and keeps the postings that fit you. Two short steps make it yours; you can change anything later in Search setup.</p>
    </>,
    <>
      <h2 className="small">What roles are you looking for, and where?</h2>
      <p>Pathfinder keeps a job when its title contains one of your job titles and none of the words you skip, and it is
        in one of your places. Stack keywords are optional.</p>
      <div className="field-stack">Job titles
        <ListField value={draft.titles} onChange={(titles) => set({ titles })} label="job titles" /></div>
      <div className="field-stack">Skip titles with
        <ListField value={draft.skip_titles} onChange={(skip_titles) => set({ skip_titles })} label="skip titles" /></div>
      <div className="field-stack">Places
        <SimplePlaces value={draft.region} onChange={(region) => set({ region })} /></div>
      <div className="field-stack">Stack keywords (optional)
        <ListField value={draft.must_mention} onChange={(must_mention) => set({ must_mention })} label="skills" /></div>
    </>,
    <>
      <h2 className="small">Your resume, if you have it</h2>
      <p>A PDF helps rank your matches. A .tex file is only needed later, to tailor a resume to a job. Upload either one now, or
        later in Search setup.</p>
      <ResumeUpload />
    </>,
  ];

  return (
    <div className="welcome" role="dialog" aria-modal="true" aria-label="Set up Pathfinder" ref={overlay}>
      {/* R2 19: a 760 px dialog over Jobs on a scrim, not a full page */}
      <div className="welcome-card">
      <div className="welcome-inner">
        <p className="welcome-brand">
          <Logo size={40} />
          <span className="brand-text">
            <span className="brand-name">{APP_NAME}</span>
            <External href={REPO_URL} className="brand-by">by {AUTHOR}</External>
          </span>
        </p>
        <ol className="welcome-steps" aria-label="Steps" style={{ listStyle: "none", padding: 0 }}>
          {STEPS.map((s, i) => (
            <li key={s} className={`welcome-step ${i === step ? "is-on" : i < step ? "is-done" : ""}`} aria-current={i === step ? "step" : undefined}>{s}</li>
          ))}
        </ol>
        <div className="welcome-body enter" key={step}>{page[step]}</div>
        <div className="welcome-actions">
          <Button type="button" variant="ghost" className="skip" disabled={saving} onClick={() => void skip()}>Skip setup</Button>
          {step > 0 && <Button type="button" variant="outline" onClick={() => setStep(step - 1)}>Back</Button>}
          {step < STEPS.length - 1 ? (
            <Button type="button" onClick={() => setStep(step + 1)}>{step === 0 ? "Get started" : "Next"}</Button>
          ) : (
            <>
              <Button type="button" variant="outline" onClick={() => void finish(false)} disabled={saving || !canSave}>Save</Button>
              <Button type="button" onClick={() => void finish(true)} disabled={saving || !canSave}>
                Save and run the first check
              </Button>
            </>
          )}
        </div>
      </div>
      </div>
    </div>
  );
}
