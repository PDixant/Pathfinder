# What CI runs

For whoever changes the workflows or wonders why a job did or didn't run. The numbers behind it are in the [audit of December 2026](ci-audit-2026-12.md).

## Which jobs start

`.github/scripts/choose_jobs.py` decides. It has one rule for each kind of file, and a pull request gets the jobs of all its files together.

| Change | Python tests | Also |
|---|---|---|
| Documents, README, changelog | Linux 3.12 | |
| Other workflows and their scripts | Linux 3.12 | The Windows candidate if its own workflow changed |
| `ui/`, `jobwatcher/ui_dist/` | Linux 3.12 | Interface build, browser tests |
| `docs/design/`, `tests/` | Linux and Windows, 3.10 and 3.12 | |
| `packaging/` | Linux and Windows, 3.10 and 3.12 | The Windows candidate |
| The app: `jobwatcher/`, `outreach.py`, `config.toml`, `companies.csv` | Linux and Windows, 3.10 and 3.12 | Browser tests, a real upgrade on Windows and on Linux |
| Updater, maintenance, database | Linux and Windows, 3.10 and 3.12 | Browser tests, all six real upgrades |
| Installer, requirements | Linux and Windows, 3.10 and 3.12 | Browser tests, all six real upgrades, native tray, source install on three systems |
| Start-up, tray, icons, `pyproject.toml`, version | Linux and Windows, 3.10 and 3.12 | The same, and the Windows candidate |
| `tests.yml`, `choose_jobs.py`, or a file without a rule | Linux, Windows and macOS, 3.10 and 3.12 | Everything |

Secrets, dependencies and `beta-stays-out` always run.

| Run | What it does |
|---|---|
| Push to `main` | Everything. Only this can lead to a release |
| Pull request that brings `main` into `prod-beta` | Everything, whatever changed. Known by its commits, not by its branch name |
| Push to `prod-beta` | Everything |
| Each Wednesday, on `main` | Everything. The requirements are lower limits, so a new version of a package can break new installs without any change here. It never leads to a release or a sync |
| Started by hand | Everything, or only Linux with the box off |

A push to `prod-beta`, its sync pull request and a run by hand have one exception. If exactly the same files already passed everything, for example in the sync that was just merged, only the Linux part runs again. "The same" means the same commit, already up to date with `prod-beta`, and every job by name.

To see what a change would start:

```bash
python .github/scripts/choose_jobs.py --files jobwatcher/desktop.py docs/GUIDE.md
```

## When you add something

- **Something only `prod-beta` needs:** give it a workflow of its own, like `extension.yml`, and add its name to `CHECKS` in `sync_prod_beta.py`, or no sync starts it. Keep `tests.yml` and every other workflow that both branches have the same on both. A sync can then push them with GitHub's built-in token, which may not push a version of a workflow that no branch has yet. That is why `tests.yml` sets `PATHFINDER_TEST_AS_STABLE` on `main` too, where nothing reads it.
- **A new folder or file at the top:** add a rule. Until then it starts everything, and `tests/test_ci_routing.py` fails to remind you.
- **A job that uses another file:** the same test reads `tests.yml` and fails if a change to that file wouldn't start the job.
- **A new job:** add it to `needs` and `runs_when` in `all-checks`. `tests/test_ci_gate.py` checks both.

- **A dependency:** `pyproject.toml` counts. A test fails if one of the `requirements` files says something else. Dependabot changes both, as long as no marker has a `<`: write `python_version == "3.10"`, not `python_version < "3.11"`.

  Two ways to have only one list were tried and left. `pyproject.toml` can't read the `requirements` files: the updater of every installed copy looks only at `pyproject.toml` to decide whether to install packages, so people would keep the old ones. And the files can't just say `-e .[app]`: that installs Pathfinder itself, with its commands, for people who only wanted what it needs, and means another folder when it is called from elsewhere.

A wrong choice can't pass quietly. If Git can't compare the commits, `changes` fails and so does `all-checks`. A job that was needed and got skipped or cancelled fails it too.

## Updates by Dependabot

Dependabot raises versions, but can't build the interface. Its npm pull requests change only `ui/package.json` and the lock file, so `frontend` fails on them. That job then keeps the build it made to compare, and `rebuild-interface.yml` adds it to the pull request as one commit. After that, press **Approve workflows to run** on the pull request: GitHub doesn't start tests by itself for a commit that a workflow made. Look at the change before you merge: a font or an icon can look different and pass every test.

The job that writes runs nothing it was given. It takes only files of a build, only for a branch of Dependabot, and only if nothing but those two files changed. `frontend` builds and compares all of it again.

## What a pull request tests

Most jobs test the pull request merged with its target, as GitHub prepared it. The real upgrades test the pull request's own commit, because the updater only takes a commit that is on a branch.

## When a green run proves something

`.github/scripts/proof.py` decides, for the sync, for `trusted-gate`, and for the exception above. It asks which commit was tested, what started the run, for which pull request and target, and whether every needed job passed, in the newest attempt.

It reads the pull request and target from the start of the run's name (`#161 into main: …`), so don't change `run-name` in `tests.yml` without changing it there. A run by hand tests a branch by itself, so it only counts if the branch already contains its target.

## Python coverage

On Linux with Python 3.12 the whole suite runs twice: first without `pypdf`, which only the desktop app brings, then with everything. Windows and macOS run the full suite once on 3.12 with development dependencies.

On 3.10 each selected system compiles the application and runs compatibility tests for TOML settings, entry points, stored data, matching, discovery, concurrent usage limits and PDF handling. The separate Windows and macOS tray jobs still run on both versions. The job names and routing stay the same.

## Windows candidates

`tests.yml` calls `windows-candidates.yml` for a pull request into `main` that changes one of the files above. It builds the installer and the portable ZIP and tries them, and `all-checks` fails if that fails. GitHub keeps them for 7 days. To get one for any other branch, open **Actions**, **Windows packaging candidates**, **Run workflow**. That one is kept for 30 days. They are for testing, never a release.

## Go back to testing everything

- **For one branch, now:** **Actions**, **tests**, **Run workflow**, with the box on.
- **For every pull request:** let `needs()` return `UNKNOWN` for every file. Nothing else has to change.
- **The old workflow:** revert the commits. None of them changes a release, a version or a setting on GitHub.

## The packaged update check

`packaged-update / windows` builds three versions of the Windows app, the last broken on purpose, and updates between them, installed and portable. It runs when
something in `SELF_UPDATE` (`.github/scripts/choose_jobs.py`) changes in a pull request into `main`. `all-checks` waits for it. It does not run
for `prod-beta`, whose spec refuses the stable build. The update trust files are among the files that `trusted-gate` asks a person to read.
