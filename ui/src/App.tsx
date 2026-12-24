import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, TOKEN } from "./api";
import { External, Icon, Logo } from "./components/bits";
import { APP_NAME, AUTHOR, REPO_URL } from "./brand";
import { Welcome } from "./components/Welcome";
import { RunControls } from "./components/RunControls";
import { UpdateBeforeRun, UpdateNotice, WhatsNew } from "./components/Update";
import { HelpButton, SuggestButton, SupportLink } from "./components/Feedback";
import { applyPaint, applyTheme, currentPaint, onPaintChange, type PaintChoice, type ThemeChoice } from "./theme";
import { n } from "./format";
import { connect, dismissToast, holdToast, onLiveRefresh, releaseToast, setRun, useLive, type RefreshKind } from "./live";
import { crumbFor, jobsBadge, NAV, onRailChange, railIsChosen, railState, setRailChosen } from "./nav";
import { useMeta, useSummary } from "./queries";
import { go, useRoute, type Place } from "./router";
import { ApplicationsTabs, CompaniesHead, type CompaniesTab } from "./components/PlaceTabs";
import { FindingCompanies } from "./screens/FindingCompanies";
import { Companies } from "./screens/Companies";
import { HowPathfinderWorks } from "./screens/HowPathfinderWorks";
import { JobsScreen, PostingsScreen } from "./screens/Jobs";
import { FoundOnGoogle } from "./screens/FoundOnGoogle";
import { Settings } from "./screens/Settings";
import { AccountPanel, useAccount } from "./components/Account";
import { StatsScreen } from "./screens/Stats";
import { Outreach } from "./screens/Outreach";
import { Pipeline, usePipeline } from "./screens/Pipeline";

// One paint per screen. Structural is the default; the application journey wears Nori; Settings is ink.
// A paint chosen in Settings, Appearance replaces this and is worn on every screen.
const PAINT: Partial<Record<Place, string>> = { applications: "nori", analytics: "nori", settings: "sumi", account: "sumi", setup: "sumi" };

/** A place in the sidebar (08 §7 nav item): a number, a dot, or a warning count, each with an accessible name. */
type NavItem = { screen: Place; label: string; icon: string; count?: number; dot?: boolean; warn?: number; badgeLabel?: string };

function skipToContent(e: React.MouseEvent<HTMLAnchorElement>) {
  e.preventDefault(); // the address is the router's, so the link never changes it
  const page = document.querySelector<HTMLElement>("#main-content .page");
  const target = page?.querySelector<HTMLElement>("table.data tbody tr.is-selected, table.data tbody tr[tabindex]")
    ?? page?.querySelector<HTMLElement>("h1");
  if (!target) return;
  if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "nearest" });
}

export function App() {
  const route = useRoute();
  const paint = useSyncExternalStore(onPaintChange, currentPaint);
  const client = useQueryClient();
  const live = useLive();
  const summary = useSummary();
  const meta = useMeta();
  usePipeline(); // keeps follow-ups warm for Applications
  const rail = useSyncExternalStore(onRailChange, railState);
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api<{ needed: boolean; companies: number }>("setup") });
  const [welcomed, setWelcomed] = useState(false);
  const content = useRef<HTMLElement>(null);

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
      body: JSON.stringify({ screen: route.screen === "account" ? "settings" : route.screen }),
    }).catch(() => { /* best effort */ });
  }, [route.screen]);

  // Soft invite to review the local usage log (dismissible; after 5 opens or 3 active days).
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
      : kind === "account" ? [["account"]]
      : [["jobs"], ["summary"], ["pipeline"], ["outreach"], ["companies"], ["runs"], ["discovery"],
        ["analytics"], ["found-on-google"], ["google-checks"], ["postings"], ["companies-missing"], ["log"], ["schedule"]];
    if (kind !== "schedule" && kind !== "account") keys.push(["review-inventory"], ["scan-ledger"]);
    if (kind === "finished") keys.push(["site-candidates"]);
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

  const jobs = jobsBadge(summary.data);
  const needsYou = summary.data?.jobs.needs_you ?? 0;
  const issues = summary.data?.companies.issues ?? 0;
  const account = useAccount();
  const places: NavItem[] = [
    { screen: "jobs", label: NAV.jobs, icon: "jobs", count: jobs.count, dot: jobs.dot, badgeLabel: jobs.label },
    { screen: "applications", label: NAV.applications, icon: "applications", count: needsYou || undefined,
      badgeLabel: needsYou ? `${needsYou} need you` : undefined },
    { screen: "analytics", label: NAV.analytics, icon: "analytics" },
    { screen: "companies", label: NAV.companies, icon: "companies", warn: issues || undefined,
      badgeLabel: issues ? `${issues} could not be read` : undefined },
    { screen: "setup", label: NAV.setup, icon: "setup" },
  ];
  const footer: NavItem[] = [
    ...(account.data?.available ? [{ screen: "account", label: NAV.account, icon: "account", dot: account.data.profile?.plan_state === "payment_problem" || undefined,
      badgeLabel: account.data.profile?.plan_state === "payment_problem" ? "a payment needs your attention" : undefined } as NavItem] : []),
    { screen: "settings", label: NAV.settings, icon: "settings" },
  ];
  const view = route.params.get("view");
  const companiesTab = (["find", "searches", "activity"] as const).find((t) => t === route.params.get("tab")) ?? "watching";
  const running = live.run?.status === "running";
  const lastCheck = summary.data?.last_check ?? null;

  return (
    // R2-17: a paint picked in Appearance colours the whole shell. The per-screen paint (the "screen" choice) now tints
    // only the page body, so the sidebar, the top bar and every primary button keep one paint, as Figma draws them.
    <div className={rail ? "shell is-rail" : "shell"} data-paint={paint === "screen" ? undefined : paint}>
      {/* B3: the first Tab stop. It moves focus (not just the scroll) to the list on Jobs and Applications, or to the
          page heading elsewhere; hidden until focused, so it adds no everyday stop. */}
      <a className="skip-link" href="#main-content" onClick={skipToContent}>Skip to content</a>
      <aside className="sidenav" aria-label="Sidebar">
        <div className="brand">
          <Logo size={32} lit={running || busyElsewhere || converting} />
          <span className="brand-text">
            <span className="brand-name">{APP_NAME}</span>
            <External href={REPO_URL} className="brand-by">by {AUTHOR}</External>
          </span>
        </div>
        <SideNav places={places} footer={footer} screen={route.screen} rail={rail} />
        {!live.connected && <p className="offline-note"><Icon name="alert" /><span className="nav-text">Reconnecting to the app</span></p>}
        <p className="sidenav-foot nav-text">Runs on this computer only</p>
      </aside>

      <main className="content is-wide" ref={content} id="main-content">
        <header className="topbar">
          <span className="topbar-crumb">{crumbFor(route.screen, route.params)}</span>
          <div className="topbar-end">
            {!(running || busyElsewhere || converting) && lastCheck && (
              <span className="topbar-check">Last check {formatCheck(lastCheck)}</span>
            )}
            <RunControls lastRun={summary.data?.last_run ?? null} busyElsewhere={busyElsewhere} />
            <UpdateNotice />
          </div>
          <span className="topbar-sweep" aria-hidden="true" />
        </header>
        <div className="page" data-paint={paint === "screen" ? PAINT[route.screen] : undefined}>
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
                  Pathfinder keeps a private usage log on this computer. Nothing is uploaded. You can preview,
                  export or clear it in Settings.
                </span>
                <button className="text-button" onClick={() => go("settings", { tab: "privacy" })}>Review privacy settings</button>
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
          {route.screen === "jobs" && (view === "all" ? <PostingsScreen /> : <JobsScreen view={view === "close" ? "close" : view === "skipped" ? "skipped" : "jobs"} />)}
          {route.screen === "applications" && (view === "outreach" ? (
            <>
              <header className="page-head with-tabs">
                <h1>{NAV.applications}</h1>
                <ApplicationsTabs view={view} />
              </header>
              <hr className="character" style={{ marginBottom: 32 }} />
              <Outreach embedded />
            </>
          ) : <Pipeline />)}
          {route.screen === "analytics" && (
            <>
              <header className="page-head"><h1>{NAV.analytics}</h1></header>
              <hr className="character" style={{ marginBottom: 32 }} />
              <StatsScreen view="analytics" />
            </>
          )}
          {route.screen === "companies" && <CompaniesPlace tab={companiesTab} />}
          {(route.screen === "settings" || route.screen === "setup") && <Settings place={route.screen} />}
          {route.screen === "account" && (
            <>
              <header className="page-head"><h1>{NAV.account}</h1></header>
              <hr className="character" style={{ marginBottom: 32 }} />
              <AccountPanel />
            </>
          )}
          {route.screen === "how" && <HowPathfinderWorks />}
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

function formatCheck(iso: string) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(d);
}

/** Companies: one header with four tabs; Watching is health first (Phase 5). */
function CompaniesPlace({ tab }: { tab: CompaniesTab }) {
  return (
    <>
      <CompaniesHead tab={tab} />
      <hr className="character" style={{ marginBottom: 32 }} />
      {tab === "watching" && <Companies embedded />}
      {tab === "find" && <FindingCompanies />}
      {tab === "searches" && <FoundOnGoogle embedded />}
      {tab === "activity" && <StatsScreen view="activity" />}
    </>
  );
}

/** The places, then Settings, Help, Suggest a feature and Support Pathfinder at the foot. In the rail each item is an icon with a tooltip;
 *  its accessible name always carries the label and the badge. */
/** The sidebar scrolls, so its tip is fixed to the window and placed beside the item it explains. */
function placeTip(e: React.SyntheticEvent<HTMLElement>) {
  const r = e.currentTarget.getBoundingClientRect();
  e.currentTarget.style.setProperty("--tip-x", `${Math.round(r.right + 8)}px`);
  e.currentTarget.style.setProperty("--tip-y", `${Math.round(r.top + r.height / 2)}px`);
}

function SideNav({ places, footer, screen, rail }: { places: NavItem[]; footer: NavItem[]; screen: Place; rail: boolean }) {
  const item = (it: NavItem) => {
    const on = it.screen === screen;
    const name = it.badgeLabel ? `${it.label}, ${it.badgeLabel}` : it.label;
    return (
      <button key={it.screen} type="button" className={on ? "nav-item is-active" : "nav-item"}
        aria-current={on ? "page" : undefined} aria-label={name}
        onMouseEnter={placeTip} onFocus={placeTip}
        onClick={() => go(it.screen)}>
        <Icon name={it.icon} size={20} />
        <span className="nav-text">{it.label}</span>
        {it.count != null && <span className="num nav-badge" aria-hidden="true">{n(it.count)}</span>}
        {it.count == null && it.dot && <span className="nav-dot" aria-hidden="true" />}
        {it.warn != null && <span className="nav-warn" aria-hidden="true"><Icon name="alert" size={12} />{n(it.warn)}</span>}
        {/* B5: what the count means, shown on keyboard focus as well as hover (a title only shows to a mouse) */}
        {(rail || it.badgeLabel) && <span className="nav-tip" role="presentation" aria-hidden="true">{rail ? name : it.badgeLabel}</span>}
      </button>
    );
  };
  return (
    <>
      <nav className="nav" aria-label="Places">{places.map(item)}</nav>
      <nav className="nav nav-footer" aria-label="System">
        {footer.map(item)}
        <HelpButton inNav active={screen === "how"} rail={rail} />
        <SuggestButton rail={rail} />
        <SupportLink rail={rail} />
        <button type="button" className="nav-item nav-rail-toggle" aria-pressed={railIsChosen()}
          aria-label={railIsChosen() ? "Show labels" : "Icons only"} title={railIsChosen() ? "Show labels" : "Icons only"}
          onClick={() => setRailChosen(!railIsChosen())}>
          <Icon name="rail" size={20} />
          <span className="nav-text">{railIsChosen() ? "Show labels" : "Icons only"}</span>
        </button>
      </nav>
    </>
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
