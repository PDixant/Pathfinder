import { n } from "../../format";
import { chartShare as share, validCount, validObservation } from "./chart-data";
import "./charts.css";

type Bar = { label: string; value: number; good?: number };

/** Unlabelled is a leftover bucket, so it never sits between real levels. */
function unlabelledLast(items: Bar[]): Bar[] {
  const tail = items.filter((b) => b.label === "Unlabelled");
  return tail.length ? [...items.filter((b) => b.label !== "Unlabelled"), ...tail] : items;
}

function toneFor(label: string, tones: boolean): string {
  if (label === "Unlabelled") return "is-other";
  if (!tones) return "is-count";
  if (label === "Strong") return "is-strong";
  if (label === "Good") return "is-tier";
  if (label === "Fair") return "is-fair";
  if (label === "Weak") return "is-weak";
  return "is-count";
}

/**
 * Horizontal bars. Yield charts draw Good or Strong over the total.
 * A chart titled for Good or Strong scales to that count, so a large weak company stays short.
 * A bar opens Jobs or Companies filtered when onPick is set.
 */
export function RankedBarChart({ items, withGood = false, scale = "value", tones = false, unlabelledLast: pin = false, onPick, canPick }: {
  items: Bar[]; withGood?: boolean; scale?: "value" | "good"; tones?: boolean; unlabelledLast?: boolean;
  onPick?: (label: string) => void; canPick?: (label: string) => boolean;
}) {
  const rows = pin ? unlabelledLast(items) : items;
  const valid = (b: Bar) => validObservation(b.value, b.good) && (!withGood || validCount(b.good));
  const measure = (b: Bar) => (scale === "good" ? b.good ?? 0 : b.value);
  const max = Math.max(1, ...rows.filter(valid).map(measure));
  const total = rows.every(b => validCount(b.value)) ? rows.reduce((sum, b) => sum + b.value, 0) : NaN;
  if (!rows.length) return <p className="hint">Nothing yet.</p>;
  const widthOf = (amount: number) => validCount(amount) ? `${amount / max * 100}%` : "0%";
  return (
    <>
      {withGood && scale === "value" && (
        <p className="an-legend">
          <span><i className="an-swatch is-yield" aria-hidden="true" /> Good or Strong</span>
          <span><i className="an-swatch is-total" aria-hidden="true" /> Other open matches</span>
        </p>
      )}
      <ul className="hbars">
        {rows.map((b) => {
          const good = b.good ?? 0;
          const mixed = withGood && scale === "value" && good > 0 && good < b.value;
          const yieldPct = withGood ? share(good, b.value) : null;
          const part = tones ? share(b.value, total) : null;
          return (
            <li key={b.label}>
              {onPick && (!canPick || canPick(b.label)) ? (
                <button type="button" className="hbar-label text-button" aria-label={`Filter by ${b.label}`} title={b.label} onClick={() => onPick(b.label)}>{b.label}</button>
              ) : (
                <span className="hbar-label" title={b.label}>{b.label}</span>
              )}
              <span className="hbar-track" aria-hidden="true">
                {valid(b) && withGood && scale === "value" && <span className="hbar-fill is-total" style={{ width: widthOf(b.value) }} />}
                {valid(b) && <span className={`hbar-fill ${withGood ? "is-yield" : toneFor(b.label, tones)}${mixed ? " has-remainder" : ""}`}
                  style={{ width: widthOf(withGood ? good : b.value) }} />}
              </span>
              <span className="hbar-value num">{!valid(b) ? "Unavailable" : withGood
                ? <>{n(good)}<span className="quiet"> / {n(b.value)}{yieldPct ? ` (${yieldPct})` : ""}</span></>
                : <>{n(b.value)}{part && <span className="quiet"> ({part})</span>}</>}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

