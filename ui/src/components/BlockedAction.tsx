import { type ReactNode, useState } from "react";
import { Popover, PopoverPopup, PopoverTrigger } from "./ui/popover";

/** A row action that stays visible when setup is missing. The card names what to add. */
export function BlockedAction({ blocked, pending, label, reason, actionLabel, onAction, onClick, children, className }: {
  blocked: boolean;
  pending?: boolean;
  label: string;
  reason: string;
  actionLabel: string;
  onAction: () => void;
  onClick: () => void;
  children: ReactNode;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  if (!blocked) {
    return (
      <button type="button" disabled={pending} className={className} onClick={(e) => { e.stopPropagation(); onClick(); }}>
        {children}
      </button>
    );
  }
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        className={`${className ?? ""} is-blocked`}
        aria-label={label}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </PopoverTrigger>
      <PopoverPopup className="blocked-card" align="end">
        <p className="blocked-title">{reason}</p>
        <p className="hint">{label}</p>
        <div className="blocked-actions">
          <button type="button" className="button small primary" onClick={() => { setOpen(false); onAction(); }}>{actionLabel}</button>
          <button type="button" className="text-button" onClick={() => setOpen(false)}>Not now</button>
        </div>
      </PopoverPopup>
    </Popover>
  );
}
