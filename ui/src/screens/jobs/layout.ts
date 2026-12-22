import { useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { onRailChange, railIsChosen, railState, setRailForced } from "../../nav";

/** Jobs geometry, 08 §5. All widths in CSS px.
 *  Panel P = clamp(440, round8(0.38 × M), 880), where M is the window less the sidebar.
 *  While the panel is open on a window under 1600 px the sidebar becomes the 56 px rail.
 *  Below 960 px the panel becomes a sheet over the list. */
export const NAV_FULL = 232;
export const NAV_RAIL = 56;
export const SHEET_BELOW = 960;
export const RAIL_BELOW = 1600;
export const TWO_COLUMN_PANEL = 760;

export type RowLayout = "compact" | "medium" | "wide" | "xwide";

export function panelWidth(windowWidth: number, navWidth: number): number {
  const main = windowWidth - navWidth;
  return Math.min(880, Math.max(440, Math.round((0.38 * main) / 8) * 8));
}

/** Row layout by list content width (the list less its 24 px padding each side). */
export function rowLayout(contentWidth: number): RowLayout {
  if (contentWidth < 520) return "compact";
  if (contentWidth < 760) return "medium";
  if (contentWidth < 1200) return "wide";
  return "xwide";
}

/** 08 §5.3. Compact and Medium put company, place and pay under the role. Wide adds Pay. Extra wide adds Company,
 *  and once Role and Company reach their caps, Board and Posted. Columns you added yourself (Fit, Decide, Do, Status,
 *  Outreach, the tick box) stay from Wide up; Place stays under the role, since there is no Place column. */
const REQUIRED: Record<RowLayout, string[]> = {
  compact: ["title", "match", "found"],
  medium: ["title", "match", "found"],
  wide: ["title", "match", "pay", "found"],
  xwide: ["title", "company", "match", "pay", "found"],
};
const OPTIONAL: Record<RowLayout, string[]> = {
  compact: [], medium: [],
  wide: ["pick", "fit", "decide"], // hover decisions (I, A, S) fit beside Role; Resume · Recruiter waits for Extra wide
  xwide: ["pick", "fit", "decide", "do", "status", "outreach"],
};

/** Board and Posted join once Role, Company and Place have reached their caps (08 §5.3). */
export const EXTRA_COLUMNS_FROM = 1800;

export function columnsFor(layout: RowLayout, chosen: string[], contentWidth: number): Set<string> {
  const ids = new Set(REQUIRED[layout]);
  for (const id of OPTIONAL[layout]) if (chosen.includes(id)) ids.add(id);
  if (layout === "xwide" && contentWidth >= EXTRA_COLUMNS_FROM) { ids.add("board"); ids.add("posted"); }
  return ids;
}

/** Role keeps at least this much width; the fixed columns give way first (UX: a title must never be cut mid-word). */
export const TITLE_MIN = 240;
/** Decide shown as its compact stage menu instead of the Interested, Applied, Skip buttons. */
export const DECIDE_COMPACT = 152;
const WIDTHS: Record<string, number> = {
  pick: 40, company: 160, match: 88, fit: 124, found: 120, pay: 148, decide: 320, do: 252, status: 188, outreach: 124,
  board: 110, posted: 96,
};

/** When the chosen columns would leave Role under TITLE_MIN, they give way in this order: Resume · Recruiter and
 *  Outreach leave (both are in the job panel), Decide becomes its compact menu (triage buttons stay longest), then
 *  Pay (which moves under the role), Fit, the tick box and Company leave. */
export function fitColumns(ids: Set<string>, contentWidth: number, widths: Record<string, number> = WIDTHS):
  { ids: Set<string>; compactDecide: boolean } {
  const kept = new Set(ids);
  let compactDecide = false;
  const used = () => [...kept].reduce((sum, id) => sum + (id === "title" ? 0
    : id === "decide" && compactDecide ? DECIDE_COMPACT : widths[id] ?? 0), 0);
  const steps: (() => void)[] = [
    () => kept.delete("do"), () => kept.delete("outreach"),
    () => { if (kept.has("decide")) compactDecide = true; },
    () => kept.delete("pay"), () => kept.delete("fit"), () => kept.delete("pick"), () => kept.delete("company"),
  ];
  for (const step of steps) {
    if (contentWidth - used() >= TITLE_MIN) break;
    step();
  }
  return { ids: kept, compactDecide };
}

function useWindowWidth() {
  const [width, setWidth] = useState(() => window.innerWidth);
  useEffect(() => {
    const on = () => setWidth(window.innerWidth);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return width;
}

export function useJobsGeometry(panelOpen: boolean) {
  const windowWidth = useWindowWidth();
  const rail = useSyncExternalStore(onRailChange, railState);
  const sheet = windowWidth < SHEET_BELOW;
  const forceRail = panelOpen && !sheet && windowWidth < RAIL_BELOW;
  useLayoutEffect(() => {
    setRailForced(forceRail);
  }, [forceRail]);
  useEffect(() => () => setRailForced(false), []);
  const navWidth = rail || railIsChosen() || forceRail ? NAV_RAIL : NAV_FULL;
  const panel = panelOpen && !sheet ? panelWidth(windowWidth, navWidth) : 0;

  const list = useRef<HTMLDivElement>(null);
  const [contentWidth, setContentWidth] = useState(1000);
  // Measure again when the shell commits the forced rail. navWidth already predicts
  // that width on the preceding render, before the list actually gains the space.
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    const measure = () => {
      const width = Math.round(el.getBoundingClientRect().width);
      setContentWidth((previous) => previous === width ? previous : width);
    };
    measure();
    const watch = typeof ResizeObserver !== "undefined" ? new ResizeObserver(measure) : null;
    watch?.observe(el);
    return () => watch?.disconnect();
  }, [panelOpen, panel, sheet, rail, windowWidth]);
  return { list, panel, sheet, layout: rowLayout(contentWidth), contentWidth, twoColumn: panel >= TWO_COLUMN_PANEL };
}
