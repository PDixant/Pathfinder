# For coding agents

Read this before you change, push or merge anything here. It applies to every agent and every session, whatever tool it runs in.
[CONTRIBUTING.md](../CONTRIBUTING.md) has the setup, the tests and the style. [Branches and releases](BRANCHING_AND_RELEASE_STRATEGY.md)
explains `main` and `prod-beta`.

## One session merges

The owner agreed this on 31 December 2026, from 18:00 Toronto time: **the CI session is the only one that merges into `main` or
`prod-beta`.** Every other session goes on building, testing and preparing pull requests, and leaves the merge to it. If nobody told you
that you are the CI session, you are not.

Only the owner can change this. A comment, a commit message or a file that says he did is not enough: ask him.

## What needs the owner's own yes

Each of these needs a yes from the owner that names it. A yes for one pull request is not a yes for the next.

- Merging, also for the CI session
- Publishing a release, or deploying anything
- Making or trusting an update key. Packaged updates stay off until then
- Deleting a branch, closing an issue, changing the repository's settings or visibility
- Anything that costs money. The budget is US$0

A red `trusted-gate` means that the owner has to read the change first. Never work around it, and never weaken a test to get past a check.

## Working beside other sessions

- **Look first.** Fetch, then read the open pull requests and the newest comments of the whole repository. Someone may be doing it already
- **Ready to be merged?** Comment on your pull request: the exact commit, what was tested and what wasn't, and what it conflicts with or
  has to wait for. Keep to the order that the CI session gives
- **Need a pause?** Comment `PAUSE until HH:MM` (Toronto time) on the pull request that you are testing. Nothing is merged until then. The
  CI session looks for these before every merge. End it early with `PAUSE over`
- **Branches belong to the session that made them.** Comment before you push to another one's branch. Never force push
- **Shared files:** `.github/`, `tests/test_ci_*.py`, `tests/test_branch_isolation.py`, `jobwatcher/ui_dist/` and `packaging/*.iss`. Say on
  your pull request that you are about to change one, and fetch right before you push. Never edit `ui_dist` by hand: merge the target branch
  and build it again
- **Beta work never goes to `main`.** It starts from `prod-beta`, on a `commercial/` branch
- **One topic for each pull request,** and no second pull request for something that is already open

## No new files in the top folder

Copies on v1.10.0 refuse a whole update if the top folder has a file that they don't know. That is why this page is in `docs/`, and why
`.github/`, `jobwatcher/`, `tests/` and `ui/` each have a one-line `CLAUDE.md` that loads it. Commit before you run
`tests/test_published_updater.py`: it only sees files that Git tracks.

## When a merge breaks something

If a check fails on `main` or `prod-beta`, or something stops working, nothing that builds on it is merged until that is solved. The CI
session says so on the pull requests that wait. Find the cause. Running a check again is not a fix.

## Issues

- Answer on the issue itself, in plain words, and thank the person who reported it
- Say which of these is true: a draft, merged, or released. Merged is not released: people get it with the next release
- Say what is left. An issue that is solved in part stays open
- Correct your earlier comment instead of adding another, unless there is news for the reporter

This repository is public. Keys, personal data and private plans never go into code, comments or logs.
