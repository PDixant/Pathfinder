// Live run progress and log lines, streamed from the server (Server-Sent Events).
import { useSyncExternalStore } from "react";
import { api, eventsUrl, type Run } from "./api";

export type BoardOutcome = "read" | "missing" | "paused" | "error";

type ToastAction = { label: string; run: () => void; persist?: boolean };
type Toast = { id: number; text: string; tone: "good" | "bad" | "info"; action?: ToastAction };

/** In-window work that isn't a board run (Convert, …) — drives the top bar progress like a run. */
export type WorkProgress = {
  kind: "convert";
  label: string;
  /** 0–1 when known; null = sweeping bar. */
  share: number | null;
};

type LiveState = {
  connected: boolean;
  run: Run | null;
  boards: Record<string, BoardOutcome>; // company -> what happened to its board, for the run in progress
  boardsStartedAt: number | null; // when this window saw board reading start, for "min left"
  phases: string[]; // the steps this run has been through, in order
  step: { name: string; done: number; total: number } | null; // how far the current step has got, when it says
  log: string[];
  toasts: Toast[];
  updateStep: string; // what an update is doing right now
  work: WorkProgress | null; // Convert (and similar) progress for the top bar
  version: number; // bumps when a run ends, so screens refetch
  saved: number; // bumps when a run that is still going saves new matches, so you see them right away
};

let state: LiveState = {
  connected: false, run: null, boards: {}, boardsStartedAt: null, phases: [], step: null, log: [], toasts: [],
  updateStep: "", work: null, version: 0, saved: 0,
};
const listeners = new Set<() => void>();
let toastId = 0;
const toastTimers = new Map<number, number>();
const toastHolds = new Map<number, number>();

function set(patch: Partial<LiveState>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}

export function useLive(): LiveState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

/** When the matches called "latest" were found: the run going now once it has found some, else your last run. */
export function useLatestRun(lastRun: string | null): string | null {
  const { run } = useLive();
  return run?.status === "running" && run.new.length ? run.started : lastRun;
}

/** How long a note stays up, in milliseconds. A problem, or an Undo that has to wait, stays until
 *  you dismiss it (null). Anything else scales with the sentence, from 4 seconds to 10. An action
 *  gets at least 6 seconds so it can be clicked. */
export function toastDurationMs(text: string, tone: Toast["tone"], opts: { persist?: boolean; hasAction?: boolean } = {}): number | null {
  if (opts.persist || tone === "bad") return null;
  const scaled = Math.min(10_000, Math.max(4_000, 3_000 + 50 * text.length));
  return opts.hasAction ? Math.max(6_000, scaled) : scaled;
}

function clearToastTimer(id: number) {
  const timer = toastTimers.get(id);
  if (timer !== undefined) window.clearTimeout(timer);
  toastTimers.delete(id);
  toastHolds.delete(id);
}

function armToast(item: Toast) {
  const persist = item.tone === "bad" || Boolean(item.action?.persist);
  const ms = toastDurationMs(item.text, item.tone, { persist, hasAction: Boolean(item.action) });
  if (ms == null) return;
  clearToastTimer(item.id);
  toastTimers.set(item.id, window.setTimeout(() => dismissToast(item.id), ms));
}

/** A one-line note at the bottom of the window. Pass persist on an Undo so it stays until dismissed. */
export function toast(text: string, tone: Toast["tone"] = "info", action?: ToastAction) {
  const id = ++toastId;
  const item: Toast = { id, text, tone, action };
  const next = [...state.toasts, item].slice(-3);
  for (const old of state.toasts) if (!next.some((t) => t.id === old.id)) clearToastTimer(old.id);
  set({ toasts: next });
  armToast(item);
}

/** Pause a note's timer while the pointer or keyboard is on it. */
export function holdToast(id: number) {
  const item = state.toasts.find((t) => t.id === id);
  if (!item || toastDurationMs(item.text, item.tone, { persist: Boolean(item.action?.persist), hasAction: Boolean(item.action) }) == null) return;
  toastHolds.set(id, (toastHolds.get(id) ?? 0) + 1);
  const timer = toastTimers.get(id);
  if (timer !== undefined) window.clearTimeout(timer);
  toastTimers.delete(id);
}

/** Start the timer again once the pointer and keyboard have both left. */
export function releaseToast(id: number) {
  const holds = toastHolds.get(id) ?? 0;
  if (holds > 1) {
    toastHolds.set(id, holds - 1);
    return;
  }
  if (!holds) return;
  toastHolds.delete(id);
  const item = state.toasts.find((t) => t.id === id);
  if (item) armToast(item);
}

export function clearUpdateStep() {
  set({ updateStep: "" });
}

/** Show or clear non-run work (Convert) on the top bar progress line. */
export function setWork(work: WorkProgress | null) {
  set({ work });
}

export function dismissToast(id: number) {
  clearToastTimer(id);
  set({ toasts: state.toasts.filter((t) => t.id !== id) });
}

export type RefreshKind = "saved" | "changed" | "schedule" | "reconnect" | "finished" | "account";
const refreshers = new Set<(kind: RefreshKind) => void>();

/** Server-owned screens subscribe here. One event kind is one refresh, even when several events arrive together. */
export function onLiveRefresh(fn: (kind: RefreshKind) => void) {
  refreshers.add(fn);
  return () => { refreshers.delete(fn); };
}

function refresh(kind: RefreshKind) {
  if (kind === "saved") set({ saved: state.saved + 1 });
  else set({ version: state.version + 1 });
  refreshers.forEach((fn) => fn(kind));
}

export function seedLog(lines: string[]) {
  if (!state.log.length) set({ log: lines });
}

export function replaceLog(lines: string[]) {
  set({ log: lines });
}

/** Apply a run snapshot from the server, unless this window already knows that run ended
 *  (an HTTP reply can arrive after the event that finished the run). */
export function setRun(run: Run | null) {
  const mine = state.run;
  if (run && mine && mine.id === run.id && mine.status !== "running" && run.status === "running") return;
  set({ run });
}

function refreshRun() {
  api<Run | null>("runs/current")
    .then((run) => { if (run) setRun(run); })
    .catch(() => undefined);
}

/** Progress for a run this window doesn't know about yet (it opened mid-run): ask for it, at most
 *  every few seconds. */
let lastCatchUp = 0;
function catchUp() {
  if (state.run?.status === "running" || Date.now() - lastCatchUp < 3000) return;
  lastCatchUp = Date.now();
  refreshRun();
}

type Message = { kind: string; [key: string]: unknown };

function finish(status: Run["status"], error = "") {
  if (state.run) set({ run: { ...state.run, status, error, finished: state.run.finished ?? new Date().toISOString() } });
  refresh("finished");
  refreshRun(); // the server's record is the final word on how the run ended
}

function eventRun(m: Message) {
  if (typeof m.run_id === "string" || typeof m.run_id === "number") return String(m.run_id);
  const snap = m.run;
  if (snap && typeof snap === "object" && "id" in snap) return String((snap as Run).id);
  return null;
}

/** Lifecycle events may name a run. Progress for another run must not move the one on screen. */
function forCurrentRun(m: Message) {
  const id = eventRun(m);
  return !state.run || id == null || id === state.run.id;
}

let sawHello = false;
let announcedRun = "";

function handle(m: Message) {
  const run = state.run;
  switch (m.kind) {
    case "hello": {
      const reconnecting = sawHello;
      sawHello = true;
      set({ connected: true });
      if ("run" in m) setRun((m.run as Run | null) ?? null);
      if (reconnecting) refresh("reconnect");
      break;
    }
    case "log":
      set({ log: [...state.log, String(m.line)].slice(-600) });
      break;
    case "run_started": {
      const started = (m.run as Run | null | undefined) ?? null;
      if (!started || started.id !== state.run?.id) set({ boards: {}, boardsStartedAt: null, phases: [], step: null });
      if (!started) {
        refreshRun();
      } else {
        setRun(started); // started stays the server's Jobs cohort time
        if (started.source === "schedule" && started.id !== announcedRun) {
          announcedRun = started.id;
          toast("Your scheduled run started. Its progress is at the bottom of the side bar.");
        }
      }
      break;
    }
    case "recruiters_done":
      if (m.problem) toast(`Stopped looking up recruiters. ${m.problem}`, "bad");
      else toast(`Found someone to write to at ${m.found} of ${m.asked} ${m.asked === 1 ? "company" : "companies"}.`, "good");
      break;
    case "account_changed":
      refresh("account");
      break;
    case "schedule_changed":
      refresh("schedule");
      break;
    case "job_changed":
      refresh("changed");
      break;
    case "step_progress":
      if (!forCurrentRun(m)) break;
      set({ step: { name: String(m.name), done: Number(m.done), total: Number(m.total) } });
      break;
    case "phase":
      if (!forCurrentRun(m)) break;
      set({ step: null });
      if (run) set({ run: { ...run, phase: String(m.name) } });
      if (!state.phases.includes(String(m.name))) set({ phases: [...state.phases, String(m.name)] });
      catchUp();
      break;
    case "boards_started":
      if (!forCurrentRun(m)) break;
      set({ boardsStartedAt: Date.now(), phases: state.phases.includes("boards") ? state.phases : [...state.phases, "boards"] });
      if (run) set({ run: { ...run, phase: "boards", total: Number(m.total), done: 0 } });
      catchUp();
      break;
    case "board_done":
      if (!forCurrentRun(m)) break;
      catchUp();
      set({
        boards: { ...state.boards, [String(m.company)]: (m.outcome as BoardOutcome | undefined) ?? (m.ok ? "read" : "error") },
        run: run
          ? {
              ...run,
              done: Number(m.done),
              total: Number(m.total),
              last_company: String(m.company),
              waiting: [],
              failed_boards: run.failed_boards + ((m.outcome ?? (m.ok ? "read" : "error")) === "error" ? 1 : 0),
            }
          : run,
      });
      break;
    case "update_step":
      set({ updateStep: String(m.text) });
      break;
    case "waiting":
      if (forCurrentRun(m) && run) set({ run: { ...run, waiting: (m.companies as string[]) ?? [] } });
      break;
    case "rate_limited":
      if (forCurrentRun(m) && run) set({ run: { ...run, rate_limited: [...run.rate_limited, String(m.site)].slice(-20) } });
      break;
    case "new_match":
      if (forCurrentRun(m) && run) set({ run: { ...run, new: [...run.new, String(m.text)] } });
      break;
    case "matches_saved":
      if (forCurrentRun(m)) refresh("saved");
      break;
    case "run_cancelling":
      if (forCurrentRun(m) && run) set({ run: { ...run, cancelled: true, phase: "cancelling" } });
      break;
    case "run_finished":
    case "run_failed":
    case "run_skipped": {
      if (!forCurrentRun(m)) break;
      const snap = m.run as Run | undefined;
      const cancelled = Boolean(snap?.cancelled ?? run?.cancelled);
      if (snap) {
        setRun(snap);
        refresh("finished");
        refreshRun();
      }
      if (m.kind === "run_failed") {
        if (!snap) finish("failed", String(m.error ?? ""));
        toast(`Run failed: ${m.error ?? "see the log"}`, "bad");
      } else if (m.kind === "run_skipped") {
        if (!snap) finish("skipped", "Another run was going, so this one did not start.");
        toast("Another run was going (a terminal or the scheduled task), so this one did not start.", "bad");
      } else {
        const found = Number(m.new ?? 0);
        if (!snap) finish(cancelled ? "cancelled" : "finished");
        toast(
          cancelled ? "Run stopped. Boards not read yet are read next run."
            : `Run finished: ${found} new ${found === 1 ? "match" : "matches"}.`,
          found > 0 ? "good" : "info",
        );
      }
      break;
    }
  }
}

let source: EventSource | null = null;

export function connect() {
  if (source) return;
  source = new EventSource(eventsUrl());
  source.onmessage = (e) => {
    try {
      handle(JSON.parse(e.data));
    } catch {
      /* ignore a malformed message */
    }
  };
  source.onerror = () => set({ connected: false });
}
