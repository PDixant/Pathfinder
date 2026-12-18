import { useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./bits";

export const APPLICATION_STATUSES = ["New", "Applied", "Interviewing", "Offer", "Rejected", "Skipped"];
const APPLICATION_HISTORY = new Set(["Applied", "Interviewing", "Offer", "Rejected"]);

export const isApplication = (status: string, applied?: string | null, recorded?: boolean) =>
  APPLICATION_HISTORY.has(status) || (status !== "New" && Boolean(applied || recorded));

export function ApplicationStatus({ title, status, choices = APPLICATION_STATUSES, onChange }: {
  title: string; status: string; choices?: string[]; onChange: (status: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const label = useId();
  const current = status || "New";
  const appliedOn = current !== "New";
  const atApplied = current === "Applied";
  const options = choices.filter((choice) => choice !== current && choice !== "New");

  useLayoutEffect(() => {
    if (!open || !trigger.current || !panel.current) return;
    const anchor = trigger.current;
    const list = panel.current;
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
    const closeMoved = () => setOpen(false);
    window.addEventListener("pointerdown", closeOutside);
    window.addEventListener("resize", closeMoved);
    window.addEventListener("scroll", closeMoved, true);
    return () => {
      window.removeEventListener("pointerdown", closeOutside);
      window.removeEventListener("resize", closeMoved);
      window.removeEventListener("scroll", closeMoved, true);
    };
  }, [open]);

  const close = () => {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  };
  return (
    <span className="application-status">
      <button type="button" className="status-pill status-applied-toggle" aria-pressed={appliedOn}
        aria-label={appliedOn ? `Mark ${title} as not applied` : `Mark ${title} as applied`}
        title={appliedOn ? "Clear application tracking and return to New" : "Record an application you've already submitted"}
        onClick={() => onChange(appliedOn ? "New" : "Applied")}>
        {appliedOn && <Icon name="check" />}
        {appliedOn ? "Applied" : "Mark applied"}
      </button>
      {appliedOn ? (
        <>
          <button ref={trigger} type="button"
            className={`status-pill status-stage${atApplied ? " more" : ""}`}
            aria-label={`Change status for ${title} (currently ${current})`}
            aria-expanded={open} aria-controls={open ? label : undefined}
            onClick={() => setOpen(!open)}>
            {atApplied ? null : <span>{current}</span>}
            <Icon name="down" />
          </button>
          {open && createPortal(
            <div ref={panel} id={label} className="application-status-popover" role="group" aria-label={`Status choices for ${title}`}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.stopPropagation();
                  close();
                } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                  e.preventDefault();
                  const items = [...e.currentTarget.querySelectorAll("button")];
                  const index = items.indexOf(e.target as HTMLButtonElement);
                  items[(index + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
                }
              }}
              onBlur={(e) => { if (e.relatedTarget !== trigger.current && !e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
              {options.map((choice) => <button key={choice} type="button" className="menu-item" onClick={() => {
                close();
                onChange(choice);
              }}>{choice}</button>)}
            </div>, document.body)}
        </>
      ) : null}
    </span>
  );
}