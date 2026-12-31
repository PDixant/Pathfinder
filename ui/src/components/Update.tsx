import { useRef, useState, useSyncExternalStore } from "react";
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, ApiError, send, type Release, type UpdateInfo, type UpdateResult } from "../api";
import { External, Jewels, Logo, Spinner, useDismiss } from "./bits";
import { Modal } from "./Modal";
import { APP_NAME, AUTHOR, REPO_URL } from "../brand";
import { clearUpdateStep, toast, useLive } from "../live";
import { go } from "../router";

const THREE_HOURS = 3 * 60 * 60 * 1000;
const DISMISSED = "jw.updateDismissed";
const UPDATE = "update?target_echo=true";
type ReviewedInfo = UpdateInfo & { review_id?: string };

/** Whether GitHub has a newer Pathfinder. The server asks GitHub at most every few hours. */
export function useUpdate() {
  return useQuery({ queryKey: ["update"], queryFn: () => api<ReviewedInfo>(UPDATE), refetchInterval: THREE_HOURS,
    staleTime: THREE_HOURS });
}

/** Ask GitHub now, whatever the three-hour cache says. Updates in Settings shows Checking, then the answer or the failure. */
export function useCheckForUpdates() {
  const client = useQueryClient();
  return () => client.fetchQuery({ queryKey: ["update"], queryFn: () => api<ReviewedInfo>(`${UPDATE}&force=true`), staleTime: 0 })
    .catch(() => { /* the query keeps the error, and Updates shows it */ });
}

/** Install the update; the app closes and opens again on the new version (and, with thenRun,
 *  starts that run as soon as it's open). */
export function useApplyUpdate() {
  const client = useQueryClient();
  const [state, setState] = useState<"idle" | "working" | "restarting" | "reopen">("idle");
  // program files were edited on this computer: the update waits for a yes
  const [question, setQuestion] = useState<{ text: string; answer: (yes: boolean) => void } | null>(null);
  const [packages, setPackages] = useState(false); // this version needs more installed, so opening takes longer
  async function run(reviewId?: string, thenRun?: string, saveChanges = false): Promise<boolean> {
    clearUpdateStep();
    setState("working");
    try {
      const r = await send<UpdateResult>("update/apply", "POST", {
        review_id: reviewId, ...(thenRun ? { then_run: thenRun } : {}), save_changes: saveChanges,
      });
      setPackages(r.packages);
      setState(r.restart ? "restarting" : "reopen");
      client.invalidateQueries({ queryKey: ["update"] });
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 428 && !saveChanges) {
        const yes = await new Promise<boolean>((resolve) => setQuestion({ text: e.message, answer: resolve }));
        setQuestion(null);
        if (yes) return run(reviewId, thenRun, true);
        setState("idle");
        return false;
      }
      setState("idle");
      if (e instanceof ApiError && e.status === 400) {
        // A manual pull can invalidate the revision still displayed in this window.
        void client.invalidateQueries({ queryKey: ["update"] });
      }
      toast(e instanceof Error ? e.message : "The update didn't go through. Nothing changed.", "bad");
      return false;
    }
  }
  return { state, question, packages, run };
}

/** The new version by name, or just "A new version" when GitHub doesn't say. */
export const newVersion = (u: UpdateInfo) =>
  u.version ? `Pathfinder ${u.version}`
    : u.kind === "installed" || u.kind === "portable" ? `Pathfinder ${(u.latest ?? "").replace(/^v/, "")}` : "A new version";

/** What's new, version by version, in the changelog's own words. brief: only each version's title and opening words. */
export function News({ releases, brief, limit = 99 }: { releases: Release[]; brief?: boolean; limit?: number }) {
  const shown = releases.slice(0, limit);
  return (
    <div className="news">
      {shown.map((r) => (
        <section key={r.version}>
          <p className="news-title"><span className="num">{r.version}</span>{r.title && <> {r.title}</>}</p>
          {!brief && (
            <ul>
              {r.items.map((i) => (
                <li key={i.text}>{i.lead && i.text.startsWith(i.lead) ? <><b>{i.lead}</b>{i.text.slice(i.lead.length)}</> : i.text}</li>
              ))}
            </ul>
          )}
        </section>
      ))}
      {releases.length > shown.length && <p className="quiet">and {releases.length - shown.length} earlier {releases.length - shown.length === 1 ? "version" : "versions"}</p>}
    </div>
  );
}

/** What changed: the news when there is some, else the plain list of changes. */
function WhatChanged({ u, brief, limit }: { u: UpdateInfo; brief?: boolean; limit?: number }) {
  if (u.news?.length) return <News releases={u.news} brief={brief} limit={limit} />;
  const shown = brief ? u.changes.slice(0, 5) : u.changes;
  if (!shown.length) return <p className="hint">Small fixes.</p>;
  return (
    <ul className="update-list">
      {shown.map((c) => <li key={c.sha + c.message}>{c.message}</li>)}
      {u.changes.length > shown.length && <li>and {u.changes.length - shown.length} more</li>}
    </ul>
  );
}

function SaveChangesAsk({ text, answer }: { text: string; answer: (yes: boolean) => void }) {
  // B6: the shared Modal (focus trap, inert page, Escape closes only this question). Escape and Not now both say no.
  const first = useRef<HTMLButtonElement>(null);
  return (
    <Modal onClose={() => answer(false)} labelledBy="save-changes-title" describedBy="save-changes-text" role="alertdialog"
      initialFocus={first} dismissible={false}>
      <h2 id="save-changes-title">Update anyway?</h2>
      <p id="save-changes-text">{text}</p>
      <div className="card-foot" style={{ marginTop: 28 }}>
        <button ref={first} className="button primary" onClick={() => answer(true)}>Save copies and update</button>
        <button className="text-button" onClick={() => answer(false)}>Not now</button>
      </div>
    </Modal>
  );
}

/** What an update shows on top of the window: a question about files you changed, then the restart. */
export function UpdatingNote({ apply: { state, question, packages } }: { apply: ReturnType<typeof useApplyUpdate> }) {
  const { updateStep } = useLive();
  if (question) return <SaveChangesAsk {...question} />;
  if (state === "idle") return null;
  // B6: while it installs and restarts nothing can be undone, so these hold the window: no Escape, no click outside.
  // The step line is a polite status, so each step is read out as it changes.
  const hold = () => undefined;
  if (state === "working") {
    return (
      <Modal onClose={hold} labelledBy="updating-title" dismissible={false}>
        <h2 id="updating-title">Updating Pathfinder</h2>
        <p className="update-step" role="status"><Spinner />{updateStep || "Getting ready"}</p>
        <p className="hint" style={{ marginTop: 16 }}>Pathfinder closes and opens again by itself when it's done. Your settings, jobs and keys stay as they are.</p>
      </Modal>
    );
  }
  return (
    <Modal onClose={hold} labelledBy="updated-title" describedBy="updated-text" dismissible={false}>
      <h2 id="updated-title">{state === "restarting" ? "Updated" : "Updated. Open it again"}</h2>
      <p id="updated-text" role="status">{state === "restarting"
        ? packages
          ? "Pathfinder closes now and opens on the new version. This one needs a few more parts installed first, so it can take a minute or two."
          : "Pathfinder closes and opens on the new version in a few seconds. Your settings and jobs are as you left them."
        : "Close Pathfinder and open it again to use the new version."}</p>
      {state === "restarting" && <p style={{ marginTop: 24 }}><Jewels lit /></p>}
    </Modal>
  );
}

/** In the top bar: a quiet pill when a new version is ready, with what changed and the button. */
export function UpdateNotice() {
  const update = useUpdate();
  const apply = useApplyUpdate();
  const [open, setOpen] = useState(false);
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISSED) ?? ""; } catch { return ""; }
  });
  const box = useRef<HTMLDivElement>(null);
  useDismiss(box, open, () => setOpen(false));
  const u = update.data;
  if (!u?.newer || u.latest === dismissed) return <UpdatingNote apply={apply} />;
  const later = () => {
    setDismissed(u.latest ?? "");
    setOpen(false);
    try { localStorage.setItem(DISMISSED, u.latest ?? ""); } catch { /* storage unavailable */ }
  };
  return (
    <div ref={box} style={{ position: "relative" }}>
      <button className="update-pill" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="dot" aria-hidden="true" />Update ready
      </button>
      {open && (
        <div className="popover" role="dialog" aria-label="New version">
          <p className="t-title-s">{newVersion(u)} is ready</p>
          <WhatChanged u={u} brief limit={4} />
          {u.problem && <p className="hint">{u.problem}</p>}
          <p className="hint" style={{ marginTop: 16 }}>Your settings, company list, jobs and keys stay as they are.</p>
          <div className="card-foot" style={{ marginTop: 20 }}>
            {u.can_update ? (
              <button className="button primary small" onClick={() => apply.run(u.review_id)} disabled={apply.state !== "idle"}>
                {apply.state === "working" ? "Updating" : "Update now"}
              </button>
            ) : u.installed && u.url ? <External href={u.url}>View release on GitHub</External> : null}
            <button className="text-button" onClick={() => { setOpen(false); go("settings", { tab: "updates" }); }}>What's new</button>
            <button className="text-button" onClick={later}>Not now</button>
          </div>
        </div>
      )}
      <UpdatingNote apply={apply} />
    </div>
  );
}

/** Settings: the version you have, what's new, and the Update button. */
export function UpdatesPanel() {
  const release = useQuery({
    queryKey: ["current-release"], queryFn: () => api<Release | null>("news/current"), staleTime: Infinity,
  });
  const date = release.data?.date;
  return (
    <>
      <UpdateStatus />
      <section className="card settings-section" aria-labelledby="sec-update-history">
        <h2 id="sec-update-history">Update history</h2>
        {release.isPending ? <p className="hint">Loading release notes…</p>
          : release.data?.items.length ? (
            <>
              <p className="hint">Installed release{date && <> · <time dateTime={date}>
                {new Date(date + "T00:00:00").toLocaleDateString(undefined, { dateStyle: "long" })}
              </time></>}</p>
              <News releases={[release.data]} />
            </>
          ) : <p className="hint">Release notes for this version are unavailable.</p>}
        <div className="card-foot">
          <External href={`${REPO_URL}/releases`}>View previous updates on GitHub</External>
        </div>
      </section>
    </>
  );
}

function UpdateStatus() {
  const client = useQueryClient();
  const update = useUpdate();
  const apply = useApplyUpdate();
  const [checking, setChecking] = useState(false);
  const [failed, setFailed] = useState(false);
  const u = update.data;
  async function checkNow() {
    setChecking(true);
    try {
      client.setQueryData(["update"], await api<ReviewedInfo>(`${UPDATE}&force=true`));
      setFailed(false);
    } catch {
      setFailed(true);
    } finally {
      setChecking(false);
    }
  }
  const checkButton = <button className="button" onClick={checkNow} disabled={checking || update.isFetching}>
    {checking || update.isFetching ? "Checking" : "Check for updates"}
  </button>;
  if (!u || failed || update.isError) return (
    <section className="card settings-section" aria-labelledby="sec-updates">
      <h2 id="sec-updates">Updates</h2>
      <p role="status">{checking || update.isFetching ? "Checking for updates…"
        : "Pathfinder couldn't complete the update check. Try again or restart Pathfinder."}</p>
      <div className="card-foot">{checkButton}</div>
    </section>
  );
  if (u.kind === "beta") return (
    <section className="card settings-section" aria-labelledby="sec-updates">
      <h2 id="sec-updates">Updates</h2>
      <p>{APP_NAME} {u.current}</p>
      <p className="hint" style={{ marginTop: 8 }}>{u.problem} It keeps its own settings, jobs and keys, separate from Pathfinder.</p>
    </section>
  );
  const version = u.current || "unavailable";
  const checkedAt = u.checked ? new Date(u.checked) : null;
  const checkedLabel = checkedAt && !Number.isNaN(checkedAt.getTime()) ? checkedAt.toLocaleString() : "not yet";
  const have = u.kind === "installed" || u.kind === "portable" ? `Version ${version}`
    : `Version ${version}${u.commit ? ` (${u.commit}${u.date && !Number.isNaN(new Date(u.date).getTime()) ? `, ${new Date(u.date).toLocaleDateString()}` : ""})` : ""}`;
  return (
    <section className="card settings-section" aria-labelledby="sec-updates">
      <h2 id="sec-updates">Updates</h2>
      <div className="about-app">
        <Logo size={48} />
        <div>
          <p className="t-title-s">{APP_NAME}</p>
          <p className="hint">{have}. Made by <External href={REPO_URL}>{AUTHOR}</External>; the code is on GitHub.</p>
        </div>
      </div>
      <p style={{ marginTop: 16 }}>{u.newer
        ? `${newVersion(u)} is ready. Here's what's new since yours.`
        : u.problem
          ? "Pathfinder could not confirm whether this is the latest version."
          : "You have the latest version."}</p>
      {u.problem && <p className="hint" style={{ marginTop: 8 }}>{u.problem}</p>}
      {u.newer && <WhatChanged u={u} />}
      <div className="card-foot">
        {u.newer && u.can_update && (
          <button className="button primary" onClick={() => apply.run(u.review_id)} disabled={apply.state !== "idle"}>
            {apply.state === "working" ? "Updating" : "Update now"}
          </button>
        )}
        {u.newer && !u.can_update && u.installed && u.url && <External href={u.url}>View release on GitHub</External>}
        {checkButton}
        {u.url && u.newer && u.can_update && <External href={u.url}>See the code changes</External>}
      </div>
      <p className="hint" style={{ marginTop: 24 }}>
        {u.kind === "git" ? "This folder is a Git clone, so updating fast-forwards to the revision shown here."
          : u.kind === "download" ? "Updating verifies the reviewed revision against GitHub's file manifest and keeps recoverable backups while replacing files."
          : u.can_update ? "The download is checked against a signed description before anything is installed. Pathfinder closes and opens on the new version."
          : u.newer ? "Verified Windows update artifacts are not available. Check the release notes for source installation options."
          : "Updates install from here only when they pass a signature check."}{" "}
        Your settings, company list, jobs and keys are never touched. Checked {checkedLabel}.
      </p>
      <UpdatingNote apply={apply} />
    </section>
  );
}

// ------------------------------------------------------------------ before a run

type Choice = "run" | "update" | "cancel";
type Ask = { info: ReviewedInfo; mode: string; resolve: (c: Choice) => void };
let asking: Ask | null = null;
const listeners = new Set<() => void>();
const skipped = new Set<string>();  // versions you chose to run without, until the app reopens
const tell = () => listeners.forEach((l) => l());

function withTimeout<T>(p: Promise<T>, ms: number) {
  return Promise.race([p, new Promise<never>((_, no) => setTimeout(() => no(new Error("timeout")), ms))]);
}

/** Run now asks GitHub first. With a newer version, you choose: update and then run, or run this
 *  version. Offline, slow (over 10 seconds) or already answered for this version: it just runs. */
export async function checkBeforeRun(client: QueryClient, mode: string): Promise<Choice> {
  let info: ReviewedInfo;
  try {
    info = await withTimeout(api<ReviewedInfo>(`${UPDATE}&force=true`), 10_000);
    client.setQueryData(["update"], info);
  } catch {
    return "run";
  }
  if (!info.newer || skipped.has(info.latest ?? "")) return "run";
  return new Promise<Choice>((resolve) => {
    asking = { info, mode, resolve };
    tell();
  });
}

function answer(choice: Choice) {
  if (!asking) return;
  if (choice === "run") skipped.add(asking.info.latest ?? "");
  asking.resolve(choice);
  asking = null;
  tell();
}

/** The question Run now asks when GitHub has a newer version: what changed, and what to do. */
export function UpdateBeforeRun() {
  const ask = useSyncExternalStore((l) => (listeners.add(l), () => listeners.delete(l)), () => asking);
  const apply = useApplyUpdate();
  const first = useRef<HTMLButtonElement>(null);
  if (apply.state !== "idle") return <UpdatingNote apply={apply} />;
  if (!ask) return null;
  const u = ask.info;
  const update = async () => {
    if (await apply.run(ask.info.review_id, ask.mode)) answer("update");  // if it didn't go through, the choice stays open
  };
  // B6: the shared Modal. Escape and a click outside cancel, as before; only while nothing is installing, because
  // during an install this component shows the UpdatingNote instead.
  return (
    <Modal onClose={() => { if (apply.state === "idle") answer("cancel"); }} labelledBy="update-ask-title" className="update-ask"
      initialFocus={first}>
        <h2 id="update-ask-title">{newVersion(u)} is ready</h2>
        <p>You have {u.current}. Update before this run? Your settings, company list, jobs and keys stay as they are.</p>
        <div className="news-scroll" tabIndex={0} role="region" aria-label="What's new"><WhatChanged u={u} /></div>
        {u.problem && <p className="hint" style={{ marginTop: 16 }}>{u.problem}</p>}
        <div className="card-foot" style={{ marginTop: 28 }}>
          {u.can_update ? (
            <>
              <button ref={first} className="button primary" onClick={update}>
                Update, then run
              </button>
              <button className="button" onClick={() => answer("run")}>Run this version</button>
            </>
          ) : (
            <>
              {u.installed && u.url && <External href={u.url}>View release on GitHub</External>}
              <button ref={first} className="button primary" onClick={() => answer("run")}>Run this version</button>
            </>
          )}
          <button className="text-button" onClick={() => answer("cancel")}>Cancel</button>
        </div>
    </Modal>
  );
}

/** Once, after an update: what's new in the version now open. */
export function WhatsNew() {
  const client = useQueryClient();
  const got = useQuery({ queryKey: ["news"], queryFn: () => api<{ version: string; news: Release[] }>("news"), staleTime: Infinity });
  const [closed, setClosed] = useState(false);
  const first = useRef<HTMLButtonElement>(null);
  const open = Boolean(got.data?.news.length) && !closed;
  if (!open || !got.data) return null;
  function close() {
    setClosed(true);
    send("news/seen", "POST", {}).then(() => client.setQueryData(["news"], { version: got.data?.version ?? "", news: [] })).catch(() => undefined);
  }
  // B6: the shared Modal; Escape, a click outside and Got it all mark the news seen, as before.
  return (
    <Modal onClose={close} labelledBy="whats-new-title" className="update-ask" initialFocus={first}>
        <h2 id="whats-new-title">Pathfinder is now {got.data.version}</h2>
        <p>Here's what's new.</p>
        <div className="news-scroll" tabIndex={0} role="region" aria-label="What's new"><News releases={got.data.news} /></div>
        <div className="card-foot" style={{ marginTop: 28 }}>
          <button ref={first} className="button primary" onClick={close}>Got it</button>
        </div>
    </Modal>
  );
}
