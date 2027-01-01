import type { Job, FollowUp } from "../../api";

export function searchWords(text: string) {
  return text.toLowerCase().split(/\s+/).filter(Boolean);
}

/** The words a search looks in: the union of what the List and the Board searched before. Stage words only where
 *  the stage differs between rows (Applications), so "new" does not match every row on To review. */
export function searchText(j: Job, withStage: boolean) {
  return [j.title, j.company, ...(j.locations ?? []), j.region ?? "", j.level ?? "", ...(j.stack ?? []),
    withStage ? j.status || "New" : ""].join(" ").toLowerCase();
}

/** Build the row text once even when several words match, and skip it entirely for an empty query. */
export function matchesSearch(job: Job, withStage: boolean, words: string[]) {
  if (!words.length) return true;
  const hay = searchText(job, withStage);
  return words.every((word) => hay.includes(word));
}

/** Follow-ups have a smaller set of searchable fields and no implicit New status. */
export function matchingFollowUps(rows: (FollowUp & { region?: string; level?: string; status?: string })[], query: string) {
  const words = searchWords(query);
  if (!words.length) return rows;
  return rows.filter((job) => {
    const hay = `${job.title} ${job.company} ${job.region ?? ""} ${job.level ?? ""} ${job.status ?? ""}`.toLowerCase();
    return words.every((word) => hay.includes(word));
  });
}
