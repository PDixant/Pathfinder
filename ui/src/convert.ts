/** Convert resumes outside the Jobs screen so leaving Jobs does not drop progress. */
import { useSyncExternalStore } from "react";
import { send, type Job, type Tailored } from "./api";
import { setWork, toast } from "./live";

export type ConvertBatch = { current: number; total: number };

export type ConvertState = {
  key: string | null;
  company: string | null;
  batch: ConvertBatch | null;
  soft: number;
  busy: boolean;
};

type OpenSaved = (saved: Pick<Tailored, "tex" | "pdf">, folder?: boolean) => void;

let state: ConvertState = { key: null, company: null, batch: null, soft: 0, busy: false };
const listeners = new Set<() => void>();
let softTimer = 0;
let softStarted = 0;

function emit() {
  listeners.forEach((l) => l());
  publishWork();
}

function publishWork() {
  if (!state.key) {
    setWork(null);
    return;
  }
  const label = state.batch
    ? `Converting ${state.batch.current} of ${state.batch.total}`
    : state.company
      ? `Converting ${state.company}`
      : "Converting resume";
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

function begin(job: Job, batch: ConvertBatch | null) {
  state = { key: job.key, company: job.company, batch, soft: 0, busy: true };
  startSoft();
  emit();
}

function advanceBatch(job: Job, batch: ConvertBatch) {
  state = { key: job.key, company: job.company, batch, soft: 0, busy: true };
  startSoft();
  emit();
}

function end() {
  stopSoft();
  state = { key: null, company: null, batch: null, soft: 0, busy: false };
  emit();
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
  if (c.batch) return `Converting ${c.batch.current} of ${c.batch.total}`;
  if (c.company) return `Converting ${c.company}`;
  return "Converting resume";
}

export async function convertOne(
  job: Job,
  opts: { openSaved: OpenSaved; after?: () => void | Promise<void> },
): Promise<void> {
  if (state.busy) {
    toast("A convert is already running — wait for it to finish.", "info");
    return;
  }
  begin(job, null);
  try {
    const saved = await send<Tailored>(`jobs/tailor?key=${encodeURIComponent(job.key)}`, "POST");
    await opts.after?.();
    const name = (saved.pdf || saved.tex).split("/").pop() || saved.tex;
    const tip = saved.overleaf || saved.problem;
    toast(
      tip
        ? `Converted resume saved for ${job.company} as ${name}. ${tip}`
        : `Converted resume saved for ${job.company} as ${name}.`,
      tip && !saved.pdf ? "bad" : "good",
      {
        label: saved.pdf ? "Open PDF" : "Open resume",
        run: () => opts.openSaved(saved),
      },
    );
  } catch (e) {
    toast(e instanceof Error ? e.message : "That resume didn't convert. Try again in a minute.", "bad");
  } finally {
    end();
  }
}

export async function convertMany(
  jobs: Job[],
  opts: { openSaved: OpenSaved; after?: () => void | Promise<void> },
): Promise<void> {
  if (!jobs.length) return;
  if (state.busy) {
    toast("A convert is already running — wait for it to finish.", "info");
    return;
  }
  let ok = 0;
  let fail = 0;
  let firstSaved: Pick<Tailored, "tex" | "pdf"> | null = null;
  try {
    for (let i = 0; i < jobs.length; i++) {
      const job = jobs[i];
      advanceBatch(job, { current: i + 1, total: jobs.length });
      try {
        const saved = await send<Tailored>(`jobs/tailor?key=${encodeURIComponent(job.key)}`, "POST");
        ok += 1;
        firstSaved ??= { tex: saved.tex, pdf: saved.pdf };
      } catch {
        fail += 1;
      }
    }
  } finally {
    end();
  }
  await opts.after?.();
  const openAction = firstSaved
    ? {
        label: (ok === 1 && firstSaved.pdf ? "Open PDF" : ok === 1 ? "Open resume" : "Show in folder") as string,
        run: () => opts.openSaved(firstSaved!, ok !== 1),
      }
    : undefined;
  if (ok && !fail) {
    toast(
      ok === 1
        ? "Converted 1 resume into your Tailored resumes folder."
        : `Converted ${ok} resumes into your Tailored resumes folder.`,
      "good",
      openAction,
    );
  } else if (ok) toast(`Converted ${ok}, ${fail} failed.`, "bad", openAction);
  else toast("None of those resumes converted. Try one at a time.", "bad");
}
