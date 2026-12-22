# 11. Desktop packaging and updates

No updater, installer or release file was changed. This plan adopts issue #123 and adds what paid customers need.

## 1. Where things stand

| | Today | Evidence |
|---|---|---|
| Windows from source | `.bat`, `.venv`, shortcuts to `pythonw` and `app.py` | `install/install.py:1` |
| Windows package | PyInstaller folder build and an Inno Setup installer, built in CI, unsigned, unpublished | `packaging/pathfinder.spec:1`, `packaging/pathfinder.iss:14-31 (AppId)`, `.github/workflows/windows-candidates.yml:1` |
| macOS and Linux | Source only | `install.sh` |
| Update, source copies | Reviewed, atomic, with rollback and a database backup | `jobwatcher/updates.py:359 (apply)`, `jobwatcher/maintenance.py:599 (maintain)` |
| Update, packaged | Refused on purpose | `jobwatcher/api_system.py:134 (UpdateProblem)` |
| Trust | GitHub over TLS and a Git tree check. No signature of our own | `jobwatcher/updates.py:217 (_check_download)` |

## 2. Keep the current tools

| Tool | Verdict |
|---|---|
| PyInstaller and Inno Setup | **Keep (ADR-16).** Already working in CI |
| Nuitka | No: slower builds, little gain; compiling is not protection |
| Electron | No: replaces a working window and adds a browser engine to patch |
| Tauri | No: the Python server would still have to be bundled |
| MSIX or Microsoft Store | Later. Rules on updates and background programs need study |

Making the app harder to read is not a goal. It is open source.

## 3. Windows

1. Sign `Pathfinder.exe`, `jobwatcher.exe`, bundled native files and `PathfinderSetup.exe`, with timestamps.
2. Use Azure Artifact Signing. Microsoft lists it at about US$10 a month against US$300 to US$500 a year for a standard certificate (S-19). An answer on Microsoft's forum says individual developers in the US and Canada can use it (S-20); that answer was machine-written, so **confirm by applying**. The signature shows the founder's own legal name.
3. Expect a SmartScreen warning at first even when signed. Microsoft says reputation builds over several weeks of downloads (S-19). Tell users in plain words. Do not teach them to turn protection off.
4. Install for the current user without admin rights, as today (`packaging/pathfinder.iss:31 (PrivilegesRequired)`).
5. x64 first. ARM computers run x64 programs through emulation; a native build waits for demand.
6. Submit false positives to antivirus vendors before release day.

## 4. macOS

1. Apple Developer Program, US$99 a year (S-18). Notarization has no extra fee.
2. PyInstaller `.app` with the bundle id `ca.pathfinder.desktop` or similar (choose once), hardened runtime, the fewest entitlements that work, signed inside out with Developer ID.
3. Put it in a `.dmg`, sign, notarize, staple, then test on a Mac that has never seen it, offline.
4. Apple silicon first. Add an Intel build if beta testers need it. Two builds are simpler than one universal build with native Python packages.
5. Check that the Keychain works in the signed app and that the menu-bar icon (`jobwatcher/tray/macos.py`) loads under the hardened runtime.

Linux stays source-only with `install.sh`. A package waits for demand.

## 5. Updates

**First, in M0 (BL-08):** source copies follow the newest **published release** and not the tip of `main`. Tags and `main` are protected, and the release commit must be on `main`. This step adds no signature of our own, because ZIP users have no tool that checks one and the app ships no library for it. This matters now, whether or not anything is ever sold, because today every merge is offered to users (F-05). It must be done by whoever owns the updater work, as its own pull request, with the existing upgrade tests.

**The gap:** copies on v1.10.0 keep following the tip of `main` until their owner installs the new updater. So during the change-over, day-to-day work happens on another branch and `main` moves only when a release is ready. A copy that is already ahead of the newest release waits for the next one and is not moved back.

**Then, in M6:** packaged updates, following issue #123: download only from the reviewed tag; check signature, publisher, hash and version before running anything; back up the database; keep the old version if anything fails.

| Rule | Detail |
|---|---|
| Release description (M6) | A small signed file attached to each release: version, channel, file names, sizes, hashes, oldest version that may update, date |
| Key (M6) | Ed25519, kept offline, public key in the app, a standby key from the start. Checking it needs one more packaged library, such as `cryptography`. Signing is a manual step on every release, a few minutes each |
| No going back | Refuse a version lower than the installed one unless the user picks it by hand |
| Channels | `stable` and `beta`; joining beta is a choice in Settings |
| Security fixes | Free for everyone, signed in or not |
| Files | Nothing new at the top level of the repository (F-21) |
| Hosting | GitHub releases stay the source; object storage may mirror |

## 6. Moving people from source to the installer

This is the easiest place to frighten users, because the two kinds of install look in different folders (F-18).

1. First packaged start: look for an earlier folder using the shortcut record in `.venv/jobwatcher-install.json`, then ask the person to point to it.
2. Show what was found: number of applications, last used date.
3. Copy, never move. Use SQLite's backup for `postings.db` and check the copy.
4. Copy settings, company list, resume files and tailored resumes. Keys are already in the password store under the same name (`jobwatcher/keys.py:21 (SERVICE)`).
5. Record that it was done. Doing it again changes nothing. If it fails, remove the partial copy and leave the old folder alone.
6. Keep the old folder and say where it is.

Uninstalling keeps data unless the person ticks a box that says what will be deleted. Today's uninstaller already keeps it.

## 7. Test list

| Case | Windows | macOS |
|---|---|---|
| Clean computer, standard user | yes | yes |
| Update from each of the last three versions | yes | yes |
| Move from a git copy and from a ZIP copy with real-sized made-up data | yes | yes |
| No internet; internet lost during the update | yes | yes |
| Changed file, wrong publisher, older version, wrong hash | refused | refused |
| Disk full during the database copy | old data intact | old data intact |
| Plan ended | every local feature works | same |
| Uninstall and reinstall | data still there | same |
| Two accounts on one computer | separate data | same |
| Older version opens a newer database | clear message, no damage. Needs a schema version, which does not exist yet (F-20) | same |

Use real Windows and macOS runners and at least one real computer of each. The existing acceptance notes (`docs/testing/native-desktop-acceptance.md:1`) cover the tray and stay in use.

## 8. Needs coordination

- Issue #123 and any open updater branch: the same person should own BL-08 and BL-21.
- Release workflow: needs a protected environment for signing.
- The installer comments that describe a tag build are out of date (F-17).
- Founder only: Apple enrollment, Microsoft identity check, the offline key.
