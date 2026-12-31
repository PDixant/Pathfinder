import { useEffect, useId, useState } from "react";

/** The match range (#64): keep jobs whose score, as shown out of 100, is between two limits. Both ends count. */

type Limit = number | null;

const isLimit = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0 && v <= 100;

/** The saved limits, with anything that is not a usable range dropped (an edited or older saved entry). */
export function cleanRange(saved: { scoreMin?: unknown; scoreMax?: unknown }): { scoreMin: Limit; scoreMax: Limit } {
  const min = isLimit(saved.scoreMin) ? saved.scoreMin : null;
  const max = isLimit(saved.scoreMax) ? saved.scoreMax : null;
  return min != null && max != null && min > max ? { scoreMin: null, scoreMax: null } : { scoreMin: min, scoreMax: max };
}

/** With a limit set, a job with no score is left out: it can't be said to be inside the range. */
export function inRange(score: number | null, min: Limit, max: Limit): boolean {
  if (min == null && max == null) return true;
  return score != null && (min == null || score >= min) && (max == null || score <= max);
}

export function rangeLabel(min: Limit, max: Limit): string {
  if (min != null && max != null) return min === max ? `Match: ${min}` : `Match: ${min} to ${max}`;
  return min != null ? `Match: ${min} or more` : max != null ? `Match: ${max} or less` : "";
}

/** What was typed: a limit, nothing, or why it can't be used. */
function read(text: string): Limit | undefined {
  const t = text.trim();
  if (!t) return null;
  const v = /^\d{1,3}$/.test(t) ? Number(t) : NaN;
  return isLimit(v) ? v : undefined;
}

/** Two number boxes. A pair that can't work says so and changes nothing: the last range that worked stays on. */
export function ScoreRange({ min, max, onChange }: { min: Limit; max: Limit; onChange: (min: Limit, max: Limit) => void }) {
  const id = useId();
  const [text, setText] = useState({ min: min?.toString() ?? "", max: max?.toString() ?? "" });
  // Cleared from its chip, or by Clear filters, while this is open.
  useEffect(() => {
    setText((t) => (read(t.min) === min && read(t.max) === max ? t : { min: min?.toString() ?? "", max: max?.toString() ?? "" }));
  }, [min, max]);
  const low = read(text.min), high = read(text.max);
  const problem = low === undefined || high === undefined ? "Use whole numbers from 0 to 100."
    : low != null && high != null && low > high ? "Lowest is above highest, so this range isn't used yet." : "";
  function type(next: { min: string; max: string }) {
    setText(next);
    const a = read(next.min), b = read(next.max);
    if (a === undefined || b === undefined || (a != null && b != null && a > b)) return;
    if (a !== min || b !== max) onChange(a, b);
  }
  const box = (key: "min" | "max", label: string, bad: boolean) => (
    <label>{label}
      <input inputMode="numeric" autoComplete="off" maxLength={3} placeholder={key === "min" ? "0" : "100"} value={text[key]}
        aria-label={`${label} match score`} aria-invalid={bad || undefined} aria-describedby={`${id}-note`}
        onChange={(e) => type({ ...text, [key]: e.target.value })} />
    </label>
  );
  const crossed = Boolean(problem) && low !== undefined && high !== undefined;
  return (
    <fieldset className="field-stack score-range">
      <legend>Match score, out of 100</legend>
      <span className="score-range-boxes">
        {box("min", "Lowest", low === undefined || crossed)}
        {box("max", "Highest", high === undefined || crossed)}
      </span>
      <small id={`${id}-note`} role="status" className={problem ? "is-bad" : undefined}>
        {problem || "Both ends count. Jobs with no score are left out."}
      </small>
    </fieldset>
  );
}
