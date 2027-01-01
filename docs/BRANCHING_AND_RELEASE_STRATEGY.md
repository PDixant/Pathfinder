# Branches and releases

`main` is what releases are made from, and [some people get it sooner](#who-gets-main-and-when). So treat every merge into `main` as something people may get the same day. `prod-beta` is where larger work that isn't ready for everyone comes together. Both branches are public.

| Branch | Starts from | Pull request goes to | Reaches people |
|---|---|---|---|
| `main` | | | With a release, or sooner |
| `feat/*`, `fix/*` | `main` | `main` | The same, after the merge |
| `prod-beta` | `main` | | No |
| `commercial/*` | `prod-beta` | `prod-beta` | No |
| `sync/main-to-prod-beta-*` | `prod-beta` | `prod-beta` | No |

Work goes one way by itself: from `main` to `prod-beta`. Nothing brings `prod-beta` back into `main` automatically.

```mermaid
flowchart LR
    F["feat/*, fix/*"] --> M["main"]
    M --> R["Release"]
    M -- "sync pull request" --> B["prod-beta"]
    C["commercial/*"] --> B
```

## Who gets `main`, and when

| Copy of Pathfinder | What an update brings |
|---|---|
| Source, v1.10.0 as it was released, or older: a Git clone, or a folder from GitHub's **Download ZIP** | The newest commit of `main`, released or not |
| Source, with #142 (on `main` since 31 December 2026) | The newest published release |
| The Windows app | The newest published release. It says that there is one, and people install it by hand |

An older copy changes to releases with the first update it takes, because that update brings #142. The version number doesn't show which
kind a copy is: `main` said 1.10.0 too when #142 went in. Nobody can see how many older copies are left, so unreleased work on `main` has
to be safe to use at any time.

## Which branch do I use?

- **A fix or feature for everyone:** branch from `main`, pull request into `main`. The next sync brings it to `prod-beta`.
- **Part of the larger work:** branch from `prod-beta`, pull request into `prod-beta`.
- **A bug found while working on `prod-beta` that `main` has too:** fix it on a small branch from `main`. Don't copy it back from `prod-beta`.

```bash
git fetch origin
git switch -c fix/company-search origin/main        # for everyone
git switch -c commercial/account-page origin/prod-beta   # for the larger work
```

Never put keys, personal data or private server code in either branch.

## The sync

After the tests of a push to `main` pass, each Monday, and when someone starts it by hand, `.github/workflows/sync-prod-beta.yml` does this:

1. Reads the newest commits of both branches. If `prod-beta` already contains `main`, it stops.
2. Asks GitHub whether the push of exactly that commit of `main` passed every job. If `main` has moved on to a commit that is still being tested or that failed, it changes nothing. A run started by hand, or for a pull request, doesn't count.
3. Merges `main` with a real merge commit on `sync/main-to-prod-beta-auto`. If both branches changed `ui/`, it builds `jobwatcher/ui_dist` again from the merged files (below).
4. Opens one pull request into `prod-beta`, or updates the open one. Commits people added there stay.
5. Makes sure that every test ran, or is running, on that exact commit, and says which. Missing or cancelled tests are started again, three times at most. Failed ones are not: read them first.

It never merges the pull request, never pushes to `main` or `prod-beta`, and never forces a push. If a branch changes while it works, it starts over with the new commits.

Every pull request that brings `main` into `prod-beta` runs everything, whoever opened it and whatever its branch is called. The merge itself runs everything again, unless exactly the same files just passed. [What CI runs](testing/ci.md) has the details.

**If `main`'s newest commit has no result** because its run was cancelled or never started, a sync by hand or on Monday turns red. Open that commit's run under **Actions** and re-run it. The sync then starts by itself.

**The tests of a sync don't show up on its pull request** when the built-in token made it: GitHub neither lists them there nor counts them for a required check. **Approve workflows to run**, on the pull request, adds a run that counts. `trusted-gate (prod-beta)` comes by itself: the sync waits for the tests and then asks for it.

**The built interface.** `jobwatcher/ui_dist` is made from `ui/`, so merging two versions of it makes no sense, not even when Git sees no conflict. If only one branch changed `ui/`, its build is taken whole. If both did, a job without any right to write builds it from the merged `ui/`, and the sync goes on with those files. The tests of the sync build it once more and compare every byte.

**GitHub's token may not push a new version of a workflow.** It may push one that a branch already has. So a sync works by itself as long as `prod-beta` has the same `tests.yml` as `main`. If it doesn't, the run turns red and names the file: sync by hand.

**The sync app is optional.** With `SYNC_APP_CLIENT_ID` (variable) and `SYNC_APP_KEY` (secret), the tests start and count without **Approve workflows to run**. It needs **Contents**, **Pull requests** and **Issues** (read and write) and **Actions** (read), on this repository only, no webhook, and not **Workflows**. The price is a private key that has to be kept safe: any workflow on any branch of this repository can read a repository secret. Without the app there is no key at all.

**Merge a sync with "Create a merge commit".** After a squash or rebase, Git no longer knows that `prod-beta` has those changes, and they come back as conflicts.

**A conflict** pushes nothing and picks no side. The run turns red, and one issue lists the files and both commits. Whoever last changed those files on `prod-beta` fixes them by hand. If `ui/` itself conflicts, fix it there and then rebuild `jobwatcher/ui_dist` with `npm run build`. Tests check that it matches.

### By hand

Use this for a conflict, or when the workflow is off:

```bash
git fetch origin
git switch -c sync/main-to-prod-beta-auto origin/prod-beta
git merge --no-ff origin/main
# fix any conflicts, run the tests, then: git commit
git push origin sync/main-to-prod-beta-auto
```

Check first that the tests of `main`'s newest commit passed. Then open a pull request into `prod-beta`, which runs everything. To see what a sync would do without changing anything, run `python .github/scripts/sync_prod_beta.py --dry-run`.

After the merge, this prints `synced`:

```bash
git fetch origin && git merge-base --is-ancestor origin/main origin/prod-beta && echo synced
```

## What keeps beta work away from people

- Updates and releases follow `main` only. A release needs passing tests for a push to `main`.
- `beta-stays-out` fails a pull request into `main` that carries a commit, a file, or several lines first written on `prod-beta` or on any `commercial/*` branch, merged or not. If `main` needs the same fix, add `Shared-with-beta: why` to the commit message.
- **A `commercial/*` branch that is built on an open pull request into `main`** has that pull request's commits, so `beta-stays-out` would take them for beta work. Do this in order:
  1. Open the pull request into `main` first, from a branch of this repository with an ordinary name.
  2. Merge that branch into the commercial one.
  3. Name the commit you merged in a commit made on the commercial branch: `Built-on: ` and its full 40 characters. If the merge is already made, `git commit --allow-empty` works too.

  The line is only a claim. The check asks GitHub whether an open or merged pull request into `main` has that commit, and whether everything it brings was in that pull request before any `prod-beta`, `commercial/`, `hold/` or `sync/` branch had it. It uses the log of pushes for that, not the dates in the commits. If GitHub doesn't confirm it or can't be asked, the claim doesn't count, and the check says why. Each commercial branch speaks for itself, and what it wrote stays beta work, also when it was copied into the pull request.
  What it can't see: beta code that was never pushed under one of those names before it went into a pull request into `main`. Reading that pull request is the only protection there.
- `all-checks` knows which jobs a change needs. It fails if one of them failed, was cancelled, was skipped, or is missing.
- `trusted-gate` judges each pull request from `main`, where the pull request can't change the rules. It wants every job that `main`'s own rules ask for, passed on this commit, for this pull request and this target. A Linux-only run by hand doesn't count. A new commit starts without a status, and `prod-beta` has its own: `trusted-gate (prod-beta)`.
- `prod-beta` gets no tag, release or installer. That needs its own decision, and a separate app name, data folder and update channel.

**A pull request that changes the checks** gets a red `trusted-gate`, even when everything passed. Read those files, then merge on purpose. A sync stays green unless `prod-beta` has its own version of a file that `main` changed.

**To judge a pull request again** (its target changed, say): **Actions**, **trusted gate**, **Run workflow**, with its number.

These catch accidents. They can't recognize beta code that someone rewrote, and anyone who can push to the repository can change a workflow or set a status by hand. Reading the change is still what decides.

### Branch protection

`all-checks` says that every job this change needs has passed. `trusted-gate` says that the change didn't choose its own jobs. They fail for different reasons, so give them separate rulesets (**Settings**, **Rules**, **Rulesets**):

| Ruleset | For | Rules | Who can get past it |
|---|---|---|---|
| `protect-main` | `main` | Pull requests only, no force push, no deletion, `all-checks` | Nobody |
| `main: reviewed checks` | `main` | `trusted-gate` | Repository admin, **For pull requests only** |
| `protect-prod-beta` | `prod-beta` | Pull requests only, no force push, no deletion, `all-checks`, `extension`, `beta-installers` | Nobody |

- Choose **GitHub Actions** as the source of each check.
- Turn on **Require branches to be up to date before merging** in all three. Without it, two changes that pass alone can break each other, and `trusted-gate` only knows the target as it was. The price is one more run before a merge if something else was merged first: usually 5 to 10 minutes. Only the pull request you merge next needs it.
- **To merge a change to the checks,** read it, then tick the box to bypass `trusted-gate` on that pull request. `all-checks` still has to pass. GitHub records it on the pull request. Anyone or anything that works with an admin's account can do the same.
- **Don't add `trusted-gate` before it has been right** on an ordinary pull request, on one that changes the checks, and after a push that replaced a commit. Its results only exist once it runs from `main`.
- **If a required check can't run at all,** for example because GitHub Actions is down, set the ruleset to **Disabled**, merge, and set it back to **Active**. Don't add a permanent exception.
- On `prod-beta`, each sync needs **Approve workflows to run**, unless the sync app makes it.

**One thing `all-checks` can't see:** a pull request keeps its green check when its target changes. So one that passed for `prod-beta` could be pointed at `main`. `trusted-gate` catches that. Until it is required, close and reopen a pull request after changing its target, which tests it again.

A status can be set by anyone who can write to this repository, also from a workflow. These rules stop mistakes and outsiders, not a maintainer.

A maintainer can still get past a check on purpose. Bringing `prod-beta` to everyone is that kind of decision, made in its own reviewed pull request.
