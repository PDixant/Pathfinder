# CI audit, December 2026

Measured on 31 December 2026 (UTC) from all 917 workflow runs since 22 November, their jobs and steps, and the 1,342 stored artifacts. `main` was at `8de3779`. How things work now is in [What CI runs](ci.md). A second review on the same day changed some of it: see [the end](#second-review).

## In short

- **Money isn't the problem, waiting is.** The repository is public, and GitHub's standard runners are free for public repositories. What runs out is the number of jobs at once: 20 on the free plan, 5 of them on macOS. A macOS job waited up to 5 minutes for its turn during this audit.
- **Half of every Python job repeated the other half.** The suite ran twice in each of six environments. The two rounds differ by one package and by two of 872 tests.
- **A change to one document started 19 jobs.** A change to the interface started 21, six of them on Windows and four on macOS.
- **Some changes were tested too little.** See below.

## Minutes for each kind of run

Every job rounded up to a whole minute, the way GitHub counts.

| Run | Jobs | Minutes | macOS minutes | |
|---|---|---|---|---|
| Everything (`main`, sync) | 26 → 26 | 60 → 48 | 17 → 13 | Measured the same evening, 5 old runs (53 to 62) and 1 new |
| Merge into `prod-beta` of files that just passed everything | 26 → 12 | 60 → 18 | 17 → 0 | New: measured once, started by hand |
| Any other merge into `prod-beta` | 26 → 26 | 60 → 48 | 17 → 13 | The same as "everything" |
| Documents | 19 → 6 | 37 → 8 | 4 → 0 | Projected |
| Interface | 21 → 8 | 42 → 13 | 4 → 0 | Projected |
| Tests only | 19 → 9 | 37 → 19 | 4 → 0 | Projected |
| Ordinary app code | 19 → 12 | 37 → 26 | 4 → 0 | Projected. Includes 4 new minutes of browser tests |
| Updater or database | 19 → 16 | 37 → 31 | 4 → 2 | Projected |
| Start-up, tray, installer | 19 → 23 | 37 → 39 | 4 → 5 | Projected. More is tested than before |
| Requirements or version | 19 → 23 | 37 → 39 | 4 → 5 | Projected. More is tested than before |
| npm lock file only | 7 → 8 | 10 → 13 | 0 → 0 | Projected. More is tested than before |

**Projected** means: the jobs that the new rules choose, times what each job took. Unchanged jobs use their median since 22 December (24 to 73 runs each, 6 and 9 for the two newest), changed ones the new runs.

Replaying 311 pull request runs through both sets of rules:

| Pull request runs | Median | 90th percentile | Total | macOS total |
|---|---|---|---|---|
| All 311 | 42 → 32 | 55 → 48 | 13,216 → 10,039 (24% less) | 1,943 → 1,319 |
| The 246 that don't change `tests.yml` | 42 → 27 | 42 → 40 | 9,641 → 6,919 (28% less) | 968 → 474 |

The replay leaves out 27 runs whose commits are gone, and counts the jobs of today for older runs too.

## What was tested too little, and now isn't

| Before | Now |
|---|---|
| If `git diff` failed, the script went on with an empty list | The run fails |
| Moving a file showed only its new name, so moving code into `docs/` looked like a document | Both names count |
| `config.toml` or `companies.csv` next to a change in `ui/` started no Python tests | Every file has a rule |
| A change in `ui/src` alone started no Python tests, though five test files read it | Python tests always run |
| App code never ran the browser tests before the merge | It does |
| An installer change was installed on Linux only. The `.bat` files started no install at all | Three systems |
| Requirements and version changes didn't test the installer or the browser | They do |
| "Lean Ubuntu" by hand started 19 jobs on three systems | Linux only |
| A run by hand on `main` could cancel the run that a release waits for | Separate queues |
| A second release run could stop the first between its tag and its page, even when it had nothing to publish | One at a time, never stopped halfway |
| A branch name was pasted into a command | It is passed as a value |

## What is tested less, and what covers it

| Less | Why that is safe enough | What still covers it |
|---|---|---|
| The second round of the suite, on five of six environments | It installs one extra package, `pypdf`, which is the same on every system | Both rounds on Linux 3.12, for every change |
| Fewer rounds also mean fewer chances to catch a test that fails now and then. All 14 failures that only the second round had were of that kind | One full round on each system remains: 5 instead of 8 for app code, 7 instead of 12 on `main` | Windows on every change to the app |
| Native tray only for start-up, tray, icons and requirements | Its tests use only `desktop.py` and `tray/`. A test fails if that changes | All four on every push to `main` |
| Two of six real upgrades for ordinary app code | In about 70 runs, the only failures came from work on the updater, which still runs all six | All six on `main`, before any release |
| Windows for interface-only changes | The one interface change that failed on Windows alone hit a timing failure in `test_one_run_at_a_time` | `main` |
| Windows and macOS after a merge into `prod-beta` | Only if exactly these files passed everything just before | That run |

A problem with the tray, an upgrade or the interface on Windows can now reach `main` and turn it red there. It can't reach a release, because a release needs that same run to pass.

## Other findings

- **Dependabot:** ten separate pull requests on 30 December took about 970 minutes in 75 minutes: 15 runs of their own, 11 Windows builds, and 10 on `main`. Grouped, the same updates would have been three pull requests and about 210 minutes. A new major version of an Action or an npm package still comes alone. Python packages are grouped without `update-types`, because Dependabot can't tell a minor from a major update when a requirement is only a lower limit.
- **Storage:** 10.4 GB, of which 10.2 GB is 146 Windows candidates kept for 90 days. New ones are kept for 7 days, which is 92% less over time. The secrets job also stored an empty result for every run, 574 so far. That stopped.
- **Stuck tests:** on 18 December 47 test jobs hung for 15 to 39 minutes until their runs were cancelled, about 1,470 minutes. The limit was 90 minutes and is now 20. The slowest normal job took 9.
- **The sync** started every test again for each push to `main`, including those replaced minutes later. It now waits until `main` passed.

## Looked at and left alone

| Idea | Why not |
|---|---|
| Let runs on `main` finish instead of cancelling them | Replayed over 116 pushes it changes the minutes by 1 to 2% |
| Cache Python packages | Installing takes 2 to 19 seconds of jobs that take minutes, and each branch would store its own copy |
| Cache the browser | Installing it takes 19 of 190 seconds. The tests take 153 |
| Run tests in parallel in one job | The suite has a history of timing failures. Not before those are understood |
| One Gitleaks instead of two | Both fit in one 20 second job, and they check different things: this change, and the whole history |
| Merge the small jobs | They cost a rounded minute each, but no waiting, and each has its own name when it fails |
| Fewer audits of dependencies | 28 seconds, and it found a real one in Pillow on 22 December |
| A weekly run of everything | `main` runs often enough at the moment. Worth it if the project goes quiet, since the packages aren't locked |

## Workflows

| Workflow | Decision |
|---|---|
| `tests.yml` | Kept. Choice of jobs, limits and rounds changed |
| `release.yml` | Kept. Only its queue changed. What it checks and publishes is the same |
| `sync-prod-beta.yml` | Kept. Starts after `main` passed, and checks that itself |
| `trusted-gate.yml` | Kept. Judges by the jobs that ran. Can be started by hand |
| `windows-candidates.yml` | Kept. `tests.yml` calls it. Also builds for start-up, tray and icons. Shorter storage |
| `beta-installers.yml`, `extension.yml` | Not on `main`. Not changed |
| `packaging/tests.yml`, `packaging/dependabot.yml` | Copies from version 1.0.0. GitHub never reads them there and nothing refers to them. Safe to delete, left for the owner |

`release.yml` was removed on 25 November and came back on 17 December. No other workflow was ever removed.

## Second review

Another reviewer looked at `8758a36`. Each point was tried against that version first.

| Point | Result | Now |
|---|---|---|
| The sync could bring a commit of `main` that hadn't passed | **True.** Commit A's tests started it, and it merged commit B | It asks about the newest commit itself, however it was started |
| A sync could be tested too little | **True** if the sync app or a person opened it: a sync of only documents ran 6 jobs | Everything, known by its commits |
| `prod-beta` ran only Linux after any merge | **True,** also after ordinary beta work, which had run only what it needed | Everything, unless exactly those files just passed everything |
| Missing checks of a sync were never started again | **True.** The next round said "unchanged" and was green | Started again, three times at most |
| A run by hand counts for a required check | **It doesn't,** says GitHub, and it isn't shown on the pull request | Explained on the sync's pull request |
| `trusted-gate` could be fooled | **True:** by a green Linux-only run by hand, and by a run for another target | It looks for every needed job by name, for this pull request and target |
| | It also refused a green second attempt, because the first one's `all-checks` is still listed | The newest attempt counts |
| | It never judged a sync by the built-in token: 3 of 3 had no status. GitHub starts nothing after such a run | Can be started by hand |
| | It would blame an older branch for a later change to the checks on `main` | It looks at the merged result |
| `all-checks` could miss a failed job | **Not true.** Failed, cancelled, skipped and missing jobs each fail it, also inside a matrix | The Windows candidate was added |
| A broken Windows installer could go unnoticed | **True.** Its workflow stood alone, and no required check waited for it | Part of `all-checks` |
| `requirements-app.txt` should start the Windows build | **No.** The build reads `pyproject.toml`. But nothing noticed if the two said different things | A test keeps them the same |
| A Windows build of beta code could pass as the normal one | **Already prevented:** the packaging file on `prod-beta` refuses it | Not changed |
| Major updates of Actions were grouped | **True** | They come alone |

## Not checked

- **Billing, cache contents and the default storage time:** not readable with the access used here.
- **The release itself:** its script and tests are unchanged, and no release was made to try the new queue. GitHub doesn't say whether a skipped job can replace one that waits. If so, the next push that passes publishes the version.
- **The sync, `trusted-gate` and Dependabot's groups:** they only work from `main`. The scripts were tested with real Git and a pretend GitHub, and run against the real one without changing anything. The groups were checked against Dependabot's published schema and source.
- **The sync app, and Approve workflows to run:** no app is set up, and nobody has approved a run on a sync yet.
- **Whether the built-in token may push a merged `tests.yml`:** `prod-beta` has two lines of its own in that file, so the merged file is new. If GitHub refuses, the sync says so, and it has to be done by hand once.
- **Pull requests from forks:** the jobs need no secrets, but none was opened to try.

## Sources

[Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), [limits](https://docs.github.com/en/actions/reference/limits), [concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [caching](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching), [required checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), [what a token's events start](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow), [rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository), [Dependabot options](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference), [Dependabot's grouping code](https://github.com/dependabot/dependabot-core/blob/main/updater/lib/dependabot/updater/semver_grouping_rules.rb). Runs: [new, everything](https://github.com/PDixant/Pathfinder/actions/runs/52908266709), [new, Linux only](https://github.com/PDixant/Pathfinder/actions/runs/52909388412), [old, the same evening](https://github.com/PDixant/Pathfinder/actions/runs/52907998716).
