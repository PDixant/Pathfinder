import { createContext, useContext, useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { n } from "../../format";
import { chartDay, chartScale, tickIndices, validObservation, validCount, weeklySums } from "./chart-data";
import "./charts.css";

export type ChartObservation = {
  key: string;
  value: number | null;
  good?: number;
  name?: string;
  tick?: string;
  tip?: ReactNode;
  /** Explicit zero-result search; absent observation is represented by null. */
  zeroMarker?: boolean;
  current?: boolean;
  partial?: boolean;
};

type Props = {
  items: ChartObservation[];
  label: string;
  first?: string;
  last?: string;
  unit?: string;
  note?: string;
  compact?: boolean;
  daily?: boolean;
};

function useInspection() {
  const [selection, setSelection] = useState<{ key: string | null; owner: string }>();
  const [hovered, preview] = useState<string | null>(null);
  function select(key: string | null, owner: string) {
    setSelection({ key, owner });
    preview(null);
  }
  return { selected: selection?.key, owner: selection?.owner, hovered, select, preview };
}

const Inspection = createContext<ReturnType<typeof useInspection> | null>(null);

export function SharedInspection({ children }: { children: ReactNode }) {
  return <Inspection.Provider value={useInspection()}>{children}</Inspection.Provider>;
}

export function TimeSeriesChart(props: Props) {
  const { items } = props;
  if (!items.length) return <p className="hint">No observations yet.</p>;
  return <Series key={JSON.stringify([items[0].key, items.at(-1)?.key, items.length])} {...props} />;
}

/** The plot is a visual equivalent of the adjacent native select and data table.
 * No hover, color perception or precise pointer movement is needed to read a value. */
function Series({ items, label, first, last, unit = "count", note, compact = false, daily = false }: Props) {
  const [numbers, setNumbers] = useState(false);
  const [weekly, setWeekly] = useState(false);
  const local = useInspection();
  const shared = useContext(Inspection);
  const { selected, owner, hovered, preview, select } = shared ?? local;
  const [focused, setFocused] = useState(false);
  const id = useId();
  const pin = (key: string | null) => select(key, id);
  const [tickWidth, setTickWidth] = useState(92);
  const [width, setWidth] = useState(0);
  const plot = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = plot.current;
    if (!el) return;
    const update = () => setWidth(el.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const subset = items.some(x => x.good !== undefined);
  const grouped = useMemo(() => daily && items.length >= 60 ? weeklySums(items) : null, [daily, items]);
  const weeklyMode = Boolean(weekly && grouped);
  const plotted: ChartObservation[] = weeklyMode && grouped ? grouped : items;
  const valid = (x: ChartObservation) => validObservation(x.value, x.good) && (!subset || validCount(x.good));
  const { ceiling, ticks: guides } = chartScale(plotted.flatMap(x => valid(x) ? [x.value as number] : []));
  const ticks = compact ? [0, ceiling] : guides;
  const labels = useMemo(() => plotted.map(x => x.tick ?? chartDay(x.key)), [plotted]);
  useEffect(() => {
    const axis = plot.current?.nextElementSibling;
    const ctx = document.createElement("canvas").getContext("2d");
    if (!axis || !ctx) return;
    const measure = () => {
      ctx.font = getComputedStyle(axis).font;
      setTickWidth(Math.max(72, Math.ceil(Math.max(...labels.map(t => ctx.measureText(t).width))) + 20));
    };
    measure();
    document.fonts.addEventListener("loadingdone", measure);
    return () => document.fonts.removeEventListener("loadingdone", measure);
  }, [labels]);
  const indices = tickIndices(plotted.length, width, tickWidth);
  const chosen = plotted.find(x => x.key === selected) ?? plotted[plotted.length - 1];
  const active = plotted.find(x => x.key === hovered) ?? chosen;
  const index = plotted.indexOf(chosen);
  const bucket = (el: HTMLElement, clientX: number) => {
    const rect = el.getBoundingClientRect();
    const i = Math.floor((clientX - rect.left) / rect.width * plotted.length);
    return plotted[Math.max(0, Math.min(i, plotted.length - 1))].key;
  };
  const name = (x: ChartObservation) => x.name ?? x.key;
  const exact = (value: number | null | undefined) => validCount(value) ? n(value) : "Unknown";
  const detail = (x: ChartObservation, weeklyTotal = false) => {
    if (!valid(x)) return x.value == null ? x.tip ?? "Unavailable" : "Invalid observation";
    return x.tip ?? <><strong>{exact(x.value)} {unit === "count" ? "total" : unit}{weeklyTotal && " for the week"}</strong>
      {subset && <> · {exact(x.good)} Good or Strong · {exact(x.value! - x.good!)} other</>}</>;
  };
  const period = (x: ChartObservation) => x.current ? (x.partial ? " (partial week in progress)" : " (in progress)") : x.partial ? " (partial week)" : "";
  const reading = (x: ChartObservation) => <>{name(x)}{period(x)} · {detail(x, weeklyMode)}</>;
  const height = (value: number) => `${value / ceiling * 100}%`;

  return (
    <figure className={`an-columns chart-series ${compact ? "weeks chart-compact" : ""}`} aria-labelledby={id + "-caption"}>
      <figcaption id={id + "-caption"} className={compact ? "eyebrow" : "sr-only"}>{label}{weeklyMode && " · Weekly sums"}</figcaption>
      {note && <p className="chart-scope">{note}</p>}
      <div className="chart-key">
        {(first || last) && <span>{[first, last].filter(Boolean).join(" – ")} · {weeklyMode ? "Weekly sums (Mon–Sun)" : daily ? "Daily" : ""} {unit}</span>}
        {subset && <><span><i className="chart-swatch chart-good" />Good or Strong</span><span><i className="chart-swatch chart-other" />Other matches</span></>}
        {daily && <span>● Incomplete</span>}
        {grouped && <button type="button" className="text-button" aria-pressed={weeklyMode}
          onClick={() => { setWeekly(v => !v); pin(null); }}>{weeklyMode ? "Show daily columns" : "Show weekly sums"}</button>}
      </div>
      <div className="chart-plot" aria-hidden="true">
        <div className="chart-yaxis">
          <span className="chart-axis-reserve">{n(ceiling)}</span>
          {ticks.map(t => <span key={t} style={{ bottom: height(t) }}>{n(t)}</span>)}
        </div>
        <div className="chart-area" ref={plot}>
          {ticks.map(t => <div key={t} className={t === 0 ? "chart-gridline chart-baseline" : "chart-gridline"} style={{ bottom: height(t) }} />)}
          <div className="chart-marks" style={{ gridTemplateColumns: `repeat(${plotted.length}, minmax(0, 1fr))` }}
            onPointerMove={e => { if (e.pointerType !== "touch") preview(bucket(e.currentTarget, e.clientX)); }}
            onPointerLeave={() => preview(null)} onPointerCancel={() => preview(null)}
            onClick={e => pin(bucket(e.currentTarget, e.clientX))}>
            {plotted.map(x => (
              <div key={x.key} className={`chart-mark ${x.key === active.key ? "chart-active" : ""} ${x.current || x.partial ? "is-current" : ""}`}>
                {valid(x) && (x.value as number) > 0 && <div className={`chart-bar ${subset ? "chart-other" : ""} ${x.current || x.partial ? "chart-current" : ""}`}
                  style={{ height: height(x.value as number) }}>
                  {subset && validCount(x.good) && x.good > 0 && <span className={x.good < x.value! ? "chart-good has-remainder" : "chart-good"} style={{ height: `${x.good / (x.value as number) * 100}%` }} />}
                </div>}
                {valid(x) && x.value === 0 && x.zeroMarker && <span className="chart-zero" />}
                {!valid(x) && <span className="chart-unknown" />}
              </div>
            ))}
          </div>
        </div>
        <div className="chart-xaxis" style={{ gridTemplateColumns: `repeat(${plotted.length}, minmax(0, 1fr))` }}>
          {indices.map((index, i) => {
            const x = plotted[index];
            return <span key={x.key} className={i === 0 ? "chart-first" : i === indices.length - 1 ? "chart-last" : ""}
              style={{ gridColumn: index + 1 }}>{labels[index]}</span>;
          })}
        </div>
      </div>
      <div className="chart-readout">
        {!compact && <div className="chart-detail">
          {/* Overlap readings to reserve the tallest wrapped value without measuring on hover. */}
          {plotted.map(x => <span key={x.key} style={{ visibility: x === active ? "visible" : "hidden" }}>{reading(x)}</span>)}
        </div>}
        <div className="chart-actions">
          {!compact && <button type="button" className="text-button" aria-label="Previous observation" disabled={!index}
            onClick={() => pin(plotted[index - 1].key)}>‹</button>}
          <select aria-label={weeklyMode ? "Inspect weekly sum" : "Inspect value"} value={focused ? chosen.key : active.key}
            onFocus={() => { setFocused(true); preview(null); }} onBlur={() => setFocused(false)}
            onKeyDown={() => preview(null)} onChange={e => pin(e.target.value)}>
            {plotted.map((x, i) => <option key={x.key} value={x.key}>{compact ? `${labels[i]} · ${exact(x.value)}${x.current ? " (partial)" : ""}` : name(x) + period(x)}</option>)}
          </select>
          {!compact && <button type="button" className="text-button" aria-label="Next observation" disabled={index === plotted.length - 1}
            onClick={() => pin(plotted[index + 1].key)}>›</button>}
        </div>
        <span className="sr-only" role="status">{owner === id && selected && reading(chosen)}</span>
      </div>
      <button type="button" className="text-button an-numbers-toggle" aria-label={compact ? (numbers ? "Hide table" : "Show table") : undefined} aria-expanded={numbers} aria-controls={id}
        onClick={() => setNumbers(v => !v)}>{compact ? (numbers ? "Hide" : "Table") : numbers ? "Hide the numbers" : "Show the numbers"}</button>
      {/* Hidden, the table sits in a 1 px clipped box: a table ignores width: 1px on itself, so on a phone its columns
          ran past the window edge. */}
      <div className={numbers ? "chart-table-wrap" : "sr-only"}>
        <table id={id} className={numbers ? "an-numbers chart-table" : undefined}>
          <caption className={numbers ? "sr-only" : undefined}>{label} — exact {daily ? "daily " : ""}values</caption>
          <thead><tr><th scope="col">Observation</th><th scope="col">{unit === "count" ? "Total" : unit}</th>{subset && <th scope="col">Good or Strong</th>}<th scope="col">Details</th></tr></thead>
          <tbody>{items.map(x => <tr key={x.key}><th scope="row">{name(x)}{period(x)}</th>
            <td className="num">{exact(x.value)}</td>{subset && <td className="num">{exact(x.good)}</td>}
            <td>{detail(x)}{!valid(x) && " — not plotted"}</td></tr>)}</tbody>
        </table>
      </div>
    </figure>
  );
}
