import {
  AlertDialog, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogPopup, AlertDialogTitle,
} from "../../components/ui/alert-dialog";
import { Button } from "../../components/ui/button";

/** Replaces the browser confirm. Stay is the safe choice; leaving drops the draft. */
export function LeaveDialog({ onStay, onLeave, onSave }: { onStay: () => void; onLeave: () => void; onSave: () => void }) {
  return (
    <AlertDialog open onOpenChange={(open) => { if (!open) onStay(); }}>
      <AlertDialogPopup>
        <AlertDialogHeader>
          <AlertDialogTitle>Leave without saving?</AlertDialogTitle>
          <AlertDialogDescription>Changes to my_settings.toml are still on this page. Save them, or leave and drop them.</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <Button type="button" variant="outline" onClick={onStay}>Keep editing</Button>
          <Button type="button" onClick={onSave}>Save and leave</Button>
          <Button type="button" variant="destructive-outline" onClick={onLeave}>Leave without saving</Button>
        </AlertDialogFooter>
      </AlertDialogPopup>
    </AlertDialog>
  );
}
