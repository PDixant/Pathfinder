# Contributing to Pathfinder

Thanks for helping. Bug reports and ideas are welcome from the app itself: **Help**, then **Report a
problem** or **Suggest a feature**. This page is for changing the code.

## Run it from source

You need Python 3.10 or newer, and Node 20 or newer only if you change the interface.

```
git clone https://github.com/PDixant/findJobApplications.git
cd findJobApplications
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
npm install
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

`tests/test_interface.py` opens every screen in a real browser at phone and desktop width, in light and
dark. It needs Playwright (`pip install playwright` then `python -m playwright install chromium`) and is
skipped without it.

Every test runs against a throwaway folder, never yours, and no test reaches a real website.

## Pull requests

- One change per pull request, with a test when it fixes a bug.
- Plain words in anything a user reads: say what happens, not how it's built.
- Never commit keys, personal files or your own settings.

## Say what changed

Open a pull request rather than pushing to `main`, so anyone can see what changed and why. If people using
Pathfinder would notice the change, give it a version:

1. Add a heading at the top of `CHANGELOG.md`, like `## 1.9.0 (2026-12-20): What it's about`, with what changed under
   **Added**, **Changed** or **Fixed**. Start each line with the short version in bold. These words are what the app
   shows when it offers the update, so write them for the person using it. Say so there too if it sends anything new to
   another service.
2. Put the same number in `jobwatcher/__init__.py` and `pyproject.toml`. Raise the last number for fixes, the middle one
   for something new, and the first when people have to change something themselves. A test checks that all three agree.

Once it's merged into `main` and the tests pass, `.github/workflows/release.yml` publishes that version as a release on
GitHub with the same notes. A change nobody would notice needs no new version, and no release is made.
