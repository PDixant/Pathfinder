"""What the runs of a workflow prove about one commit. Used to sync prod-beta, to judge pull requests, and to skip a second round.

A green run alone proves little. One started by hand with "full" off is green, and so is one for another target. So this looks at the
commit, at what started the run, and at the jobs by name, in the newest attempt.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also when a test loads this file by its path
import choose_jobs  # noqa: E402

TESTS = "tests.yml"


def gh(method, path, body=None):
    args = ["gh", "api", "--method", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    r = subprocess.run([*args, "--input", "-"] if body is not None else args, input=json.dumps(body) if body is not None else None,
                       capture_output=True, text=True, timeout=90, check=True)
    return json.loads(r.stdout) if r.stdout.strip() else None


def runs(ask, sha, workflow=TESTS):
    """This workflow's runs on exactly this commit, newest attempt first."""
    found = ask("GET", f"actions/workflows/{workflow}/runs?head_sha={sha}&per_page=100")["workflow_runs"]
    mine = [r for r in found if r["head_sha"] == sha and r["path"].split("@")[0] == f".github/workflows/{workflow}"]
    return sorted(mine, key=lambda r: (r["run_started_at"], r["id"]), reverse=True)


def results(ask, run):
    """Job name -> how it ended, in the newest attempt. If a name comes twice, the worse one counts."""
    ended = {}
    for job in ask("GET", f"actions/runs/{run['id']}/jobs?filter=latest&per_page=100")["jobs"]:
        if ended.get(job["name"], "success") == "success":
            ended[job["name"]] = job["conclusion"]
    return ended


def gaps(ended, chosen):
    """What had to pass and didn't."""
    return [f"{name}: {ended.get(name) or 'not run'}" for name in choose_jobs.names(chosen) if ended.get(name) != "success"]


def main_passed(ask, sha):
    """Whether main's own push of this commit passed everything. Returns (yes, why not, whether that needs a person).
    A run by hand, for a pull request, or of another commit is no answer."""
    repo = os.environ["GITHUB_REPOSITORY"]
    own = [r for r in runs(ask, sha) if r["event"] == "push" and r["head_branch"] == "main" and (r["head_repository"] or {}).get("full_name") == repo]
    if not own:
        return False, "its tests never started", True
    if own[0]["status"] != "completed":
        return False, "its tests are still running", False
    if own[0]["conclusion"] != "success":
        return False, f"its tests ended with {own[0]['conclusion']}: {own[0]['html_url']}", own[0]["conclusion"] == "cancelled"
    missing = gaps(results(ask, own[0]), choose_jobs.choose("push", "refs/heads/main"))
    return (False, f"its tests left something out ({', '.join(missing[:3])}): {own[0]['html_url']}", True) if missing else (True, "", False)


def tested(ask, sha, chosen, target, number=None, exact=False):
    """Whether this commit passed all of `chosen` for a pull request into `target`. Returns (state, why).

    number  only runs of that pull request count, or of any pull request into the target if this is None
    exact   the commit already contains the newest target, so its own files are what the merge will be. Only then does a run
            by hand say anything: it tests the branch by itself, not merged with the target
    """
    mine = re.compile(rf"#{number or '[0-9]+'} into {re.escape(target)}: ")  # run-name in tests.yml puts this first
    short = []
    for run in runs(ask, sha):
        by_hand = run["event"] == "workflow_dispatch" and exact
        if not by_hand and not (run["event"] == "pull_request" and mine.match(run["display_title"])):
            continue
        if run["status"] != "completed":
            if by_hand:
                continue
            return "pending", "The newest tests are not finished"
        ended = results(ask, run)
        if not ended or (by_hand and run["conclusion"] == "cancelled"):
            continue  # waits for someone to approve it, or was stopped
        if run["conclusion"] != "success":
            return "failure", f"The tests ended with: {run['conclusion']}"
        missing = gaps(ended, chosen)
        if not missing:
            return "success", run["html_url"]
        short = short or missing
    if short:
        return "failure", f"Green, but {len(short)} of the jobs that this needs did not pass, such as {short[0]}"
    return "pending", "No tests of this commit for this target yet"
