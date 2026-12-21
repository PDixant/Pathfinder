import { useEffect, useRef, useState } from "react";
import { Modal } from "./Modal";
import { Button } from "./ui/button";
import { Kbd } from "./ui/kbd";

/** Phase 2 UX (H-11, A-07): the keyboard shortcuts that exist today, in one place. Opened from Help or with "?".
 *  This lists keys only; it is not a command palette. Keep it in step with useJobsKeyboard (screens/jobs/Matches.tsx)
 *  and the Settings handlers. */
const GROUPS: { title: string; note?: string; keys: [string[], string][] }[] = [
  {
    title: "Jobs and the Applications list",
    note: "When focus is on the list, not in a text box.",
    keys: [
      [["J"], "Next job"],
      [["K"], "Previous job"],
      [["Enter"], "Open the selected job's details"],
      [["Esc"], "Close the details"],
      [["I"], "Interested"],
      [["A"], "Applied"],
      [["S"], "Skip"],
      [["U"], "Undo the last decision, or move the job back to review"],
      [["O"], "Open the posting"],
      [["P"], "Prepare now, right after Interested"],
      [["/"], "Search this list"],
    ],
  },
  {
    title: "Search setup and Settings",
    keys: [
      [["/"], "Search every setting"],
      [["Ctrl", "S"], "Save changes (⌘ S on a Mac)"],
    ],
  },
  {
    title: "Anywhere",
    keys: [
      [["?"], "Show these shortcuts"],
      [["Esc"], "Close a dialog or menu"],
    ],
  },
];

export function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  return (
    <Modal onClose={onClose} labelledBy="shortcuts-title" className="shortcuts">
      <h2 id="shortcuts-title">Keyboard shortcuts</h2>
      <p className="hint">Single letters work when focus is not in a text box. Every one of these also has a button.</p>
      {GROUPS.map((g) => (
        <section key={g.title} className="shortcuts-group" aria-labelledby={`sc-${g.title}`}>
          <h3 id={`sc-${g.title}`}>{g.title}</h3>
          {g.note && <p className="hint">{g.note}</p>}
          <dl>
            {g.keys.map(([keys, what]) => (
              <div key={`${keys.join("+")}-${what}`} className="shortcut-row">
                <dt>{keys.map((k, i) => <span key={k}>{i > 0 && <span aria-hidden="true"> </span>}<Kbd>{k}</Kbd></span>)}</dt>
                <dd>{what}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      <div className="card-foot">
        <Button type="button" onClick={onClose}>Close</Button>
      </div>
    </Modal>
  );
}

/** "?" opens the list anywhere, unless you are typing or another dialog is open. */
export function useShortcutsDialog() {
  const [open, setOpen] = useState(false);
  const openRef = useRef(open);
  openRef.current = open;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "?" || e.metaKey || e.ctrlKey || e.altKey || openRef.current) return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT" || target.isContentEditable)) return;
      if (document.querySelector("[aria-modal='true'], [role='menu']")) return;
      e.preventDefault();
      setOpen(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return { open: () => setOpen(true), dialog: open ? <ShortcutsDialog onClose={() => setOpen(false)} /> : null };
}
