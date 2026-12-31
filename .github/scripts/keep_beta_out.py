"""Stop beta work from reaching main by accident. Runs on every pull request into main.

It compares the pull request with prod-beta and with every commercial/* branch, merged or not, and fails when it:

  1. carries commits that exist only there,
  2. adds or changes a file that exists only there, or
  3. adds three or more lines that were first written there (a copy or a cherry-pick into a file both have).

A fix found on prod-beta that main needs too is a good reason for the third. Say so in a commit message of the pull request:

    Shared-with-beta: the crash also happens in the normal app

A commercial/* branch may need work that is still in a pull request into main, and merge it. Those commits are main's, but until then
only the commercial branch has them, so that pull request would look like beta work. The commercial branch can say which commit it is
built on, in any of its commit messages:

    Built-on: 36d1d4ecc6bacb3ece38424b1ed32f75f511c31f

That counts for that branch alone, and only for work it merged in: never for commits made on the branch itself, for anything that
prod-beta or another commercial branch has, or for what the branch adds to those files. The pull request can't say it about itself.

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
BUILT_ON = re.compile(r"^Built-on: ([0-9a-f]{40})\s*$", re.M)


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


def built_on(beta, base):
    """Commits of main's line that this commercial branch merged and names. Everything else it has is its own."""
    if "/commercial/" not in beta:  # what is on prod-beta went through a decision already, so only a merge into main can free it
        return []
    named = set(BUILT_ON.findall(git("log", "--format=%B", beta, f"^{base}")))
    if not named:
        return []
    merged = set(split(git("rev-list", beta, f"^{base}"))) - set(split(git("rev-list", "--first-parent", beta, f"^{base}")))
    return sorted(named & merged)


def beta_refs():
    return split(git("for-each-ref", "--format=%(refname)", *REFS))


def check(base, head, betas=None):
    """Returns the reasons to refuse."""
    betas = beta_refs() if betas is None else betas
    if not betas:
        return []
    fork = git("merge-base", base, head).strip()
    in_base = set(split(git("ls-tree", "-r", "-z", "--name-only", base), "\0"))
    commits, files, lines = set(), set(), set()
    for beta in betas:
        start, below = git("merge-base", base, beta).strip(), built_on(beta, base)
        commits |= set(split(git("rev-list", beta, f"^{base}", *(f"^{c}" for c in below))))
        new = set(split(git("diff", "-z", "--name-only", "--no-renames", "--diff-filter=A", start, beta), "\0")) - in_base
        added = added_lines(start, beta)
        for commit in below:
            new -= set(split(git("ls-tree", "-r", "-z", "--name-only", commit), "\0"))
            added -= added_lines(git("merge-base", base, commit).strip(), commit)
        files |= new
        lines |= added
    problems = []
    carried = [c for c in split(git("rev-list", head, f"^{base}")) if c in commits]
    if carried:
        problems.append(f"{len(carried)} commit(s) that exist only on the beta branches, first {carried[-1][:12]}")
    touched = set(split(git("diff", "-z", "--name-only", "--no-renames", "--diff-filter=AM", fork, head), "\0")) & files
    if touched:
        problems.append("file(s) that exist only on the beta branches: " + ", ".join(sorted(touched)[:10]))
    if problems:
        return problems
    copied = {line for line in added_lines(fork, head) & lines if not known_in(base, line)}
    if len(copied) >= COPIED and not TRAILER.search(git("log", "--format=%B", f"{base}..{head}")):
        problems.append(f"{len(copied)} lines first written on the beta branches. If main needs them too, add a line to a commit message: "
                        "Shared-with-beta: why")
    return problems


if __name__ == "__main__":
    found = check(*sys.argv[1:3])
    print("\n".join(f"This pull request would bring beta work into main: {p}" for p in found) or "No beta work found in this pull request.")
    if found:
        print("Is a commercial/ branch only built on this pull request? Then say so on that branch, not here. How: docs/BRANCHING_AND_RELEASE_STRATEGY.md")
    sys.exit(bool(found))
