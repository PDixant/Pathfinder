import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, send, type Company, type Job, type TodayJob, type JobEdit, type JobUndo, type Meta, type Summary } from "./api";
import { toast } from "./live";

// checked every 15 s, so a fixed settings file or new files on disk show without a reload
export const useMeta = () =>
  useQuery({ queryKey: ["meta"], queryFn: () => api<Meta>("meta"), staleTime: 10_000, refetchInterval: 15_000 });

export const useSummary = () =>
  useQuery({
    queryKey: ["summary"],
    queryFn: ({ signal }) => api<Summary>("summary", { signal }),
    // Poll faster while a terminal or the scheduled task is running, to see when it ends.
    refetchInterval: (q) => (q.state.data?.busy_elsewhere ? 10_000 : 60_000),
  });

export const useJobs = () => useQuery({
  queryKey: ["jobs"], queryFn: ({ signal }) => api<Job[]>("jobs", { signal }), refetchInterval: 60_000,
});

// Today's list doesn't wait for every description to be read. Its key sits under "jobs", so whatever refreshes one refreshes both.
export const useTodayJobs = () =>
  useQuery({ queryKey: ["jobs", "today"], queryFn: ({ signal }) => api<TodayJob[]>("jobs/today", { signal }), refetchInterval: 60_000 });

export const useCompanies = () =>
  useQuery({ queryKey: ["companies"], queryFn: () => api<Company[]>("companies"), refetchInterval: 120_000 });

// When you last looked at the app, so the Dashboard can show what is new since then.
const VISIT_KEY = "jw.lastVisit";
function readVisit(): string | null {
  try {
    const previous = localStorage.getItem(VISIT_KEY);
    localStorage.setItem(VISIT_KEY, new Date().toISOString());
    return previous;
  } catch {
    return null;
  }
}
export const PREVIOUS_VISIT = readVisit();

// Filters the window remembers between visits.
export function loadPrefs<T extends object>(key: string, initial: T): T {
  try {
    const saved = localStorage.getItem(`jw.${key}`);
    return saved ? { ...initial, ...JSON.parse(saved) } : initial;
  } catch {
    return initial;
  }
}

export function savePrefs(key: string, value: object) {
  try {
    localStorage.setItem(`jw.${key}`, JSON.stringify(value));
  } catch {
    /* storage unavailable */
  }
}

// ------------------------------------------------------------------ edits

type JobWrite = JobEdit & { applied?: string | null; application_recorded?: boolean | null; undo?: JobUndo | null };
type EditRequest = { key: string; changes?: JobEdit; undo?: JobUndo; quiet?: boolean };

function withServerWrite(job: Job, data: JobWrite, request: EditRequest): Job | null {
  const group = request.undo?.group ?? (request.changes && "status" in request.changes ? "status"
    : request.changes && "outreach" in request.changes ? "outreach" : "notes");
  const next = { ...job };
  if (!request.undo && request.changes && "applied" in request.changes && !("status" in request.changes)) {
    next.applied = data.applied ?? job.applied;
    return next;
  }
  if (group === "status") {
    const expected = request.undo ? request.undo.after.status : request.changes?.status;
    if (job.status !== expected) return null;
    next.status = data.status ?? job.status;
    next.applied = data.applied ?? null;
    if (data.application_recorded) next.application_recorded = true;
    else delete next.application_recorded;
  } else if (group === "notes") {
    if (job.notes !== request.changes?.notes) return null;
    next.notes = data.notes ?? job.notes;
  } else if ((job.outreach || "") !== (request.undo ? request.undo.after.outreach || "" : request.changes?.outreach || "")) {
    return null;
  } else {
    next.outreach = data.outreach ?? "";
  }
  return next;
}

/** The job just marked Interested, for P (Prepare now) while its message is showing. */
let interested: { key: string; until: number } | null = null;
function markInterested(key: string) { interested = { key, until: Date.now() + 10_000 }; }
export function justInterested(): string | null {
  return interested && interested.until > Date.now() ? interested.key : null;
}

/** Save a job's Status, Notes or Outreach. The screen updates at once; a refusal puts back only that field. */
export function useEditJob() {
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: ({ key, changes, undo }: EditRequest) =>
      send<JobWrite>(`jobs?key=${encodeURIComponent(key)}`, "PATCH", undo ? { undo } : changes),
    onMutate: async ({ key, changes, undo }) => {
      await client.cancelQueries({ queryKey: ["jobs"] });
      if (undo || !changes) return {};
      const before = client.getQueryData<Job[]>(["jobs"])?.find((job) => job.key === key);
      client.setQueryData<Job[]>(["jobs"], (jobs) => jobs?.map((j) => (j.key === key ? { ...j, ...changes } : j)));
      return { before };
    },
    onError: (e, { key, changes }, ctx) => {
      const before = ctx?.before;
      if (before && changes) client.setQueryData<Job[]>(["jobs"], (jobs) => jobs?.map((job) => {
        if (job.key !== key) return job;
        const restored = { ...job };
        for (const k of ["status", "notes", "outreach"] as const) {
          if (k in changes && job[k] === changes[k]) restored[k] = before[k];
        }
        if ("applied" in changes && job.applied === changes.applied) restored.applied = before.applied;
        return restored;
      }));
      toast(e instanceof Error ? e.message : "The change was not saved.", "bad");
    },
    onSuccess: (data, request) => {
      let title = "";
      client.setQueryData<Job[]>(["jobs"], (jobs) => jobs?.map((job) => {
        if (job.key !== request.key) return job;
        const next = withServerWrite(job, data, request);
        if (!next) return job;
        title = job.title;
        return next;
      }));
      // Status and Outreach save on one click. Undo restores the exact previous timestamp too.
      if (request.quiet || !data.undo || !title) return;
      const undo = data.undo;
      const undoAction = { label: "Undo", run: () => revert({ key: request.key, undo, quiet: true }) };
      if (request.changes && "applied" in request.changes && !("status" in request.changes)) {
        toast(`Applied date set to ${String(data.applied ?? "").slice(0, 10)} for ${title}. Follow-ups count from it.`, "info", undoAction);
        return;
      }
      if (data.status === "Interested") {
        // 08 §6: the hand-off. P prepares it now while this message is up; nothing nags later (proposed default 2).
        markInterested(request.key);
        toast(`Interested: ${title}. It waits in Applications until you prepare it. Press P to prepare it now.`, "info", undoAction);
        return;
      }
      const what = data.undo.group === "status" ? `Status set to ${data.status}` : `Outreach set to ${data.outreach || "none"}`;
      toast(`${what} for ${title}.`, "info", undoAction);
    },
    onSettled: (_data, _error, { changes, undo }) => {
      if (undo || !changes || "status" in changes || "outreach" in changes) {
        client.invalidateQueries({ queryKey: ["pipeline"] });
      }
      client.invalidateQueries({ queryKey: ["jobs", "today"] });
      client.invalidateQueries({ queryKey: ["summary"] });
    },
  });
  const revert = mutation.mutate;
  return mutation;
}
