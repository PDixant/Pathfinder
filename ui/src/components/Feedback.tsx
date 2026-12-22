import { Modal } from "./Modal";
import { SUPPORT_URL } from "../brand";
import { useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { toast } from "../live";
import { External, Icon } from "./bits";
import { safeWebUrl } from "../weblinks";
import { Kbd } from "./ui/kbd";
import { Menu, MenuItem, MenuPopup, MenuSeparator, MenuTrigger } from "./ui/menu";
import { go } from "../router";
import { NAV } from "../nav";
import { useCheckForUpdates, useUpdate } from "./Update";
import { useShortcutsDialog } from "./Shortcuts";

// Report a problem or suggest a feature. Pathfinder holds no GitHub key and posts nothing itself: it
// opens a new GitHub issue in your browser with everything already written in it, and you press Submit.
// The text goes in the link itself (title and body), which works on any repository. It used to rely on
// an issue template and on Discussions, and neither was set up, so reports arrived empty and ideas got a 404.

type Info = { repo: string; details: string; log: string };
type Kind = "problem" | "idea";

// GitHub refuses very long links. Signed out, it carries the link inside its sign-in page's own address,
// where every % is written again, so that longer form is the one that has to fit.
const MAX_LINK = 7500;
const fits = (link: string) => encodeURIComponent(link).length <= MAX_LINK;

const newIssue = (repo: string, title: string, body: string) =>
  `https://github.com/${repo}/issues/new?title=${encodeURIComponent(title.trim())}&body=${encodeURIComponent(body)}`;

const sections = (parts: [heading: string, text: string][]) =>
  parts.filter(([, text]) => text.trim()).map(([heading, text]) => `### ${heading}\n\n${text.trim()}`).join("\n\n");

/** In a code block, longer than any run of backticks inside it, so a log can't break out of it. */
function codeBlock(text: string) {
  const fence = "`".repeat(Math.max(3, ...(text.match(/`+/g) ?? []).map((run) => run.length + 1)));
  return `${fence}\n${text}\n${fence}`;
}

function problemBody(info: Info, f: ProblemFields, logLines: string[]) {
  const log = logLines.join("\n").trim();
  return sections([
    ["What happened", f.what], ["How to make it happen", f.steps], ["What I expected", f.expected],
    ["Version and system", f.withDetails && info.details ? codeBlock(info.details) : ""],
    ["Recent log", log ? codeBlock(log) : ""],
  ]);
}

const ideaBody = (f: IdeaFields) => sections([["The idea", f.idea], ["How it would help", f.why]]);
const ideaTitle = (f: IdeaFields) => `Idea: ${f.title.trim()}`;
const logOf = (info: Info, f: ProblemFields) => (f.withDetails && f.withLog && info.log.trim() ? info.log.trim().split("\n") : []);

/** Cut what you typed only when it alone is too long for a link, and say so in the issue. */
function cutToFit(repo: string, title: string, body: string) {
  const note = "\n\n(The rest didn't fit in the link. Please paste it here.)";
  // half an emoji can't go in a link, so a cut never ends inside one
  const upTo = (end: number) => newIssue(repo, title, body.slice(0, end).replace(/[\uD800-\uDBFF]$/, "") + note);
  let end = body.length;
  while (end > 0 && !fits(upTo(end))) end = Math.floor(end * 0.9);
  return upTo(end);
}

/** The issue link. cut: "log" when only older log lines were left out, "text" when your own words were. */
export function problemLink(info: Info, f: ProblemFields): { link: string; cut: "" | "log" | "text" } {
  const all = logOf(info, f);
  for (let lines = all; ; lines = lines.slice(Math.ceil(lines.length / 6))) {
    const body = problemBody(info, f, lines);
    const link = newIssue(info.repo, f.title, body);
    if (fits(link)) return { link, cut: lines.length < all.length ? "log" : "" };
    if (!lines.length) return { link: cutToFit(info.repo, f.title, body), cut: "text" };
  }
}

export function ideaLink(info: Info, f: IdeaFields): { link: string; cut: "" | "log" | "text" } {
  const link = newIssue(info.repo, ideaTitle(f), ideaBody(f));
  return fits(link) ? { link, cut: "" } : { link: cutToFit(info.repo, ideaTitle(f), ideaBody(f)), cut: "text" };
}

type ProblemFields = { title: string; what: string; steps: string; expected: string; withDetails: boolean; withLog: boolean };
type IdeaFields = { title: string; idea: string; why: string };

const reportText = (kind: Kind, info: Info, p: ProblemFields, i: IdeaFields) =>
  kind === "idea" ? `${ideaTitle(i)}\n\n${ideaBody(i)}` : `${p.title.trim()}\n\n${problemBody(info, p, logOf(info, p))}`;

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast("Copied in full. Paste it into the GitHub issue, or a message to Dixant.", "good");
  } catch {
    toast("Couldn't reach the clipboard. Select the text and press Ctrl+C instead.", "bad");
  }
}

/** The report or idea form. Help opens the report; Suggest a feature opens the idea. */
function useFeedbackForm() {
  const [open, setOpen] = useState<Kind | null>(null);
  const dialog = open ? createPortal(<FeedbackDialog kind={open} onClose={() => setOpen(null)} />, document.body) : null;
  return { setOpen, dialog };
}

/** Help: in the sidebar foot as a nav item that opens the menu. Suggest and Support are items of their own below it. */
export function HelpButton({ inNav = false, active = false, rail = false }: { inNav?: boolean; active?: boolean; rail?: boolean }) {
  const { setOpen, dialog } = useFeedbackForm();
  const shortcuts = useShortcutsDialog();
  const update = useUpdate();
  const checkForUpdates = useCheckForUpdates();
  const newer = Boolean(update.data?.newer);
  const version = update.data?.version || update.data?.latest?.replace(/^v/, "") || "";
  return (
    <div className={inNav ? "help-menu in-nav" : "help-menu"}>
      <Menu>
        {inNav ? (
          <MenuTrigger className={active ? "nav-item is-active" : "nav-item"} aria-label="Help" title={rail ? "Help" : undefined}
            aria-current={active ? "page" : undefined}>
            <Icon name="help" size={20} /><span className="nav-text">Help</span>
          </MenuTrigger>
        ) : <MenuTrigger className="button help-button" aria-label="Help">Help ▾</MenuTrigger>}
        <MenuPopup align={inNav ? "start" : "end"} side={inNav ? "right" : undefined} className="shell-menu" aria-label="Help">
          <MenuItem className="shell-menu-item" onClick={() => go("how")}>
            <span className="shell-menu-title">{NAV.how} <span className="nav-new">New</span></span>
            <small>In-app guide</small>
          </MenuItem>
          <MenuItem className="shell-menu-item" onClick={shortcuts.open}>
            <span className="shell-menu-title">Keyboard shortcuts <Kbd>?</Kbd></span>
            <small>Every key, on one page</small>
          </MenuItem>
          <MenuSeparator />
          <MenuItem className="shell-menu-item" onClick={() => setOpen("problem")}>
            <span>Report a problem</span>
            <small>A form; copy it or continue on GitHub</small>
          </MenuItem>
          <MenuItem className="shell-menu-item" onClick={() => { go("settings", { tab: "updates" }); void checkForUpdates(); }}>
            <span>Check for updates</span>
            <small>{newer ? (version ? `${version} is ready` : "Update ready") : "And what's new in your version"}</small>
          </MenuItem>
        </MenuPopup>
      </Menu>
      {dialog}
      {shortcuts.dialog}
    </div>
  );
}

/** Suggest a feature: in the sidebar foot, so an idea is one press away. */
export function SuggestButton({ rail = false }: { rail?: boolean }) {
  const { setOpen, dialog } = useFeedbackForm();
  return (
    <>
      <button type="button" className="nav-item" aria-haspopup="dialog" aria-label={NAV.suggest} title={rail ? NAV.suggest : undefined}
        onClick={() => setOpen("idea")}>
        <Icon name="suggest" size={20} /><span className="nav-text">{NAV.suggest}</span>
      </button>
      {dialog}
    </>
  );
}

/** Support Pathfinder: the Sponsors page, in your browser. Not shown when brand.ts has no address. */
export function SupportLink({ rail = false }: { rail?: boolean }) {
  const href = safeWebUrl(SUPPORT_URL);
  if (!href) return null;
  return (
    <a className="nav-item" href={href} target="_blank" rel="noopener noreferrer"
      aria-label={`${NAV.support} (opens GitHub Sponsors in your browser)`} title={rail ? NAV.support : undefined}>
      <Icon name="support" size={20} /><span className="nav-text">{NAV.support}</span>
      <span className="nav-text nav-external" aria-hidden="true">↗</span>
    </a>
  );
}

function FeedbackDialog({ kind, onClose }: { kind: Kind; onClose: () => void }) {
  const query = useQuery({ queryKey: ["feedback"], queryFn: () => api<Info>("feedback"), staleTime: 0, retry: false });
  // without the app details (the app couldn't read them) a report still works, just without them
  const info = { ...query, data: query.data ?? (query.isError ? { repo: "PDixant/Pathfinder", details: "", log: "" } : undefined) };
  const [p, setP] = useState<ProblemFields>({ title: "", what: "", steps: "", expected: "", withDetails: false, withLog: false });
  const [i, setI] = useState<IdeaFields>({ title: "", idea: "", why: "" });
  const first = useRef<HTMLInputElement>(null);

  // Focus, Escape, the inert page and focus return are the Modal's job (P0-1).

  const ready = kind === "problem" ? Boolean(p.title.trim() && p.what.trim()) : Boolean(i.title.trim() && i.idea.trim());
  const { link, cut } = useMemo(() => {
    if (!info.data || !ready) return { link: "", cut: "" as const };
    return kind === "problem" ? problemLink(info.data, p) : ideaLink(info.data, i);
  }, [info.data, ready, kind, p, i]);
  const repo = info.data?.repo ?? "PDixant/Pathfinder";

  return (
    <Modal onClose={onClose} labelledBy="feedback-title" className="feedback" initialFocus={first}>
        <h2 id="feedback-title">{kind === "problem" ? "Report a problem" : "Suggest a feature"}</h2>
        <p className="feedback-lede">
          {kind === "problem"
            ? "Tell Dixant what went wrong. It becomes an issue on Pathfinder's GitHub, where you can follow the fix."
            : "Tell Dixant what would make Pathfinder better. Others can give it a thumbs up, so he can see what's most wanted."}
        </p>

        {kind === "problem" ? (
          <div className="feedback-fields">
            <label>In a few words
              <input ref={first} value={p.title} maxLength={120} placeholder="Run stops at 'Finishing up'"
                onChange={(e) => setP({ ...p, title: e.target.value })} />
            </label>
            <label>What happened
              <textarea rows={3} value={p.what} placeholder="What you saw, and any message on screen"
                onChange={(e) => setP({ ...p, what: e.target.value })} />
            </label>
            <label><span>How to make it happen <span className="optional">optional</span></span>
              <textarea rows={3} value={p.steps} placeholder={"1. Open Settings\n2. Press Save\n3. ..."}
                onChange={(e) => setP({ ...p, steps: e.target.value })} />
            </label>
            <label><span>What you expected <span className="optional">optional</span></span>
              <textarea rows={2} value={p.expected} onChange={(e) => setP({ ...p, expected: e.target.value })} />
            </label>
            <label className="check">
              <input type="checkbox" checked={p.withDetails} onChange={(e) => setP({ ...p, withDetails: e.target.checked })} />
              Include Pathfinder's version and my system
            </label>
            <label className="check">
              <input type="checkbox" checked={p.withDetails && p.withLog} disabled={!p.withDetails}
                onChange={(e) => setP({ ...p, withLog: e.target.checked })} />
              Include the last lines of the log
            </label>
            {p.withDetails && info.data && (
              <details className="feedback-preview">
                <summary>See exactly what's included</summary>
                <pre>{[info.data.details, ...logOf(info.data, p)].join("\n")}</pre>
                <p className="hint">Keys, passwords and your user folder's name are taken out. The log can name companies and job titles from your runs.</p>
              </details>
            )}
            <p className="hint feedback-next">
              <Icon name="info" size={16} /><span>Next, GitHub opens in your browser with this filled in. Add screenshots or files there:
              drag them into the box, or paste a screenshot with Ctrl+V (Windows+Shift+S takes one). Then press Submit.
              You need a free GitHub account.</span>
            </p>
          </div>
        ) : (
          <div className="feedback-fields">
            <label>The idea, in a few words
              <input ref={first} value={i.title} maxLength={120} placeholder="Filter jobs by salary"
                onChange={(e) => setI({ ...i, title: e.target.value })} />
            </label>
            <label>What it would do
              <textarea rows={3} value={i.idea} onChange={(e) => setI({ ...i, idea: e.target.value })} />
            </label>
            <label><span>How it would help you <span className="optional">optional</span></span>
              <textarea rows={3} value={i.why} onChange={(e) => setI({ ...i, why: e.target.value })} />
            </label>
            <p className="hint feedback-next">
              <Icon name="info" size={16} /><span>Next, GitHub opens in your browser with this filled in. Press Submit there. You need a
              free GitHub account. Before posting, <External href={`https://github.com/${repo}/issues?q=${encodeURIComponent("is:issue is:open Idea in:title sort:reactions-+1-desc")}`}>
              see what others have asked for</External>: if yours is there, a thumbs up on it counts too.</span>
            </p>
          </div>
        )}

        {cut && (
          <p className="hint" role="status">{cut === "log"
            ? "The log is too long for a link, so its newest lines are included. Copy everything has all of it, if you want to paste it in."
            : "This is too long to send through a link. Press Copy everything first, then paste it into the GitHub issue."}</p>
        )}
        <div className="card-foot feedback-foot">
          {link ? (
            <External href={link} className="button">Continue on GitHub</External>
          ) : (
            <button type="button" className="button" disabled>Continue on GitHub</button>
          )}
          <button type="button" className="button" disabled={!ready || !info.data}
            onClick={() => info.data && copy(reportText(kind, info.data, p, i))}
            title="No GitHub account? Copy it and send it to Dixant another way">
            {cut ? "Copy everything" : "Copy instead"}
          </button>
          <button type="button" className="text-button" onClick={onClose}>Cancel</button>
        </div>
        {info.isError && <p className="hint">Couldn't read the app details. You can still continue; they just won't be included.</p>}
    </Modal>
  );
}
