import { useEffect, useRef } from "react";
import { logOpen, type Job, type JobEdit } from "../../api";
import { shortcutBlocked } from "../../components/focus";
import { justInterested } from "../../queries";
import { go } from "../../router";
import { openWebUrl } from "../../weblinks";

const typingTarget = (target: EventTarget | null) => {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
};

/** J/K move the row cursor without a prior click. A/S/O and / no-op while an input is focused. */
export function useJobsKeyboard({ label, jobs, selected, onPeek, onEdit, search }: {
  label: string; jobs: Job[]; selected: string | null; onPeek: (key: string) => void;
  onEdit: (key: string, changes: JobEdit) => void; search: { current: HTMLInputElement | null };
}) {
  const latest = useRef({ label, jobs, selected, onPeek, onEdit });
  latest.current = { label, jobs, selected, onPeek, onEdit };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (shortcutBlocked(e) || typingTarget(e.target)) return; // B2: typing, IME, modifiers, menus, popovers, dialogs
      const target = e.target instanceof HTMLElement ? e.target : null;
      const now = latest.current;
      if (e.key === "/") {
        e.preventDefault();
        search.current?.focus();
        return;
      }
      if (e.key === "p" || e.key === "P") {
        const key = justInterested();
        if (!key) return;
        e.preventDefault();
        go("applications", { view: "list", group: "interested", job: key });
        return;
      }
      if (e.key === "j" || e.key === "J" || e.key === "k" || e.key === "K") {
        const table = document.querySelector(`table[aria-label="${CSS.escape(now.label)}"]`);
        const rows = table ? [...table.querySelectorAll<HTMLElement>("tbody tr[tabindex]")] : [];
        if (!rows.length) return;
        const active = target?.closest<HTMLElement>("tr[tabindex]");
        const activeIndex = active ? rows.indexOf(active) : -1;
        e.preventDefault();
        const down = e.key === "j" || e.key === "J";
        const from = activeIndex >= 0 ? activeIndex : rows.findIndex((row) => row.getAttribute("data-key") === now.selected);
        const next = from < 0 ? (down ? 0 : rows.length - 1) : Math.max(0, Math.min(rows.length - 1, from + (down ? 1 : -1)));
        rows[next]?.focus();
        return;
      }
      const active = target?.closest<HTMLElement>("tr[tabindex]");
      const currentKey = active?.getAttribute("data-key") || now.selected;
      if (currentKey == null) return;
      const job = now.jobs.find((item) => item.key === currentKey);
      if (!job) return;
      if (e.key === "Enter" || e.key === " ") {
        if (!active || (target !== active && target?.closest("a, button, input, select, textarea, label"))) return;
        e.preventDefault();
        now.onPeek(job.key);
        return;
      }
      // 08 §7 keys. I, A and S decide; pressing the same key again, or U, moves it back to review.
      const undecided = job.status === "New" || job.status === "Old";
      if (e.key === "i" || e.key === "I") {
        if (!undecided && job.status !== "Interested") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Interested" ? "New" : "Interested" });
        return;
      }
      if (e.key === "a" || e.key === "A") {
        if (!undecided && job.status !== "Interested" && job.status !== "Applied" && job.status !== "Skipped") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Applied" ? "New" : "Applied" });
        return;
      }
      if (e.key === "s" || e.key === "S") {
        if (!undecided && job.status !== "Interested" && job.status !== "Skipped") return;
        e.preventDefault();
        now.onEdit(job.key, { status: job.status === "Skipped" ? "New" : "Skipped" });
        return;
      }
      if (e.key === "u" || e.key === "U") {
        if (job.status !== "Interested" && job.status !== "Skipped" && job.status !== "Applied") return;
        e.preventDefault();
        now.onEdit(job.key, { status: "New" });
        return;
      }
      if (e.key === "o" || e.key === "O") {
        e.preventDefault();
        logOpen(job.key, "keyboard");
        openWebUrl(job.url);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [search]);
}
