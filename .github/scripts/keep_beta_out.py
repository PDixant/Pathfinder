"""Stop beta work from reaching main by accident. Runs on every pull request into main.

It fails when the pull request carries commits that exist only on prod-beta, or adds or changes a file that exists only there.
Bringing the beta to everyone is a decision, not a merge: see docs/BRANCHING_AND_RELEASE_STRATEGY.md.

    python .github/scripts/keep_beta_out.py BASE_SHA HEAD_SHA [BETA_REF]
"""
import subprocess
import sys


def lines(*args):
    return [x for x in subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.split("\0" if "-z" in args else "\n") if x]


def check(base, head, beta="origin/prod-beta"):
    """Returns the reasons to refuse."""
    fork = lines("merge-base", base, head)[0]
    # Commits the beta has through main, or through a sync, are shared. Only what main lacks counts.
    only_beta = set(lines("rev-list", beta, f"^{base}"))
    carried = [c for c in lines("rev-list", head, f"^{base}") if c in only_beta]
    beta_files = set(lines("ls-tree", "-r", "-z", "--name-only", beta)) - set(lines("ls-tree", "-r", "-z", "--name-only", base))
    touched = set(lines("diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", fork, head))
    problems = [f"{len(carried)} commit(s) that exist only on prod-beta, first {carried[-1][:12]}"] if carried else []
    if touched & beta_files:
        problems.append("file(s) that exist only on prod-beta: " + ", ".join(sorted(touched & beta_files)[:10]))
    return problems


if __name__ == "__main__":
    found = check(*sys.argv[1:])
    print("\n".join(f"This pull request would bring beta work into main: {p}" for p in found) or "No beta work in this pull request.")
    sys.exit(bool(found))
