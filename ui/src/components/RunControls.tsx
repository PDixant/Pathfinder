import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { api, type Run, type RunMode } from "../api";
import { APP_NAME } from "../brand";
import { setRun, toast, useLive } from "../live";
import { n, plural, when } from "../format";
import { Icon, Jewels } from "./bits";
import { Menu, MenuItem, MenuPopup, MenuSeparator, MenuTrigger } from "./ui/menu";
import { Popover, PopoverPopup, PopoverTrigger } from "./ui/popover";
import { Progress, ProgressIndicator, ProgressTrack } from "./ui/progress";
import { go } from "../router";
import { useSummary } from "../queries";

export const PHASES: Record<string, string> = {
  starting: "Starting",
  search: "Searching the web for new companies",
  career_pages: "Finding job boards for companies with none",
  explore: "Checking companies from the open list",
  boards: "Reading job boards",
  postings: "Saving the postings",
  filter: "Finding your matches",
  export: "Writing all_postings.csv",
  save: "Saving your tracker",
  cancelling: "Stopping",
};

/** What each step is called while it happens and once it's done. */
const STEP: Record<string, { doing: string; done: string }> = {
  search: { doing: "Searching the web for new companies", done: "Searched the web for new companies" },
  career_pages: { doing: "Finding job boards for companies with none", done: "Looked for job boards" },
  explore: { doing: "Checking companies from the open list", done: "Checked companies from the open list" },
  boards: { doing: "Reading job boards", done: "Checked the job boards" },
  postings: { doing: "Saving the postings the boards listed", done: "Saved the postings" },
  filter: { doing: "Finding your matches", done: "Found your matches" },
  export: { doing: "Writing all_postings.csv", done: "Wrote all_postings.csv" },
  save: { doing: "Saving your tracker", done: "Saved your tracker" },
};
/** Steps after the boards: the run can't be stopped any more, it is finishing up. */
export const FINISHING = ["postings", "filter", "export", "save"];

export type Step = { id: string; label: string; state: "done" | "doing" | "todo" };

/** The run's steps in order: the ones it has been through, then the ones still to come. */
export function runSteps(run: Run, seen: string[], step: { name: string; done: number; total: number } | null = null): Step[] {
  const tail = run.mode === "refilter" ? ["filter", "export", "save"]
    : ["boards", "postings", "filter", "export", "save"];
  const shown = (s: string) => s in STEP;
  const current = run.phase === "cancelling" ? "boards" : run.phase;
  const order = [...seen.filter(shown)];
  if (shown(current) && !order.includes(current)) order.push(current);
  for (const s of tail) if (!order.includes(s)) order.push(s);
  const at = order.indexOf(current);
  return order.map((id, i) => ({
    id,
    state: at === -1 ? "todo" : i < at ? "done" : i === at ? "doing" : "todo",
    label: i < at && id === "boards" && run.total ? `Checked ${n(run.total)} job boards` : i < at ? STEP[id].done
      : i === at && step?.name === id && step.total ? `${STEP[id].doing} (${n(step.done)} of ${n(step.total)})` : STEP[id].doing,
  }));
}

export function phaseText(run: Run) {
  if (run.cancelled && !FINISHING.includes(run.phase)) return PHASES.cancelling;
  return PHASES[run.phase] ?? "Working";
}

/** The steps as a short list: done ones ticked, the current one lit, the rest waiting. */
export function RunSteps({ steps }: { steps: Step[] }) {
  return (
    <ol className="run-steps" aria-label="Steps of this run">
      {steps.map((s) => (
        <li key={s.id} className={`run-step is-${s.state}`} aria-current={s.state === "doing" ? "step" : undefined}>
          <span className="run-step-mark">{s.state === "doing" ? <Jewels lit /> : <Icon name={s.state === "done" ? "check" : "dash"} />}</span>
          {s.label}
        </li>
      ))}
    </ol>
  );
}

/** How long the rest of the boards should take, once enough are read to judge. */
export function timeLeft(done: number, total: number, since: number | null): string {
  if (!since || done < 20 || done >= total) return "";
  const left = ((Date.now() - since) / done) * (total - done);
  const mins = Math.round(left / 60000);
  return mins < 1 ? "under a minute left" : `about ${mins} min left`;
}

export function useRunActions() {
  const [busy, setBusy] = useState(false);
  async function start(mode: RunMode, company?: string) {
    setBusy(true);
    try {
      setRun(await api<Run>("runs", { method: "POST", body: JSON.stringify({ mode, company }) }));
    } catch (e) {
      toast(e instanceof Error ? e.message : "The run didn't start.", "bad");
    } finally {
      setBusy(false);
    }
  }
  async function cancel() {
    setBusy(true);
    try {
      setRun(await api<Run>("runs/current", { method: "DELETE" }));
    } catch (e) {
      toast(e instanceof Error ? e.message : "The run didn't stop.", "bad");
    } finally {
      setBusy(false);
    }
  }
  return { start, cancel, busy, checking: false };
}

const SEARCH_KEY_REASON = "Needs a search key. Add one under Settings, Connections.";

const RUN_MENU: { mode: RunMode | "last"; label: string; what: string }[] = [
  { mode: "full", label: "Run now", what: "Read every watched board, then find matches" },
  { mode: "since", label: "Run and list what's new", what: "Same run, then a list of only the new jobs" },
  { mode: "search", label: "Search the web, then run", what: "Looks for companies you don't watch yet, then reads every board." },
  { mode: "refilter", label: "Re-filter saved postings", what: "Apply changed settings to what is saved, no board reads" },
  { mode: "last", label: "See the last run", what: "Steps, boards read, problems" },
];

/** Paint a 2px sweep or fill along the top bar while a run is going. Not window chrome. */
function useTopbarSweep(ref: RefObject<HTMLElement | null>, active: boolean, share: number | null) {
  useLayoutEffect(() => {
    const bar = ref.current?.closest(".topbar");
    if (!(bar instanceof HTMLElement)) return;
    bar.classList.toggle("is-live", active);
    bar.classList.toggle("is-sweep", active && share == null);
    if (active && share != null) bar.style.setProperty("--run-share", String(Math.max(0, Math.min(1, share))));
    else bar.style.removeProperty("--run-share");
    return () => {
      bar.classList.remove("is-live", "is-sweep");
      bar.style.removeProperty("--run-share");
    };
  }, [ref, active, share]);
}

function RunMenu({ lastRun, busy, checking, searchKey, running, start }: {
  lastRun: string | null; busy: boolean; checking: boolean; searchKey: boolean; running: boolean;
  start: (mode: RunMode) => void;
}) {
  return (
    <Menu>
      <div className={`run-split ${running ? "is-running" : ""}`}>
        {running ? (
          <span className="button small run-go" aria-hidden="true">Running…</span>
        ) : (
          <button type="button" className="button small run-go" onClick={() => start("full")} disabled={busy}
            title={lastRun ? `Last run ${when(lastRun)}` : "No runs yet"}>
            {checking ? "Checking for updates" : "Run now"}
          </button>
        )}
        <MenuTrigger className="button small run-more-btn" aria-label="Other ways to run" disabled={busy && !running}>
          <Icon name="down" size={16} />
        </MenuTrigger>
      </div>
      <MenuPopup align="end" className="shell-menu" aria-label="Other ways to run">
        {RUN_MENU.map((item) => {
          if (item.mode === "last") {
            return (
              <div key={item.mode}>
                <MenuSeparator />
                <MenuItem className="shell-menu-item" onClick={() => go("activity")}>
                  <span>{item.label}</span>
                  <small>{item.what}</small>
                </MenuItem>
              </div>
            );
          }
          const blocked = item.mode === "search" && !searchKey;
          const locked = running || busy || blocked || (item.mode === "full" && checking);
          return (
            <MenuItem key={item.mode} className="shell-menu-item" disabled={locked}
              onClick={() => { if (!locked && item.mode !== "last") start(item.mode); }}>
              <span>{item.label}</span>
              <small>{blocked ? SEARCH_KEY_REASON : item.what}</small>
            </MenuItem>
          );
        })}
      </MenuPopup>
    </Menu>
  );
}

/** Compact run control in the top bar: start one, pick another way, or stop the one that's going. */
export function RunControls({ lastRun, busyElsewhere }: { lastRun: string | null; busyElsewhere: boolean }) {
  const { run, boardsStartedAt, phases, step, work } = useLive();
  const { start, cancel, busy, checking } = useRunActions();
  const summary = useSummary();
  const searchKey = Boolean(summary.data?.usage.search.key_set);
  const box = useRef<HTMLDivElement>(null);
  const running = run?.status === "running";
  const boards = running && run?.phase === "boards" && run.total ? run.total : 0;
  const runShare = !running || !run ? null
    : boards ? run.done / boards
    : step && step.name === run.phase && step.total ? step.done / step.total : null;
  const converting = Boolean(work?.kind === "convert");
  // Board runs own the top bar when both are going; Convert gets it otherwise.
  const topActive = running || busyElsewhere || converting;
  const topShare = running ? runShare : converting ? work!.share : null;
  useTopbarSweep(box, topActive, topShare);

  useEffect(() => {
    const base = APP_NAME;
    if (running && run) {
      const pct = runShare == null ? null : Math.round(Math.min(1, runShare) * 100);
      document.title = `${pct != null ? `${pct}% ` : ""}${phaseText(run)} | ${base}`;
    } else if (converting && work) {
      const pct = work.share == null ? null : Math.round(Math.min(1, work.share) * 100);
      document.title = `${pct != null ? `${pct}% ` : ""}${work.label} | ${base}`;
    } else {
      document.title = base;
    }
    return () => { document.title = base; };
  }, [running, runShare, run, converting, work]);

  if (running && run) {
    const finishing = FINISHING.includes(run.phase);
    const steps = runSteps(run, phases, step);
    const at = steps.findIndex((s) => s.state === "doing");
    const counts = boards
      ? `${n(run.done)} of ${n(boards)}`
      : at >= 0 ? `${at + 1} of ${steps.length}`
      : step && step.name === run.phase && step.total ? `${n(step.done)} of ${n(step.total)}` : null;
    const left = boards ? timeLeft(run.done, boards, boardsStartedAt) : "";
    const fresh = run.new.length;
    const failed = run.failed_boards;
    return (
      <div className="run-control is-running" ref={box} role="status" aria-live="polite">
        <button type="button" className="run-progress" onClick={() => go("dashboard")}
          title={["See this run in Jobs", left].filter(Boolean).join(". ")}>
          <span className="run-progress-text">
            {phaseText(run)}
            {counts && <span className="num quiet"> · {counts}</span>}
            {fresh > 0 && <span className="num quiet"> · +{n(fresh)}</span>}
          </span>
          <Progress value={runShare == null ? null : Math.round(Math.min(1, runShare) * 100)} className="run-progress-bar">
            <ProgressTrack className="run-progress-track">
              <ProgressIndicator className="run-progress-fill" />
            </ProgressTrack>
          </Progress>
        </button>
        <Popover>
          <PopoverTrigger className="button small">Steps</PopoverTrigger>
          <PopoverPopup align="end" className="shell-steps" aria-label="Steps of this run">
            <RunSteps steps={steps} />
            {counts && (
              <p className="run-steps-note">
                {counts}{failed ? ` · ${n(failed)} could not be read` : ""}
              </p>
            )}
          </PopoverPopup>
        </Popover>
        {fresh > 0 && (
          <button type="button" className="text-button run-fresh" onClick={() => go("jobs", { found: "run" })}>
            {plural(fresh, "new match", "new matches")}
          </button>
        )}
        {finishing ? (
          <span className="run-chip-note" title={run.cancelled
            ? "Stopped. Saving what was found so far."
            : "The boards are read. Finishing up, which can't be stopped now."}>Finishing up</span>
        ) : (
          <button type="button" className="text-button run-stop" onClick={cancel} disabled={busy || run.cancelled}>
            {run.cancelled ? "Stopping" : "Cancel run"}
          </button>
        )}
        <RunMenu lastRun={lastRun} busy={busy} checking={checking} searchKey={searchKey} running start={start} />
      </div>
    );
  }

  if (busyElsewhere) {
    return (
      <div className="run-control" ref={box} role="status" title="In a terminal or the scheduled task. This window refreshes when it ends.">
        <span className="run-chip is-quiet"><span className="run-dot" aria-hidden="true" />A run is going elsewhere</span>
      </div>
    );
  }

  if (converting && work) {
    const pct = work.share == null ? null : Math.round(Math.min(1, work.share) * 100);
    return (
      <div className="run-control is-running" ref={box} role="status" aria-live="polite">
        <span className="run-chip" title="Tailoring a resume. About a minute each.">
          <span className="run-dot" aria-hidden="true" />
          <span className="run-chip-text">
            {work.label}
            {pct != null && <span className="num quiet"> {pct}%</span>}
          </span>
        </span>
      </div>
    );
  }

  return (
    <div className="run-control" ref={box}>
      <RunMenu lastRun={lastRun} busy={busy} checking={checking} searchKey={searchKey} running={false} start={start} />
    </div>
  );
}
