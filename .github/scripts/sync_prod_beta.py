"""Bring main into prod-beta through a pull request. One direction only, never by force, never straight onto a branch people use.

    python .github/scripts/sync_prod_beta.py            # what the workflow runs
    python .github/scripts/sync_prod_beta.py --dry-run  # merge locally, change nothing on GitHub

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

SOURCE, TARGET = "main", "prod-beta"
BRANCH = "sync/main-to-prod-beta-auto"
ISSUE_TITLE = "main does not merge cleanly into prod-beta"
CHECKS = ("tests.yml", "extension.yml")  # whichever of these prod-beta has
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
    return (f"Brings the latest `{SOURCE}` into `{TARGET}`. Opened by the sync workflow. It is never merged automatically.\n\n{head}"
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


def start_checks(sha, wait=90):
    """Pull requests made with the built-in token do not start checks by themselves. Ask for them, then make sure they are there."""
    there = [c for c in CHECKS if git("cat-file", "-e", f"{sha}:.github/workflows/{c}", check=False).returncode == 0]
    if CHECKS[0] not in there:
        raise Stop(f"The merged branch has no {CHECKS[0]}, so nothing would be checked.")
    urls = []
    for name in there:
        gh("POST", f"actions/workflows/{name}/dispatches", {"ref": BRANCH, **({"inputs": {"full": "true"}} if name == CHECKS[0] else {})})
        end = time.monotonic() + wait
        while time.monotonic() < end:
            runs = gh("GET", f"actions/workflows/{name}/runs?event=workflow_dispatch&head_sha={sha}")["workflow_runs"]
            if runs:
                urls.append(runs[0]["html_url"])
                break
            time.sleep(3)
        else:
            raise Stop(f"The checks in {name} did not start. The pull request must not be merged on missing checks.")
    return " ".join(urls)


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
        checks = "started by the sync app" if os.environ.get("SYNC_APP") == "true" else start_checks(commit) if commit != old else "unchanged"
        return note(f"Pull request: {pull['html_url']}\n\nmain {main}\nprod-beta {beta}\nmerge {commit}\nchecks: {checks}")
    raise Stop("The branches kept changing. The next push to main, or a manual run, will try again.")


if __name__ == "__main__":
    try:
        sync("--dry-run" in sys.argv[1:])
    except Stop as problem:
        note(f"Stopped: {problem}")
        sys.exit(1)
