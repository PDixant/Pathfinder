import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { type RegionValue, type SettingField } from "../../api";
import { Icon } from "../../components/bits";
import { ListField } from "../../components/ListField";
import { Button } from "../../components/ui/button";
import { Checkbox } from "../../components/ui/checkbox";
import { CheckboxGroup } from "../../components/ui/checkbox-group";
import { Field as UiField, FieldDescription, FieldLabel } from "../../components/ui/field";
import { Fieldset, FieldsetLegend } from "../../components/ui/fieldset";
import { Input } from "../../components/ui/input";
import {
  NumberField, NumberFieldDecrement, NumberFieldGroup, NumberFieldIncrement, NumberFieldInput,
} from "../../components/ui/number-field";
import { Select, SelectItem, SelectPopup, SelectTrigger, SelectValue } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { Toggle } from "../../components/ui/toggle";
import { Textarea } from "../../components/ui/textarea";
import { asCsv, mergeList, parseListText } from "../../lib/listParse";
import { toast } from "../../live";
import { hex, n } from "../../format";
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "../../components/ui/collapsible";
import { LABELS, SWATCHES, same } from "./catalog";

// ------------------------------------------------------------------ fields

export function Field({ field, value, changed, onChange, hit }: {
  field: SettingField; value: unknown; changed: boolean; onChange: (v: unknown) => void; hit?: boolean;
}) {
  const label = LABELS[field.key] ?? field.key;
  const [kind, options] = field.kind.split(":");
  const inputId = `f-${field.key}`;
  const longText = field.key === "resume" || field.key === "about_me" || field.key === "resume_tex"
    || field.key === "resume_rules" || field.key === "tailored_resumes_folder" || field.key === "ntfy_server"
    || field.key === "ollama_base";
  const wide = kind === "regions" || kind === "lines" || kind === "list" || kind === "choices"
    || field.key === "skills" || field.key === "sites" || longText;
  const compact = !wide && (kind === "number" || kind === "choice" || kind === "bool" || kind === "text");
  const listLike = kind === "list" || field.key === "skills";
  let control;
  if (field.key === "skills") control = <SkillField value={(value as string[]) ?? []} onChange={onChange} />;
  else if (kind === "list") control = <ListField id={inputId} value={(value as string[]) ?? []} onChange={onChange} label={label} />;
  else if (kind === "lines") control = <Lines id={inputId} value={(value as string[]) ?? []} onChange={onChange} label={label} />;
  else if (kind === "number")
    control = (
      <NumberField id={inputId} min={0} value={value === "" || value == null ? null : Number(value)}
        onValueChange={(next) => onChange(next == null ? "" : next)}>
        <NumberFieldGroup>
          <NumberFieldDecrement />
          <NumberFieldInput />
          <NumberFieldIncrement />
        </NumberFieldGroup>
      </NumberField>
    );
  else if (kind === "bool")
    control = <Switch id={inputId} checked={Boolean(value)} onCheckedChange={(checked) => onChange(Boolean(checked))}
      aria-label={label} />;
  else if (kind === "choice")
    control = (
      <Select value={String(value)} onValueChange={(next) => next != null && onChange(String(next))}>
        <SelectTrigger id={inputId} aria-label={label}><SelectValue /></SelectTrigger>
        <SelectPopup>
          {/* an older setting that is still in force but no longer offered stays selectable while it is the one in use */}
          {[...new Set([...options.split(","), String(value)])].map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
        </SelectPopup>
      </Select>
    );
  else if (field.key === "sites")
    control = <SiteGrid options={options.split(",")} value={(value as string[]) ?? []} onChange={onChange} label={label} />;
  else if (kind === "choices") {
    const chosen = (value as string[]) ?? [];
    control = (
      <Fieldset>
        <FieldsetLegend className="sr-only">{label}</FieldsetLegend>
        <CheckboxGroup aria-label={label} value={chosen} onValueChange={(next) => onChange(next)} className="choice-group">
          {options.split(",").map((o) => (
            <label key={o} className="check">
              <Checkbox value={o} />
              {o}
            </label>
          ))}
        </CheckboxGroup>
      </Fieldset>
    );
  } else if (kind === "regions") control = <Regions value={(value as RegionValue[]) ?? []} onChange={onChange} />;
  else control = <Input id={inputId} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />;
  return (
    <UiField className={`field ${changed ? "is-changed" : ""} ${wide ? "wide" : ""} ${compact ? "compact" : ""}`} data-setting-hit={hit ? "true" : undefined}>
      <div className="field-label">
        <span className="field-name">
          <FieldLabel htmlFor={inputId}>{label}</FieldLabel>
          {kind !== "bool" && !listLike && <CopyField kind={kind} value={value} label={label} />}
        </span>
        <FieldDescription>{field.help}</FieldDescription>
      </div>
      <div className="field-control">{control}</div>
    </UiField>
  );
}

export function fieldText(kind: string, value: unknown): string {
  if (kind === "regions") return asCsv(((value as RegionValue[]) ?? []).map((r) => r.name));
  if (Array.isArray(value)) return asCsv(value);
  return value === null || value === undefined ? "" : String(value);
}

export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // older webviews: copy through a hidden text box
    const box = document.createElement("textarea");
    box.value = text;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand("copy");
    box.remove();
    if (!ok) throw new Error("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.");
  }
}

/** Copy: the field's whole value to the clipboard, as CSV. */
export function CopyField({ kind, value, label }: { kind: string; value: unknown; label: string }) {
  const text = fieldText(kind, value);
  const count = Array.isArray(value) ? value.length : 0;
  async function copy() {
    try {
      await copyText(text);
      toast(Array.isArray(value) ? `Copied ${label} (${count}) as CSV.` : `Copied ${label}.`, "good");
    } catch {
      toast("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.", "bad");
    }
  }
  return (
    <Button type="button" variant="ghost" size="sm" className="copy-field" onClick={copy} disabled={!text}
      aria-label={`Copy ${label}`} title={Array.isArray(value) ? "Copy all of it as one comma-separated (CSV) line" : "Copy"}>
      Copy
    </Button>
  );
}

export function saveShortcut() {
  const platform = typeof navigator === "undefined" ? "" : navigator.platform || "";
  return /Mac|iPhone|iPad/.test(platform) ? "⌘S" : "Ctrl+S";
}

/** One item per line, for long values such as search queries. Keeps your typing as is and saves the
 *  non-empty lines. */
export function Lines({ id, value, onChange, label }: { id?: string; value: string[]; onChange: (v: string[]) => void; label: string }) {
  const [text, setText] = useState(value.join("\n"));
  useEffect(() => {
    setText((t) => (same(t.split("\n").map((x) => x.trim()).filter(Boolean), value) ? t : value.join("\n")));
  }, [value]);
  return (
    <Textarea id={id} className="lines-input" value={text} aria-label={label} spellCheck={false}
      rows={Math.min(8, Math.max(3, text.split("\n").length + 1))}
      placeholder={'site:jobs.ashbyhq.com intitle:"Frontend" ("Vancouver" OR "Remote")'}
      onChange={(e) => {
        setText(e.target.value);
        onChange(e.target.value.split("\n").map((x) => x.trim()).filter(Boolean));
      }} />
  );
}


export const SITES: [string, string][] = [
  ["ashby", "Ashby"], ["greenhouse", "Greenhouse"], ["lever", "Lever"], ["workable", "Workable"],
  ["smartrecruiters", "SmartRecruiters"], ["workday", "Workday"], ["gem", "Gem"], ["rippling", "Rippling"],
  ["breezy", "Breezy HR"], ["bamboohr", "BambooHR"],
];
export const SITE_NAME: Record<string, string> = Object.fromEntries(SITES);
export const SITE_IDS = SITES.map(([id]) => id);

/** Job sites as a compact grid, with one control to select or clear every site. */
export function SiteGrid({ options, value, onChange, label }: {
  options: string[]; value: string[]; onChange: (v: string[]) => void; label: string;
}) {
  const selected = options.filter((o) => value.includes(o)).length;
  const all = options.length > 0 && selected === options.length;
  return (
    <div className="site-grid-wrap">
      <div className="site-grid-head">
        <span className="hint">{n(selected)} of {n(options.length)} selected</span>
        <Button type="button" variant="ghost" size="sm" onClick={() => onChange(all ? [] : [...options])}>
          {all ? "Clear" : "Select all"}
        </Button>
      </div>
      <Fieldset>
        <FieldsetLegend className="sr-only">{label}</FieldsetLegend>
        <CheckboxGroup className="site-grid" aria-label={label} value={value} onValueChange={(next) => onChange(next)}>
          {options.map((o) => (
            <label key={o} className="check">
              <Checkbox value={o} aria-label={SITE_NAME[o] ?? o} />
              {SITE_NAME[o] ?? o}
            </label>
          ))}
        </CheckboxGroup>
      </Fieldset>
    </div>
  );
}

// Known skills, grouped the same way the resume reader lists them. Core stays open; the rest are
// one click away, so a long resume never paints a wall of pills.
const SKILL_GROUPS: { id: string; label: string; skills: string[] }[] = [
  { id: "core", label: "Core stack", skills: ["TypeScript", "JavaScript", "React", "Node.js", "Python", "SQL", "PostgreSQL", "AWS", "Docker", "Git", "HTML", "CSS"] },
  { id: "languages", label: "Languages", skills: ["Java", "C#", "C++", "Go", "Rust", "Ruby", "Ruby on Rails", "PHP", "Laravel", "Kotlin", "Swift", "Scala", "Elixir", "Dart", "Flutter", "Perl", "Bash", "Solidity"] },
  { id: "frontend", label: "Frontend", skills: ["React Native", "Next.js", "Redux", "Vue", "Nuxt", "Angular", "Svelte", "Lit", "Web Components", "Sass", "Tailwind", "Three.js", "WebGL", "D3", "Storybook", "Webpack", "Vite", "jQuery", "Expo", "MobX", "Accessibility", "Design Systems", "Responsive Design"] },
  { id: "backend", label: "Backend and APIs", skills: ["Express", "NestJS", ".NET", "ASP.NET", "Django", "Flask", "FastAPI", "Spring Boot", "GraphQL", "REST APIs", "gRPC", "WebSockets", "Microservices", "Kafka", "RabbitMQ", "Stripe", "OAuth", "SSO", "RBAC", "Headless CMS"] },
  { id: "cloud", label: "Cloud and data", skills: ["DynamoDB", "AWS Lambda", "S3", "Azure", "Google Cloud", "Firebase", "MySQL", "SQL Server", "Oracle", "SQLite", "MongoDB", "Redis", "Elasticsearch", "Snowflake", "Kubernetes", "Terraform", "Linux"] },
  { id: "testing", label: "Testing and delivery", skills: ["Playwright", "Cypress", "Selenium", "Jest", "Vitest", "pytest", "Testing Library", "End-to-End Testing", "Unit Testing", "CI/CD", "GitHub Actions", "Jenkins"] },
  { id: "design", label: "Design and AI", skills: ["Figma", "Adobe XD", "Usability Testing", "UX Research", "A/B Testing", "LLMs", "Claude", "OpenAI", "RAG", "Machine Learning", "PyTorch", "TensorFlow", "Data Visualization"] },
];
const KNOWN_SKILLS = new Set(SKILL_GROUPS.flatMap((g) => g.skills));

/** Your skills: the core dozen as pills, everything else behind search or a closed group.
 *  A removal is only a draft until Save. The Undo note waits until that save finishes. */
export function SkillField({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const latest = useRef(value);
  latest.current = value;
  const [query, setQuery] = useState("");
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const [browsing, setBrowsing] = useState(() => value.length === 0); // new users see the suggestions straight away
  const [hi, setHi] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const chosen = new Set(value);
  const q = query.trim().toLowerCase();
  const suggestions = useMemo(() => {
    if (!q) return [];
    const pool = [...SKILL_GROUPS.flatMap((g) => g.skills), ...value.filter((s) => !KNOWN_SKILLS.has(s))];
    const seen = new Set<string>();
    const hits: string[] = [];
    for (const skill of pool) {
      const key = skill.toLowerCase();
      if (seen.has(key) || !key.includes(q)) continue;
      seen.add(key);
      hits.push(skill);
      if (hits.length === 8) break;
    }
    return hits;
  }, [q, value]);
  const typed = query.trim().replace(/,+$/, "");
  const exactHit = Boolean(typed) && [...SKILL_GROUPS.flatMap((g) => g.skills), ...value]
    .some((s) => s.toLowerCase() === typed.toLowerCase());
  const canAddCustom = Boolean(typed) && !exactHit;
  const choices = canAddCustom ? [...suggestions, typed] : suggestions;
  useEffect(() => setHi(0), [q]);
  useEffect(() => {
    if (!q) return;
    const onDown = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setQuery("");
    };
    window.addEventListener("mousedown", onDown);
    return () => window.removeEventListener("mousedown", onDown);
  }, [q]);

  function add(skill: string) {
    const name = skill.trim().replace(/,+$/, "");
    if (!name || latest.current.some((s) => s.toLowerCase() === name.toLowerCase())) {
      setQuery("");
      return;
    }
    onChange([...latest.current, name]);
    setQuery("");
  }
  function addMany(raw: string) {
    const incoming = parseListText(raw);
    if (!incoming.length) {
      setQuery("");
      return;
    }
    onChange(mergeList(latest.current, incoming).next);
    if (incoming.some((skill) => !KNOWN_SKILLS.has(skill))) {
      setOpenGroups((s) => ({ ...s, yours: true }));
    }
    setQuery("");
  }
  function remove(skill: string) {
    const at = latest.current.findIndex((s) => s.toLowerCase() === skill.toLowerCase());
    if (at < 0) return;
    onChange(latest.current.filter((_, i) => i !== at));
  }
  function toggle(skill: string) {
    if (latest.current.some((s) => s.toLowerCase() === skill.toLowerCase())) remove(skill);
    else add(skill);
  }
  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" && choices.length) {
      e.preventDefault();
      setHi((i) => (i + 1) % choices.length);
    } else if (e.key === "ArrowUp" && choices.length) {
      e.preventDefault();
      setHi((i) => (i + choices.length - 1) % choices.length);
    } else if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      if (!typed && e.key === "Enter") return;
      if (e.key === "," || !choices.length) addMany(query);
      else {
        const pick = choices[Math.min(hi, choices.length - 1)];
        if (canAddCustom && pick === typed) addMany(query);
        else toggle(pick);
      }
      setQuery("");
    } else if (e.key === "Escape") setQuery("");
  }

  const yours = value.filter((s) => !KNOWN_SKILLS.has(s));
  const groups = yours.length ? [...SKILL_GROUPS, { id: "yours", label: "Also yours", skills: yours }] : SKILL_GROUPS;
  const shownSkills = value.slice(0, 8).join(", ");
  return (
    <div className="skill-field" ref={box}>
      <ListField value={value} onChange={onChange} label="Your skills" showChips={false} />
      {/* A4: with skills already chosen, the catalogue starts closed behind one button; the list of yours stays in view. */}
      <p className="hint skill-summary">
        <span className="num">{n(value.length)} {value.length === 1 ? "skill" : "skills"}</span>
        {value.length > 0 ? <>: {shownSkills}{value.length > 8 && <span className="quiet"> and {n(value.length - 8)} more</span>}</> : ". Search a preset, type a new skill, or browse the suggestions."}
      </p>
      <div className="skill-search">
        <input
          aria-label="Find or add a skill"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={Boolean(q)}
          aria-controls={q ? "skill-matches" : undefined}
          placeholder="Type or paste, separated by commas"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={onKey}
          onPaste={(e) => {
            const pasted = e.clipboardData.getData("text");
            if (!pasted || (!pasted.includes(",") && !pasted.includes("\n") && !pasted.includes("\t"))) return;
            e.preventDefault();
            addMany(pasted);
          }}
        />
        {q && (
          <ul id="skill-matches" className="skill-suggest" role="listbox" aria-label="Skill matches">
            {suggestions.map((skill, i) => (
              <li key={skill} role="option" aria-selected={i === hi}>
                <button type="button" aria-selected={i === hi} onMouseDown={(e) => e.preventDefault()} onClick={() => toggle(skill)}>
                  <span>{skill}</span>
                  {chosen.has(skill) ? <span className="quiet">Added</span> : null}
                </button>
              </li>
            ))}
            {canAddCustom && (
              <li role="option" aria-selected={hi === suggestions.length}>
                <button type="button" aria-selected={hi === suggestions.length} onMouseDown={(e) => e.preventDefault()} onClick={() => addMany(query)}>
                  Add "{typed}"
                </button>
              </li>
            )}
            {!suggestions.length && !canAddCustom && (
              <li><span className="quiet" style={{ display: "block", padding: "8px 12px" }}>No matching skill.</span></li>
            )}
          </ul>
        )}
      </div>
      <Button type="button" variant="ghost" size="sm" className="skill-browse" aria-expanded={browsing} aria-controls="skill-catalogue"
        onClick={() => setBrowsing((open) => !open)}>
        <Icon name={browsing ? "down" : "right"} size={14} />
        {browsing ? "Hide suggested skills" : `Browse suggested skills (${n(groups.length)} groups)`}
      </Button>
      {browsing && <div id="skill-catalogue" className="skill-catalogue">
      {groups.map((g) => {
        const count = g.skills.filter((s) => chosen.has(s)).length;
        const isCore = g.id === "core";
        const opened = isCore || Boolean(openGroups[g.id]);
        return (
          <div key={g.id} className="skill-block">
            {isCore ? (
              <p className="skill-group-label">Core stack <span className="num">{n(count)}</span></p>
            ) : (
              <Collapsible open={opened} onOpenChange={(next) => setOpenGroups((s) => ({ ...s, [g.id]: Boolean(next) }))}>
                <CollapsibleTrigger className="skill-group">
                  <Icon name={opened ? "down" : "right"} size={14} />
                  {g.label}
                  <span className="num">{n(count)}</span>
                </CollapsibleTrigger>
                <CollapsiblePanel>
                  <div className="skill-pills">
                    {g.skills.map((skill) => {
                      const on = chosen.has(skill);
                      return (
                        <Toggle key={skill} pressed={on} onPressedChange={() => toggle(skill)}
                          className={`skill-pill ${on ? "is-on" : ""}`} aria-label={skill}>
                          {skill}
                        </Toggle>
                      );
                    })}
                  </div>
                </CollapsiblePanel>
              </Collapsible>
            )}
            {isCore && opened && (
              <div className="skill-pills">
                {g.skills.map((skill) => {
                  const on = chosen.has(skill);
                  return (
                    <Toggle key={skill} pressed={on} onPressedChange={() => toggle(skill)}
                      className={`skill-pill ${on ? "is-on" : ""}`} aria-label={skill}>
                      {skill}
                    </Toggle>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
      </div>}
    </div>
  );
}

export function Regions({ value, onChange }: { value: RegionValue[]; onChange: (v: RegionValue[]) => void }) {
  const update = (i: number, patch: Partial<RegionValue>) => onChange(value.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const move = (i: number, by: number) => {
    const next = [...value];
    [next[i], next[i + by]] = [next[i + by], next[i]];
    onChange(next);
  };
  // Phase 2 UX: each place shows a one-line summary of its words; the chips open on request (and for a new, empty place).
  const [openCards, setOpenCards] = useState<Set<number>>(() => new Set());
  const toggle = (i: number) => setOpenCards((was) => { const next = new Set(was); if (next.has(i)) next.delete(i); else next.add(i); return next; });
  return (
    <div className="regions">
      {value.map((r, i) => {
        const open = openCards.has(i) || r.match.length === 0;
        const shown = r.match.slice(0, 6).join(", ");
        const more = r.match.length - Math.min(6, r.match.length);
        return (
        <div key={i} className="region-card" style={{ ["--region-color" as string]: hex(r.color || "EDEDED") }}>
          <div className="region-top">
            <Input className="region-name" value={r.name} onChange={(e) => update(i, { name: e.target.value })}
              aria-label="Region name" placeholder="Region name" />
            <div className="swatches" role="group" aria-label={`Colour for ${r.name} in your tracker`}>
              <span className="eyebrow">In your tracker</span>
              {SWATCHES.map((c) => (
                <button key={c} type="button" className={`sw ${r.color === c ? "is-on" : ""}`} style={{ background: hex(c) }}
                  aria-label={`Colour ${c}`} aria-pressed={r.color === c} onClick={() => update(i, { color: c })} />
              ))}
            </div>
            <div className="region-actions">
              <Button type="button" variant="ghost" size="sm" disabled={i === 0} onClick={() => { setOpenCards(new Set()); move(i, -1); }}>Up</Button>
              <Button type="button" variant="ghost" size="sm" disabled={i === value.length - 1} onClick={() => { setOpenCards(new Set()); move(i, 1); }}>Down</Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => { setOpenCards(new Set()); onChange(value.filter((_, j) => j !== i)); }}>Remove</Button>
            </div>
          </div>
          <div className="region-words">
            {r.match.length > 0 && (
              <p className="region-summary">
                <span className="num">{r.match.length} {r.match.length === 1 ? "word" : "words"}:</span> {shown}{more > 0 && <span className="quiet"> and {more} more</span>}
              </p>
            )}
            {r.match.length > 0 && (
              <Button type="button" variant="ghost" size="sm" aria-expanded={open} aria-controls={`region-words-${i}`} onClick={() => toggle(i)}>
                {open ? "Done" : "Edit words"}
              </Button>
            )}
          </div>
          {open && <div id={`region-words-${i}`}><ListField value={r.match} onChange={(match) => update(i, { match })} label={`places for ${r.name}`} /></div>}
        </div>
        );
      })}
      <Button type="button" variant="outline" size="sm" style={{ alignSelf: "flex-start" }}
        onClick={() => onChange([...value, { name: "", color: "", match: [] }])}>
        Add a region
      </Button>
      <p className="hint">Short codes such as BC, ON and CA must match exactly. The first region that matches wins. Removing a region takes effect when you save.</p>
    </div>
  );
}

