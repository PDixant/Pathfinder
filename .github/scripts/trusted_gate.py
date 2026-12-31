"""Judge a pull request from outside it. The tests run the pull request's own copy of the workflow, so a change there could make
`all-checks` pass by itself. This runs from main after the tests finish, never runs code from the pull request, and sets one
commit status, `trusted-gate`, on the exact commit that was tested:

  success   all-checks passed on this commit, the files that decide what is checked are the reviewed ones, and no beta work goes to main
  failure   one of those is not so. A change to the checks themselves always lands here: read it, then merge it on purpose

A new commit has no status, so an old result never counts for it. Someone who can push to this repository can still set a status
by hand; this protects against mistakes and against pull requests from outside, not against its own maintainers.
"""
import json
import os
import subprocess
import sys

import keep_beta_out

CONTEXT = "trusted-gate"
DECIDES = (".github/workflows", ".github/scripts", ".github/gitleaks", "tests/test_ci_gate.py", "tests/test_ci_routing.py",
           "tests/test_branch_isolation.py", "tests/test_secret_scanning.py", "packaging/publish_release.py", "packaging/release.py")


def gh(method, path, body=None):
    args = ["gh", "api", "--method", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    r = subprocess.run([*args, "--input", "-"] if body is not None else args, input=json.dumps(body) if body is not None else None,
                       capture_output=True, text=True, timeout=90, check=True)
    return json.loads(r.stdout) if r.stdout.strip() else None


def entries(ref):
    """path -> blob of every file that decides what is checked, in that commit."""
    out = keep_beta_out.git("ls-tree", "-r", "-z", ref, "--", *DECIDES)
    return {line.split("\t", 1)[1]: line.split("\t", 1)[0] for line in out.split("\0") if line}


def changed_gate(head, *reviewed):
    """Files that differ from every reviewed version (the target branch's, and main's: a sync brings main's into beta)."""
    mine, known = entries(head), [entries(r) for r in reviewed]
    return sorted(p for p in set(mine).union(*known) if all(mine.get(p) != k.get(p) for k in known))


def verdict(run, pull, checks, gate_files, beta_problems):
    """Pure, so every way it can go wrong is tested. Returns (state, description)."""
    if run["head_sha"] != pull["head"]["sha"]:
        return None  # not the newest commit any more: say nothing about it
    if run["path"].split("@")[0] != ".github/workflows/tests.yml":
        return "failure", "The run was not made by the tests workflow"
    mine = [c for c in checks if c["name"] == "all-checks" and c["app"]["slug"] == "github-actions" and c["check_suite"]["id"] == run["check_suite_id"]]
    if run["conclusion"] != "success" or len(mine) != 1 or mine[0]["conclusion"] != "success":
        return "failure", f"The tests ended with: {run['conclusion'] or 'nothing'}"
    if beta_problems:
        return "failure", "Beta work in a pull request into main"
    if gate_files:
        return "failure", f"Changes what is checked ({gate_files[0]}{' and others' if len(gate_files) > 1 else ''}). Read it, then merge on purpose"
    return "success", "Tests passed on this commit, and the checks are the reviewed ones"


def main():
    run = json.load(open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8"))["workflow_run"]
    owner = run["head_repository"]["owner"]["login"]
    pulls = [p for p in gh("GET", f"pulls?state=open&head={owner}:{run['head_branch']}&per_page=20") if p["head"]["sha"] == run["head_sha"]]
    if not pulls:
        return print("No open pull request has this commit.")
    checks = gh("GET", f"commits/{run['head_sha']}/check-runs?check_name=all-checks&filter=all&per_page=100")["check_runs"]
    for pull in pulls:
        base = pull["base"]["ref"]
        subprocess.run(["git", "fetch", "--quiet", "--no-tags", "origin", f"+refs/pull/{pull['number']}/head:refs/judged", f"+refs/heads/{base}:refs/remotes/origin/{base}"], check=True)
        if keep_beta_out.git("rev-parse", "refs/judged").strip() != run["head_sha"]:
            continue
        beta = keep_beta_out.check(f"refs/remotes/origin/{base}", "refs/judged") if base == "main" else []
        result = verdict(run, pull, checks, changed_gate("refs/judged", f"refs/remotes/origin/{base}", "refs/remotes/origin/main"), beta)
        if result:
            print(f"#{pull['number']}: {result[0]}. {result[1]}", *beta, sep="\n")
            gh("POST", f"statuses/{run['head_sha']}", {"state": result[0], "context": CONTEXT, "description": result[1][:140], "target_url": run["html_url"]})


if __name__ == "__main__":
    sys.exit(main())
