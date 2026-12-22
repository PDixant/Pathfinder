# Branches and releases

`main` is what people run. Copies of Pathfinder update themselves from it, so treat every merge into `main` as something people may get the same day. `prod-beta` is where larger work that isn't ready for everyone comes together. Both branches are public.

| Branch | Starts from | Pull request goes to | Reaches people |
|---|---|---|---|
| `main` | | | Yes |
| `feat/*`, `fix/*` | `main` | `main` | After the merge |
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

After every push to `main`, each Monday, and when someone starts it by hand, `.github/workflows/sync-prod-beta.yml` does this:

1. Reads the newest commits of both branches. If `prod-beta` already contains `main`, it stops.
2. Merges `main` with a real merge commit on `sync/main-to-prod-beta-auto`.
3. Opens one pull request into `prod-beta`, or updates the open one. Commits people added there stay.
4. Starts the full tests on that exact commit, and fails if they didn't start.

It never merges the pull request, never pushes to `main` or `prod-beta`, and never forces a push. If a branch changes while it works, it starts over with the new commits.

**Merge a sync with "Create a merge commit".** After a squash or rebase, Git no longer knows that `prod-beta` has those changes, and they come back as conflicts.

**A conflict** pushes nothing and picks no side. The run turns red, and one issue lists the files and both commits. Whoever last changed those files on `prod-beta` fixes them by hand. `jobwatcher/ui_dist` is built from `ui/`: rebuild it with `npm run build` instead of editing it. Tests check that it matches.

### By hand

Use this for a conflict, or when the workflow is off:

```bash
git fetch origin
git switch -c sync/main-to-prod-beta-auto origin/prod-beta
git merge --no-ff origin/main
# fix any conflicts, run the tests, then: git commit
git push origin sync/main-to-prod-beta-auto
```

Open a pull request into `prod-beta`. To see what a sync would do without changing anything, run `python .github/scripts/sync_prod_beta.py --dry-run`.

After the merge, this prints `synced`:

```bash
git fetch origin && git merge-base --is-ancestor origin/main origin/prod-beta && echo synced
```

## What keeps beta work away from people

- Updates and releases follow `main` only. A release needs passing tests for a push to `main`.
- The `beta-stays-out` check fails a pull request into `main` that carries a commit or file that exists only on `prod-beta`.
- `all-checks` fails if any needed check failed, was cancelled, or never ran.
- `prod-beta` gets no tag, release or installer. That needs its own decision, and a separate app name, data folder and update channel.

A maintainer can still get past a check on purpose. Bringing `prod-beta` to everyone is that kind of decision, made in its own reviewed pull request.
