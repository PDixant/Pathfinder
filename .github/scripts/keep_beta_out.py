"""Stop beta work from reaching main by accident. Runs on every pull request into main.

It compares the pull request with prod-beta and with every commercial/* branch, merged or not, and fails when it:

  1. carries commits that exist only there,
  2. adds or changes a file that exists only there, or
  3. adds three or more lines that were first written there (a copy or a cherry-pick into a file both have).

A fix found on prod-beta that main needs too is a good reason for the third. Say so in a commit message of the pull request:

    Shared-with-beta: the crash also happens in the normal app

This catches accidents and careless copying. It cannot catch code that was rewritten, and it is no reason to skip reading the change.

    python .github/scripts/keep_beta_out.py BASE_SHA HEAD_SHA
"""
import re
import subprocess
import sys

REFS = ("refs/remotes/origin/prod-beta", "refs/remotes/origin/commercial/")
BUILT = [":(exclude)jobwatcher/ui_dist", ":(exclude,glob)**/package-lock.json"]  # made from other files, which are compared
LONG, COPIED = 30, 3  # shorter lines, such as a lone bracket or a common import, prove nothing
TRAILER = re.compile(r"^Shared-with-beta: \S.{4,}$", re.M)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def split(text, by="\n"):
    return [x for x in text.split(by) if x]


def added_lines(start, end):
    text = git("diff", "--unified=0", "--no-color", "--no-ext-diff", start, end, "--", ".", *BUILT)
    return {line[1:].strip() for line in text.split("\n") if line.startswith("+") and not line.startswith("+++") and len(line.strip()) > LONG}


def known_in(ref, line):
    """Whether the line is already somewhere in that version, so that using it once more says nothing."""
    return subprocess.run(["git", "grep", "-q", "-F", "-e", line, ref, "--"], capture_output=True).returncode == 0


def beta_refs():
    return split(git("for-each-ref", "--format=%(refname)", *REFS))


def check(base, head, betas=None):
    """Returns the reasons to refuse."""
    betas = beta_refs() if betas is None else betas
    if not betas:
        return []
    fork = git("merge-base", base, head).strip()
    in_base = set(split(git("ls-tree", "-r", "-z", "--name-only", base), "\0"))
    commits, files, lines = set(split(git("rev-list", *betas, f"^{base}"))), set(), set()
    for beta in betas:
        start = git("merge-base", base, beta).strip()
        files |= set(split(git("diff", "-z", "--name-only", "--no-renames", "--diff-filter=A", start, beta), "\0")) - in_base
        lines |= added_lines(start, beta)
    problems = []
    carried = [c for c in split(git("rev-list", head, f"^{base}")) if c in commits]
    if carried:
        problems.append(f"{len(carried)} commit(s) that exist only on the beta branches, first {carried[-1][:12]}")
    touched = set(split(git("diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", fork, head), "\0")) & files
    if touched:
        problems.append("file(s) that exist only on the beta branches: " + ", ".join(sorted(touched)[:10]))
    copied = {line for line in added_lines(fork, head) & lines if not known_in(base, line)}
    if len(copied) >= COPIED and not carried and not touched and not TRAILER.search(git("log", "--format=%B", f"{base}..{head}")):
        problems.append(f"{len(copied)} lines first written on the beta branches. If main needs them too, add a line to a commit message: "
                        "Shared-with-beta: why")
    return problems


if __name__ == "__main__":
    found = check(*sys.argv[1:3])
    print("\n".join(f"This pull request would bring beta work into main: {p}" for p in found) or "No beta work found in this pull request.")
    sys.exit(bool(found))
