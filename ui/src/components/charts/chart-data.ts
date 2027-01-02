/** Presentation only: never coerce missing or invalid observations to zero. */
export const validCount = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

export function validObservation(value: unknown, good?: unknown): value is number {
  return validCount(value) && (good === undefined || (validCount(good) && good <= value));
}

export function chartScale(values: number[]) {
  const max = Math.max(0, ...values.filter(validCount));
  if (max <= 1) return { ceiling: 1, ticks: [0, 1] };
  const rough = max / 4;
  const magnitude = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, Math.ceil([1, 2, 5, 10].find(x => x * magnitude >= rough)! * magnitude));
  const count = Math.ceil(max / step);
  const ceiling = count * step;
  if (!Number.isFinite(ceiling)) return { ceiling: max, ticks: [0, max] };
  return { ceiling, ticks: Array.from({ length: count + 1 }, (_, i) => i * step) };
}

export function tickIndices(length: number, width: number, labelWidth = 92) {
  if (length <= 1) return length ? [0] : [];
  if (width > 0 && width < labelWidth * 2) return [0];
  const count = Math.min(length, Math.max(2, Math.floor(width / labelWidth)));
  return Array.from({ length: count }, (_, i) => Math.round(i * (length - 1) / (count - 1)));
}

export function chartShare(part: number, whole: number): string | null {
  if (!validCount(part) || !validCount(whole) || whole === 0 || part > whole) return null;
  const pct = Math.round(part / whole * 1000) / 10;
  return `${pct}%`;
}

/** Calendar dates are local dates, not UTC instants. Parse at local noon to avoid day drift. */
export function chartDay(iso: string | null | undefined): string {
  if (!iso) return "";
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + "T12:00:00" : iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

type DailyValue = { key: string; value: number | null; good?: number; current?: boolean };
export type WeeklyValue = DailyValue & { name: string; tick: string; partial: boolean };

/** Group consecutive local calendar dates into Monday–Sunday sums.
 * UTC is used only for calendar arithmetic on ISO dates, never for display.
 * A bucket with any unknown/invalid observation stays unknown rather than undercounting.
 */
export function weeklySums(items: DailyValue[]): WeeklyValue[] | null {
  const buckets = new Map<string, DailyValue[]>();
  let previous: number | undefined;
  const hasGood = items.some(x => x.good !== undefined);
  for (const item of items) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(item.key)) return null;
    const date = new Date(item.key + "T00:00:00Z");
    const time = date.getTime();
    if (!Number.isFinite(time) || date.toISOString().slice(0, 10) !== item.key ||
        (previous !== undefined && time - previous !== 86400000)) return null;
    previous = time;
    date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7);
    const monday = date.toISOString().slice(0, 10);
    const bucket = buckets.get(monday) ?? [];
    bucket.push(item);
    buckets.set(monday, bucket);
  }
  return [...buckets].map(([key, bucket]) => {
    const current = bucket.some(x => x.current);
    const partial = bucket.length < 7 || current;
    const valid = bucket.every(x => validObservation(x.value, x.good) && (!hasGood || validCount(x.good)));
    const total = valid ? bucket.reduce((sum, x) => sum + (x.value as number), 0) : null;
    const good = valid && hasGood ? bucket.reduce((sum, x) => sum + (x.good as number), 0) : undefined;
    const available = validCount(total) && (!hasGood || validObservation(total, good));
    const first = bucket[0].key, last = bucket[bucket.length - 1].key;
    return { key, name: first + " – " + last, tick: chartDay(first), value: available ? total : null,
      good: available ? good : undefined, current, partial };
  });
}
