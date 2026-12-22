import { useEffect, useState } from "react";
import { Button } from "../../components/ui/button";
import { send } from "../../api";
import { toast } from "../../live";
import { n } from "../../format";
import { useMeta } from "../../queries";
import { scrollToId } from "../../motion";
import { TABS, type TabId } from "./catalog";

export function railItems(tab: TabId, querying: boolean): { id: string; label: string }[] {
  if (querying) return [];
  // Phase 2 UX (Figma R7b): what you are looking for comes first; the resume and the finer matching rules follow.
  if (tab === "jobs") return [
    { id: "sec-jobs", label: "Job titles" },
    { id: "f-max_age_hours", label: "Posted within" },
    { id: "sec-places", label: "Places" },
    { id: "sec-resume", label: "Resume and skills" },
    { id: "order-extras", label: "More matching options" },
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
    { id: "sec-advanced", label: "Posting storage" },
  ];
  if (tab === "connections") return [
    { id: "sec-status", label: "Status" },
    { id: "sec-usage", label: "Usage this month" },
    { id: "sec-claude", label: "AI help" },
    { id: "sec-ai", label: "Models" },
    { id: "sec-outreach", label: "Recruiter emails" },
    { id: "sec-connections", label: "People you know" },
    { id: "sec-keys", label: "Keys and accounts" },
  ];
  if (tab === "appearance") return [{ id: "sec-appearance", label: "Appearance" }];
  if (tab === "privacy") return [{ id: "sec-privacy", label: "Privacy" }];
  if (tab === "updates") return [{ id: "sec-updates", label: "Updates" }];
  if (tab === "advanced") return [{ id: "sec-settings-file", label: "Settings file" }];
  return [];
}

/** Phase 2 UX, Option B (Figma E10): one grouped list for Settings instead of a tab row plus a per-tab rail.
 *  Categories are links to their `?tab=` address; the open category lists its sections, and the marker follows the
 *  scroll. Below 1180 px the list wraps into one row of categories above the form and the section list is left out. */
export function SettingsNav({ tabs, tab, querying, hitsByTab, changedIn, sections, current, onPick }: {
  tabs: typeof TABS; tab: TabId; querying: boolean; hitsByTab: Record<TabId, number>;
  changedIn: (t: (typeof TABS)[number]) => number;
  sections: { id: string; label: string }[]; current: string | undefined; onPick: (id: string) => void;
}) {
  return (
    <nav className="settings-rail settings-nav" aria-label="Settings">
      <ul className="settings-nav-list">
        {tabs.map((t) => {
          const count = querying
            ? (hitsByTab[t.id] ? `${n(hitsByTab[t.id])} matching` : "")
            : (changedIn(t) ? `${n(changedIn(t))} changed` : "");
          const open = t.id === tab;
          return (
            <li key={t.id} className={open ? "is-open" : undefined}>
              <a className="settings-nav-cat" href={`#/settings?tab=${t.id}`} aria-current={open ? "page" : undefined} title={t.hint}>
                <span>{t.label}</span>{count && <span className="num">{count}</span>}
              </a>
              {open && sections.length > 1 && (
                <ul className="settings-nav-sections" aria-label={`Sections in ${t.label}`}>
                  {sections.map((item) => (
                    <li key={item.id}>
                      <Button type="button" variant="ghost" size="sm" className="settings-rail-item"
                        aria-current={current === item.id ? "true" : undefined} onClick={() => onPick(item.id)}>
                        {item.label}
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** A2: where a Settings or Search setup address points. Precedence: a valid `tab` names the category; otherwise a
 *  `section` that is itself a category (the legacy alias) does; otherwise the category that owns the section; otherwise
 *  the first category. A section counts only if the chosen category lists it, given as its id ("sec-keys") or short
 *  name ("keys"). Anything unknown falls back to the category with no section, never to a blank page. */
export function settingsTarget(params: URLSearchParams, categories: TabId[]): { tab: TabId; section: string | null } {
  const tabParam = params.get("tab");
  const sectionParam = params.get("section");
  const owns = (t: TabId, sid: string | null) => {
    if (!sid) return null;
    const items = railItems(t, false).map((r) => r.id);
    const id = items.find((x) => x === sid || x === `sec-${sid}` || x === `f-${sid}`);
    return id ?? null;
  };
  let tab: TabId | undefined = categories.find((t) => t === tabParam);
  if (!tab && sectionParam && categories.includes(sectionParam as TabId)) return { tab: sectionParam as TabId, section: null };
  if (!tab && sectionParam) tab = categories.find((t) => owns(t, sectionParam));
  tab = tab ?? categories[0];
  return { tab, section: owns(tab, sectionParam) };
}

/** Jump to a section and put keyboard focus on its heading, so Tab continues from there (also below 1180 px, where the
 *  section list scrolls out of view). Motion follows the reduced-motion helper. */
export function jumpToSection(id: string) {
  const target = document.getElementById(id);
  if (!target) return;
  if (target instanceof HTMLDetailsElement) target.open = true; // a deep link to a closed group opens it
  scrollToId(id);
  const focusable = target.matches("details") ? target.querySelector<HTMLElement>("summary") : target;
  if (!focusable) return;
  if (!focusable.matches("summary, a[href], button, input, select, textarea") && !focusable.hasAttribute("tabindex")) {
    focusable.setAttribute("tabindex", "-1");
  }
  focusable.focus({ preventScroll: true });
}

/** Phase 2 UX (P1-2): the section marker follows the scroll, not only clicks, checked at most once per frame. The
 *  current section is the last one whose top has passed the band under the top bar. At the very end of the page the
 *  last section counts, so a short final section can still be marked. */
export function useScrollSpy(ids: string[], enabled: boolean) {
  const [current, setCurrent] = useState<string | undefined>(ids[0]);
  const key = ids.join(" ");
  useEffect(() => {
    setCurrent(ids[0]);
    if (!enabled || !ids.length) return;
    const root = document.querySelector<HTMLElement>(".content");
    if (!root) return;
    const pick = () => {
      const band = root.getBoundingClientRect().top + 96;
      const atEnd = root.scrollTop + root.clientHeight >= root.scrollHeight - 2;
      let found = ids[0];
      for (const id of ids) {
        const el = document.getElementById(id);
        if (el && el.getBoundingClientRect().top <= band) found = id;
      }
      if (atEnd && root.scrollTop > 0) found = ids[ids.length - 1];
      setCurrent(found);
    };
    let frame = 0;
    const onScroll = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(pick); }; // at most once a frame
    root.addEventListener("scroll", onScroll, { passive: true });
    const settle = window.setTimeout(pick, 300); // sections render after the settings arrive
    pick();
    return () => { root.removeEventListener("scroll", onScroll); cancelAnimationFrame(frame); window.clearTimeout(settle); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled]);
  return [current, setCurrent] as const;
}

/** The settings file, by name. The folder path stays on the tooltip of Open folder. */
export function SettingsTools({ onCopy, copying }: { onCopy: () => void; copying: boolean }) {
  const meta = useMeta();
  // R2-24: the tooltip shows the home folder as ~, so a screenshot does not carry the account name
  const folder = meta.data?.folder?.replace(/^(\/Users\/[^/]+|\/home\/[^/]+|[A-Za-z]:\\Users\\[^\\]+)/, "~");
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

