"""Bring main into prod-beta through a pull request. One direction only, never by force, never straight onto a branch people use.

    python .github/scripts/sync_prod_beta.py            # what the workflow runs
    python .github/scripts/sync_prod_beta.py --dry-run  # merge locally, change nothing on GitHub

It starts only from a commit of main whose own push passed every test, whatever started this script. If main has moved on to a commit
that is still being tested or that failed, nothing happens: the run that tests that commit starts the next sync.

What it does: takes prod-beta (or the open sync branch, so a person's conflict fixes are kept), merges main with a real merge
commit, pushes the sync branch and opens or updates one pull request. A conflict is reported in one issue and nothing is pushed.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import choose_jobs  # noqa: E402
import proof  # noqa: E402

SOURCE, TARGET = "main", "prod-beta"
BRANCH = "sync/main-to-prod-beta-auto"
ISSUE_TITLE = "main does not merge cleanly into prod-beta"
CHECKS = (proof.TESTS, "extension.yml")  # whichever of these prod-beta has
FULL = "Everything, started by hand"  # run-name in tests.yml, for a run that isn't finished
BUILT = "jobwatcher/ui_dist/"  # made from ui/, so a conflict there is rebuilt, not edited
TRIES = 3


class Stop(Exception):
    """A problem a person has to look at. The workflow run turns red."""


def git(*args, check=True, cwd=None):
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=cwd, timeout=300)
    if check and r.returncode:
        raise Stop(f"git {args[0]} failed: {r.stderr.strip()[-400:]}")
    return r


def gh(method, path, body=None):
    args = ["gh", "api", "--method", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    r = subprocess.run([*args, "--input", "-"] if body is not None else args, input=json.dumps(body) if body is not None else None, capture_output=True, text=True, timeout=90)
    if r.returncode:
        raise Stop(f"GitHub refused {method} {path.split('?')[0]}: {(r.stderr or r.stdout).strip()[-400:]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def heads():
    """The branches as they are on GitHub right now, not as they were when the run started."""
    out = git("ls-remote", "--heads", "origin", f"refs/heads/{SOURCE}", f"refs/heads/{TARGET}", f"refs/heads/{BRANCH}").stdout
    found = {line.split("\t")[1].removeprefix("refs/heads/"): line.split("\t")[0] for line in out.splitlines()}
    for name in (SOURCE, TARGET):
        if name not in found:
            raise Stop(f"The branch {name} does not exist.")
    git("fetch", "--quiet", "--no-tags", "origin", *(f"+refs/heads/{n}:refs/remotes/origin/{n}" for n in found))
    return found


def contains(newer, older):
    return git("merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def merge(start, *parts):
    """Merge the parts onto start in a throwaway worktree. Returns (commit, []) or (None, files that conflict)."""
    with tempfile.TemporaryDirectory() as tmp:
        tree = os.path.join(tmp, "merge")
        git("worktree", "add", "--quiet", "--detach", tree, start)
        try:
            for name, sha in parts:
                if contains(git("rev-parse", "HEAD", cwd=tree).stdout.strip(), sha):
                    continue
                r = git("-c", "merge.conflictStyle=merge", "merge", "--no-ff", "--no-edit", "-m", f"Sync {name} into {TARGET}\n\n{name} at {sha}", sha, check=False, cwd=tree)
                if r.returncode:
                    files = git("diff", "--name-only", "--diff-filter=U", "-z", cwd=tree).stdout.split("\0")
                    if not any(files):
                        raise Stop(f"The merge failed without naming a conflict: {(r.stderr or r.stdout).strip()[-300:]}")
                    return None, [f for f in files if f]
            return git("rev-parse", "HEAD", cwd=tree).stdout.strip(), []
        finally:
            git("worktree", "remove", "--force", tree, check=False)


def open_pull():
    owner = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    found = gh("GET", f"pulls?state=open&base={TARGET}&head={owner}:{BRANCH}")
    return found[0] if found else None


def by_app():
    return os.environ.get("SYNC_APP") == "true"


def describe(main, beta, conflicts=()):
    """Text for the pull request or issue. Only file names and commits: this repository is public."""
    names = "\n".join("- `" + re.sub(r"[`\r\n]", "?", f) + "`" for f in conflicts[:50])
    head = f"| | Commit |\n|---|---|\n| `{SOURCE}` | {main} |\n| `{TARGET}` | {beta} |\n\n"
    by_hand = (f"```bash\ngit fetch origin\ngit switch -c {BRANCH} origin/{TARGET}\ngit merge --no-ff origin/{SOURCE}\n"
               f"# fix the files, run the tests, then:\ngit commit\ngit push origin {BRANCH}\n```\n\n"
               f"Then open a pull request into `{TARGET}`. Use **Create a merge commit**. Don't squash or rebase.")
    if any(f.startswith(BUILT) for f in conflicts):
        names += f"\n\n`{BUILT}` is built from `ui/`. Fix the files in `ui/` first, then rebuild it: `cd ui && npm ci && npm run build`."
    if conflicts:
        return (f"The latest `{SOURCE}` changes the same lines as `{TARGET}`. Nothing was pushed, and no side was chosen.\n\n{head}**Files**\n\n{names}\n\n"
                f"**Who:** whoever last changed these files on `{TARGET}`.\n\n**Fix it by hand**\n\n{by_hand}\n\nThe next sync keeps your fixes and closes this issue.")
    checks = "" if by_app() else ("**Checks:** every test runs on this exact commit, but GitHub doesn't show those runs here or count them for a "
                                  "required check. **Approve workflows to run** adds one that counts. Once the others passed, it repeats only the Linux part.\n\n")
    return (f"Brings the latest `{SOURCE}` into `{TARGET}`. Opened by the sync workflow. It is never merged automatically.\n\n{head}{checks}"
            f"**Merge with \"Create a merge commit\".** A squash or rebase would lose the shared history, and the same changes would come back as conflicts.")


def report_conflict(main, beta, files):
    found = [i for i in gh("GET", "issues?state=open&per_page=100") if i["title"] == ISSUE_TITLE and "pull_request" not in i]
    body = describe(main, beta, files)
    if not found:
        found = [gh("POST", "issues", {"title": ISSUE_TITLE, "body": body})]
    elif found[0].get("body") != body:
        gh("PATCH", f"issues/{found[0]['number']}", {"body": body})
    raise Stop(f"{len(files)} file(s) conflict. See issue #{found[0]['number']}.")


def close_conflict():
    for i in gh("GET", "issues?state=open&per_page=100"):
        if i["title"] == ISSUE_TITLE and "pull_request" not in i:
            gh("PATCH", f"issues/{i['number']}", {"state": "closed", "state_reason": "completed"})


def checks(sha, wait=90):
    """Make sure that every set of tests ran, or is running, on this commit. Starting is not passing, so this says which it is.

    Pull requests made with the built-in token start nothing by themselves, so the tests are started here, at most TRIES times for one
    commit. With the sync app, the pull request starts them, and this only makes sure that it did. Tests that failed are not started
    again: someone has to read them first."""
    there = [c for c in CHECKS if git("cat-file", "-e", f"{sha}:.github/workflows/{c}", check=False).returncode == 0]
    if CHECKS[0] not in there:
        raise Stop(f"The merged branch has no {CHECKS[0]}, so nothing would be checked.")
    return "\n".join(f"- {name}: {check(name, sha, wait)}" for name in there)


def check(name, sha, wait):
    main_set, wanted = name == CHECKS[0], "pull_request" if by_app() else "workflow_dispatch"
    before, started = proof.runs(gh, sha, name), 0
    for run in before:
        by_hand = run["event"] == "workflow_dispatch"
        if not by_hand and not (run["event"] == "pull_request" and (not main_set or f" into {TARGET}: " in run["display_title"])):
            continue
        started += by_hand
        if run["status"] != "completed":
            if not main_set or not by_hand or run["display_title"] == FULL:
                return f"running, not finished. {run['html_url']}"
            continue  # only the Linux part
        ended = proof.results(gh, run)
        if not ended:
            continue  # it waited for someone to approve it
        if run["conclusion"] == "success" and not (main_set and proof.gaps(ended, choose_jobs.EVERYTHING)):
            return f"passed. {run['html_url']}"
        if run["conclusion"] == "failure":
            return f"FAILED, and not started again. {run['html_url']}"
    if not by_app():
        if started >= TRIES:
            raise Stop(f"{name} was already started {started} times on {sha[:12]} without a result. See {before[0]['html_url']}")
        gh("POST", f"actions/workflows/{name}/dispatches", {"ref": BRANCH, **({"inputs": {"full": "true"}} if main_set else {})})
    known, end = {r["id"] for r in before}, time.monotonic() + wait
    while time.monotonic() < end:
        new = [r for r in proof.runs(gh, sha, name) if r["id"] not in known and r["event"] == wanted]
        if new:
            return f"started, not finished. {new[0]['html_url']}"
        time.sleep(3)
    raise Stop(f"The checks in {name} did not start on {sha[:12]}. The pull request must not be merged on missing checks.")


def note(text):
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def sync(dry_run=False):
    for _ in range(TRIES):
        now = heads()
        main, beta = now[SOURCE], now[TARGET]
        if contains(beta, main):
            if not dry_run:
                close_conflict()
            return note(f"Nothing to do: {TARGET} ({beta[:12]}) already contains {SOURCE} ({main[:12]}).")
        if not dry_run:
            passed, why, needs_someone = proof.main_passed(gh, main)
            if not passed:
                text = f"Not yet: {SOURCE} is at {main[:12]}, and {why}"
                if needs_someone and os.environ.get("GITHUB_EVENT_NAME") != "workflow_run":  # else its own run may only just be starting
                    raise Stop(f"{text}\n\nOpen that commit's run of the tests under Actions and re-run it. A run started by hand doesn't count.")
                return note(f"{text}\n\nNothing was changed. The sync starts by itself when they pass.")
        pull = None if dry_run else open_pull()
        old = now.get(BRANCH)
        if old and not pull and not dry_run and not contains(beta, old):
            raise Stop(f"{BRANCH} has work that is not in {TARGET} and no open pull request. Open one for it, or delete the branch, then run this again.")
        start = old if old and not contains(beta, old) else beta
        commit, conflicts = merge(start, (TARGET, beta), (SOURCE, main))
        if dry_run:
            return note(f"Conflicts: {', '.join(conflicts)}" if conflicts else f"Clean merge of {SOURCE} {main[:12]} into {TARGET} {beta[:12]}.")
        if conflicts:
            report_conflict(main, beta, conflicts)
        if heads() != now:
            continue  # someone pushed meanwhile: start over with the new heads
        if commit != old:
            # No force. If the sync branch moved, this is refused and the next round looks again.
            r = git("push", "origin", f"{commit}:refs/heads/{BRANCH}", check=False)
            if r.returncode and ("non-fast-forward" in r.stderr or "fetch first" in r.stderr):
                continue
            if r.returncode:
                raise Stop("Could not push the sync branch. If main changed a workflow file, the built-in token may not be allowed to push it: "
                           f"use the sync app or sync by hand (docs/BRANCHING_AND_RELEASE_STRATEGY.md). {r.stderr.strip()[-300:]}")
        title, body = f"Sync main into prod-beta ({main[:7]})", describe(main, beta)
        if pull:
            gh("PATCH", f"pulls/{pull['number']}", {"title": title, "body": body})
        else:
            pull = gh("POST", "pulls", {"title": title, "body": body, "head": BRANCH, "base": TARGET})
        close_conflict()
        return note(f"Pull request: {pull['html_url']}\n\nmain {main}\nprod-beta {beta}\nmerge {commit}\n\n{checks(commit)}")
    raise Stop("The branches kept changing. The next push to main, or a manual run, will try again.")


if __name__ == "__main__":
    try:
        sync("--dry-run" in sys.argv[1:])
    except Stop as problem:
        note(f"Stopped: {problem}")
        sys.exit(1)
