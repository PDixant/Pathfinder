import { logOpen } from "../api";
import { safeWebUrl } from "../weblinks";
import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type Ref, type RefObject } from "react";
import { scrollToElement } from "../motion";
import { inertOutside, keepFocusInside, trapTab } from "./focus";

// ------------------------------------------------------------------ icons
// Kanso icons: 24 px grid, 1.5 px stroke, butt caps, mitred joins. They support labels, never replace them
// (except close, search and the link arrow).
const PATHS: Record<string, ReactNode> = {
  copy: <><rect x="8.25" y="8.25" width="11.5" height="11.5" rx="2" /><path d="M15.75 8.25V4.25H4.25V15.75H8.25" /></>,
  mail: <><path d="M3.75 5.75H20.25V18.25H3.75Z" /><path d="M4 6l8 7 8-7" /></>,
  folder: <path d="M3.75 6.75V18.25H20.25V8.75H11.5L9.5 6.75Z" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  search: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="M15.5 15.5 20 20" /></>,
  down: <path d="M6 9l6 6 6-6" />,
  up: <path d="M6 15l6-6 6 6" />,
  right: <path d="M9 6l6 6-6 6" />,
  external: <path d="M7 17 17 7M9 7h8v8" />,
  check: <path d="M5 12.5 9.5 17 19 7.5" />,
  dash: <path d="M6 12h12" />,
  alert: <><path d="M12 4 21 19.5H3Z" /><path d="M12 10v4.5M12 16.5V18" /></>,
  info: <><circle cx="12" cy="12" r="8.5" /><path d="M12 11v5.5M12 7.5V9" /></>,
  people: <><circle cx="9" cy="8.5" r="3.5" /><path d="M3 19.5c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5" /><path d="M16 5.5a3 3 0 0 1 0 6M18 14.5c1.8.6 3 2.4 3 5" /></>,
  filter: <path d="M4 6h16M7 12h10M10 18h4" />,
  // Places (Dec 2026 redesign): shown alone only in the rail, where each has a tooltip and an accessible name.
  jobs: <><path d="M4.75 6.75H19.25M4.75 12H19.25M4.75 17.25H13.25" /></>,
  applications: <><path d="M6.75 3.75H17.25V20.25H6.75Z" /><path d="M9.5 12.25 11.25 14 14.75 10.5" /></>,
  analytics: <><path d="M3.75 20.25H20.25" /><path d="M6.75 17.25V12.25M12 17.25V4.75M17.25 17.25V8.75" /></>,
  suggest: <><path d="M9.25 16.25V14.6a5.75 5.75 0 1 1 5.5 0V16.25Z" /><path d="M9.75 19.25H14.25" /></>,
  support: <path d="M12 19.25 5.2 12.4a4.1 4.1 0 0 1 5.8-5.8L12 7.6 13 6.6a4.1 4.1 0 0 1 5.8 5.8Z" />,
  companies: <><path d="M4.75 20.25V7.75L11.25 4.75V20.25" /><path d="M11.25 9.75H19.25V20.25" /><path d="M3.75 20.25H20.25" /></>,
  setup: <><path d="M4.75 7.25H19.25M4.75 16.75H19.25" /><circle cx="9" cy="7.25" r="2" /><circle cx="15" cy="16.75" r="2" /></>,
  account: <><circle cx="12" cy="8.5" r="3.75" /><path d="M4.75 20c0-3.75 3.2-6 7.25-6s7.25 2.25 7.25 6" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M12 3.75V6.25M12 17.75V20.25M3.75 12H6.25M17.75 12H20.25M6.2 6.2 7.95 7.95M16.05 16.05 17.8 17.8M6.2 17.8 7.95 16.05M16.05 7.95 17.8 6.2" /></>,
  help: <><circle cx="12" cy="12" r="8.5" /><path d="M9.75 9.5a2.25 2.25 0 1 1 3.2 2.05c-.6.3-.95.8-.95 1.45v.5M12 16.25V17.5" /></>,
  rail: <><path d="M3.75 4.75H20.25V19.25H3.75Z" /><path d="M9.25 4.75V19.25" /></>,
};

export function Icon({ name, size = 16, label }: { name: keyof typeof PATHS | string; size?: number; label?: string }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={1.5} strokeLinecap="butt" strokeLinejoin="miter" role={label ? "img" : undefined}
      aria-label={label} aria-hidden={label ? undefined : true}>
      {PATHS[name]}
    </svg>
  );
}

// ------------------------------------------------------------------ light

/** Four jewel dots. Still, they are the brand mark; lit, they are the loading light. */
export function Jewels({ lit = false }: { lit?: boolean }) {
  return <span className={`jewels ${lit ? "is-lit" : ""}`} aria-hidden="true"><i /><i /><i /><i /></span>;
}

/** Pathfinder's mark: two ink L-brackets around one jewel of paint, the job you were looking for,
 *  found. The same drawing as jobwatcher/assets/logo.svg, drawn in the theme's own paper and ink so it
 *  sits quietly in dark mode too. Lit, the jewel glows while a run goes. */
export function Logo({ size = 28, lit = false }: { size?: number; lit?: boolean }) {
  return (
    <svg className={`logo ${lit ? "is-lit" : ""}`} width={size} height={size} viewBox="0 0 256 256" aria-hidden="true">
      <rect className="logo-tile" x="0.5" y="0.5" width="255" height="255" rx="56" fill="#FDFBF2" stroke="#E1DFD7" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      <path className="logo-ink" d="M65 134V65H134M122 191H191V122" fill="none" stroke="#111314" strokeWidth="18" strokeLinecap="butt" strokeLinejoin="miter" />
      <circle className="logo-jewel" cx="128" cy="128" r="24" fill="#1C4286" />
    </svg>
  );
}

/** A 2 px line of light: how far a piece of work has got, or a sweep when that isn't known. */
export function LineProgress({ share, label }: { share: number | null; label: string }) {
  const pct = share == null ? null : Math.max(0, Math.min(100, share * 100));
  return (
    <div className={`line-progress ${pct == null ? "is-sweep" : ""}`} role="progressbar" aria-label={label}
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct == null ? undefined : Math.round(pct)}>
      <span style={pct == null ? undefined : { width: `${Math.max(1, pct)}%` }} />
    </div>
  );
}

/** The Mesh: small L-shaped strokes that grow heavier and closer toward the right edge, after the
 *  LC 500 grille. Brand surfaces only (empty states, the welcome band), never behind reading text. */
export function Mesh() {
  const bands = useMemo(() => {
    const W = 480, H = 160, CELL = 8;
    const out = ["", "", ""];
    for (let x = 0; x < W; x += CELL) {
      const t = x / W;
      const band = t < 0.4 ? 0 : t < 0.72 ? 1 : 2;
      const arm = [3, 3.5, 4.5][band];
      for (let y = 0; y < H; y += CELL) {
        const hash = (((x * 73856093) ^ (y * 19349663)) >>> 0) % 1000 / 1000;
        if (hash < (1 + 2 * t * t) / 3) out[band] += `M${x + 2} ${y + 2}v${arm}h${arm}`;
      }
    }
    return out;
  }, []);
  return (
    <svg className="mesh" viewBox="0 0 480 160" preserveAspectRatio="xMaxYMid slice" aria-hidden="true">
      {bands.map((d, i) => <path key={i} d={d} fill="none" stroke="currentColor" strokeWidth={[0.75, 1, 1.5][i]} strokeLinecap="butt" strokeLinejoin="miter" />)}
    </svg>
  );
}

// ------------------------------------------------------------------ controls

/** Text tabs with the active line beneath, as wide as the chosen tab; it slides to the tab you pick. */
export function Tabs<T extends string>({ items, active, onPick, label }: {
  items: { id: T; label: string; short?: string; count?: number | string }[]; active: T; onPick: (id: T) => void; label: string;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [line, setLine] = useState<{ x: number; w: number } | null>(null);
  useLayoutEffect(() => {
    const el = refs.current[active];
    if (!el) return;
    const measure = () => setLine({ x: el.offsetLeft, w: el.offsetWidth });
    measure();
    // the width changes when the fonts arrive or a count updates
    const watch = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    // any tab: a count arriving on an earlier one moves this one along
    for (const tab of Object.values(refs.current)) if (tab) watch?.observe(tab);
    return () => watch?.disconnect();
  }, [active, items.length]);
  return (
    <nav className="tabs" aria-label={label}>
      {items.map((t) => (
        <button key={t.id} ref={(el) => { refs.current[t.id] = el; }} className={t.id === active ? "tab is-active" : "tab"}
          onFocus={({ currentTarget }) => {
            if (currentTarget.matches(":focus-visible")) {
              currentTarget.scrollIntoView({ block: "nearest", inline: "nearest" });
            }
          }}
          aria-current={t.id === active ? "page" : undefined} onClick={() => onPick(t.id)}>
          {t.short ? <><span className="tab-long">{t.label}</span><span className="tab-short">{t.short}</span></> : t.label}
          {t.count != null && t.count !== "" && <span className="num">{t.count}</span>}
        </button>
      ))}
      {line && <span className="tab-light" style={{ width: line.w, transform: `translateX(${line.x}px)` }} aria-hidden="true" />}
    </nav>
  );
}

/**
 * R2-14: one stat tile for the Applications board and Stats (R2 10 and R2 16 draw the same tile): label, a serif
 * number, an optional note. "stat" and "is-zero" are the board's tested class names.
 */
export function StatTile({ label, value, note, quiet }: { label: ReactNode; value: ReactNode; note?: ReactNode; quiet?: boolean }) {
  return (
    <div className={`stat stat-tile${quiet ? " is-zero" : ""}`}>
      <span className="stat-tile-label">{label}</span>
      <span className="stat-tile-value num">{value}</span>
      {note ? <span className="stat-tile-note">{note}</span> : null}
    </div>
  );
}

/** A filter shown as a pill ("Fit: Apply") that opens the normal menu. */
export function PillSelect({ label, value, options, onChange, labels, any = "Any" }: {
  label: string; value: string; options: string[]; onChange: (v: string) => void; labels?: Record<string, string>; any?: string;
}) {
  return (
    <span className={`pill-select ${value ? "is-set" : ""}`}>
      {label}: <b>{value ? labels?.[value] ?? value : any}</b>
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{any}</option>
        {options.map((o) => <option key={o} value={o}>{labels?.[o] ?? o}</option>)}
      </select>
    </span>
  );
}

/** Close a popover when you click elsewhere or press Escape. */
export function useDismiss(ref: RefObject<HTMLElement | null>, open: boolean, close: () => void) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    window.addEventListener("mousedown", onDown);
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("mousedown", onDown); window.removeEventListener("keydown", onKey); };
  }, [ref, open, close]);
}

/** Which side a popover should open from, so it stays inside the window. */
export function usePopSide(ref: RefObject<HTMLElement | null>, open: boolean, width = 300): "start" | "end" {
  const [side, setSide] = useState<"start" | "end">("start");
  useLayoutEffect(() => {
    if (!open || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    setSide(r.left + width > window.innerWidth - 16 ? "end" : "start");
  }, [open, ref, width]);
  return side;
}

/** Search box with its magnifier. */
export function SearchInput({ value, onChange, placeholder, label, inputRef, kbd }: {
  value: string; onChange: (v: string) => void; placeholder: string; label: string; inputRef?: Ref<HTMLInputElement>;
  /** A keyboard hint shown inside the field, on the right (R2 02: "/"). */
  kbd?: ReactNode;
}) {
  return (
    <span className={`search-input${kbd ? " has-kbd" : ""}`}>
      <Icon name="search" />
      <input ref={inputRef} type="search" value={value} placeholder={placeholder} aria-label={label} onChange={(e) => onChange(e.target.value)} />
      {kbd && <span className="search-kbd" aria-hidden="true">{kbd}</span>}
    </span>
  );
}

/** For things that can't be undone: the first click asks, in plain words, what will happen. */
export function Confirm({ label, question, yes, onYes, disabled, button = false }: {
  label: string; question: string; yes: string; onYes: () => void; disabled?: boolean;
  /** Use a normal button instead of a text-link style control. */
  button?: boolean;
}) {
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button
        type="button"
        className={button ? "button" : "text-button danger"}
        disabled={disabled}
        onClick={() => setAsking(true)}
      >
        {label}
      </button>
    );
  }
  return (
    <div className="confirm" role="group" aria-label={question}>
      <p>{question}</p>
      <button type="button" className="button danger small" onClick={() => { setAsking(false); onYes(); }}>{yes}</button>
      <button type="button" className="text-button" onClick={() => setAsking(false)}>Keep it</button>
    </div>
  );
}

// ------------------------------------------------------------------ surfaces

export function Meter({ used, limit, label, note }: { used: number; limit: number; label: string; note?: string }) {
  const share = limit > 0 ? Math.min(1, used / limit) : 0;
  const high = share >= 0.8;
  return (
    <div className="meter">
      <div className="meter-head">
        <span>{label}</span>
        <span className="num">{used.toLocaleString()} of {limit.toLocaleString()}</span>
      </div>
      <div className="meter-track" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used}>
        <div className={`meter-fill ${high ? "high" : ""}`} style={{ width: `${share * 100}%` }} />
      </div>
      {(note || high) && <p className="meter-note">{note ?? (used >= limit ? "This month's limit is used up. It resets on the 1st, or raise it in Settings."
        : `Close to this month's limit: ${(limit - used).toLocaleString()} left until the 1st.`)}</p>}
    </div>
  );
}

/**
 * Job details beside the table. Fixed width, not a covering sheet.
 * Does not take focus, so the list keeps its scroll position and a note keeps its caret.
 * Escape closes it unless a menu inside is open (that menu takes the first Escape).
 */
export function QuickView({ open, onClose, title, sub, foot, actions, size = "standard", sheet, takeFocus, id, children }: {
  /** A stable id, so the row that opens the panel can name it in aria-controls. */
  id?: string;
  open: boolean; onClose: () => void; title: ReactNode; sub?: ReactNode; foot?: ReactNode;
  /** Buttons in the header, before Close. */
  actions?: ReactNode;
  /**
   * standard: 360 px (All saved postings, Board, Close matches). drawer: 380 px (Companies, R2 14).
   * wide: the job inspector on Jobs (R2 04), grows up to 648 px and keeps the list at least 400 px wide.
   */
  size?: "standard" | "drawer" | "wide";
  /** Refit after the Jobs panel switches between fixed sheet and docked layout. */
  sheet?: boolean;
  /** Move focus into the panel when it opens and give it back when it closes (Companies). */
  takeFocus?: boolean;
  children: ReactNode;
}) {
  const close = useRef(onClose);
  const panel = useRef<HTMLElement>(null);
  useLayoutEffect(() => { close.current = onClose; }, [onClose]);
  useLayoutEffect(() => {
    if (!open || !takeFocus) return;
    const el = panel.current;
    const previous = document.activeElement;
    el?.focus({ preventScroll: true });
    // Stacked under the list (narrow windows), the panel can start below the fold: bring its top into view.
    if (el && el.getBoundingClientRect().top > window.innerHeight - 80) scrollToElement(el, { block: "start" });
    return () => {
      if (previous instanceof HTMLElement && previous.isConnected &&
          (document.activeElement === document.body || el?.contains(document.activeElement))) {
        previous.focus({ preventScroll: true });
      }
    };
  }, [open, takeFocus]);
  // B1: below the sheet breakpoint the Jobs panel covers the list, so it is a modal dialog: the page behind is inert,
  // Tab stays inside, Escape closes, and focus goes back to the row that opened it (or the list if that row left).
  // Docked, it stays a non-modal region and nothing here runs. Resizing across the breakpoint keeps focus where it is.
  const modal = Boolean(open && sheet);
  const titleId = useId();
  const openRef = useRef(open);
  openRef.current = open;
  useLayoutEffect(() => {
    if (!modal) return;
    const el = panel.current;
    if (!el) return;
    const active = document.activeElement;
    const opener = active instanceof HTMLElement && active !== document.body && !el.contains(active) ? active : null;
    const rowKey = document.querySelector<HTMLElement>(".jobs-workspace table.data tbody tr.is-selected")?.dataset.key ?? null;
    const restore = inertOutside(el);
    const onTab = trapTab(el);
    window.addEventListener("keydown", onTab, true);
    if (!el.contains(document.activeElement)) el.focus({ preventScroll: true });
    return () => {
      window.removeEventListener("keydown", onTab, true);
      restore();
      if (openRef.current) return; // still open, now docked: leave focus alone
      const row = rowKey ? document.querySelector<HTMLElement>(`.jobs-workspace table.data tbody tr[data-key="${CSS.escape(rowKey)}"]`) : null;
      const back = (opener?.isConnected ? opener : null) ?? row
        ?? document.querySelector<HTMLElement>(".jobs-workspace table.data tbody tr[tabindex], main");
      if (document.activeElement === document.body || !document.activeElement || el.contains(document.activeElement)) {
        back?.focus({ preventScroll: true });
      }
    };
  }, [modal]);
  // Sheet or docked: a redraw that replaces the focused control doesn't drop focus out of the panel.
  useLayoutEffect(() => (open && panel.current ? keepFocusInside(panel.current) : undefined), [open]);
  // Docked beside the list, the panel is part of the page and the effect above doesn't run. Closing it with focus inside
  // would leave focus nowhere, so it goes to the row whose details these were.
  function leave() {
    const row = !modal && !takeFocus && panel.current?.contains(document.activeElement)
      ? document.querySelector<HTMLElement>("table.data tbody tr.is-selected[tabindex]") : null;
    close.current();
    if (row) requestAnimationFrame(() => { if (row.isConnected && document.activeElement === document.body) row.focus({ preventScroll: true }); });
  }
  const leaving = useRef(leave);
  useLayoutEffect(() => { leaving.current = leave; });
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (document.querySelector(".application-status-popover, .popover")) return;
      leaving.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
  useLayoutEffect(() => {
    if (!open) return;
    const el = panel.current;
    if (!el) return;
    const fit = () => {
      const bar = Number.parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--bar")) || 64;
      const top = Math.max(el.getBoundingClientRect().top, bar);
      el.style.maxHeight = `${Math.max(240, window.innerHeight - top - 12)}px`;
    };
    fit();
    const scroller = document.querySelector(".content");
    window.addEventListener("resize", fit);
    scroller?.addEventListener("scroll", fit, { passive: true });
    const watch = typeof ResizeObserver !== "undefined" ? new ResizeObserver(fit) : null;
    watch?.observe(document.body);
    return () => {
      window.removeEventListener("resize", fit);
      scroller?.removeEventListener("scroll", fit);
      watch?.disconnect();
      el.style.maxHeight = "";
    };
  }, [open, title, sheet]);
  if (!open) return null;
  return (
    <aside id={id} className={`quick-view${size === "standard" ? "" : ` is-${size}`}${modal ? " is-modal-sheet" : ""}`} ref={panel}
      {...(modal ? { role: "dialog", "aria-modal": true, "aria-labelledby": titleId } : { "aria-label": "Details" })}
      tabIndex={takeFocus || modal ? -1 : undefined}>
      <header className="sheet-head">
        <div>
          <h2 id={titleId}>{title}</h2>
          {sub && <p className="sheet-sub">{sub}</p>}
        </div>
        <span className="quick-view-actions">
          {actions}
          <button type="button" className="button small quick-view-close" onClick={leave} aria-label="Close details">Close</button>
        </span>
      </header>
      <div className="sheet-body">{children}</div>
      {foot && <footer className="sheet-foot">{foot}</footer>}
    </aside>
  );
}

export function External({ href, children, className, log }: {
  href: string; children: ReactNode; className?: string; log?: { key: string; place: string };
}) {
  // pywebview opens target=_blank links in your normal browser. A posting's link also logs the open.
  const safe = safeWebUrl(href);
  if (!safe) return <span className={className}>{children}</span>;
  const opened = log ? () => logOpen(log.key, log.place) : undefined;
  return <a href={safe} target="_blank" rel="noopener noreferrer" className={className} onClick={opened} onAuxClick={opened}>{children}</a>;
}

/** An empty screen is an invitation: one serif line, one sentence, one button, on the Mesh. */
export function Empty({ title, children, action, small }: { title: string; children?: ReactNode; action?: ReactNode; small?: boolean }) {
  return (
    <div className={`empty ${small ? "small" : ""}`}>
      {!small && <Mesh />}
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

/** onRetry: a Try again that repeats the same local read; give it only where repeating is harmless. */
export function ErrorNote({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (!error) return null;
  return (
    <p className="error-note"><Icon name="alert" />{error instanceof Error ? error.message : String(error)}
      {onRetry && <> <button type="button" className="text-button error-retry" onClick={onRetry}>Try again</button></>}</p>
  );
}

export function Skeleton({ width = "100%", height = 20, style }: { width?: number | string; height?: number; style?: React.CSSProperties }) {
  return <span className="skeleton" style={{ display: "block", width, height, ...style }} aria-hidden="true" />;
}

export const Spinner = () => <span className="spinner" aria-hidden="true" />;

/** Something is on its way: what it is, in words, above its skeleton. slow: added after a few seconds. */
export function Loading({ label, slow, rows = 4, gap = 16 }: { label: string; slow?: string; rows?: number; gap?: number }) {
  const [waited, setWaited] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setWaited(true), 3000);
    return () => window.clearTimeout(t);
  }, []);
  return (
    <div className="loading">
      <p role="status"><Spinner /><span>{label}{waited && slow ? <>. <span className="quiet">{slow}</span></> : "…"}</span></p>
      <div style={{ display: "grid", gap }}>{Array.from({ length: rows }, (_, i) => <Skeleton key={i} height={40} />)}</div>
    </div>
  );
}

/** A small card that follows the pointer, for charts. */
export function useTip() {
  const [tip, setTip] = useState<{ x: number; y: number; body: ReactNode } | null>(null);
  const show = (e: { clientX: number; clientY: number }, body: ReactNode) => setTip({ x: e.clientX, y: e.clientY, body });
  const at = (el: HTMLElement, body: ReactNode) => {
    const r = el.getBoundingClientRect();
    setTip({ x: r.left + r.width / 2, y: r.top, body });
  };
  const node = tip ? (
    <div className="tooltip" role="tooltip"
      style={{ left: Math.min(tip.x + 12, window.innerWidth - 340), top: Math.max(8, tip.y - 12), transform: "translateY(-100%)" }}>
      {tip.body}
    </div>
  ) : null;
  return { show, at, hide: () => setTip(null), node };
}
