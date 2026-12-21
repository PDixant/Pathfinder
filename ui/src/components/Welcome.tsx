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

const STEPS = ["Roles", "Places", "Resume, optional"]; // A7: Figma E11, a full window in three steps

/** A7 (E11): role groups are shortcuts for job titles Pathfinder already matches on. Ticking a group adds its titles to
 *  your list, unticking takes them out again; your list is always shown and editable, and nothing else changes. */
const ROLE_GROUPS: { id: string; label: string; titles: string[] }[] = [
  { id: "frontend", label: "Frontend and UI", titles: ["Frontend", "Front End", "Front-End", "UI Engineer", "React", "JavaScript"] },
  { id: "fullstack", label: "Full stack", titles: ["Full Stack", "Full-Stack", "Fullstack", "Product Engineer"] },
  { id: "general", label: "Software engineer, general", titles: ["Software Engineer", "Software Developer", "Web Developer"] },
  { id: "backend", label: "Backend and platform", titles: ["Backend", "Back End", "Back-End", "Platform Engineer"] },
  { id: "mobile", label: "Mobile", titles: ["iOS", "Android", "React Native", "Mobile Engineer", "Mobile Developer"] },
];
/** The levels switch: words that keep senior, junior and management titles out, as Skip titles with already does. */
const LEVEL_WORDS = ["Staff", "Principal", "Intern", "Internship", "Junior", "Manager", "Director"];
const lower = (xs: string[]) => new Set(xs.map((x) => x.toLowerCase()));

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

  const firstStep = useRef(true);
  useEffect(() => {
    overlay.current?.scrollTo(0, 0);
    if (firstStep.current) { firstStep.current = false; return; }
    // A7: a new step moves focus to its heading, so keyboard and screen reader users start at the top of it
    const heading = document.getElementById("welcome-step-title");
    heading?.setAttribute("tabindex", "-1");
    heading?.focus({ preventScroll: true });
  }, [step]);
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

  const titleSet = lower(draft.titles);
  const groupOn = (g: (typeof ROLE_GROUPS)[number]) => g.titles.every((t) => titleSet.has(t.toLowerCase()));
  const toggleGroup = (g: (typeof ROLE_GROUPS)[number]) => {
    if (groupOn(g)) {
      const others = lower(ROLE_GROUPS.filter((x) => x.id !== g.id && groupOn(x)).flatMap((x) => x.titles));
      const drop = lower(g.titles);
      set({ titles: draft.titles.filter((t) => !drop.has(t.toLowerCase()) || others.has(t.toLowerCase())) });
    } else {
      set({ titles: [...draft.titles, ...g.titles.filter((t) => !titleSet.has(t.toLowerCase()))] });
    }
  };
  const skipSet = lower(draft.skip_titles);
  const levelsOn = LEVEL_WORDS.every((w) => skipSet.has(w.toLowerCase()));
  const toggleLevels = () => set({ skip_titles: levelsOn
    ? draft.skip_titles.filter((w) => !lower(LEVEL_WORDS).has(w.toLowerCase()))
    : [...draft.skip_titles, ...LEVEL_WORDS.filter((w) => !skipSet.has(w.toLowerCase()))] });
  const page = [
    <>
      <h2 id="welcome-step-title">What roles are you looking for?</h2>
      <p>Pick the groups that fit. Each adds job titles to your list below, which you can edit now or later in Search setup.</p>
      <fieldset className="role-groups">
        <legend className="sr-only">Role groups</legend>
        {ROLE_GROUPS.map((g) => {
          const on = groupOn(g);
          return (
            <label key={g.id} className={`role-card ${on ? "is-on" : ""}`}>
              <input type="checkbox" checked={on} onChange={() => toggleGroup(g)} />
              <span className="role-card-text">
                <strong>{g.label}</strong>
                <span className="quiet">{g.titles.slice(0, 4).join(", ")}{g.titles.length > 4 ? ` and ${g.titles.length - 4} more` : ""}</span>
              </span>
            </label>
          );
        })}
      </fieldset>
      <label className="level-switch">
        <input type="checkbox" role="switch" checked={levelsOn} onChange={toggleLevels} />
        <span>Leave out levels you are not after: {LEVEL_WORDS.slice(0, 5).join(", ")} and more</span>
      </label>
      <div className="field-stack">Your job titles ({n(draft.titles.length)})
        <ListField value={draft.titles} onChange={(titles) => set({ titles })} label="job titles" /></div>
      <details className="welcome-more">
        <summary>More: words to skip and stack keywords</summary>
        <div className="field-stack">Skip titles with
          <ListField value={draft.skip_titles} onChange={(skip_titles) => set({ skip_titles })} label="skip titles" /></div>
        <div className="field-stack">Stack keywords (optional)
          <ListField value={draft.must_mention} onChange={(must_mention) => set({ must_mention })} label="skills" /></div>
      </details>
      {!draft.titles.length && <p className="welcome-need" role="status">Pick a group or add a job title to continue.</p>}
    </>,
    <>
      <h2 id="welcome-step-title">Where can you work?</h2>
      <p>Name the places you would take a job in. A job is kept when its location fits one of them; remote jobs count too.</p>
      <div className="field-stack">Places
        <SimplePlaces value={draft.region} onChange={(region) => set({ region })} /></div>
      {!draft.region.length && <p className="welcome-need" role="status">Add at least one place to continue.</p>}
    </>,
    <>
      <h2 id="welcome-step-title">Your resume, if you have it</h2>
      <p>A PDF helps rank your matches. A .tex file is only needed later, to tailor a resume to a job. Upload either one now, or
        later in Search setup.</p>
      <ResumeUpload />
    </>,
  ];
  const canNext = step === 0 ? draft.titles.length > 0 : step === 1 ? draft.region.length > 0 : true;

  return (
    <div className="welcome" role="dialog" aria-modal="true" aria-label="Set up Pathfinder" ref={overlay}>
      {/* A7 (E11): the whole window, not a card on a scrim; the shell behind stays inert */}
      <header className="welcome-top">
        <p className="welcome-brand">
          <Logo size={32} />
          <span className="brand-text">
            <span className="brand-name">{APP_NAME}</span>
            <External href={REPO_URL} className="brand-by">by {AUTHOR}</External>
          </span>
        </p>
        <ol className="welcome-steps" aria-label="Steps">
          {STEPS.map((s, i) => (
            <li key={s} className={`welcome-step ${i === step ? "is-on" : i < step ? "is-done" : ""}`} aria-current={i === step ? "step" : undefined}>
              <span className="num" aria-hidden="true">{i + 1}</span> {s}
            </li>
          ))}
        </ol>
      </header>
      <div className="welcome-grid">
        <div className="welcome-main">
          <p className="welcome-count">Step {step + 1} of {STEPS.length}</p>
          <div className="welcome-body enter" key={step}>{page[step]}</div>
          <div className="welcome-actions">
            {step > 0 && <Button type="button" variant="outline" onClick={() => setStep(step - 1)}>Back</Button>}
            {step < STEPS.length - 1 ? (
              <Button type="button" onClick={() => setStep(step + 1)} disabled={!canNext}>Continue</Button>
            ) : (
              <>
                <Button type="button" onClick={() => void finish(true)} disabled={saving || !canSave}>Save and run the first check</Button>
                <Button type="button" variant="outline" onClick={() => void finish(false)} disabled={saving || !canSave}>Save</Button>
              </>
            )}
            <Button type="button" variant="ghost" className="skip" disabled={saving} onClick={() => void skip()}>Set up later</Button>
          </div>
        </div>
        <aside className="welcome-aside" aria-labelledby="welcome-next">
          <p className="eyebrow" id="welcome-next">What happens next</p>
          <p className="welcome-promise">Find fresh jobs before everyone else. Pathfinder reads the job boards of {n(companies)} {companies === 1 ? "company" : "companies"}
            directly, several times a day, and shows only the postings that fit.</p>
          <p>When you finish, you choose whether the first check starts now. Matches appear in Jobs as they arrive.</p>
          <p>Everything stays on this computer.</p>
        </aside>
      </div>
    </div>
  );
}
