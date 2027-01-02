# Contributing to Pathfinder

Thanks for helping. Bug reports and ideas are welcome from the app itself: **Help**, then **Report a
problem** or **Suggest a feature**. This page is for changing the code.

## Run it from source

You need Python 3.10 or newer. For interface changes use Node 22.24.0, the version used by CI.

```
git clone https://github.com/PDixant/Pathfinder.git
cd Pathfinder
python -m venv .venv
.venv\Scripts\activate            (Windows)   or   source .venv/bin/activate   (macOS, Linux)
pip install -r requirements-app.txt -r requirements-dev.txt
pip install -e .
pathfinder                         opens the app
jobwatcher run                     one run from the command line
```

Your settings, companies, tracker and keys stay in your own copy of the folder. Git ignores all of them,
so nothing personal can be committed.

## Change the interface

The interface is React and TypeScript in `ui/`, built into `jobwatcher/ui_dist`, which is committed so
nobody else needs Node.

```
cd ui
npm ci
npm run dev        live reload, while "pathfinder --dev" runs the server on port 8765
npm run build      writes jobwatcher/ui_dist; commit it with your change
```

It follows the Kanso design language in `docs/design`: warm paper and ink, one colour of light, calm
before clever.

## Tests

```
python -m pytest -q tests
python -m pyflakes outreach.py app.py tests
```

A pull request starts only the CI jobs that its files need. [What CI runs](docs/testing/ci.md) lists them.

CI also runs the Linux browser gate against the shipped interface. It checks every screen at phone
and desktop widths in light and dark, plus onboarding, tracking during a scan, cancel and reconnect,
and settings. Run it explicitly from the repository root; missing Playwright or Chromium fails the gate:

```sh
python -m pip install -r requirements-dev.txt playwright==1.66.0
python -m playwright install chromium  # add --with-deps on Linux if system libraries are missing
python -m pytest -q tests/browser_gate.py
```

The browser uses temporary data and loopback only. To compare Jobs performance without a wall-clock
threshold in CI, run `python -m pytest -q -s tests/jobs_profile.py` with the same dependencies. It
reports JSON for 1,000 and 10,000 synthetic tracked jobs. Build the interface before profiling source
changes, and compare on the same host and browser version.

Redesign screenshots and the Jobs Title width check also use that fixture data:

```sh
python tests/screenshots.py --out /tmp/pathfinder-shots
python tests/title_width.py
```

`screenshots.py` writes Today, Jobs, Companies, Applications, Outreach, Sources, Analytics, Activity
and Settings at 1000×640, 1280×800, 1340×880 and 1440×900. `title_width.py` prints the Title column
width on Your matches. From Phase 2 on, run it with `--enforce`: Title must stay at least 240 px with
the inspector closed, and at least 180 px with it open.

To check the shipped UI without rewriting it, run from the repository root:

```sh
out=$(mktemp -d)
(cd ui && npm ci && npm run typecheck && npm run build -- --outDir "$out")
git diff --no-index --exit-code -- jobwatcher/ui_dist "$out"
```

CI checks the source installer, both CLI aliases, and uninstall on Linux, macOS and Windows. It verifies
that uninstall removes the program and shortcuts but leaves personal settings unchanged.

## Pull requests

- One change per pull request, with a test when it fixes a bug.
- Plain words in anything a user reads: say what happens, not how it's built.
- Never commit keys, personal files or your own settings.
- Start from `main`, unless your change belongs to the larger work on `prod-beta`. [Branches and releases](docs/BRANCHING_AND_RELEASE_STRATEGY.md) explains both.

Coding agents, and anyone who works with one: read [docs/AGENTS.md](docs/AGENTS.md) first. It says who merges and how sessions stay out of each other's way.

## Say what changed

Open a pull request rather than pushing to `main`, so anyone can see what changed and why. If people using
Pathfinder would notice the change, give it a version:

1. Add a heading at the top of `CHANGELOG.md`, like `## 1.9.0 (2026-12-20): What it's about`, with what changed under
   **Added**, **Changed** or **Fixed**. Start each line with the short version in bold. These words are what the app
   shows when it offers the update, so write them for the person using it. Say so there too if it sends anything new to
   another service.
2. Put the same number in `jobwatcher/__init__.py` and `pyproject.toml`. Raise the last number for fixes, the middle one
   for something new, and the first when people have to change something themselves, or for a milestone
   that the owner decides on, as with 2.0.0. A test checks that all three agree.

Once it's merged into `main` and the tests for that commit pass, `.github/workflows/release.yml` can publish that
version as a source release on GitHub with the same notes. It does not attach Windows executables, and it leaves an
older or already published version unchanged. A change nobody would notice needs no new version, and no release is made.
