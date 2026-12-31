"""Bring main into prod-beta through a pull request. One direction only, never by force, never straight onto a branch people use.

    python .github/scripts/sync_prod_beta.py            # what the workflow runs
    python .github/scripts/sync_prod_beta.py --dry-run  # merge locally, change nothing on GitHub
    python .github/scripts/sync_prod_beta.py --interface DIR  # merge locally, and put the merged ui/ there
    python .github/scripts/sync_prod_beta.py --built DIR      # the same as the first, with the interface that was built from it

It starts only from a commit of main whose own push passed every test, whatever started this script. If main has moved on to a commit
that is still being tested or that failed, nothing happens: the run that tests that commit starts the next sync.

What it does: takes prod-beta (or the open sync branch, so a person's conflict fixes are kept), merges main with a real merge
commit, pushes the sync branch and opens or updates one pull request. A conflict is reported in one issue and nothing is pushed.

jobwatcher/ui_dist is made from ui/, so a merge of it means nothing. If both branches changed ui/, it is built again from the merged
ui/, whether Git saw a conflict there or not. That runs npm packages, so another job does it, without any right to write
(sync-prod-beta.yml). A conflict anywhere else is still for a person.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import choose_jobs  # noqa: E402
import proof  # noqa: E402

SOURCE, TARGET = "main", "prod-beta"
BRANCH = "sync/main-to-prod-beta-auto"
ISSUE_TITLE = "main does not merge cleanly into prod-beta"
CHECKS = (proof.TESTS, "extension.yml", "beta-installers.yml")  # whichever of these prod-beta has
FULL = "Everything, started by hand"  # run-name in tests.yml, for a run that isn't finished
BUILT = "jobwatcher/ui_dist/"  # made from ui/, so a conflict there is rebuilt, not edited
BUILT_FILE = re.compile(r"(assets/)?[A-Za-z0-9][A-Za-z0-9@._-]*")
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


class Rebuild(Exception):
    """Only the interface has to be built again. Holds the merged commit, whose jobwatcher/ui_dist is of no use yet."""


def holds(commit, path, cwd=None):
    """What a folder holds, as one hash. Two folders with the same one are the same, file by file."""
    return git("rev-parse", "--verify", "--quiet", f"{commit}:{path.rstrip('/')}", check=False, cwd=cwd).stdout.strip()


def built_interface(folder):
    """The files of a build, checked before they are used: made by npm packages, in a job that can't write anything itself."""
    root, found = Path(folder), []
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink() or not (path.is_dir() or path.is_file()) or not BUILT_FILE.fullmatch(name):
            raise Stop(f"The new build of the interface has something that doesn't belong there: {name[:80]!r}")
        found += [name] if path.is_file() else []
    if not {"index.html", "assets/app.js", "assets/app.css"} <= set(found) or len(found) > 200 or sum((root / n).stat().st_size for n in found) > 20_000_000:
        raise Stop("The new build of the interface is not complete, or far too large.")
    return found


def put_interface(where, folder):
    """Replace jobwatcher/ui_dist with this build, ready to commit."""
    names = built_interface(folder)
    git("rm", "-rq", "--ignore-unmatch", "--", BUILT, cwd=where)
    for name in names:
        (Path(where) / BUILT / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(folder) / name, Path(where) / BUILT / name)
    git("add", "-A", "--", BUILT, cwd=where)


def right_interface(where, commits, built):
    """Make jobwatcher/ui_dist fit the merged ui/. `built` is (folder, the hash of the ui/ it was made from). Returns whether it does."""
    now = holds("HEAD", "ui", where)
    same = [c for c in commits if holds(c, "ui", where) == now]
    if not now or (same and holds(same[0], BUILT, where) == holds("HEAD", BUILT, where)):
        return True
    if not same and (not built or built[1] != now):
        return False
    if same:  # only one side changed ui/, and its own tests compared it with this build
        git("rm", "-rq", "--ignore-unmatch", "--", BUILT, cwd=where)
        git("checkout", same[0], "--", BUILT, cwd=where)
    else:
        put_interface(where, built[0])
    if git("diff", "--cached", "--quiet", check=False, cwd=where).returncode:
        more = "" if same else f"\n\n{BUILT} was built again from the merged ui/."
        git("commit", "--quiet", "--amend", "-m", git("log", "-1", "--format=%B", cwd=where).stdout.strip() + more, cwd=where)
    return True


def merge(start, *parts, built=None):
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
                    if not all(f.startswith(BUILT) for f in files if f):
                        return None, [f for f in files if f]
                    # Any version will do for now: right_interface() decides.
                    git("rm", "-rq", "--cached", "--ignore-unmatch", "--", BUILT, cwd=tree)
                    shutil.rmtree(os.path.join(tree, BUILT), ignore_errors=True)
                    git("checkout", sha, "--", BUILT, cwd=tree)
                    git("commit", "--quiet", "--no-edit", "--cleanup=strip", cwd=tree)  # without Git's list of conflicts
            commit = git("rev-parse", "HEAD", cwd=tree).stdout.strip()
            if commit != start and not right_interface(tree, [start, *(sha for _, sha in parts)], built):
                raise Rebuild(commit)
            return git("rev-parse", "HEAD", cwd=tree).stdout.strip(), []
        finally:
            git("worktree", "remove", "--force", tree, check=False)


def beginning(now):
    """prod-beta, or the sync branch if it has something that prod-beta doesn't: fixes that a person made there are kept."""
    old, beta = now.get(BRANCH), now[TARGET]
    return old if old and not contains(beta, old) else beta


def new_workflows(commit, *known):
    """Workflows in a version that none of these commits has. GitHub refuses those from the built-in token."""
    listed = lambda ref: set(git("ls-tree", "-r", ref, "--", ".github/workflows").stdout.splitlines())  # noqa: E731
    return sorted(line.split("\t")[1].rsplit("/", 1)[1] for line in listed(commit).difference(*map(listed, known)))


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
    checks = "" if by_app() else ("**Checks:** every test runs on this exact commit, and `trusted-gate (prod-beta)` follows when they are done. GitHub doesn't "
                                  "show those runs here or count them for a required check. **Approve workflows to run** adds one that counts. Once the "
                                  "others passed, it repeats only the Linux part.\n\n")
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


def output(**values):
    """For the next jobs in sync-prod-beta.yml."""
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.writelines(f"{name}={value}\n" for name, value in values.items())


def interface(folder):
    """Put the merged ui/ into the folder and say which one it is. Needs no rights: it reads what everyone can read."""
    now = heads()
    try:
        merge(beginning(now), (TARGET, now[TARGET]), (SOURCE, now[SOURCE]))
    except Rebuild as merged:
        os.makedirs(folder, exist_ok=True)
        archive = os.path.join(folder, "ui.tar")
        git("archive", "--format=tar", "-o", archive, str(merged), "ui")
        subprocess.run(["tar", "-xf", archive, "-C", folder], check=True)
        os.remove(archive)
        output(ui=holds(str(merged), "ui"))
        return note(f"The merged interface: {holds(str(merged), 'ui')}")
    note("The interface doesn't have to be built any more. The branches changed meanwhile, and the next sync looks again.")


def sync(dry_run=False, built=None):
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
        try:
            commit, conflicts = merge(beginning(now), (TARGET, beta), (SOURCE, main), built=built)
        except Rebuild:
            if built:
                raise Stop("The interface changed on a branch while it was built. Start this again: Actions, sync main into prod-beta, Run workflow.") from None
            if not dry_run:
                output(build="true")
            return note(f"Both branches changed `ui/`, so `{BUILT}` has to be built again from the merged files. Nothing was pushed yet.")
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
                mixed = new_workflows(commit, main, beta)
                why = f"The merge makes a version of {', '.join(mixed)} that neither branch has, and GitHub doesn't let this token push one. " if mixed else ""
                raise Stop(f"Could not push the sync branch. {why}Sync by hand (docs/BRANCHING_AND_RELEASE_STRATEGY.md). {r.stderr.strip()[-300:]}")
        title, body = f"Sync main into prod-beta ({main[:7]})", describe(main, beta)
        if pull:
            gh("PATCH", f"pulls/{pull['number']}", {"title": title, "body": body})
        else:
            pull = gh("POST", "pulls", {"title": title, "body": body, "head": BRANCH, "base": TARGET})
        close_conflict()
        note(f"Pull request: {pull['html_url']}\n\nmain {main}\nprod-beta {beta}\nmerge {commit}\n\n{checks(commit)}")
        return None if by_app() else output(pull=pull["number"])
    raise Stop("The branches kept changing. The next push to main, or a manual run, will try again.")


if __name__ == "__main__":
    args = sys.argv[1:]
    try:
        if args[:1] == ["--interface"]:
            interface(args[1])
        else:
            sync("--dry-run" in args, (args[1], os.environ["UI"]) if args[:1] == ["--built"] else None)
    except Stop as problem:
        note(f"Stopped: {problem}")
        sys.exit(1)
