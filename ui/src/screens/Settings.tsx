import { Fragment, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api, send, type Changes, type KeysData, type KeyStatus, type PlainCheck, type PlainSummary, type RegionValue,
  type ScheduleStatus, type SettingField, type SettingsData,
} from "../api";
import { useRunActions } from "../components/RunControls";
import { Confirm, ErrorNote, External, Icon } from "../components/bits";
import { ListField } from "../components/ListField";
import {
  AlertDialog, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogPopup, AlertDialogTitle,
} from "../components/ui/alert-dialog";
import { Alert, AlertAction, AlertDescription } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Badge } from "../components/ui/badge";
import { Card, CardPanel } from "../components/ui/card";
import { Collapsible, CollapsiblePanel, CollapsibleTrigger } from "../components/ui/collapsible";
import { Checkbox } from "../components/ui/checkbox";
import { CheckboxGroup } from "../components/ui/checkbox-group";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "../components/ui/empty";
import { Field as UiField, FieldDescription, FieldLabel } from "../components/ui/field";
import { Fieldset, FieldsetLegend } from "../components/ui/fieldset";
import { Input } from "../components/ui/input";
import { Kbd } from "../components/ui/kbd";
import {
  NumberField, NumberFieldDecrement, NumberFieldGroup, NumberFieldIncrement, NumberFieldInput,
} from "../components/ui/number-field";
import { Radio, RadioGroup } from "../components/ui/radio-group";
import { Select, SelectItem, SelectPopup, SelectTrigger, SelectValue } from "../components/ui/select";
import { Skeleton } from "../components/ui/skeleton";
import { Switch } from "../components/ui/switch";
import { Tabs, TabsList, TabsTab } from "../components/ui/tabs";
import { Toggle } from "../components/ui/toggle";
import { Textarea } from "../components/ui/textarea";
import { asCsv, mergeList, parseListText, searchSentence } from "../lib/listParse";
import { toast } from "../live";
import { hex, n } from "../format";
import { go, setLeaveGuard, useRoute, type Route } from "../router";
import { useMeta, useSummary } from "../queries";
import { applyDensity, applyPaint, applyTheme, currentChoice, currentDensity, currentPaint, type DensityChoice, type PaintChoice, type ThemeChoice } from "../theme";
import { ClaudeHelp, Connections, PhoneAlerts } from "./SettingsExtras";
import { ResumeUpload } from "./ResumeUpload";
import { SearchBuilder } from "./SearchBuilder";
import { UpdatesPanel } from "../components/Update";

export { asCsv } from "../lib/listParse";

const LABELS: Record<string, string> = {
  titles: "Job titles", skip_titles: "Skip titles with", must_mention: "Stack keywords", max_age_hours: "Posted within (hours)",
  region: "Regions", skip: "Skip places", enabled: "On", provider: "Search service", runs_per_day: "Searches per day",
  look_back: "Look back", sites: "Job sites", places: "Places", skip_words: "Leave out words", pages_per_query: "Pages per search", all_results: "All results",
  monthly_query_limit: "Monthly search limit", new_companies: "New companies",
  new_pages_per_site_per_run: "New pages per site per run", desktop_notifications: "Desktop pop-ups",
  since_last_check_by_default: "Always list since last check", check_all_companies_every_run: "Read every company every run",
  retry_board_search_hours: "Board guessing every (hours)", check_every_minutes: "Minutes between checks (--loop)",
  resume: "Resume file", about_me: "About-me file", contacts_per_company: "Contacts per company", departments: "Hunter departments",
  verify_emails: "Verify addresses", monthly_hunter_credit_limit: "Monthly Hunter limit", follow_up_after_days: "Follow up after (days)",
  find_after_runs: "Find recruiters after each run",
  model: "Model", times: "Run at", keep_in_tray: "Keep running after closing", score_new_matches: "Score new matches", monthly_limit: "Monthly AI limit",
  active_ai: "Active AI",
  resume_tex: "Base resume (.tex)", resume_rules: "Resume rules file", ntfy_topic: "ntfy topic", ntfy_server: "ntfy server",
  tailored_resumes_folder: "Tailored resumes folder", built_queries: "Built searches", my_queries: "Your own searches", same_titles_as_jobs: "Same titles as Which jobs",
  remove_weak_searches: "Take out weak searches", judge_after_runs: "Runs before a search is judged",
  career_page_lookups_per_run: "Companies with no job board to look up each run",
  companies_added: "Tell me when a run adds companies",
  boards_per_run: "Boards per run", recheck_days: "Check again after (days)",
  good_title_words: "Title words that move a job up", poor_title_words: "Title words that move a job down",
  prefer_words: "Skills that move a job up", senior: "Senior and Lead roles", learn_from_choices: "Learn from Applied and Skipped",
  skills: "Your skills", min_skills: "Skills a job must mention", gap_list_beta: "Resume gap list (beta)",
  years_experience: "Your years of experience", years_over_ok: "Stretch allowance (years)", too_many_years: "Jobs asking for more",
  title_aliases: "Title aliases", reject_clearance: "Skip clearance jobs", reject_no_sponsorship: "Skip no-sponsorship jobs",
  reject_on_site: "Skip on-site jobs",
};
const SWATCHES = ["C6EFCE", "DDEBF7", "D9F2F2", "FCE4D6", "E4DFEC", "FFF2CC", "F8CBAD", "EDEDED"];

type TabId = "jobs" | "search" | "runs" | "claude" | "keys" | "appearance" | "privacy" | "updates";
const TABS: { id: TabId; label: string; sections: string[] }[] = [
  { id: "jobs", label: "Which jobs", sections: ["resume", "jobs", "places", "ranking"] },
  { id: "search", label: "Finding companies", sections: ["search", "explore", "career_sites"] },
  { id: "runs", label: "Runs and alerts", sections: ["schedule", "tracker", "alerts"] },
  { id: "claude", label: "AI and email", sections: ["ai", "outreach"] },
  { id: "keys", label: "Keys", sections: [] },
  { id: "appearance", label: "Appearance", sections: [] },
  { id: "privacy", label: "Privacy & Usage", sections: [] },
  { id: "updates", label: "Updates", sections: [] },
];

/** Extra Settings cards that are not rows in the config field catalog. */
type PanelId =
  | "claude_help" | "connections" | "phone_alerts" | "background"
  | "keys" | "appearance" | "privacy" | "updates"
  | "search_list" | "resume_upload" | "query_help";

const PANELS: { id: PanelId; tab: TabId; section?: string; hay: string }[] = [
  { id: "resume_upload", tab: "jobs", section: "resume",
    hay: "resume upload pdf latex base resume about me" },
  { id: "query_help", tab: "search", section: "search",
    hay: "how searches work google query sites pages monthly limit" },
  { id: "search_list", tab: "search", section: "search",
    hay: "searches each run sends built searches your own searches bring back remove" },
  { id: "phone_alerts", tab: "runs", section: "alerts",
    hay: "alerts on your phone ntfy topic private test alert" },
  { id: "background", tab: "runs",
    hay: "running in the background start when you sign in pause automatic runs tray keep running" },
  { id: "claude_help", tab: "claude",
    hay: "what claude can see and use anthropic scoring resume latex tailored drafts automatic scoring" },
  { id: "connections", tab: "claude",
    hay: "people you know linkedin connections csv import" },
  { id: "keys", tab: "keys",
    hay: "keys and accounts password store serper brave serpapi hunter anthropic gemini openai ollama local free install download google claude gmail ntfy api key set active remove ai providers" },
  { id: "appearance", tab: "appearance",
    hay: "appearance light dark theme density comfortable compact kanso structural tiger eye infrared nori sumi sandhya utthana match my computer" },
  { id: "privacy", tab: "privacy",
    hay: "privacy usage local usage log share weekly summary install id telemetry analytics amplitude" },
  { id: "updates", tab: "updates",
    hay: "updates check for updates whats new version release" },
];

function matchesWords(hay: string, text: string) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return !words.length || words.every((w) => hay.includes(w));
}

const JOB_DAILY = new Set(["titles", "skip_titles", "must_mention", "max_age_hours"]);
const id = (section: string, key: string) => `${section}.${key}`;
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
type SearchPreview = { searches: { site: string | null; query: string; mine: boolean; removed?: boolean; retired?: string }[]; pages_per_query: number; all_results: boolean; queries: number; too_long: string[] };
type SettingsPreview = { summary: PlainSummary } & SearchPreview;
const tidy = (q: string) => q.split(/\s+/).filter(Boolean).join(" ");
const skillNames = (value: unknown): string[] => Array.isArray(value)
  ? value.filter((s): s is string => typeof s === "string" && s.trim() !== "") : [];

/** Skills that were in the saved list and are absent from the list being saved. */
function droppedSkills(before: unknown, after: unknown): string[] {
  const kept = new Set(skillNames(after).map((s) => s.toLowerCase()));
  return skillNames(before).filter((s) => !kept.has(s.toLowerCase()));
}

function removedSkillNote(names: string[]): string {
  const list = names.length === 1 ? names[0]
    : names.length === 2 ? `${names[0]} and ${names[1]}`
    : `${names.slice(0, -1).join(", ")}, and ${names[names.length - 1]}`;
  return `Removed ${list}.`;
}

/** Replaces the browser confirm. Stay is the safe choice; leaving drops the draft. */
function LeaveDialog({ onStay, onLeave, onSave }: { onStay: () => void; onLeave: () => void; onSave: () => void }) {
  return (
    <AlertDialog open onOpenChange={(open) => { if (!open) onStay(); }}>
      <AlertDialogPopup>
        <AlertDialogHeader>
          <AlertDialogTitle>Leave without saving?</AlertDialogTitle>
          <AlertDialogDescription>Changes to my_settings.toml are still on this page. Save them, or leave and drop them.</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button type="button" variant="outline" onClick={onStay}>Keep editing</Button>
          <Button type="button" onClick={onSave}>Save and leave</Button>
          <Button type="button" variant="destructive-outline" onClick={onLeave}>Leave without saving</Button>
        </AlertDialogFooter>
      </AlertDialogPopup>
    </AlertDialog>
  );
}

export function Settings() {
  const client = useQueryClient();
  const route = useRoute();
  const tabParam = route.params.get("tab") ?? route.params.get("section");
  const tab: TabId = TABS.some((t) => t.id === tabParam) ? (tabParam as TabId) : "jobs";
  const focusBuilder = route.params.get("focus") === "builder";
  const settingsRequest = useRef(0);
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: async ({ signal, client }) => {
      const mine = ++settingsRequest.current;
      const data = await api<SettingsData>("settings", { signal });
      const current = client.getQueryData<SettingsData>(["settings"]);
      return mine === settingsRequest.current || !current ? data : current;
    },
  });
  const [draft, setDraft] = useState<Record<string, { value: unknown }>>({});
  const [previewResult, setPreviewResult] = useState<{ key: string; data?: SettingsPreview; error?: string }>();
  const [query, setQuery] = useState("");
  const searchBox = useRef<HTMLInputElement>(null);
  const summary = useSummary();
  const saved = useQuery({ queryKey: ["search-queries"], queryFn: () => api<SearchPreview>("search/queries"), enabled: tab === "search" });
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [justSaved, setJustSaved] = useState(false);
  const [savedFilters, setSavedFilters] = useState(false);
  const { start } = useRunActions();
  const querying = Boolean(query.trim());

  const original = useMemo(() => {
    const out: Record<string, unknown> = {};
    settings.data?.sections.forEach((s) => s.fields.forEach((f) => (out[id(s.id, f.key)] = f.value)));
    return out;
  }, [settings.data]);

  const changes = useMemo(() => {
    const out: Changes = {};
    for (const [k, { value: v }] of Object.entries(draft)) {
      if (same(v, original[k])) continue;
      const [section, key] = k.split(".");
      (out[section] ??= {})[key] = v;
    }
    return out;
  }, [draft, original]);
  const originalRef = useRef(original);
  originalRef.current = original;
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const changeCount = Object.values(changes).reduce((total, section) => total + Object.keys(section).length, 0);
  const dirty = changeCount > 0;
  const changesKey = JSON.stringify(changes);
  const preview = previewResult?.key === changesKey ? previewResult.data : undefined;
  const previewError = previewResult?.key === changesKey ? previewResult.error : undefined;
  const changedIn = (t: (typeof TABS)[number]) => t.sections.reduce((sum, s) => sum + Object.keys(changes[s] ?? {}).length, 0);

  // The plain-words summary follows your edits before you save them.
  useEffect(() => {
    if (!dirty) return;
    const request = new AbortController();
    const t = window.setTimeout(() => {
      api<SettingsPreview>("settings/preview", { method: "POST", body: JSON.stringify({ changes }), signal: request.signal })
        .then((data) => { if (!request.signal.aborted) setPreviewResult({ key: changesKey, data }); })
        .catch((e) => { if (!request.signal.aborted) setPreviewResult({ key: changesKey, error: String(e.message ?? e) }); });
    }, 400);
    return () => { window.clearTimeout(t); request.abort(); };
  }, [changes, changesKey, dirty]);

  const value = (section: string, f: SettingField) => (id(section, f.key) in draft ? draft[id(section, f.key)].value : f.value);
  // The search's own title list only matters when it isn't using your job filter's titles.
  const hidden = (s: SettingsData["sections"][number], f: SettingField) => {
    if (s.id === "search" && f.key === "skipped_queries") return true;  // managed from the search list below
    if (s.id !== "search" || f.key !== "titles") return false;
    const sameTitles = s.fields.find((x) => x.key === "same_titles_as_jobs");
    return Boolean(sameTitles && value("search", sameTitles));
  };
  const listValue = (section: SettingsData["sections"][number], key: string) => {
    const field = section.fields.find((f) => f.key === key);
    return field ? ((value(section.id, field) as string[]) ?? []) : [];
  };
  const set = (section: string, key: string, v: unknown) => {
    setJustSaved(false);
    setSaveError(null);
    setDraft((d) => ({ ...d, [id(section, key)]: { value: v } }));
  };

  async function save(): Promise<boolean> {
    if (savingRef.current || !dirty || previewError) return false;
    const dropped = changes.resume && "skills" in changes.resume
      ? droppedSkills(original["resume.skills"], changes.resume.skills) : [];
    savingRef.current = true;
    setSaving(true);
    setSaveError(null);
    try {
      const fresh = await send<SettingsData>("settings", "PUT", { changes });
      const filterChanged = ["resume", "jobs", "places", "ranking"].some((section) => changes[section]);
      settingsRequest.current += 1;
      await client.cancelQueries({ queryKey: ["settings"], exact: true });
      client.setQueryData(["settings"], fresh);
      // Only clear edits represented by this request, not anything typed while it was saving.
      setDraft((latest) => Object.fromEntries(Object.entries(latest).filter(([k, entry]) => entry !== draft[k])));
      setJustSaved(true);
      setSavedFilters(filterChanged);
      if (filterChanged) void start("refilter");
      if (dropped.length) {
        toast(removedSkillNote(dropped), "info", {
          label: "Undo",
          persist: true,
          run: () => {
            const key = "resume.skills";
            const base = skillNames(draftRef.current[key]?.value ?? originalRef.current[key]);
            const have = new Set(base.map((s) => s.toLowerCase()));
            const restored = [...base];
            for (const name of dropped) if (!have.has(name.toLowerCase())) restored.push(name);
            setDraft((d) => ({ ...d, [key]: { value: restored } }));
            setJustSaved(false);
            setSaveError(null);
          },
        });
      }
      client.invalidateQueries({ queryKey: ["meta"] });
      client.invalidateQueries({ queryKey: ["summary"] });
      client.invalidateQueries({ queryKey: ["search-queries"] });
      return true;
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : String(e));
      toast("Your settings weren't saved. The reason is in In plain words.", "bad");
      return false;
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  const saveRef = useRef(save);
  saveRef.current = save;
  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.key.toLowerCase() !== "s") return;
      e.preventDefault();
      void saveRef.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const [leaving, setLeaving] = useState<Route | null>(null);
  useEffect(() => {
    if (!dirty) {
      setLeaveGuard(null);
      setLeaving(null);
      return;
    }
    setLeaveGuard((next) => {
      if (next.screen === "settings") return true;
      setLeaving(next);
      return false;
    });
    const onBefore = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", onBefore);
    return () => {
      setLeaveGuard(null);
      window.removeEventListener("beforeunload", onBefore);
    };
  }, [dirty]);
  function discardAndLeave() {
    const next = leaving;
    setLeaving(null);
    if (!next) return;
    setLeaveGuard(null);
    go(next.screen, Object.fromEntries(next.params.entries()));
  }
  async function saveAndLeave() {
    const next = leaving;
    if (!next) return;
    if (!(await save())) return;
    setLeaving(null);
    setLeaveGuard(null);
    go(next.screen, Object.fromEntries(next.params.entries()));
  }

  const [copying, setCopying] = useState(false);
  async function copyToml() {
    if (copying) return;
    setCopying(true);
    try {
      const data = await send<SettingsPreview & { toml?: string }>("settings/preview", "POST", { changes });
      if (!data.toml) throw new Error("Couldn't copy settings.");
      await copyText(data.toml);
      toast("Copied settings as TOML.", "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't copy settings.", "bad");
    } finally {
      setCopying(false);
    }
  }

  const current = TABS.find((t) => t.id === tab)!;
  const sections = useMemo(() => {
    const found = settings.data?.sections.filter((s) => current.sections.includes(s.id)) ?? [];
    if (tab !== "runs") return found;
    const order = ["schedule", "tracker", "alerts"];
    return [...found].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  }, [settings.data, current.sections, tab]);
  const showSearches = () => {
    go("settings", { tab: "search" });
    window.setTimeout(() => document.getElementById("search-list")?.scrollIntoView({ behavior: "smooth", block: "start" }), 120);
  };

  const fieldHay = (sectionTitle: string, tabLabel: string, f: SettingField) =>
    [LABELS[f.key] ?? f.key, f.key, sectionTitle, f.help ?? "", tabLabel].join(" ").toLowerCase();

  const hitsByTab = useMemo(() => {
    const counts: Record<TabId, number> = {
      jobs: 0, search: 0, runs: 0, claude: 0, keys: 0, appearance: 0, privacy: 0, updates: 0,
    };
    if (!querying) return counts;
    for (const t of TABS) {
      if (matchesWords(t.label.toLowerCase(), query)) counts[t.id] += 1;
      for (const s of settings.data?.sections.filter((sec) => t.sections.includes(sec.id)) ?? []) {
        if (matchesWords(`${s.title} ${t.label}`.toLowerCase(), query)) counts[t.id] += 1;
        for (const f of s.fields) {
          if (hidden(s, f)) continue;
          if (matchesWords(fieldHay(s.title, t.label, f), query)) counts[t.id] += 1;
        }
      }
      for (const p of PANELS.filter((panel) => panel.tab === t.id)) {
        if (matchesWords(p.hay, query)) counts[t.id] += 1;
      }
    }
    return counts;
  }, [query, querying, settings.data, draft]); // draft/hidden may hide search.titles

  const matchCount = useMemo(
    () => TABS.reduce((sum, t) => sum + hitsByTab[t.id], 0),
    [hitsByTab],
  );

  // Jump to the first tab with hits when the open tab has none.
  useEffect(() => {
    if (!querying || !settings.data) return;
    if (hitsByTab[tab] > 0) return;
    const first = TABS.find((t) => hitsByTab[t.id] > 0);
    if (first) go("settings", { tab: first.id });
  }, [querying, query, tab, hitsByTab, settings.data]);

  useEffect(() => {
    if (!focusBuilder || tab !== "search" || !settings.data) return;
    document.getElementById("search-builder")?.scrollIntoView({ block: "start" });
  }, [focusBuilder, tab, settings.data]);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
      e.preventDefault();
      searchBox.current?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!querying) return;
    const first = document.querySelector<HTMLElement>(".settings-forms [data-setting-hit='true']");
    first?.scrollIntoView({ block: "nearest" });
  }, [query, querying, tab]);

  const sectionTitleHit = (s: SettingsData["sections"][number]) =>
    querying && matchesWords(`${s.title} ${current.label}`.toLowerCase(), query);

  const tabLabelHit = querying && matchesWords(current.label.toLowerCase(), query);

  const panelShown = (panel: PanelId, section?: SettingsData["sections"][number]) => {
    if (!querying) return true;
    if (tabLabelHit || (section && sectionTitleHit(section))) return true;
    const meta = PANELS.find((p) => p.id === panel);
    return Boolean(meta && matchesWords(meta.hay, query));
  };

  const fieldShown = (s: SettingsData["sections"][number], f: SettingField) => {
    if (hidden(s, f)) return false;
    if (!querying && tab === "jobs") {
      if (s.id === "ranking") return false;
      if (s.id === "resume" && f.key !== "skills") return false;
      if (s.id === "jobs" && !JOB_DAILY.has(f.key)) return false;
    }
    if (!querying) return true;
    if (sectionTitleHit(s) || tabLabelHit) return true;
    return matchesWords(fieldHay(s.title, current.label, f), query);
  };

  const sectionShown = (s: SettingsData["sections"][number]) => {
    if (!querying) return true;
    if (sectionTitleHit(s) || tabLabelHit) return true;
    if (s.fields.some((f) => fieldShown(s, f))) return true;
    return PANELS.some((p) => p.section === s.id && matchesWords(p.hay, query));
  };

  const visibleSections = sections.filter(sectionShown);
  const showPlain = tab === "jobs" || tab === "search";
  const searchOn = Boolean(settings.data?.sections.find((s) => s.id === "search")?.fields.find((f) => f.key === "enabled")
    && value("search", settings.data.sections.find((s) => s.id === "search")!.fields.find((f) => f.key === "enabled")!));
  const searchKeyMissing = Boolean(summary.data && !summary.data.usage.search.key_set);
  const rail = railItems(tab, querying);

  return (
    <>
      <header className="page-head with-tabs">
        <div className="settings-title">
          <h1>Settings</h1>
          <div className="settings-head-tools">
            <label className="settings-search">
              <Icon name="search" />
              <Input
                ref={searchBox}
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search every setting"
                aria-label="Search settings"
              />
              <Kbd>/</Kbd>
            </label>
            <SettingsTools onCopy={copyToml} copying={copying} />
          </div>
        </div>
        <p className="lede">Saved in my_settings.toml, which is yours alone: updates to Pathfinder never change it. Runs use your changes from their next start.</p>
        {querying && (
          <p className="hint settings-match-count">{n(matchCount)} matching</p>
        )}
        <SettingsTabs tab={tab} querying={querying} hitsByTab={hitsByTab} changedIn={changedIn} />
      </header>
      <hr className="character" style={{ marginBottom: 32 }} />
      <ErrorNote error={settings.error} />
      {justSaved && !dirty && (
        <div className="notice info" role="status">
          <Icon name="check" size={20} />
          <div className="saved-note">
            <span>{savedFilters
              ? "Saved. Pathfinder is re-filtering saved postings so your matches match these settings."
              : "Saved. Your matches update on the next run, or right now without making any requests."}</span>
            <Button type="button" variant="outline" size="sm" onClick={() => { start("refilter"); setJustSaved(false); }}>
              {savedFilters ? "Re-filter again" : "Re-filter saved postings"}
            </Button>
          </div>
        </div>
      )}
      {leaving && <LeaveDialog onStay={() => setLeaving(null)} onLeave={discardAndLeave} onSave={() => void saveAndLeave()} />}
      <div className={`settings-layout ${showPlain ? "" : "no-plain"}`}>
        {!querying && rail.length > 0 && (
          <nav className="settings-rail" aria-label="Sections on this tab">
            {rail.map((item) => (
              <Button key={item.id} type="button" variant="ghost" size="sm" className="settings-rail-item"
                onClick={() => document.getElementById(item.id)?.scrollIntoView({ behavior: "smooth", block: "start" })}>
                {item.label}
              </Button>
            ))}
          </nav>
        )}
        <div className="settings-forms">
          {!settings.data && current.sections.length > 0 && <Skeleton className="h-[400px] rounded-xl" />}
          {querying && matchCount === 0 ? (
            <Empty>
              <EmptyHeader>
                <EmptyTitle>No settings fit this search</EmptyTitle>
                <EmptyDescription>Try part of a setting name or section, or clear the search.</EmptyDescription>
              </EmptyHeader>
              <EmptyContent>
                <Button type="button" variant="outline" onClick={() => setQuery("")}>Clear search</Button>
              </EmptyContent>
            </Empty>
          ) : (
            <>
          {tab === "claude" && panelShown("claude_help") && <ClaudeHelp />}
          {visibleSections.filter((s) => querying || tab !== "jobs" || s.id !== "ranking").map((s) => (
            <section key={s.id} className="card settings-section" aria-labelledby={`sec-${s.id}`}>
              <h2 id={`sec-${s.id}`}>{s.title}</h2>
              {s.id === "resume" && panelShown("resume_upload", s) && <ResumeUpload />}
              {s.fields.filter((f) => fieldShown(s, f)).map((f) => (
                <Fragment key={f.key}>
                  <Field field={f} value={value(s.id, f)} changed={Boolean(changes[s.id] && f.key in changes[s.id])}
                    onChange={(v) => set(s.id, f.key, v)} hit={querying && fieldShown(s, f)} />
                  {s.id === "search" && f.key === "enabled" && searchOn && searchKeyMissing && (
                    <Alert variant="warning" className="settings-key-alert">
                      <AlertDescription>
                        On, but no search key: nothing is searched until you add one. Check on Google still works.
                      </AlertDescription>
                      <AlertAction>
                        <Button type="button" size="sm" onClick={() => go("settings", { tab: "keys" })}>Add search key</Button>
                      </AlertAction>
                    </Alert>
                  )}
                  {s.id === "search" && f.key === "my_queries" && (
                    <SearchBuilder
                      start={() => {
                        const same = Boolean(s.fields.find((x) => x.key === "same_titles_as_jobs")
                          && value("search", s.fields.find((x) => x.key === "same_titles_as_jobs")!));
                        const jobs = settings.data?.sections.find((sec) => sec.id === "jobs");
                        const jobTitles = jobs ? listValue(jobs, "titles") : [];
                        return {
                          sites: listValue(s, "sites"),
                          places: listValue(s, "places"),
                          titles: same ? jobTitles : listValue(s, "titles"),
                        };
                      }}
                      own={listValue(s, "my_queries")}
                      defaultOpen
                      onAdd={(added) => set("search", "my_queries", [...listValue(s, "my_queries"), ...added])} />
                  )}
                </Fragment>
              ))}
              {s.id === "search" && panelShown("query_help", s) && <QueryHelp />}
              {s.id === "alerts" && panelShown("phone_alerts", s) && <PhoneAlerts />}
              {s.id === "search" && panelShown("search_list", s) && (
                <SearchList data={preview ?? saved.data} unsaved={dirty}
                  onEdit={(q, mine) => {
                    if (!mine) {
                      // copy it into your own searches, and take the built one out so it doesn't run twice
                      const own = listValue(s, "my_queries");
                      if (!own.map(tidy).includes(q)) set("search", "my_queries", [...own, q]);
                      const skipped = listValue(s, "skipped_queries");
                      if (!skipped.map(tidy).includes(q)) set("search", "skipped_queries", [...skipped, q]);
                    }
                    editYourSearch(q);
                  }}
                  onRemove={(q, mine) => {
                    if (mine) set("search", "my_queries", listValue(s, "my_queries").filter((x) => tidy(x) !== q));
                    else set("search", "skipped_queries", [...listValue(s, "skipped_queries"), q]);
                  }}
                  onRestore={(q) => set("search", "skipped_queries",
                    q === null ? [] : listValue(s, "skipped_queries").filter((x) => tidy(x) !== q))}
                  onBringBack={async (q) => {
                    try {
                      await send("search/bring-back", "POST", { query: q });
                      await client.invalidateQueries({ queryKey: ["search-queries"] });
                      client.invalidateQueries({ queryKey: ["discovery"] });
                      toast("That search runs again, and gets a fresh start.", "good");
                    } catch (e) {
                      toast(e instanceof Error ? e.message : "That didn't save. Try again.", "bad");
                    }
                  }} />
              )}
            </section>
          ))}
          {tab === "jobs" && !querying && settings.data && (
            <details className="card settings-section" id="order-extras">
              <summary>Order and extras</summary>
              <p className="hint">Years, ranking, and other match extras. The daily filters stay above.</p>
              {settings.data.sections.filter((s) => ["resume", "jobs", "ranking"].includes(s.id)).map((s) => (
                <Fragment key={`extra-${s.id}`}>
                  {s.id === "ranking" && <h2>{s.title}</h2>}
                  {s.fields.filter((f) => !hidden(s, f) && (s.id === "ranking" || (s.id === "resume" && f.key !== "skills") || (s.id === "jobs" && !JOB_DAILY.has(f.key)))).map((f) => (
                    <Field key={f.key} field={f} value={value(s.id, f)} changed={Boolean(changes[s.id] && f.key in changes[s.id])}
                      onChange={(v) => set(s.id, f.key, v)} />
                  ))}
                </Fragment>
              ))}
            </details>
          )}
          {tab === "runs" && panelShown("background") && <Background />}
          {tab === "claude" && panelShown("connections") && <Connections />}
          {tab === "keys" && panelShown("keys") && <Keys />}
          {tab === "appearance" && panelShown("appearance") && <Appearance />}
          {tab === "privacy" && panelShown("privacy") && <PrivacyUsage />}
          {tab === "updates" && panelShown("updates") && <UpdatesPanel />}
            </>
          )}
        </div>
        {showPlain && (
          <PlainWords summary={preview?.summary ?? settings.data?.summary} saved={settings.data?.summary} dirty={dirty}
            problem={previewError ?? saveError} onSearches={showSearches} />
        )}
      </div>
      {dirty && (
        <div className="save-bar" role="region" aria-label="Unsaved changes">
          <span>Unsaved changes to <code>my_settings.toml</code> ({n(changeCount)} {changeCount === 1 ? "field" : "fields"})</span>
          <Button type="button" variant="ghost" disabled={saving} onClick={() => { setDraft({}); setSaveError(null); }}>Discard</Button>
          <Button type="button" onClick={save} disabled={saving || Boolean(previewError)} aria-keyshortcuts="Control+S Meta+S">
            {saving ? "Saving" : "Save changes"}
            <Kbd className="save-kbd">{saveShortcut()}</Kbd>
          </Button>
        </div>
      )}
    </>
  );
}

function railItems(tab: TabId, querying: boolean): { id: string; label: string }[] {
  if (querying) return [];
  if (tab === "jobs") return [
    { id: "sec-resume", label: "Titles and skills" },
    { id: "sec-jobs", label: "Job titles" },
    { id: "sec-places", label: "Places" },
    { id: "f-max_age_hours", label: "Posted within" },
    { id: "order-extras", label: "Order and extras" },
  ];
  if (tab === "search") return [
    { id: "sec-search", label: "Web search" },
    { id: "search-builder", label: "Search builder" },
    { id: "search-list", label: "Your searches" },
    { id: "sec-explore", label: "Open company lists" },
    { id: "sec-career_sites", label: "Careers websites" },
  ];
  if (tab === "runs") return [
    { id: "sec-schedule", label: "Automatic runs" },
    { id: "sec-tracker", label: "Runs and alerts" },
    { id: "sec-background", label: "Background" },
    { id: "sec-alerts", label: "Phone alerts" },
  ];
  if (tab === "claude") return [
    { id: "sec-claude", label: "AI help" },
    { id: "sec-ai", label: "Models" },
    { id: "sec-outreach", label: "Recruiter emails" },
    { id: "sec-connections", label: "People you know" },
  ];
  if (tab === "keys") return [{ id: "sec-keys", label: "Keys and accounts" }];
  if (tab === "appearance") return [{ id: "sec-appearance", label: "Appearance" }];
  if (tab === "privacy") return [{ id: "sec-privacy", label: "Privacy" }];
  if (tab === "updates") return [{ id: "sec-updates", label: "Updates" }];
  return [];
}

function SettingsTabs({ tab, querying, hitsByTab, changedIn }: {
  tab: TabId; querying: boolean; hitsByTab: Record<TabId, number>;
  changedIn: (t: (typeof TABS)[number]) => number;
}) {
  return (
    <div className="settings-tabs">
      <nav aria-label="Settings">
        <Tabs value={tab} onValueChange={(next) => go("settings", { tab: String(next) })}>
          <div className="settings-tab-scroll">
          <TabsList variant="underline" className="settings-tab-list tabs">
            {TABS.map((t) => {
              const count = querying
                ? (hitsByTab[t.id] ? n(hitsByTab[t.id]) : undefined)
                : (changedIn(t) ? `${changedIn(t)} changed` : undefined);
              return (
                <TabsTab key={t.id} value={t.id} className="tab">
                  {t.label}{count != null && count !== "" && <span className="num">{count}</span>}
                </TabsTab>
              );
            })}
          </TabsList>
          </div>
        </Tabs>
      </nav>
    </div>
  );
}

// ------------------------------------------------------------------ in plain words

const SHOWN = 6;

/** Words, the first few, with the rest one click away. */
function Words({ words, empty = "None" }: { words: string[]; empty?: string }) {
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

function CheckValue({ c }: { c: PlainCheck }) {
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

function OnOff({ on, children, bad }: { on: boolean; children: ReactNode; bad?: boolean }) {
  return (
    <span className={`plain-state ${bad ? "bad" : on ? "on" : "off"}`}>
      <Icon name={bad ? "alert" : on ? "check" : "dash"} />{children}
    </span>
  );
}

/** What your settings do, in short sentences: the checks a job must pass, how new companies are
 *  found, and what else is on. With unsaved changes it shows the result of them, and marks what moved. */
function PlainWords({ summary, saved, dirty, problem, onSearches }: {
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
            {!s.key && <p className="plain-value" style={{ marginTop: 4 }}><OnOff on={false} bad>No {s.provider} key yet. Add it under Keys.</OnOff></p>}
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

// ------------------------------------------------------------------ fields

function Field({ field, value, changed, onChange, hit }: {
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
          {options.split(",").map((o) => <SelectItem key={o} value={o}>{o}</SelectItem>)}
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

function fieldText(kind: string, value: unknown): string {
  if (kind === "regions") return asCsv(((value as RegionValue[]) ?? []).map((r) => r.name));
  if (Array.isArray(value)) return asCsv(value);
  return value === null || value === undefined ? "" : String(value);
}

async function copyText(text: string) {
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
function CopyField({ kind, value, label }: { kind: string; value: unknown; label: string }) {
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

function saveShortcut() {
  const platform = typeof navigator === "undefined" ? "" : navigator.platform || "";
  return /Mac|iPhone|iPad/.test(platform) ? "⌘S" : "Ctrl+S";
}

/** One item per line, for long values such as search queries. Keeps your typing as is and saves the
 *  non-empty lines. */
function Lines({ id, value, onChange, label }: { id?: string; value: string[]; onChange: (v: string[]) => void; label: string }) {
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

/** Bring Your own searches into view, focused, with this search selected so you can change it. */
function editYourSearch(query: string) {
  window.setTimeout(() => {
    const box = document.getElementById("f-my_queries") as HTMLTextAreaElement | null;
    if (!box) return;
    box.scrollIntoView({ behavior: "smooth", block: "center" });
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

function SearchList({ data, unsaved, onEdit, onRemove, onRestore, onBringBack }: {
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
function QueryHelp() {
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

const SITES: [string, string][] = [
  ["ashby", "Ashby"], ["greenhouse", "Greenhouse"], ["lever", "Lever"], ["workable", "Workable"],
  ["smartrecruiters", "SmartRecruiters"], ["workday", "Workday"], ["gem", "Gem"], ["rippling", "Rippling"],
  ["breezy", "Breezy HR"], ["bamboohr", "BambooHR"],
];
const SITE_NAME: Record<string, string> = Object.fromEntries(SITES);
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
function SkillField({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const latest = useRef(value);
  latest.current = value;
  const [query, setQuery] = useState("");
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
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
  return (
    <div className="skill-field" ref={box}>
      <ListField value={value} onChange={onChange} label="Your skills" showChips={false} />
      <p className="hint">{n(value.length)} {value.length === 1 ? "skill" : "skills"}. Core stack stays open. Search a preset, type a new skill, or open a group.</p>
      <div className="skill-search">
        <input
          aria-label="Find or add a skill"
          aria-autocomplete="list"
          aria-expanded={Boolean(q)}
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
          <ul className="skill-suggest" role="listbox" aria-label="Skill matches">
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
  return (
    <div className="regions">
      {value.map((r, i) => (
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
              <Button type="button" variant="ghost" size="sm" disabled={i === 0} onClick={() => move(i, -1)}>Up</Button>
              <Button type="button" variant="ghost" size="sm" disabled={i === value.length - 1} onClick={() => move(i, 1)}>Down</Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => onChange(value.filter((_, j) => j !== i))}>Remove</Button>
            </div>
          </div>
          <ListField value={r.match} onChange={(match) => update(i, { match })} label={`places for ${r.name}`} />
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" style={{ alignSelf: "flex-start" }}
        onClick={() => onChange([...value, { name: "", color: "", match: [] }])}>
        Add a region
      </Button>
      <p className="hint">Short codes such as BC, ON and CA must match exactly. The first region that matches wins. Removing a region takes effect when you save.</p>
    </div>
  );
}

// ------------------------------------------------------------------ appearance

const THEME_CHOICES: { id: ThemeChoice; label: string; note: string }[] = [
  { id: "system", label: "Match my computer", note: "Light or dark, whichever your computer is set to, and it changes when your computer does." },
  { id: "light", label: "Light", note: "Always light, whatever your computer is set to." },
  { id: "dark", label: "Dark", note: "Always dark, whatever your computer is set to." },
];

const PAINT_CHOICES: { id: PaintChoice; label: string; note: string }[] = [
  { id: "screen", label: "Kanso", note: "Warm paper and ink, with a colour that changes by screen: blue for finding jobs, green for your applications, ink in Settings." },
  { id: "structural", label: "Structural", note: "Cool grey paper and deep blue. In dark, a midnight blue." },
  { id: "tiger-eye", label: "Tiger Eye", note: "Warm sand and burnt orange. In dark, a deep brown." },
  { id: "infrared", label: "Infrared", note: "Blush paper and carmine red. In dark, a red-tinged black. Losses and errors keep their own red, with a sign or an icon." },
  { id: "nori", label: "Nori", note: "Pale sage and dusky green. In dark, a deep forest green with ivory light." },
  { id: "sumi", label: "Sumi", note: "Paper and ink only, no colour at all." },
  { id: "sandhya", label: "Sandhyā", note: "Twilight, drawn from photographs, with its own typeface. Light is Ekānta: cool mist and ember, soft and slow. Dark is Sūkṣma: warm night and amber, square and exact." },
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

function PrivacyUsage() {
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
      <h2 id="sec-privacy">Privacy &amp; Usage</h2>
      <p className="hint">
        Pathfinder can keep a short, allowlisted log of product events on this computer so Analytics can grow.
        Résumé text, about-me notes, job descriptions, company names, URLs and keys are never stored in it.
        Sharing a weekly summary is off until you turn it on. Cloud upload to Amplitude is not active yet.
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
          <small>Off by default. When cloud sharing lands, only allowlisted counts and enums leave — never résumé or job text. Preview the JSON first.</small>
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
              ? `${data.install_id_preview} — anonymous; reset anytime.`
              : "Not set yet. Created if you turn sharing on."}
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

type AppearanceChoice = { theme: ThemeChoice; paint: PaintChoice };

function Appearance() {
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
      <p className="hint">The whole look: page, cards, text and accent. Each has a light and a dark version. Sandhyā and Utthāna are design languages of their own; the rest come from Kanso.</p>
      <RadioGroup className="theme-choices" aria-labelledby="appearance-paint" value={paint}
        onValueChange={(next) => next && save({ paint: next as PaintChoice })}>
        {PAINT_CHOICES.map((c) => (
          <label key={c.id} className={`theme-choice ${paint === c.id ? "is-on" : ""}`}>
            <Radio value={c.id} />
            <span className={`theme-preview is-${c.id}`} aria-hidden="true" />
            <span className="theme-text">
              <span className="theme-label">{c.label}</span>
              <span className="hint">{c.note}</span>
            </span>
          </label>
        ))}
      </RadioGroup>
    </section>
  );
}

// ------------------------------------------------------------------ keys

const SOURCE_TEXT: Record<string, string> = {
  "password store": "Saved in your computer's password store",
  ".env": "From the .env file",
  environment: "From a system environment variable",
};

function DensityChoices() {
  const [density, setDensity] = useState<DensityChoice>(currentDensity);
  const choices: { id: DensityChoice; label: string; note: string }[] = [
    { id: "comfortable", label: "Comfortable", note: "Taller rows and a little air above each title." },
    { id: "compact", label: "Compact", note: "Shorter rows for triage on a large monitor." },
  ];
  return (
    <RadioGroup className="theme-choices" aria-labelledby="appearance-density" value={density}
      onValueChange={(next) => { if (!next) return; applyDensity(next as DensityChoice); setDensity(next as DensityChoice); }}>
      {choices.map((c) => (
        <label key={c.id} className={`theme-choice ${density === c.id ? "is-on" : ""}`}>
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

/** The settings file, by name. The folder path stays on the tooltip of Open folder. */
function SettingsTools({ onCopy, copying }: { onCopy: () => void; copying: boolean }) {
  const meta = useMeta();
  const folder = meta.data?.folder;
  async function open() {
    try {
      await send("folder/open", "POST");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't open the folder.", "bad");
    }
  }
  return (
    <div className="head-actions">
      <span className="file-pill" title={folder}>my_settings.toml</span>
      {folder && (
        <Button type="button" variant="ghost" size="sm" title={folder} onClick={open}>
          Open folder
        </Button>
      )}
      <Button type="button" variant="outline" size="sm" onClick={onCopy} disabled={copying}>
        {copying ? "Copying" : "Copy TOML"}
      </Button>
    </div>
  );
}

// What each key unlocks and costs, shown under its name.
const KEY_NOTES: Record<string, string> = {
  SERPER_API_KEY: "Finds new companies with web search. 2,500 free searches when you sign up at serper.dev.",
  BRAVE_API_KEY: "Finds new companies with Brave's web search. About 1,000 free searches a month.",
  SERPAPI_API_KEY: "Finds new companies with Google results. 250 free searches a month.",
  HUNTER_API_KEY: "Finds recruiters' email addresses for Outreach. 50 free credits a month at hunter.io.",
  ANTHROPIC_API_KEY: "Claude: fit scores, tailored resumes and email drafts. Paid per use; your monthly limit is in AI and email.",
  GEMINI_API_KEY: "Google Gemini from aistudio.google.com/apikey. Save it, then Set active to use Gemini for Convert and fit scores (free tier available).",
  OPENAI_API_KEY: "OpenAI or OpenAI-compatible (OpenRouter, Groq, …). Save it, then Set active to use that provider for Convert and fit scores.",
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

function Keys() {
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
          ? `${AI_SHORT[provider]} is active — Model set to ${out.model}.`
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
            Prefer free Convert? Install{" "}
            <External href="https://ollama.com">Ollama</External>, pull any tool-capable model, Set active below — no API key, nothing leaves this computer.
            Or save a cloud key and Set active. Fit scores and Convert use the active provider.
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
              Ollama (local) — free
              {active === "ollama" ? <span className="ai-active-pill">Active</span> : null}
            </span>
            <small className="key-note">
              Unlimited local Convert and fit scores with no cloud bill.{" "}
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
              No API key — runs on this computer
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
                  <SelectTrigger aria-label="Ollama model for Convert"><SelectValue /></SelectTrigger>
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

function Background() {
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
          ? "Closing the window keeps Pathfinder running by the clock, so automatic runs happen. Quit it from that icon."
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
