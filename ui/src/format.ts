const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });
const dayFmt = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const dayTimeFmt = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
const num = new Intl.NumberFormat();

export const n = (value: number | null | undefined) => num.format(value ?? 0);

export function when(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return `today ${timeFmt.format(d)}`;
  if (d.toDateString() === yesterday.toDateString()) return `yesterday ${timeFmt.format(d)}`;
  return dayTimeFmt.format(d);
}

export function day(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : dayFmt.format(d);
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "";
  const ms = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(ms)) return "";
  const min = Math.round(ms / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.round(min / 60);
  if (h < 24) return `${h} h ago`;
  const d = Math.round(h / 24);
  return d === 1 ? "1 day ago" : `${d} days ago`;
}

export function minutes(fromIso: string, toIso?: string | null): string {
  const ms = (toIso ? new Date(toIso).getTime() : Date.now()) - new Date(fromIso).getTime();
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s} s`;
  const m = Math.floor(s / 60);
  return m < 60 ? `${m} min ${String(s % 60).padStart(2, "0")} s` : `${Math.floor(m / 60)} h ${m % 60} min`;
}

export const hex = (c: string | null | undefined) => (c ? `#${c.replace(/^#/, "")}` : undefined);

export function plural(count: number, one: string, many = `${one}s`) {
  return `${n(count)} ${count === 1 ? one : many}`;
}

const ms = (iso: string | null | undefined) => (iso ? new Date(iso).getTime() : NaN);

/** Found by the latest run? Jobs a run finds carry that run's start time, which is the summary's last_run. */
export function fromRun(found: string | null | undefined, lastRun: string | null | undefined): boolean {
  const f = ms(found), r = ms(lastRun);
  return !Number.isNaN(f) && !Number.isNaN(r) && f >= r - 1000;
}

/** Within the last day. */
export const withinDay = (iso: string | null | undefined) => Date.now() - ms(iso) <= 24 * 3600 * 1000;

export const PAY_MISSING = "Not listed";

const payShort = (value: number) => (Math.abs(value) >= 1000 ? `${Math.round(value / 1000)}k` : String(Math.round(value)));

/** "$200k–$300k" plus "USD / yr". Missing pay is an em dash and no unit line. */
export function formatCompactPay(pay: { min: number; max: number; currency?: string; period?: string } | null | undefined): { range: string; unit: string } {
  if (!pay || pay.min == null || pay.max == null) return { range: PAY_MISSING, unit: "" };
  const range = pay.min === pay.max ? `$${payShort(pay.min)}` : `$${payShort(pay.min)}–$${payShort(pay.max)}`;
  const period = pay.period === "hour" ? "hr" : "yr";
  return { range, unit: `${pay.currency || "USD"} / ${period}` };
}

/** When a match was found, as short as a table cell allows: a time today, "Yesterday", or a date. */
export function foundAt(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return timeFmt.format(d);
  if (d.toDateString() === yesterday.toDateString()) return "Yesterday";
  return dayFmt.format(d);
}

/** Compact Found stamp for a narrow list: a time today or yesterday, otherwise a date. */
export function foundShort(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const today = new Date();
  const yesterday = new Date();
  yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString() || d.toDateString() === yesterday.toDateString()) {
    return timeFmt.format(d);
  }
  return dayFmt.format(d);
}

/** Posted age on a Your matches row. Missing dates stay named. */
export function postedAge(iso: string | null | undefined): string {
  if (!iso) return "No date on the posting";
  const text = ago(iso);
  return text ? `Posted ${text}` : "No date on the posting";
}

export type FoundGroupId = "run" | "today" | "yesterday" | "week" | "older";

export const FOUND_GROUPS: { id: FoundGroupId; label: string }[] = [
  { id: "run", label: "New this run" },
  { id: "today", label: "Earlier today" },
  { id: "yesterday", label: "Yesterday" },
  { id: "week", label: "This week" },
  { id: "older", label: "Older" },
];

/** Newest-sort buckets for Your matches. Last-run jobs stay in New this run. */
export function foundGroups(lastRun: string | null | undefined, now = Date.now()) {
  // One local calendar per table render. A page must use the same day as its group totals, even at midnight.
  const date = new Date(now);
  const today = date.toDateString();
  date.setDate(date.getDate() - 1);
  const yesterday = date.toDateString();
  return (found: string | null | undefined): FoundGroupId => {
    if (fromRun(found, lastRun)) return "run";
    if (!found) return "older";
    const d = new Date(found);
    if (Number.isNaN(d.getTime())) return "older";
    const day = d.toDateString();
    if (day === today) return "today";
    if (day === yesterday) return "yesterday";
    if (now - d.getTime() <= 7 * 86_400_000) return "week";
    return "older";
  };
}

export function foundGroup(found: string | null | undefined, lastRun: string | null | undefined): FoundGroupId {
  return foundGroups(lastRun)(found);
}
