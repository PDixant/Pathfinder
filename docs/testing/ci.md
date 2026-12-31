# What CI runs

For whoever changes the workflows or wonders why a job did or didn't run. The numbers behind it are in the [audit of December 2026](ci-audit-2026-12.md).

## Which jobs start

`.github/scripts/choose_jobs.py` decides. It has one rule for each kind of file, and a pull request gets the jobs of all its files together.

| Change | Python tests | Also |
|---|---|---|
| Documents, README, changelog | Linux 3.12 | |
| Other workflows and their scripts | Linux 3.12 | |
| `ui/`, `jobwatcher/ui_dist/` | Linux 3.12 | Interface build, browser tests |
| `docs/design/`, `tests/`, `packaging/` | Linux and Windows, 3.10 and 3.12 | |
| The app: `jobwatcher/`, `outreach.py`, `config.toml`, `companies.csv` | Linux and Windows, 3.10 and 3.12 | Browser tests, a real upgrade on Windows and on Linux |
| Updater, maintenance, database | Linux and Windows, 3.10 and 3.12 | Browser tests, all six real upgrades |
| Installer, start-up, tray, icons, requirements, version | Linux and Windows, 3.10 and 3.12 | All of the above, native tray, source install on three systems |
| `tests.yml`, `choose_jobs.py`, or a file without a rule | Linux, Windows and macOS, 3.10 and 3.12 | Everything |

Secrets, dependencies and `beta-stays-out` always run.

| Run | What it does |
|---|---|
| Push to `main` | Everything. Only this can lead to a release |
| Sync pull request into `prod-beta` | Everything |
| Push to `prod-beta` | Everything that runs on Linux |
| Started by hand | Everything, or only Linux with the box off |

To see what a change would start:

```bash
python .github/scripts/choose_jobs.py --files jobwatcher/desktop.py docs/GUIDE.md
```

## When you add something

- **A new folder or file at the top:** add a rule. Until then it starts everything, and `tests/test_ci_routing.py` fails to remind you.
- **A job that uses another file:** the same test reads `tests.yml` and fails if a change to that file wouldn't start the job.
- **A new job:** add it to `needs` and `runs_when` in `all-checks`. `tests/test_ci_gate.py` checks both.

A wrong choice can't pass quietly. If Git can't compare the commits, `changes` fails and so does `all-checks`. A job that was needed and got skipped or cancelled fails it too.

## What a pull request tests

Most jobs test the pull request merged with its target, as GitHub prepared it. The real upgrades test the pull request's own commit, because the updater only takes a commit that is on a branch.

## The two rounds of Python tests

On Linux with Python 3.12 the whole suite runs twice: first without `pypdf`, which only the desktop app brings, then with everything. Elsewhere it runs once, with everything.

## Windows candidates

`windows-candidates.yml` builds the installer and the portable ZIP when a pull request changes packaging, `pyproject.toml`, the version, start-up, the tray or the icons. GitHub keeps them for 7 days. To get one for any other branch, open **Actions**, **Windows packaging candidates**, **Run workflow**. That one is kept for 30 days. They are for testing, never a release.

## Go back to testing everything

- **For one branch, now:** **Actions**, **tests**, **Run workflow**, with the box on.
- **For every pull request:** in `choose()`, return `set(EVERYTHING)` for a pull request. Nothing else has to change.
- **The old workflow:** revert the commits. None of them changes a release, a version or a setting on GitHub.
