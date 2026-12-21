/** Convert resumes outside the Jobs screen so leaving Jobs does not drop progress.
 *  One convert runs at a time. Clicking Convert while one is running adds that job to the queue. */
import { useSyncExternalStore } from "react";
import { send, type Job, type Tailored } from "./api";
import { setWork, toast } from "./live";

export type ConvertBatch = { current: number; total: number };

export type ConvertState = {
  key: string | null;
  company: string | null;
  batch: ConvertBatch | null;
  queuedKeys: string[];
  waiting: number;
  soft: number;
  busy: boolean;
};

type OpenSaved = (saved: Pick<Tailored, "tex" | "pdf">, folder?: boolean) => void;

type QueueItem = {
  job: Job;
  openSaved: OpenSaved;
  after?: () => void | Promise<void>;
};

const idle: ConvertState = {
  key: null, company: null, batch: null, queuedKeys: [], waiting: 0, soft: 0, busy: false,
};

let state: ConvertState = { ...idle };
const listeners = new Set<() => void>();
let softTimer = 0;
let softStarted = 0;
let queue: QueueItem[] = [];
let pumping = false;
let done = 0;
let ok = 0;
let fail = 0;
let firstSaved: Pick<Tailored, "tex" | "pdf"> | null = null;
let lastError: string | null = null;
let lastOpen: OpenSaved | null = null;

function emit() {
  listeners.forEach((l) => l());
  publishWork();
}

function queuedKeys() {
  return queue.map((item) => item.job.key);
}

function batchNow(): ConvertBatch | null {
  const total = done + (state.key ? 1 : 0) + queue.length;
  if (total <= 1) return null;
  return { current: Math.min(total, done + 1), total };
}

function publishWork() {
  if (!state.key) {
    setWork(null);
    return;
  }
  const label = state.batch
    ? `Tailoring resume ${state.batch.current} of ${state.batch.total}`
    : state.company
      ? `Tailoring resume for ${state.company}`
      : "Tailoring resume";
  const share = state.batch
    ? Math.min(0.99, (state.batch.current - 1 + state.soft) / state.batch.total)
    : state.soft;
  setWork({ kind: "convert", label, share });
}

function startSoft() {
  stopSoft();
  softStarted = Date.now();
  state = { ...state, soft: 0 };
  softTimer = window.setInterval(() => {
    const t = (Date.now() - softStarted) / 55_000;
    state = { ...state, soft: Math.min(0.92, 1 - Math.exp(-2.4 * t)) };
    emit();
  }, 200);
}

function stopSoft() {
  if (softTimer) window.clearInterval(softTimer);
  softTimer = 0;
}

function show(job: Job) {
  const waiting = queue.length;
  const keys = queuedKeys();
  state = {
    key: job.key,
    company: job.company,
    batch: null,
    queuedKeys: keys,
    waiting,
    soft: 0,
    busy: true,
  };
  state = { ...state, batch: batchNow() };
  startSoft();
  emit();
}

function end() {
  stopSoft();
  state = { ...idle, queuedKeys: [] };
  emit();
}

function alreadyQueued(key: string) {
  return state.key === key || queue.some((item) => item.job.key === key);
}

export function useConvert(): ConvertState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

export function convertProgressLabel(c: ConvertState): string | null {
  if (!c.key) return null;
  if (c.batch) return `Tailoring resume ${c.batch.current} of ${c.batch.total}`;
  if (c.company) return `Tailoring resume for ${c.company}`;
  return "Tailoring resume";
}

function enqueue(jobs: Job[], opts: { openSaved: OpenSaved; after?: () => void | Promise<void> }) {
  let added = 0;
  for (const job of jobs) {
    if (alreadyQueued(job.key)) continue;
    queue.push({ job, openSaved: opts.openSaved, after: opts.after });
    added += 1;
    lastOpen = opts.openSaved;
  }
  if (state.key) {
    state = { ...state, queuedKeys: queuedKeys(), waiting: queue.length, batch: batchNow() };
    emit();
  }
  return added;
}

async function pump() {
  if (pumping) return;
  pumping = true;
  done = 0;
  ok = 0;
  fail = 0;
  firstSaved = null;
  lastError = null;
  try {
    while (queue.length) {
      const item = queue.shift()!;
      show(item.job);
      try {
        const saved = await send<Tailored>(`jobs/tailor?key=${encodeURIComponent(item.job.key)}`, "POST");
        ok += 1;
        firstSaved ??= { tex: saved.tex, pdf: saved.pdf };
        lastOpen = item.openSaved;
        await item.after?.();
        if (ok + fail === 1 && !queue.length) {
          const name = (saved.pdf || saved.tex).split("/").pop() || saved.tex;
          const tip = saved.overleaf || saved.problem;
          toast(
            tip
              ? `Tailored resume saved for ${item.job.company} as ${name}. ${tip}`
              : `Tailored resume saved for ${item.job.company} as ${name}.`,
            tip && !saved.pdf ? "bad" : "good",
            {
              label: saved.pdf ? "Open PDF" : "Open resume",
              run: () => item.openSaved(saved),
            },
          );
        }
      } catch (e) {
        fail += 1;
        lastError = e instanceof Error ? e.message : "That resume wasn't tailored. Try again in a minute.";
        if (ok + fail === 1 && !queue.length) toast(lastError, "bad");
      }
      done += 1;
    }
  } finally {
    pumping = false;
    end();
  }
  if (queue.length) {
    void pump();
    return;
  }
  if (ok + fail <= 1) return;
  const openAction = firstSaved && lastOpen
    ? {
        label: (ok === 1 && firstSaved.pdf ? "Open PDF" : ok === 1 ? "Open resume" : "Show in folder") as string,
        run: () => lastOpen!(firstSaved!, ok !== 1),
      }
    : undefined;
  if (ok && !fail) {
    toast(
      ok === 1
        ? "Tailored 1 resume into your Tailored resumes folder."
        : `Tailored ${ok} resumes into your Tailored resumes folder.`,
      "good",
      openAction,
    );
  } else if (ok) toast(`Tailored ${ok}, ${fail} failed.`, "bad", openAction);
  else toast(lastError || "None of those resumes were tailored. Try one at a time.", "bad");
}

export async function convertOne(
  job: Job,
  opts: { openSaved: OpenSaved; after?: () => void | Promise<void> },
): Promise<void> {
  if (alreadyQueued(job.key)) {
    toast(state.key === job.key ? "That resume is already being tailored." : "That resume is already waiting to be tailored.", "info");
    return;
  }
  const waiting = state.busy;
  enqueue([job], opts);
  if (waiting) {
    toast(`Queued: tailor resume for ${job.title}. ${queue.length} waiting.`, "info");
    return;
  }
  await pump();
}

export async function convertMany(
  jobs: Job[],
  opts: { openSaved: OpenSaved; after?: () => void | Promise<void> },
): Promise<void> {
  if (!jobs.length) return;
  const waiting = state.busy;
  const added = enqueue(jobs, opts);
  if (!added) {
    toast("Those resumes are already being tailored or waiting.", "info");
    return;
  }
  if (waiting) {
    toast(`Queued ${added} more ${added === 1 ? "resume" : "resumes"} to tailor. ${queue.length} waiting.`, "info");
    return;
  }
  await pump();
}
