# Updating installed Windows copies

Built for Pathfinder Beta. Stable installed copies still only link to the release: their builds carry no update key.
Portable and macOS copies also only get the link (macOS in-place replacement waits for signing and notarization).

## What is checked

The app reads the newest published release of its own channel (stable: `releases/latest`; beta: prereleases tagged
`beta-vX.Y.Z-N`, where N is the build number). It runs the installer only when all of these hold:

- `update.json.sig` is a valid Ed25519 signature of `update.json` for the public key inside this build
- channel, app id, system and tag are this app's and this release's
- the version and build are higher than the running one
- the download comes from GitHub over HTTPS and has the signed size and SHA-256

The installer then runs silently into the folder the app is already in (any drive), and reopens the app. Settings, jobs
and keys are in the user's data folder and credential store, which the installer doesn't touch.

**Limits.** The installers are not Authenticode signed, and Windows shows no SmartScreen warning for a file the app
downloaded itself, so the Ed25519 signature is the protection. Whoever holds the private key can ship code to every
tester: keep it offline, with a password. Inno Setup does not fully undo a setup that is interrupted: run the installer
again from the release page.

## Turning it on (once)

1. `pip install cryptography`, then `python packaging/update_manifest.py keygen D:\keys\pathfinder-update.pem`
   (any folder outside the repository). Keep a backup: without it, installed copies can't accept new versions.
2. Put the printed public key in the repository variable `BETA_UPDATE_PUBLIC_KEY`.

## Publishing a beta update (needs the maintainer's approval each time)

1. Build with "Beta installers (unsigned)" and download the Windows artifact. N is that run's number.
2. `python packaging/update_manifest.py sign PathfinderBetaSetup-unsigned.exe --channel beta --tag beta-v1.10.0-N --key <key>`
3. Publish a **prerelease** tagged `beta-v1.10.0-N` with the installer, `update.json` and `update.json.sig`.
   Never mark it as the latest release.
