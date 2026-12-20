import { Fragment, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, TOKEN } from "./api";
import { External, Icon, Logo } from "./components/bits";
import { APP_NAME, AUTHOR, REPO_URL } from "./brand";
import { Welcome } from "./components/Welcome";
import { RunControls } from "./components/RunControls";
import { UpdateBeforeRun, UpdateNotice, WhatsNew } from "./components/Update";
import { FeedbackNav, HelpButton } from "./components/Feedback";
import { applyPaint, applyTheme, currentPaint, onPaintChange, type PaintChoice, type ThemeChoice } from "./theme";
import { n } from "./format";
import { connect, dismissToast, holdToast, onLiveRefresh, releaseToast, setRun, useLive, type RefreshKind } from "./live";
import { useCompanies, useMeta, useSummary } from "./queries";
import { go, useRoute, type Screen } from "./router";
import { Companies } from "./screens/Companies";
import { Dashboard } from "./screens/Dashboard";
import { JobsScreen, SourcesScreen } from "./screens/Jobs";
import { Settings } from "./screens/Settings";
import { Activity } from "./screens/Activity";
import { Outreach, useOutreach } from "./screens/Outreach";
import { Pipeline, usePipeline } from "./screens/Pipeline";
import { Analytics } from "./screens/Analytics";

// One paint per screen. Structural is the default; the application journey wears Nori; Settings is ink.
// A paint chosen in Settings, Appearance replaces this and is worn on every screen.
const PAINT: Partial<Record<Screen, string>> = { pipeline: "nori", applied: "nori", outreach: "nori", settings: "sumi" };
// Every working screen uses the window. Margins shrink with it; the grids stack when it gets narrow.
const WIDE = new Set<Screen>(["dashboard", "jobs", "applied", "postings", "google", "close", "pipeline", "companies", "analytics", "activity", "settings"]);
const TITLES: Record<Screen, string> = {
  dashboard: "Today", jobs: "Jobs", applied: "Applications", postings: "Sources", google: "Sources", close: "Jobs", pipeline: "Applications", outreach: "Outreach",
  companies: "Companies", analytics: "Analytics", activity: "Activity", settings: "Settings",
};

type NavItem = { screen: Screen; label: string; count?: number; also?: Screen[] };

export function App() {
  const route = useRoute();
  const paint = useSyncExternalStore(onPaintChange, currentPaint);
  const client = useQueryClient();
  const live = useLive();
  const summary = useSummary();
  const companies = useCompanies();
  const meta = useMeta();
  const outreach = useOutreach();
  const pipeline = usePipeline();
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api<{ needed: boolean; companies: number }>("setup") });
  const [welcomed, setWelcomed] = useState(false);
  const content = useRef<HTMLElement>(null);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    if (TOKEN) connect();
  }, []);

  // Local telemetry: screen views (allowlisted enums only). Never blocks navigation.
  useEffect(() => {
    if (!TOKEN) return;
    fetch("/api/telemetry/screen", {
      method: "POST",
      keepalive: true,
      headers: { "X-Token": TOKEN, "Content-Type": "application/json" },
      body: JSON.stringify({ screen: route.screen }),
    }).catch(() => { /* best effort */ });
  }, [route.screen]);

  // Soft invite to share weekly summary (dismissible; after 5 opens or 3 active days).
  const telemetry = useQuery({
    queryKey: ["telemetry"],
    queryFn: () => api<{ should_prompt?: boolean; share_weekly?: boolean }>("telemetry"),
    staleTime: 60_000,
  });
  const [inviteGone, setInviteGone] = useState(false);
  const showInvite = Boolean(telemetry.data?.should_prompt) && !telemetry.data?.share_weekly && !inviteGone;

  // Your light or dark choice (the page usually arrives with it already; this covers the dev server).
  const appearance = useQuery({ queryKey: ["appearance"], queryFn: () => api<{ theme: ThemeChoice; paint: PaintChoice }>("appearance") });
  useEffect(() => {
    if (appearance.data) { applyTheme(appearance.data.theme); applyPaint(appearance.data.paint ?? "screen"); }
  }, [appearance.data]);

  // Take the run state from the server on first load (a run may already be going).
  const seeded = useRef(false);
  useEffect(() => {
    if (!seeded.current && summary.data) {
      seeded.current = true;
      if (summary.data.run && !live.run) setRun(summary.data.run);
    }
  }, [summary.data, live.run]);

  // A run ended here, or one in a terminal finished: refresh the server-owned screens.
  const busyElsewhere = Boolean(summary.data?.busy_elsewhere);
  const converting = live.work?.kind === "convert";
  const wasBusy = useRef(busyElsewhere);
  const queued = useRef(new Map<string, readonly string[]>());
  const refreshTimer = useRef(0);
  const queueRefresh = (kind: RefreshKind) => {
    const keys = kind === "saved" ? [["jobs"], ["summary"], ["pipeline"]]
      : kind === "changed" ? [["jobs"], ["summary"], ["pipeline"], ["outreach"]]
      : kind === "schedule" ? [["schedule"], ["summary"]]
      : [["jobs"], ["summary"], ["pipeline"], ["outreach"], ["companies"], ["runs"], ["discovery"],
        ["analytics"], ["found-on-google"], ["postings"], ["companies-missing"], ["log"], ["schedule"]];
    for (const queryKey of keys) queued.current.set(queryKey.join("\0"), queryKey);
    window.clearTimeout(refreshTimer.current);
    // Events from one edit or one reconnect land together, and a short run of edits counts as one burst.
    refreshTimer.current = window.setTimeout(() => {
      for (const queryKey of queued.current.values()) client.invalidateQueries({ queryKey: [...queryKey] });
      queued.current.clear();
    }, 200);
  };
  useEffect(() => onLiveRefresh(queueRefresh), [client]);
  useEffect(() => {
    if (wasBusy.current && !busyElsewhere) queueRefresh("finished");
    wasBusy.current = busyElsewhere;
  }, [busyElsewhere, client]);

  // A new screen starts at its top.
  useEffect(() => {
    if (content.current) content.current.scrollTop = 0;
  }, [route.screen]);

  if (!TOKEN) {
    return (
      <div className="no-token">
        <h1>Open {APP_NAME} from its window</h1>
        <p>Open {APP_NAME} from the Desktop or Start menu shortcut, or run <code>pathfinder</code>. From a source checkout, <code>python app.py</code> opens the same window. This page only works inside that window.</p>
      </div>
    );
  }

  const groups: { label: string; items: NavItem[] }[] = [
    { label: "Find", items: [
      { screen: "dashboard", label: "Today" },
      { screen: "jobs", label: "Jobs", count: summary.data?.jobs.matches ?? summary.data?.jobs.open, also: ["close"] },
      { screen: "companies", label: "Companies", count: companies.data?.length },
    ] },
    { label: "Apply", items: [
      { screen: "pipeline", label: "Applications", count: pipeline.data?.follow_ups.length || undefined, also: ["applied"] },
      { screen: "outreach", label: "Outreach",
        count: outreach.data?.companies.filter((c) => ["to_write", "follow_up", "drafts"].includes(c.stage)).length || undefined },
    ] },
    { label: "Sources", items: [
      { screen: "postings", label: "All saved postings", count: summary.data?.postings.open },
      { screen: "google", label: "Found on Google" },
    ] },
    { label: "Manage", items: [
      { screen: "analytics", label: "Analytics" },
      { screen: "activity", label: "Activity" },
      { screen: "settings", label: "Settings" },
    ] },
  ];
  const running = live.run?.status === "running";

  return (
    <div className="shell" data-paint={paint === "screen" ? PAINT[route.screen] : paint}>
      <aside className="sidenav">
        <div className="brand">
          <Logo size={32} lit={running || busyElsewhere || converting} />
          <span className="brand-text">
            <span className="brand-name">{APP_NAME}</span>
            <External href={REPO_URL} className="brand-by">by {AUTHOR}</External>
          </span>
        </div>
        <SideNav groups={groups} screen={route.screen} followUps={pipeline.data?.follow_ups.length ?? 0} />
        {!live.connected && <p className="offline-note"><Icon name="alert" />Reconnecting to the app</p>}
      </aside>

      <main className={`content ${WIDE.has(route.screen) ? "is-wide" : ""}`} ref={content} onScroll={(e) => setScrolled(e.currentTarget.scrollTop > 48)}>
        <header className={`topbar ${scrolled ? "is-scrolled" : ""}`}>
          <span className="topbar-title" aria-hidden={!scrolled}>{TITLES[route.screen]}</span>
          <div className="topbar-end">
            <RunControls lastRun={summary.data?.last_run ?? null} busyElsewhere={busyElsewhere} />
            <HelpButton />
            <UpdateNotice />
          </div>
          <span className="topbar-sweep" aria-hidden="true" />
        </header>
        <div className="page">
          {meta.data?.settings_problem && (
            <div className="notice bad" role="alert">
              <Icon name="alert" size={20} />
              <div>
                <span>Your settings have a problem, so Pathfinder isn't using them yet. {meta.data.settings_problem}</span>
                {route.screen !== "settings" && <button className="text-button" onClick={() => go("settings")}>Open Settings</button>}
              </div>
            </div>
          )}
          {showInvite && (
            <div className="notice info" role="status">
              <Icon name="info" size={20} />
              <div>
                <span>
                  Pathfinder keeps a private usage log on this computer. Later you can opt in to share a weekly
                  summary of allowlisted counts — never résumé or job text. Review it in Settings.
                </span>
                <button className="text-button" onClick={() => go("settings", { tab: "privacy" })}>Review &amp; turn on</button>
                <button
                  className="text-button"
                  onClick={() => {
                    setInviteGone(true);
                    send("telemetry", "PUT", { dismiss_prompt: true }).then(() => client.invalidateQueries({ queryKey: ["telemetry"] })).catch(() => {});
                  }}
                >
                  No thanks
                </button>
              </div>
            </div>
          )}
          {meta.data?.code_changed && <RestartNotice canRestart={Boolean(meta.data.can_restart)} />}
          {route.screen === "dashboard" && <Dashboard />}
          {(route.screen === "jobs" || route.screen === "close") && <JobsScreen view={route.screen} />}
          {(route.screen === "postings" || route.screen === "google") && <SourcesScreen view={route.screen} />}
          {route.screen === "analytics" && <Analytics />}
          {route.screen === "companies" && <Companies />}
          {route.screen === "settings" && <Settings />}
          {route.screen === "outreach" && <Outreach />}
          {(route.screen === "pipeline" || route.screen === "applied") && <Pipeline />}
          {route.screen === "activity" && <Activity />}
        </div>
      </main>

      {setup.data?.needed && !welcomed && <Welcome companies={setup.data.companies} onDone={() => setWelcomed(true)} />}

      <UpdateBeforeRun />
      {setup.data && !setup.data.needed && <WhatsNew />}
      <div className="toasts" aria-live="polite">
        {live.toasts.map((t) => (
          <div key={t.id} className={`toast tone-${t.tone}`} role={t.tone === "bad" ? "alert" : "status"}
            onMouseEnter={() => holdToast(t.id)} onMouseLeave={() => releaseToast(t.id)}
            onFocus={() => holdToast(t.id)}
            onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) releaseToast(t.id); }}>
            {t.tone === "bad" && <span className="toast-mark"><Icon name="alert" /></span>}
            <span>{t.text}</span>
            {t.action && (
              <button className="toast-action" onClick={() => { t.action!.run(); dismissToast(t.id); }}>{t.action.label}</button>
            )}
            <button className="icon-button" onClick={() => dismissToast(t.id)} aria-label="Dismiss"><Icon name="close" /></button>
          </div>
        ))}
      </div>
    </div>
  );
}

/** The side nav. The active line slides to the screen you pick before the screen changes. */
function SideNav({ groups, screen, followUps }: { groups: { label: string; items: NavItem[] }[]; screen: Screen; followUps: number }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [y, setY] = useState<number | null>(null);
  const active = groups.flatMap((g) => g.items).find((i) => i.screen === screen || i.also?.includes(screen))?.screen;
  useLayoutEffect(() => {
    const el = active ? refs.current[active] : null;
    setY(el ? el.offsetTop + 10 : null);
  }, [active]);
  return (
    <nav className="nav" aria-label="Screens">
      {groups.map((g) => (
        <Fragment key={g.label}>
          <p className="nav-label eyebrow">{g.label}</p>
          {g.items.map((item) => {
            const on = item.screen === active;
            return (
              <button key={item.screen} ref={(el) => { refs.current[item.screen] = el; }}
                className={on ? "nav-item is-active" : "nav-item"} aria-current={on ? "page" : undefined}
                onClick={() => go(item.screen, item.screen === "pipeline" && followUps > 0 ? { view: "followups" } : {})}>
                <span>{item.label}</span>
                {item.count != null && <span className="num">{n(item.count)}</span>}
              </button>
            );
          })}
        </Fragment>
      ))}
      <FeedbackNav />
      {y != null && <span className="nav-light" style={{ transform: `translateY(${y}px)` }} aria-hidden="true" />}
    </nav>
  );
}


/** Pathfinder's files changed on disk since it opened (a git pull, a copied-in update): what's running
 *  is still the old version, which caused confusing half-updated behaviour before this. */
function RestartNotice({ canRestart }: { canRestart: boolean }) {
  const [busy, setBusy] = useState(false);
  async function restart() {
    setBusy(true);
    try {
      const r = await send<{ restart: boolean }>("restart", "POST");
      if (!r.restart) setBusy(false);
    } catch {
      setBusy(false);
    }
  }
  return (
    <div className="notice info" role="status">
      <Icon name="info" size={20} />
      <div>
        <span>Pathfinder's files were updated since it opened, so you're still on the old version.
          {canRestart ? " Restart to use the new one; nothing you've saved is lost." : " Close Pathfinder and open it again to use the new one."}</span>
        {canRestart && <button className="text-button" onClick={restart} disabled={busy}>{busy ? "Restarting" : "Restart now"}</button>}
      </div>
    </div>
  );
}
