# Signed updates for the packaged Windows app

Status: built and **off**. `jobwatcher/assets/update_trust.json` trusts no key, so the installer and portable app only show release
notes, as before. Turning it on is the owner's decision (see [Before turning it on](#before-turning-it-on)). Issue #123.

This covers `PathfinderSetup.exe` and `PathfinderPortable.zip` only. Git clones and ZIP downloads update
from source, as [Branches and releases](../BRANCHING_AND_RELEASE_STRATEGY.md) describes.

## What it proves, and what it doesn't

| | Answers | How | Cost |
|---|---|---|---|
| **This: update signature** | Did the owner of the update key make exactly this file, for this channel and kind of computer? | Ed25519, checked by Pathfinder before it unpacks or runs anything | none |
| **Authenticode** | Does Windows know who published this program? | A code-signing certificate, checked by Windows | a paid certificate, or a signing service |
| **SmartScreen reputation** | Has Microsoft seen this file or publisher enough? | Microsoft decides | time, and usually Authenticode |

A signed update does **not** make Windows trust the publisher. SmartScreen, Smart App Control and antivirus programs may still warn
about or stop Pathfinder. Pathfinder never turns them off, works around them or tells you to.

It protects against a changed or swapped release file, a taken-over GitHub release, an old release offered again, and a release meant
for another channel or computer. It does not protect against someone who has the private key, or against other software already
running as you on your computer, which can change Pathfinder directly.

## How an update is checked

A release carries `update.json` and `update.json.sig` beside its files. `update.json` names the app, channel, version, system, issue
and expiry dates, and the name, size and SHA-256 of each file. The signature covers a fixed prefix and the exact bytes of that file.

In this order, and anything that fails stops it with nothing changed:
1. The signature, against the public keys this build carries. Keys are never downloaded.
2. What it says: right app, channel, Windows and x64, newer than this copy, not expired, and not older than one already seen.
3. The download: https and GitHub hosts only, never more bytes than signed, enough disk space.
4. Size and SHA-256 of what arrived.
5. Room for everything it unpacks and copies, counted from the unpacked sizes. Then a backup of the job database, checked.

Then Pathfinder closes, and a helper does the rest. The helper runs from outside the app's folder, so it doesn't matter that the
folder moves:

| | Portable | Installed |
|---|---|---|
| The helper is | the new version, unpacked in `.pathfinder-update-<id>` beside the app | a copy of the version you have, in `<data>/.app_window/packaged-update/<id>` |
| Checked right before it runs | every file, against the signed ZIP | every file, against the running copy; the installer, against its signature |
| It then | copies the new files, checks the copy, and swaps two folders by renaming | runs the installer for this user, in the same folder, for at most 20 minutes |
| If that fails | the old folder is renamed back | every file of the old version is compared, and put back if it changed |

It never asks for administrator rights: a copy in a folder you can't change says so and stops. A portable folder with files of your own
in it, or a data folder inside the app's folder, also stops before anything changes.

## Knowing that the new version works

The new version says so itself, once its local server answers and it has opened your job database. If it closes with an error before
that, the helper puts the previous version back and opens it. The previous version is removed only when the new one has worked, been
closed, and worked again. Pathfinder removes only folders it made for that update: each has a random id in its name and a marker file
with the same id inside. Any other folder is left alone, whatever its name.

**Your jobs after going back.** The new version may have opened your database already. Pathfinder only adds tables and columns, so the
version before can read it. It is never replaced by the backup, because that would lose what you did since. The Updates page says where
the backup is.

**Your paid searches and credits after going back.** `.app_window/paid.db` has the count, and versions before it read a copy in
`job_watcher_state.json`. A new version pays for nothing until it is healthy (`paid._update_on_trial`), and the helper only puts the
previous version back before that. So going back by itself never leaves the previous version with a count that is too low. When you go
back by hand, also with `Put Pathfinder back.cmd`, check the copy first: see "Going back to an older version" in the
[guide](../GUIDE.md#going-back-to-an-older-version). Source updates are undone only while they hold the run lock, before any new code runs.

## If it stops in the middle

A journal, `<data>/.app_window/packaged-update.json`, says how far it got. The next start reads it, says in **Settings > Updates** what
happened, and cleans up.

| It stopped | What you find | What to do |
|---|---|---|
| Before the swap or the installer | The version you had | Nothing. Try again |
| Portable, between the two renames | No Pathfinder folder. This is a moment, but a power cut can hit it | Open `Put Pathfinder back.cmd` in the `.pathfinder-update-...` folder beside where it was |
| After the swap | The new version | Nothing |
| While the installer was replacing files | Maybe a mix | Run `PathfinderSetup.exe` from the release page, or `Put Pathfinder back.cmd` in `<data>/.app_window/packaged-update/<id>`. The installer's log is one folder up |

`Put Pathfinder back.cmd` uses only Windows' own commands, so it works when no copy of Pathfinder does. Nothing starts by itself after a
restart of the computer.

**What this can't do.** Someone who can already run programs as you can change these files between the last check and the start a moment
later. After the installer's old files are put back, Windows' list of installed apps can show the newer version number until the next
update.

## The key

`packaging/sign_update.py` makes the key, signs and checks. It runs on the owner's computer, not in CI, so no secret is stored in
GitHub.

- **Make:** `python packaging/sign_update.py keygen <a path outside this folder>`. It asks for a password and prints the public half.
  Keep the key file and password apart, with one copy offline. If every copy is lost, nobody can sign for the copies already out: they
  have to be updated by hand once.
- **Sign:** `python packaging/sign_update.py sign --key <path> --version X.Y.Z --files <folder>`, then `check --files <folder>`.
- **Change keys:** add the new public key beside the old one and release that, signed with the old key. Sign with both (`--key` twice)
  until the copies you care about have the new one. Then take out the old one.
- **A stolen key:** put its id in `revoked`, add a new key, and publish that release. Copies already out still trust the stolen key
  until they install it, and there is no way to reach them other than telling people. Take down any release you didn't make.
- **Expiry:** a description lasts a year. Sign the latest release again (same files) before then.

## Where the files come from

The repository and its releases are public, so nobody needs a GitHub login and no token is in the app. `releases/latest/download/update.json`
is the newest release that is neither a draft nor a prerelease. Until a release has that file, every check says so and changes nothing.

If the repository ever becomes private, its release files stop being downloadable without a login and updates stop. The simplest free
answer then is a second, public repository that has only releases, with `source` pointing to it. Never put a token in the app.

## Beta

Pathfinder Beta uses the same code with its own names, key and releases. It is off until `update_trust_beta.json` has a key.

- **Finding a release:** GitHub's list of releases; only published prereleases tagged `beta-vX.Y.Z-N` that carry `update.json` and its
  signature. `N` is the installer workflow's run number. The signed version is `X.Y.Z.N` and has to match the tag. The list is not
  trusted; the signature is. The stable release is never asked for, and stable never takes a beta: the tags, channel, keys and file
  names all differ.
- **A build knows its number** from `jobwatcher/assets/build.json`, which the workflow writes. A local build is build 0.

### Beta keys and releases, in Windows Command Prompt

Make one key, once. Stable gets a different one. Don't use a folder that OneDrive or another service syncs.
```
cd /d C:\path\to\Pathfinder
git switch prod-beta
python -m pip install cryptography
mkdir C:\Keys
python packaging\sign_update.py keygen C:\Keys\pathfinder-beta.pem --channel beta
```
Put the printed public half in `jobwatcher\assets\update_trust_beta.json` under `"keys"`, in a pull request of its own.

Back it up to a drive you keep unplugged, with the password written down somewhere else:
```
copy C:\Keys\pathfinder-beta.pem E:\pathfinder-beta.pem
certutil -hashfile C:\Keys\pathfinder-beta.pem SHA256
certutil -hashfile E:\pathfinder-beta.pem SHA256
```
The two hashes must be the same.

Sign a build. Download the workflow's Windows artifact into an empty folder; `57` is its run number:
```
python packaging\sign_update.py sign --key C:\Keys\pathfinder-beta.pem --version 1.10.0.57 --channel beta --files C:\release\beta-57
python packaging\sign_update.py check --files C:\release\beta-57 --channel beta
```
Publishing is a separate, manual decision: a **prerelease** tagged `beta-v1.10.0-57` with `PathfinderBetaSetup-unsigned.exe`,
`PathfinderBetaPortable.zip`, `update.json` and `update.json.sig`.

Change keys: make `pathfinder-beta-2.pem`, add its public half beside the old one, then sign with both until the copies you care about
have it:
```
python packaging\sign_update.py sign --key C:\Keys\pathfinder-beta.pem --key C:\Keys\pathfinder-beta-2.pem --version 1.10.0.58 --channel beta --files C:\release\beta-58
```
A stolen or lost key: see "The key" above.

The channel `test` reads from `127.0.0.1` only and is used by the check below, which on `prod-beta` builds and updates the beta.

## What is tested

- `tests/test_packaged_updates.py`, on every system, with pretend programs: each refusal above, files changed after the check, an
  update that stops dead at eleven points (the helper is a real process that ends there), going back, and folders that aren't ours.
- `.github/workflows/packaged-update.yml`, on Windows Server 2022: builds three real versions that trust a key made for that run, installs
  the older one, and updates it through the running app, for the installer and the portable ZIP. A changed file, a file held open by
  another program, a new version that ends with an error as it opens, a missing app folder and `Put Pathfinder back.cmd`, folder names with spaces and other alphabets, and your data.

Not tested: a real power cut (the check above takes the folder away while the app is closed, which is only like one), and everything in
the list below.

## By hand, on Windows 10 and on Windows 11

With a standard account, SmartScreen and antivirus on, for the installer and the portable app:

1. Update from a folder with a space and an accent in its name. Check a changed setting, a tracked job with a note, a resume and a saved key.
2. Read every Windows or antivirus message and write it down. Don't turn anything off.
3. Open a file of the app in another program during the update.
4. Turn the computer off while it says it is updating. Start it, open Pathfinder, and read **Settings > Updates**.
5. Press Cancel in the installer.
6. Fill the disk until less than 500 MB is free, then update.
7. Update with the tray icon on, and with a run going.
8. Install in a folder that needs administrator rights, and check that updating says no and asks for nothing.

## Before turning it on

1. Do the list above. Merging this code, publishing a release and trusting a key are three separate steps, and only the last one turns
   this on.
2. Decide about Authenticode. Issue #123 asked for it before in-app installation is offered to everyone. This work doesn't include it.
3. Make the key, and add its public half to `update_trust.json` in a pull request of its own.
4. Release that version by hand. Copies from before it carry no key, so they are updated by hand once.
5. Sign and upload the two Windows files, `update.json` and `update.json.sig` with **every** release after that. The release workflow
   publishes source only and adds none of them. Until they are on the newest release, installed copies are told that the update
   couldn't be downloaded, and nothing changes.

To turn it off again, release a version whose `keys` is empty. To stop offering one update, remove `update.json` from that release.
