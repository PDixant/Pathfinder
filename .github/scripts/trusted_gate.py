"""Judge a pull request from outside it. The tests run the pull request's own copy of the workflow, so a change there could make
`all-checks` pass by itself. This runs from main after the tests finish, never runs code from the pull request, and sets one
commit status on the pull request's newest commit:

  success   every job that main's own rules ask for passed on this commit, for this pull request and its target. The files that
            decide what is checked are the reviewed ones, and no beta work goes to main
  failure   one of those is not so. A change to the checks themselves always lands here: read it, then merge it on purpose
  pending   there is nothing to judge yet

The status is `trusted-gate` for main and `trusted-gate (prod-beta)` for prod-beta, so passing for one target is no pass for the
other. A new commit has no status. A target that moves on later doesn't change a status: that is what "Require branches to be up to
date before merging" is for, and it belongs together with this check.

Someone who can push to this repository can still set a status by hand; this protects against mistakes and against pull requests
from outside, not against its own maintainers.

GitHub starts nothing after runs that its built-in token started. For a sync made that way, sync-prod-beta.yml waits for the tests
and then runs this. By hand: Actions, trusted gate, Run workflow, with the number of the pull request.
"""
import json
import os
import subprocess
import sys
import time
from urllib.parse import quote

import choose_jobs
import keep_beta_out
import proof

DECIDES = (".github/workflows", ".github/scripts", ".github/gitleaks", "tests/test_ci_gate.py", "tests/test_ci_routing.py",
           "tests/test_branch_isolation.py", "tests/test_secret_scanning.py", "packaging/publish_release.py", "packaging/release.py",
           "jobwatcher/assets/update_trust.json", "jobwatcher/assets/update_trust_beta.json")  # whose updates the app installs


def context(base):
    return "trusted-gate" if base == "main" else f"trusted-gate ({base})"


def entries(ref):
    """path -> blob of every file that decides what is checked, in that commit."""
    out = keep_beta_out.git("ls-tree", "-r", "-z", ref, "--", *DECIDES)
    return {line.split("\t", 1)[1]: line.split("\t", 1)[0] for line in out.split("\0") if line}


def changed_gate(head, *reviewed):
    """Files that differ from every reviewed version (the target branch's, and main's: a sync brings main's into beta)."""
    mine, known = entries(head), [entries(r) for r in reviewed]
    return sorted(p for p in set(mine).union(*known) if all(mine.get(p) != k.get(p) for k in known))


def merged(base, head):
    """The files as they would be after the merge, or None if they conflict. A branch from before a change to the checks on its
    target didn't change them itself."""
    r = subprocess.run(["git", "merge-tree", "--write-tree", base, head], capture_output=True, text=True)
    return r.stdout.split("\n")[0] if r.returncode == 0 else None


def verdict(tests, exact, tree, gate_files, beta_problems):
    """Pure, so every way it can go wrong is tested. Returns (state, description)."""
    if beta_problems:
        return "failure", "Beta work in a pull request into main"
    if tests[0] != "success":
        return tests
    if tree is None:
        return "failure", "It conflicts with its target"
    if gate_files:
        return "failure", f"Changes what is checked ({gate_files[0]}{' and others' if len(gate_files) > 1 else ''}). Read it, then merge on purpose"
    return "success", "Everything needed passed on exactly these files" if exact else "Everything needed passed, but its target has moved on since. Update the branch first"


def judge(number):
    pull = proof.gh("GET", f"pulls/{int(number)}")
    if pull["state"] != "open":
        return print(f"#{number} is not open.")
    head, target = pull["head"]["sha"], pull["base"]["ref"]
    base = f"refs/remotes/origin/{target}"
    subprocess.run(["git", "fetch", "--quiet", "--no-tags", "origin", f"+refs/pull/{int(number)}/head:refs/judged", f"+refs/heads/{target}:{base}"], check=True)
    if keep_beta_out.git("rev-parse", "refs/judged").strip() != head:
        return print(f"#{number} just got another commit. Its own tests will bring this back.")
    exact = choose_jobs.contains(head, base)
    needed, _ = choose_jobs.for_pull(target, keep_beta_out.git("rev-parse", base).strip(), head)
    tests, tree = proof.tested(proof.gh, head, needed, target, number, exact), merged(base, head)
    beta = keep_beta_out.check(base, head) if target == "main" else []
    state, why = verdict(tests, exact, tree, changed_gate(tree, base, "refs/remotes/origin/main") if tree else [], beta)
    print(f"#{number} into {target}: {state}. {why}", *beta, sep="\n")
    page = f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
    proof.gh("POST", f"statuses/{head}", {"state": state, "context": context(target), "description": why[:140], "target_url": page})


def wait(number, minutes):
    """Until the tests of the pull request's newest commit have ended, as far as judge() would look at them, or the time is over.
    It decides nothing: judge() asks everything again."""
    pull, end = proof.gh("GET", f"pulls/{int(number)}"), time.monotonic() + minutes * 60
    while time.monotonic() < end:
        # Only whether they ended, so no jobs to compare. "exact" counts the run that the sync started by hand.
        if proof.tested(proof.gh, pull["head"]["sha"], set(), pull["base"]["ref"], number, exact=True)[0] != "pending":
            break
        time.sleep(30)


def main():
    if os.environ.get("PULL"):
        if os.environ.get("WAIT"):
            wait(os.environ["PULL"], int(os.environ["WAIT"]))
        return judge(os.environ["PULL"])
    run = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))["workflow_run"]
    branch = quote(f"{run['head_repository']['owner']['login']}:{run['head_branch']}", safe=":")
    pulls = [p["number"] for p in proof.gh("GET", f"pulls?state=open&head={branch}&per_page=100") if p["head"]["sha"] == run["head_sha"]]
    for number in pulls:
        judge(number)
    if not pulls:
        print("No open pull request has this commit.")


if __name__ == "__main__":
    sys.exit(main())
