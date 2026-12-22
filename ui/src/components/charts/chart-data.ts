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

export function tickIndices(length: number, width: number) {
  if (length <= 1) return length ? [0] : [];
  const count = Math.min(length, Math.max(2, Math.floor(width / 92)));
  return Array.from({ length: count }, (_, i) => Math.round(i * (length - 1) / (count - 1)));
}

export function chartShare(part: number, whole: number): string | null {
  if (!validCount(part) || !validCount(whole) || whole === 0 || part > whole) return null;
  const pct = Math.round(part / whole * 1000) / 10;
  return `${pct}%`;
}
