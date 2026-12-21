import { Dialog } from "@base-ui/react/dialog";
import type { ReactNode, RefObject } from "react";

/** Phase 2 P0-1 (A-01): one modal pattern for Pathfinder's own dialogs.
 *  Base UI does the APG dialog contract: focus moves inside and stays there (Tab and Shift+Tab), the page behind is
 *  inert and cannot be clicked, Escape closes the top dialog only (nested dialogs work), and focus goes back to the
 *  control that opened it. The markup keeps Pathfinder's own `.scrim` and `.modal` classes, so it looks as before.
 *  `role` is "alertdialog" for a question the person must answer. */
export function Modal({ open = true, onClose, labelledBy, describedBy, className, role = "dialog", initialFocus, dismissible = true, children }: {
  open?: boolean;
  onClose: () => void;
  labelledBy: string;
  describedBy?: string;
  className?: string;
  role?: "dialog" | "alertdialog";
  initialFocus?: RefObject<HTMLElement | null>;
  /** false: a click outside does nothing (Escape and the dialog's own buttons still close it). */
  dismissible?: boolean;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open={open} modal disablePointerDismissal={!dismissible} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Dialog.Portal>
        <Dialog.Viewport className="scrim">
          <Dialog.Popup className={className ? `modal ${className}` : "modal"} role={role} aria-modal="true" aria-labelledby={labelledBy}
            aria-describedby={describedBy}
            initialFocus={initialFocus}>
            {children}
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
