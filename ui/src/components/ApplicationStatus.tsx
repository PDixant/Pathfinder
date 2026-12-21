import { useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./bits";

export const APPLICATION_STATUSES = ["New", "Interested", "Applied", "Interviewing", "Offer", "Rejected", "Skipped", "Old"];
const APPLICATION_HISTORY = new Set(["Applied", "Interviewing", "Offer", "Rejected"]);

export const isApplication = (status: string, applied?: string | null, recorded?: boolean) =>
  APPLICATION_HISTORY.has(status) || (status !== "New" && Boolean(applied || recorded));

const STAGE: Record<string, string> = {
  New: "is-new",
  Interested: "is-interested",
  Applied: "is-applied",
  Interviewing: "is-applied",
  Offer: "is-applied",
  Rejected: "is-rejected",
  Skipped: "is-skipped",
  Old: "is-old",
};

/** Other stages, then New last, so a move menu opens on the next stage rather than on clearing. */
function stageOptions(choices: string[], current: string) {
  // Interested comes before applying, so an application never moves back to it (08 transitions table).
  const next = choices.filter((choice) => choice !== current && choice !== "New"
    && !(choice === "Interested" && APPLICATION_HISTORY.has(current)));
  if (current !== "New" && choices.includes("New")) next.push("New");
  return next;
}

export function ApplicationStatus({ title, status, choices = APPLICATION_STATUSES, onChange, variant = "menu", reveal = false }: {
  title: string; status: string; choices?: string[]; onChange: (status: string) => void;
  /** menu: Pipeline cards, one stage control that opens Move. triage: Jobs rows, quiet stage until hover or focus. */
  variant?: "menu" | "triage";
  /** triage actions stay visible (Jobs rows and the side inspector). */
  reveal?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const label = useId();
  const current = status || "New";
  const options = stageOptions(choices, current);
  const stage = STAGE[current] ?? "";
  const appliedOn = current === "Applied";
  const skippedOn = current === "Skipped";
  const interestedOn = current === "Interested";
  // Dec 2026 redesign (08 §3.2): Interested, Applied and Skip are the only row decisions. A decided row shows its
  // pill, which moves it back to review; Interested still offers Applied and Skip. Later stages use Move.
  const showHoverToggles = current === "New" || current === "Old";

  useLayoutEffect(() => {
    if (!open || !trigger.current || !panel.current) return;
    const anchor = trigger.current;
    const list = panel.current;
    // Place once when opened. Do not close (or re-place) on scroll: a click/scroll-into-view
    // would detach the menu mid-choice, and live run updates already churn layout.
    const bounds = anchor.getBoundingClientRect();
    const left = Math.max(8, Math.min(bounds.right - list.offsetWidth, window.innerWidth - list.offsetWidth - 8));
    const below = bounds.bottom + 5;
    const top = below + list.offsetHeight <= window.innerHeight - 8 ? below : Math.max(8, bounds.top - list.offsetHeight - 5);
    list.style.left = `${left}px`;
    list.style.top = `${top}px`;
    list.querySelector("button")?.focus({ preventScroll: true });
    const closeOutside = (event: PointerEvent) => {
      if (!list.contains(event.target as Node) && !anchor.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", closeOutside);
    return () => {
      window.removeEventListener("pointerdown", closeOutside);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  };
  // Close on outside pointerdown / Escape only. Blur-close detaches the portal when a live run
  // re-renders the jobs table (focus briefly goes to body with relatedTarget null), which breaks
  // mid-choice keyboard and click confirms in browser_gate.
  const menu = open && createPortal(
    <div ref={panel} id={label} className="application-status-popover" role="group" aria-label={`Status choices for ${title}`}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          e.preventDefault();
          close();
        } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          const items = [...e.currentTarget.querySelectorAll("button")];
          const index = items.indexOf(e.target as HTMLButtonElement);
          items[(index + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
        }
      }}>
      {options.map((choice) => <button key={choice} type="button" className="menu-item"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          close();
          onChange(choice);
        }}>{choice}</button>)}
    </div>, document.body);

  const move = (
    <button ref={trigger} type="button" className="status-action"
      aria-label={`Move: change status for ${title} (currently ${current})`}
      aria-expanded={open} aria-controls={open ? label : undefined} title="Move"
      onClick={() => setOpen(!open)}>
      <span className="status-action-label">Move</span> <Icon name="down" />
    </button>
  );

  if (variant === "menu") {
    return (
      <span className="application-status">
        <button ref={trigger} type="button" className={`status-menu ${stage}`}
          aria-label={`Change status for ${title} (currently ${current})`}
          aria-expanded={open} aria-controls={open ? label : undefined}
          onClick={() => setOpen(!open)}>
          <span>{current}</span>
          <Icon name="down" />
        </button>
        {menu}
      </span>
    );
  }

  return (
    <span className={`application-status status-triage ${current === "New" ? "is-new" : ""} ${open ? "is-open" : ""} ${reveal ? "is-revealed" : ""}`}>
      {appliedOn || skippedOn || interestedOn ? (
        <button type="button" className={`status-badge ${stage}`}
          title={`${interestedOn ? "Interested (I)" : appliedOn ? "Applied (A)" : "Skip (S)"}. Click to move back to review (U)`}
          aria-pressed="true" aria-label={skippedOn ? `${current}, skip ${title}` : `${current}, ${title}`}
          onClick={() => onChange("New")}>{current}</button>
      ) : (
        <span className={`status-badge ${stage}`}>{current}</span>
      )}
      <span className="status-actions">
        {(showHoverToggles || reveal) && !appliedOn && !skippedOn && !interestedOn && APPLICATION_HISTORY.has(current) === false && (
          <button type="button" className="status-action is-interested" title="Interested (I)" aria-pressed={interestedOn}
            aria-label={`Interested, ${title}`} onClick={() => onChange("Interested")}>Interested</button>
        )}
        {(showHoverToggles || reveal || interestedOn) && !appliedOn && !skippedOn && !APPLICATION_HISTORY.has(current) && (
          <button type="button" className="status-action" title="Applied (A)" aria-pressed={appliedOn}
            aria-label={`Applied, ${title}`} onClick={() => onChange("Applied")}>Applied</button>
        )}
        {(showHoverToggles || reveal || interestedOn) && !appliedOn && !skippedOn && !APPLICATION_HISTORY.has(current) && (
          <button type="button" className="status-action is-skip" title="Skip (S)" aria-pressed={skippedOn}
            aria-label={`Skip ${title}`} onClick={() => onChange("Skipped")}>Skip</button>
        )}
        {reveal && (appliedOn || skippedOn || interestedOn) && (
          <button type="button" className="text-button status-undo" onClick={() => onChange("New")}>Undo</button>
        )}
        {move}
        {menu}
      </span>
    </span>
  );
}
