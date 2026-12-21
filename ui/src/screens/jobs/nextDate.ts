import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Job, type Pipeline } from "../../api";

/** A3 (08 Task 6): "next date" for an application, from the follow-up lists /api/pipeline already returns.
 *  Due: the follow-up wait has passed (`days` waited minus the wait = days overdue).
 *  Coming up: still inside the wait (the wait minus `days` = days to go).
 *  No date: anything else (Interested, Interviewing, Offer, closed postings, missing or unreadable dates).
 *  Nothing new is fetched or stored; it is the same data Follow-ups uses. */
export type NextDate = { group: "due" | "soon" | "none"; days: number; kind?: "application" | "email" };

export function nextDates(data: Pipeline | undefined): Map<string, NextDate> {
  const out = new Map<string, NextDate>();
  if (!data) return out;
  const wait = Number.isFinite(data.follow_up_after_days) ? Math.max(0, Number(data.follow_up_after_days)) : 0;
  for (const d of data.follow_ups ?? []) {
    if (!d || typeof d.key !== "string" || !Number.isFinite(d.days)) continue;
    const overdue = Math.max(0, d.days - wait);
    const had = out.get(d.key);
    if (!had || had.group !== "due" || overdue > had.days) out.set(d.key, { group: "due", days: overdue, kind: d.kind });
  }
  for (const d of data.waiting ?? []) {
    if (!d || typeof d.key !== "string" || !Number.isFinite(d.days)) continue;
    const toGo = Math.max(0, wait - d.days);
    const had = out.get(d.key);
    if (had?.group === "due") continue;
    if (!had || toGo < had.days) out.set(d.key, { group: "soon", days: toGo, kind: d.kind });
  }
  return out;
}

const RANK = { due: 0, soon: 1, none: 2 } as const;

/** Due first (most overdue first), then coming up (soonest first), then no date; ties by company, title, key. */
export function byNextDate(jobs: Job[], next: Map<string, NextDate>): Job[] {
  const of = (j: Job) => next.get(j.key) ?? { group: "none" as const, days: 0 };
  return [...jobs].sort((a, b) => {
    const x = of(a), y = of(b);
    if (x.group !== y.group) return RANK[x.group] - RANK[y.group];
    if (x.group === "due" && x.days !== y.days) return y.days - x.days;
    if (x.group === "soon" && x.days !== y.days) return x.days - y.days;
    return (a.company || "").localeCompare(b.company || "") || (a.title || "").localeCompare(b.title || "") || a.key.localeCompare(b.key);
  });
}

export function nextLabel(d: NextDate | undefined): string {
  if (!d || d.group === "none") return "No date";
  const what = d.kind === "email" ? "Email follow-up" : "Follow-up";
  if (d.group === "due") return d.days === 0 ? `${what} due today` : `${what} due, ${d.days} ${d.days === 1 ? "day" : "days"} over`;
  return d.days === 0 ? `${what} due today` : `${what} in ${d.days} ${d.days === 1 ? "day" : "days"}`;
}

export function useNextDates(enabled: boolean) {
  const q = useQuery({ queryKey: ["pipeline"], queryFn: ({ signal }) => api<Pipeline>("pipeline", { signal }), enabled });
  return useMemo(() => nextDates(q.data), [q.data]); // one Map per answer, so tables do not rebuild every render
}
