# Signed updates for the packaged Windows app

Status: built and **off**. `jobwatcher/assets/update_trust.json` trusts no key, so the installer and portable app only show release
notes, as before. Turning it on is the owner's decision (see [Before turning it on](#before-turning-it-on)). Issue #123.

This covers `PathfinderSetup.exe` and `PathfinderPortable.zip` only. Git clones and ZIP downloads update as they always have.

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
5. A backup of the job database, checked.
6. **Installer:** Pathfinder closes, checks the file once more, and starts it for this user in the same folder. Never as administrator:
   a copy in a folder you can't change says so and stops.
   **Portable:** every name in the ZIP is checked before any is written. Pathfinder closes, the new copy is put beside the old one, and
   the folders are swapped by renaming. If anything fails the old folder is put back and opened. It is kept as `Pathfinder.previous`
   until the new version has opened twice.

Settings, jobs and keys are in the data folder, which no step writes to except for the backup.

If an update didn't finish, **Settings > Updates** says so the next time the app opens. A failed installer leaves its log in
`.app_window/packaged-update/setup.log`. Unlike the portable app, the installer has no automatic way back once it has started
replacing files: run `PathfinderSetup.exe` again by hand.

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

## Beta

A beta build needs its own `update_trust.json` with `"channel": "beta"`, its own source and its own key, on `prod-beta` only. A stable
copy refuses a beta description and the other way round, even when the signature is good. The channel `test` reads from `127.0.0.1` only
and is used by the check below.

## What is tested

- `tests/test_packaged_updates.py`, on every system: each refusal above, a full portable swap and each way it can fail.
- `.github/workflows/packaged-update.yml`, on Windows: builds two real versions that trust a key made for that run, installs the older
  one, and updates it through the running app, for the installer and the portable ZIP. It also checks a changed file is refused, a
  file held open by another program, folder names with spaces and other alphabets, and that data survives.

## Before turning it on

1. Try it by hand on an ordinary Windows 10 and Windows 11 computer: both kinds, SmartScreen and antivirus on, a standard (not
   administrator) account, a shutdown in the middle, and the disk nearly full.
2. Decide about Authenticode. Issue #123 asked for it before in-app installation is offered to everyone. This work doesn't include it.
3. Make the key, and add its public half to `update_trust.json` in a pull request of its own.
4. Release that version by hand. Copies from before it carry no key, so they are updated by hand once.
5. Sign and upload `update.json` and `update.json.sig` with every packaged release after that.

To turn it off again, release a version whose `keys` is empty. To stop offering one update, remove `update.json` from that release.
