import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { shortcutBlocked } from "../components/focus";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  api, send, type Changes, type SettingField, type SettingsData,
} from "../api";
import { useRunActions } from "../components/RunControls";
import { ErrorNote, Icon } from "../components/bits";
import { Alert, AlertAction, AlertDescription } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "../components/ui/empty";
import { Input } from "../components/ui/input";
import { Kbd } from "../components/ui/kbd";
import { Skeleton } from "../components/ui/skeleton";
import { toast } from "../live";
import { n } from "../format";
import { go, setLeaveGuard, useRoute, type Route } from "../router";
import { useSummary } from "../queries";
import { ClaudeHelp, Connections, PhoneAlerts } from "./SettingsExtras";
import { ResumeUpload } from "./ResumeUpload";
import { SearchBuilder } from "./SearchBuilder";
import { UpdatesPanel } from "../components/Update";
import {
  JOB_DAILY, LABELS, PANELS, TABS, placeTabs, droppedSkills, type PreviewCounts, id, matchesWords, removedSkillNote, same,
  skillNames, tidy, type PanelId, type SearchPreview, type SettingsPreview, type TabId,
} from "./settings/catalog";
import { LeaveDialog } from "./settings/LeaveDialog";
import { SettingsNav, SettingsTools, jumpToSection, railItems, settingsTarget, useScrollSpy } from "./settings/chrome";
import { PlainWords } from "./settings/plain";
import { Field, copyText, saveShortcut } from "./settings/fields";
import { QueryHelp, SearchList, editYourSearch } from "./settings/search";
import { ConnectionRows, UsageThisMonth } from "./settings/connections";
import { Appearance, PrivacyUsage } from "./settings/appearance";
import { Background, Keys } from "./settings/keys";
import { scrollToId } from "../motion";

export { asCsv } from "../lib/listParse";
export { SITE_IDS, SiteGrid, Regions } from "./settings/fields";
export { KeyRow } from "./settings/keys";

export function Settings({ place = "settings" }: { place?: "setup" | "settings" }) {
  const client = useQueryClient();
  const route = useRoute();
  const tabs = placeTabs(place);
  const target = settingsTarget(route.params, tabs.map((t) => t.id));
  const tab: TabId = place === "setup" ? "jobs" : target.tab;
  const linkedSection = target.section;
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
      api<SettingsPreview>("settings/preview", { method: "POST", body: JSON.stringify({ changes, counts: place === "setup" }), signal: request.signal })
        .then((data) => { if (!request.signal.aborted) setPreviewResult({ key: changesKey, data }); })
        .catch((e) => { if (!request.signal.aborted) setPreviewResult({ key: changesKey, error: String(e.message ?? e) }); });
    }, place === "setup" ? 250 : 400); // D7: 250 ms in Search setup
    return () => { window.clearTimeout(t); request.abort(); };
  }, [changes, changesKey, dirty, place]);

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
      const filterChanged = refilters(changes);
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
      if (next.screen === "settings" || next.screen === "setup") return true; // one draft serves both places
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
      const data = await send<SettingsPreview & { toml?: string; left_out?: boolean }>("settings/preview", "POST", { changes });
      if (!data.toml) throw new Error("Couldn't copy settings.");
      await copyText(data.toml);
      toast(data.left_out ? "Copied settings as TOML, without your citizenship and work permits." : "Copied settings as TOML.", "good");
    } catch (e) {
      toast(e instanceof Error ? e.message : "Couldn't copy settings.", "bad");
    } finally {
      setCopying(false);
    }
  }

  const current = tabs.find((t) => t.id === tab)!;
  const sections = useMemo(() => {
    const found = settings.data?.sections.filter((s) => current.sections.includes(s.id)) ?? [];
    if (tab !== "runs") return found;
    const order = ["schedule", "tracker", "alerts"];
    return [...found].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  }, [settings.data, current.sections, tab]);
  const showSearches = () => {
    go("settings", { tab: "search" });
    window.setTimeout(() => scrollToId("search-list"), 120);
  };

  const fieldHay = (sectionTitle: string, tabLabel: string, f: SettingField) =>
    [LABELS[f.key] ?? f.key, f.key, sectionTitle, f.help ?? "", tabLabel].join(" ").toLowerCase();

  const hitsByTab = useMemo(() => {
    const counts: Record<TabId, number> = {
      jobs: 0, search: 0, runs: 0, connections: 0, appearance: 0, privacy: 0, updates: 0, advanced: 0,
    };
    if (!querying) return counts;
    for (const t of tabs) {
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
    () => tabs.reduce((sum, t) => sum + hitsByTab[t.id], 0),
    [hitsByTab],
  );

  // Jump to the first tab with hits when the open tab has none.
  useEffect(() => {
    if (!querying || !settings.data) return;
    if (hitsByTab[tab] > 0) return;
    const first = tabs.find((t) => hitsByTab[t.id] > 0);
    if (first && place === "settings") go("settings", { tab: first.id });
  }, [querying, query, tab, hitsByTab, settings.data]);

  useEffect(() => {
    if (!focusBuilder || tab !== "search" || !settings.data) return;
    scrollToId("search-builder");
  }, [focusBuilder, tab, settings.data]);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "/" || shortcutBlocked(e)) return;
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
      if (s.id === "ranking" || s.id === "eligibility") return false;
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
  // Phase 2 UX (P1-2): the marker follows the scroll; a pick marks at once and moves focus to the section heading.
  const [currentSection, setCurrentSection] = useScrollSpy(rail.map((r) => r.id), !querying && Boolean(settings.data));
  const pickSection = (sectionId: string) => { setCurrentSection(sectionId); jumpToSection(sectionId); };
  // A2: a deep link opens its section once per address (back and forward included); scrolling never changes the route.
  const linkedKey = `${place}|${tab}|${linkedSection ?? ""}`;
  const jumpedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!linkedSection || !settings.data || querying || jumpedFor.current === linkedKey) return;
    jumpedFor.current = linkedKey;
    const t = window.setTimeout(() => pickSection(linkedSection), 60); // after the sections render
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [linkedKey, settings.data, querying]);
  useEffect(() => { if (!linkedSection) jumpedFor.current = null; }, [linkedSection]);
  const order = (sid: string) => (tab === "jobs" ? ["jobs", "places", "resume", "ranking"].indexOf(sid) : 0);
  const extrasChanged = ["resume", "jobs", "eligibility", "ranking"].reduce((sum, sid) => sum + Object.keys(changes[sid] ?? {})
    .filter((k) => sid === "ranking" || sid === "eligibility" || (sid === "resume" && k !== "skills") || (sid === "jobs" && !JOB_DAILY.has(k))).length, 0);

  return (
    <>
      <header className={place === "setup" ? "page-head" : "page-head settings-head"}>
        <div className="settings-title">
          <h1>{place === "setup" ? "Search setup" : "Settings"}</h1>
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
            {place === "setup" && <SettingsTools onCopy={copyToml} copying={copying} />}
          </div>
        </div>
        {place === "setup" ? (
          <p className="lede">Decide which jobs Pathfinder brings you. Job titles and places are needed; your resume and skills
            are optional and help rank what you see. Edits apply when you save; until then the preview shows what would change.</p>
        ) : (
          <p className="lede">Connections, runs, appearance and the settings file. Everything is saved in my_settings.toml on this
            computer, and runs use your changes from their next start.</p>
        )}
        {querying && (
          <p className="hint settings-match-count">{n(matchCount)} matching</p>
        )}
      </header>
      <div className="settings-head-gap" />
      <ErrorNote error={settings.error} onRetry={() => void settings.refetch()} />
      {justSaved && !dirty && (
        <div className="notice info" role="status">
          <Icon name="check" size={20} />
          <div className="saved-note">
            <span>{savedFilters
              ? "Saved. Pathfinder is re-filtering saved postings so your matches match these settings."
              : "Saved. Jobs to review update on the next run, or right now without making any requests."}</span>
            <Button type="button" variant="outline" size="sm" onClick={() => { start("refilter"); setJustSaved(false); }}>
              {savedFilters ? "Re-filter again" : "Re-filter saved postings"}
            </Button>
          </div>
        </div>
      )}
      {leaving && <LeaveDialog onStay={() => setLeaving(null)} onLeave={discardAndLeave} onSave={() => void saveAndLeave()} />}
      <div className={`settings-layout ${showPlain ? "" : "no-plain"} ${place === "settings" ? "has-nav" : ""}`}>
        {place === "settings" ? (
          <SettingsNav tabs={tabs} tab={tab} querying={querying} hitsByTab={hitsByTab} changedIn={changedIn}
            sections={rail} current={currentSection} onPick={pickSection} />
        ) : !querying && rail.length > 0 && (
          <nav className="settings-rail" aria-label="Sections in Search setup">
            {rail.map((item) => (
              <Button key={item.id} type="button" variant="ghost" size="sm" className="settings-rail-item"
                aria-current={currentSection === item.id ? "true" : undefined} onClick={() => pickSection(item.id)}>
                {item.label}
              </Button>
            ))}
          </nav>
        )}
        <div className="settings-forms">
          {!settings.data && !settings.error && current.sections.length > 0 && <Skeleton className="h-[400px] rounded-xl" />}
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
          {tab === "connections" && panelShown("status") && <ConnectionRows onSetUp={() => pickSection("sec-keys")} />}
          {tab === "connections" && panelShown("usage") && <UsageThisMonth />}
          {tab === "advanced" && panelShown("settings_file") && (
            <section className="card settings-section" aria-labelledby="sec-settings-file">
              <h2 id="sec-settings-file">Settings file</h2>
              <p className="hint section-lead">Everything in Search setup and Settings is saved in my_settings.toml in your Pathfinder folder.
                It is yours alone: updates never change it. The copy leaves out your citizenship and work permits. For a full backup,
                or to move to another computer, copy the file itself from the folder and keep it private.</p>
              <SettingsTools onCopy={copyToml} copying={copying} />
            </section>
          )}
          {tab === "connections" && panelShown("claude_help") && <ClaudeHelp />}
          {visibleSections.filter((s) => querying || tab !== "jobs" || (s.id !== "ranking" && s.id !== "eligibility"))
            .sort((a, b) => order(a.id) - order(b.id)).map((s) => (
            <section key={s.id} className="card settings-section" aria-labelledby={`sec-${s.id}`}>
              <h2 id={`sec-${s.id}`}>
                {(tab === "jobs" && SETUP_TITLES[s.id]) || s.title}
                {tab === "jobs" && SETUP_NEED[s.id] && <span className={`need-tag ${SETUP_NEED[s.id] === "Needed" ? "is-needed" : ""}`}>{SETUP_NEED[s.id]}</span>}
              </h2>
              {tab === "jobs" && SETUP_LEAD[s.id] && <p className="hint section-lead">{SETUP_LEAD[s.id]}</p>}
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
                        <Button type="button" size="sm" onClick={() => go("settings", { tab: "connections" })}>Add search key</Button>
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
            <details className="card settings-section" id="order-extras" open={extrasChanged > 0 || undefined}>
              <summary>
                More matching options <span className="need-tag">Optional</span>
                {extrasChanged > 0 && <span className="num changed-count">{n(extrasChanged)} changed</span>}
              </summary>
              <p className="hint">Years of experience, words that move a job up or down, your citizenship and work permits, and rules for clearance,
                citizenship, sponsorship and on-site jobs. Most people never need these; the choices above decide which jobs you see.</p>
              {settings.data.sections.filter((s) => ["resume", "jobs", "eligibility", "ranking"].includes(s.id)).map((s) => (
                <Fragment key={`extra-${s.id}`}>
                  {(s.id === "ranking" || s.id === "eligibility") && <h2>{s.title}</h2>}
                  {s.fields.filter((f) => !hidden(s, f) && (s.id === "ranking" || s.id === "eligibility" || (s.id === "resume" && f.key !== "skills") || (s.id === "jobs" && !JOB_DAILY.has(f.key)))).map((f) => (
                    <Field key={f.key} field={f} value={value(s.id, f)} changed={Boolean(changes[s.id] && f.key in changes[s.id])}
                      onChange={(v) => set(s.id, f.key, v)} />
                  ))}
                </Fragment>
              ))}
            </details>
          )}
          {tab === "runs" && panelShown("background") && <Background />}
          {tab === "connections" && panelShown("connections") && <Connections />}
          {tab === "connections" && panelShown("keys") && <Keys />}
          {tab === "appearance" && panelShown("appearance") && <Appearance />}
          {tab === "privacy" && panelShown("privacy") && <PrivacyUsage />}
          {tab === "updates" && panelShown("updates") && <UpdatesPanel />}
            </>
          )}
        </div>
        {place === "setup" && dirty && <DraftPreview counts={preview?.counts} waiting={!preview && !previewError} />}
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
            {saving ? "Saving" : refilters(changes) ? "Save and re-filter" : "Save changes"}
            <Kbd className="save-kbd">{saveShortcut()}</Kbd>
          </Button>
        </div>
      )}
    </>
  );
}

/** Phase 2 UX (Figma R7b): Search setup names each section by what you decide there, and says what is needed. */
const SETUP_TITLES: Record<string, string> = { jobs: "What you are looking for", places: "Where you can work", resume: "Your resume and skills" };
const SETUP_NEED: Record<string, string> = { jobs: "Needed", places: "Needed", resume: "Optional" };
const SETUP_LEAD: Record<string, string> = {
  jobs: "A job's title has to contain one of your titles and none of the words you leave out.",
  places: "Jobs are kept when their location fits one of these places. Each place lists the words a location can use.",
  resume: "Used to rank matches, and for AI fit, tailored resumes and emails.",
};

/** Saving these sections re-filters saved postings against the new settings (R2 07 "Save and re-filter"). */
const REFILTER_SECTIONS = ["resume", "jobs", "eligibility", "places", "ranking"];
function refilters(changes: Record<string, unknown>): boolean {
  return REFILTER_SECTIONS.some((section) => Boolean(changes[section]));
}

/** D7 (08 Task 8): what this draft would do, from postings already read. It cannot know what future searches find. */
function DraftPreview({ counts, waiting }: { counts?: PreviewCounts | null; waiting: boolean }) {
  return (
    <section className="draft-preview" aria-labelledby="draft-preview-title" aria-live="polite">
      <h2 id="draft-preview-title">Preview <span className="quiet">from postings already read</span></h2>
      {waiting ? <p className="quiet">Working it out…</p> : !counts ? (
        <p className="quiet">Nothing has been read yet, so there is nothing to preview. The first run uses these settings.</p>
      ) : !counts.complete ? (
        <p className="quiet">Preview unavailable: there are too many saved postings to check quickly. Save to apply it.</p>
      ) : (
        <>
          <p className="draft-preview-counts">
            <span className="draft-preview-headline">{n(counts.before)} to {n(counts.after)} jobs to review</span>
            <span className="sr-only">. </span>
            To review: <strong className="num">{n(counts.before)}</strong> now, <strong className="num">{n(counts.after)}</strong> with these settings.
            {" "}<span className="draft-preview-delta"><span className="is-up">+{n(counts.appearing)} would appear</span> <span className="is-down">{n(counts.leaving)} would leave</span></span>
          </p>
          {counts.leaving > 0 && (
            <div>
              <h3>{n(counts.leaving)} would leave when you save</h3>
              <ul>{counts.leaving_sample.map((j) => <li key={j.key}><strong>{j.title}</strong>, {j.company}. <span className="quiet">{j.why}.</span></li>)}</ul>
            </div>
          )}
          {counts.appearing > 0 && (
            <div>
              <h3>{n(counts.appearing)} would appear on the next run</h3>
              <ul>{counts.appearing_sample.map((j) => <li key={j.key}><strong>{j.title}</strong>, {j.company}</li>)}</ul>
            </div>
          )}
          {!counts.leaving && !counts.appearing && <p className="quiet">No job you already have would change.</p>}
          <p className="hint">Checked against {n(counts.postings_read)} saved {counts.postings_read === 1 ? "posting" : "postings"}. Searches you add can find jobs this preview cannot know about. Jobs you marked Interested or applied to never leave.</p>
        </>
      )}
    </section>
  );
}
