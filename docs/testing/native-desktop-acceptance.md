# Native desktop acceptance: tray, menu bar and the pystray/Pillow cleanup

CI already runs the tray on real Windows and macOS (`tray-native`). These checks cover what CI cannot see: a person
using the icon on a real desktop, and an update of a real install. About 15 minutes per computer. Use a test data
folder so your own jobs and settings are never touched:

- Windows (PowerShell): `$env:JOBWATCHER_HOME = "$env:TEMP\pathfinder-acceptance"`
- macOS (Terminal): `export JOBWATCHER_HOME="$TMPDIR/pathfinder-acceptance"`

Start Pathfinder from that same window (`pathfinder`), so it uses the test folder. Note any step that fails, with a
screenshot.

## 1. Windows tray (Windows 10 or 11)

1. Start Pathfinder. A Pathfinder icon appears by the clock (it may be under the ^ overflow arrow).
2. Hover over the icon: the tooltip says Pathfinder.
3. Right-click the icon. The menu shows **Open Pathfinder** (bold), **Run now**, **Pause automatic runs**, a
   divider and **Quit**.
4. Close the window with X. The window disappears, the icon stays, and a notification says Pathfinder is still
   running and to right-click the icon by the clock. Close and reopen once more: the notification does not repeat.
5. Double-click the icon: the window comes back to the front. **Open Pathfinder** in the menu does the same.
6. **Pause automatic runs**: reopen the menu and the item has a check mark; Settings shows automatic runs paused.
   Click it again: the check mark goes away.
7. **Run now**: a run starts (the window shows it). While it runs, **Run now** again shows a notification that a run
   is already going.
8. **Quit**: the window and the icon both disappear, and no `python`/`pythonw` Pathfinder process is left in Task
   Manager. The icon must not linger after you move the mouse over where it was.
9. Settings › keep running in the tray off, restart Pathfinder: no icon, and closing the window quits.

## 2. macOS menu bar (macOS 13 or later)

1. Start Pathfinder. A Pathfinder icon appears in the menu bar at the top right.
2. Click the icon: the same menu as Windows (**Open Pathfinder**, **Run now**, **Pause automatic runs**, **Quit**).
3. Close the window with the red button. The window goes, the menu-bar icon stays, and the icon's tooltip says
   Pathfinder is still running. (macOS shows no notification banner for this; that is expected.)
4. **Open Pathfinder** brings the window back to the front.
5. **Pause automatic runs** shows a check mark when on; clicking again clears it.
6. **Run now** starts a run; a second **Run now** while it runs puts "A run is already going" in the tooltip.
7. **Quit**: the window and the menu-bar icon both disappear and the Dock icon goes.
8. With dark and light menu bars (System Settings › Appearance), the icon stays visible.

## 3. Updating a real install (both systems)

This checks that the tray and the cleanup of the old pystray and Pillow packages do not get in the way of updates.
Use a spare copy of Pathfinder, not the one with your data, installed from a version before the native tray
(for example the commit before PR #119) with **Install Pathfinder**.

1. In that copy's folder, check the old packages are there:
   - Windows: `.venv\Scripts\python -m pip show pystray Pillow`
   - macOS: `.venv/bin/python -m pip show pystray Pillow`
   Both are listed.
2. Open Pathfinder, leave the window open, and update from Settings › Updates to the version with the native tray.
   Pathfinder closes and opens again on its own.
3. The tray icon (Windows) or menu-bar icon (macOS) appears exactly once. There is no second icon and no leftover
   old one.
4. The app works: Jobs and Settings open, and **Run now** works from the icon.
5. Look at the old packages again (step 1):
   - macOS: both are gone. `job_watcher.log` in the data folder (`pathfinder folder` shows where it is)
     says "Removed packages Pathfinder no longer uses".
   - Windows: they may still be there, because Windows keeps Pillow's files locked while Pathfinder runs. The log
     says to double-click Install Pathfinder once. Do that, with Pathfinder closed, and check again: both are gone.
6. Not removed on purpose (either system). Each should keep both packages and print the reason with the uninstall
   command:
   - `pip install tabulate` into the same `.venv` first (an environment shared with something else).
   - Or `pip install Pillow` by name (a package you installed yourself).
7. Update or reinstall a second time. Nothing more is removed, nothing fails, and the icon still appears once.

If anything in section 3 fails, run **Install Pathfinder** again. It repairs the environment, and your data folder
is not touched.

## 4. Update now on a real desktop (both systems)

CI already updates a real v1.10.0 install with v1.10.0's own Update code (`upgrade-from-published`). This section
checks what CI can't see. Use the spare v1.10.0 copy from section 3.

1. Open that copy and click **Update now**.
   - The window closes.
   - Within a few seconds a small **Finishing the update…** window appears. Its message changes as it goes
     (backing up, installing, removing, checking).
   - Then Pathfinder opens on the new version, once. There is no second window and no second tray or menu-bar icon.
2. You never see a terminal, a password prompt or a request to reinstall.
3. In the data folder (`pathfinder folder`):
   - `backups/` has a `postings-before-update-<date>.db` file;
   - `update_maintenance.log` ends with "Update finished.";
   - your settings, jobs and notes are all there in the app.
4. Check the old packages as in section 3, step 1. On Windows and macOS both are gone, with no Install Pathfinder
   needed.
5. **Windows only:** set the `.jobwatcher-update-pending` marker again
   (`echo {} > .jobwatcher-update-pending` in the copy's folder). Start Pathfinder by typing `pathfinder` in a new
   PowerShell window. It should hand over and open normally, and the log should show a second "Update finished.".
6. **A failure is explained, not hidden:** turn off Wi-Fi. In the copy's folder create both
   `.jobwatcher-update-pending` and `.jobwatcher-update-packages` (each containing `{}`), so packages are installed
   again. Then open Pathfinder.
   - It either opens (the update is retried next time) or shows a message saying why.
   - Turn Wi-Fi back on and open it again: the log says "Update finished.".
