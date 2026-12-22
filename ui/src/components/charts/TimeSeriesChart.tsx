import { useEffect, useId, useRef, useState, type ReactNode } from "react";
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

/** The plot is a visual equivalent of the adjacent native select and data table.
 * No hover, color perception or precise pointer movement is needed to read a value. */
export function TimeSeriesChart({ items, label, first, last, unit = "count", note, compact = false, daily = false }: Props) {
  const [numbers, setNumbers] = useState(false);
  const [weekly, setWeekly] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [width, setWidth] = useState(0);
  const plot = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    const el = plot.current;
    if (!el) return;
    const update = () => setWidth(el.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [items.length > 0]);
  if (!items.length) return <p className="hint">No observations yet.</p>;

  const subset = items.some(x => x.good !== undefined);
  const grouped = daily && items.length >= 60 ? weeklySums(items) : null;
  const weeklyMode = Boolean(weekly && grouped);
  const plotted: ChartObservation[] = weeklyMode && grouped ? grouped : items;
  const valid = (x: ChartObservation) => validObservation(x.value, x.good) && (!subset || validCount(x.good));
  const { ceiling, ticks } = chartScale(plotted.flatMap(x => valid(x) ? [x.value as number] : []));
  const indices = tickIndices(plotted.length, width);
  const chosen = plotted.find(x => x.key === selected) ?? plotted[plotted.length - 1];
  const active = plotted.find(x => x.key === hovered) ?? chosen;
  const name = (x: ChartObservation) => x.name ?? x.key;
  const exact = (value: number | null | undefined) => validCount(value) ? n(value) : "Unknown";
  const detail = (x: ChartObservation) => x.tip ?? <>{exact(x.value)} {unit === "count" ? "" : unit}{subset && <> · {exact(x.good)} Good or Strong</>}</>;
  const period = (x: ChartObservation) => x.current ? " (in progress)" : x.partial ? " (partial week)" : "";
  const height = (value: number) => `${value / ceiling * 100}%`;

  return (
    <figure className={`weeks an-columns chart-series ${compact ? "chart-compact" : ""}`} aria-labelledby={id + "-caption"}>
      <figcaption id={id + "-caption"} className={compact ? "eyebrow" : "sr-only"}>{label}</figcaption>
      {/* Compact (the strip above the Applications board) keeps the plot, its dates and the numbers table, so the board
          still starts near the top; the scope line, note and readout are for the full-size charts. */}
      {!compact && (first || last) && <p className="chart-scope">{[first, last].filter(Boolean).join(" – ")} · {unit === "count" ? "Count" : unit}</p>}
      {note && !compact && <p className="hint">{note}</p>}
      {daily && <p className="chart-scope">Today is in progress.</p>}
      {grouped && <div className="chart-period"><button type="button" className="text-button" aria-pressed={weeklyMode}
        onClick={() => { setWeekly(v => !v); setSelected(null); setHovered(null); }}>{weeklyMode ? "Show daily columns" : "Show weekly sums"}</button>
        {weeklyMode && <span>Monday–Sunday sums; partial weeks marked. The table keeps every daily value.</span>}</div>}
      {subset && <p className="chart-key"><span><i className="chart-swatch chart-good" />Good or Strong</span><span><i className="chart-swatch chart-other" />Remaining (combined height = total)</span></p>}
      <div className="chart-plot" aria-hidden="true">
        <div className="chart-yaxis">
          <span className="chart-axis-reserve">{n(ceiling)}</span>
          {ticks.map(t => <span key={t} style={{ bottom: height(t) }}>{n(t)}</span>)}
        </div>
        <div className="chart-area" ref={plot}>
          {ticks.map(t => <div key={t} className={t === 0 ? "chart-gridline chart-baseline" : "chart-gridline"} style={{ bottom: height(t) }} />)}
          <div className="chart-marks" style={{ gridTemplateColumns: `repeat(${plotted.length}, minmax(0, 1fr))` }}
            onPointerLeave={() => setHovered(null)}>
            {plotted.map(x => (
              <div key={x.key} className={`chart-mark ${x.key === active.key ? "chart-active" : ""} ${x.current || x.partial ? "is-current" : ""}`}
                title={compact ? `${name(x)}${period(x)}: ${exact(x.value)}` : undefined}
                onPointerEnter={() => setHovered(x.key)}>
                {valid(x) && (x.value as number) > 0 && <div className={`chart-bar ${subset ? "chart-other" : ""} ${x.current || x.partial ? "chart-current" : ""}`}
                  style={{ height: height(x.value as number) }}>
                  {subset && validCount(x.good) && x.good > 0 && <span className="chart-good" style={{ height: `${x.good / (x.value as number) * 100}%` }} />}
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
              style={{ gridColumn: index + 1 }}>{x.tick ?? chartDay(x.key)}</span>;
          })}
        </div>
      </div>
      {!compact && <div className="chart-readout">
        <label htmlFor={id + "-point"}>Inspect value</label>
        <select id={id + "-point"} value={chosen.key} onChange={e => { setSelected(e.target.value); setHovered(null); }}>
          {plotted.map(x => <option key={x.key} value={x.key}>{name(x)} · {exact(x.value)}{period(x)}</option>)}
        </select>
        <div className="chart-detail"><span>{name(active)}{period(active)}</span>
          <span>{valid(active) ? detail(active) : <>Not available for plotting. {detail(active)}</>}</span></div>
      </div>}
      <button type="button" className="text-button an-numbers-toggle" aria-expanded={numbers} aria-controls={id}
        onClick={() => setNumbers(v => !v)}>{numbers ? "Hide the numbers" : "Show the numbers"}</button>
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
