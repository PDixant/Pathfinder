"""Stop beta work from reaching main by accident. Runs on every pull request into main.

It compares the pull request with prod-beta and with every commercial/* branch, merged or not, and fails when it:

  1. carries commits that exist only there,
  2. adds or changes a file that exists only there, or
  3. adds three or more lines that were first written there (a copy or a cherry-pick into a file both have).

A fix found on prod-beta that main needs too is a good reason for the third. Say so in a commit message of the pull request:

    Shared-with-beta: the crash also happens in the normal app

A commercial/* branch may need work that is still in a pull request into main, and merge it. Those commits are main's, but until then
only the commercial branch has them, so that pull request would look like beta work. The commercial branch can say which commit it is
built on, in the message of a commit made on it:

    Built-on: 36d1d4ecc6bacb3ece38424b1ed32f75f511c31f

That is a claim, and proves nothing. It counts when GitHub's own records confirm it, which no commit can write: a pull request from a
branch of this repository into main has that commit, and every commit it brings was in that pull request before any beta branch had it.
The records are the pull requests and the log of pushes. If they can't be read or don't settle it, the claim doesn't count.

A confirmed claim counts for that branch alone. It never covers what the branch itself wrote, also when that was copied into the pull
request, or anything that prod-beta or another commercial branch has.

This catches accidents and careless copying. It cannot catch code that was rewritten, and it is no reason to skip reading the change.

    python .github/scripts/keep_beta_out.py BASE_SHA HEAD_SHA
"""
import json
import os
import re
import subprocess
import sys

REFS = ("refs/remotes/origin/prod-beta", "refs/remotes/origin/commercial/")
BUILT = [":(exclude)jobwatcher/ui_dist", ":(exclude,glob)**/package-lock.json"]  # made from other files, which are compared
LONG, COPIED = 30, 3  # shorter lines, such as a lone bracket or a common import, prove nothing
TRAILER = re.compile(r"^Shared-with-beta: \S.{4,}$", re.M)
BUILT_ON = re.compile(r"^Built-on: ([0-9a-f]{40})\s*$", re.M)
BETAS = re.compile(r"refs/heads/(prod-beta$|commercial/|hold/|sync/)")  # where beta work is made, kept or prepared
AIMED = ("base_ref_changed", "automatic_base_change_succeeded", "reopened")  # from then on it is a pull request into main, not before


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


class Unproven(Exception):
    """GitHub's records don't show it, or can't be read."""


def records(path):
    """A list from GitHub, all of its pages."""
    out = subprocess.run(["gh", "api", "--paginate", "--jq", ".[]", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"],
                         capture_output=True, text=True, encoding="utf-8", timeout=120, check=True).stdout
    return [json.loads(line) for line in split(out)]


def here(commit):
    """Whether this copy has that commit. One that no branch has any more can still be fetched for a while."""
    def known():
        return subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True).returncode == 0
    return known() or (subprocess.run(["git", "fetch", "-q", "--no-tags", "origin", commit], capture_output=True).returncode == 0 and known())


def arrivals(log, mine, work, base):
    """commit -> when a branch that `mine` picks first had it, by GitHub's clock and not by the date in the commit."""
    first = {}
    for push in log:
        left = work - first.keys()
        if not left:
            break
        if push["activity_type"] == "branch_deletion" or not mine(push["ref"]):
            continue
        if not here(push["after"]):
            raise Unproven(f"{push['ref'].removeprefix('refs/heads/')} once had {push['after'][:12]}, which is gone, so nobody can tell what was in it")
        first.update(dict.fromkeys(left.intersection(split(git("rev-list", push["after"], f"^{base}"))), push["timestamp"]))
    return first


def confirm(commit, base, ask):
    """Raises Unproven unless all that this commit would bring into main was in a pull request into main before any beta branch had it."""
    work = set(split(git("rev-list", commit, f"^{base}")))
    log = sorted(ask("activity?per_page=100"), key=lambda p: p["timestamp"])
    if not log or not any(p["activity_type"] == "branch_creation" and p["ref"] == "refs/heads/main" and p["timestamp"] == log[0]["timestamp"] for p in log):
        raise Unproven("GitHub's log of pushes doesn't go back to the start")
    beta, why = None, "no pull request into main has it"
    for pull in ask(f"commits/{commit}/pulls?per_page=100"):
        head, ref = pull["head"], "refs/heads/" + pull["head"]["ref"]
        if pull["base"]["ref"] != "main" or not (pull["state"] == "open" or pull["merged_at"]) or BETAS.match(ref):
            continue
        if not head["repo"] or head["repo"]["id"] != pull["base"]["repo"]["id"]:  # the log has only this repository's pushes
            continue
        if not here(head["sha"]) or subprocess.run(["git", "merge-base", "--is-ancestor", commit, head["sha"]]).returncode:
            continue
        since = max([pull["created_at"], *(e["created_at"] for e in ask(f"issues/{pull['number']}/events?per_page=100") if e["event"] in AIMED)])
        ours = arrivals(log, ref.__eq__, work, base)
        beta = beta or arrivals(log, BETAS.match, work, base)
        early = [c for c in work if not (c in ours and c in beta and max(ours[c], since) < beta[c])]
        if not early:
            return
        why = f"a beta branch had {min(early, key=lambda c: beta.get(c, ''))[:12]} before #{pull['number']} brought it towards main"
    raise Unproven(why)


def built_on(beta, base, ask):
    """The commits of main's line that this commercial branch merged and names, and what is wrong with the other claims."""
    if "/commercial/" not in beta:  # what is on prod-beta went through a decision already, so only a merge into main can free it
        return [], []
    own = split(git("rev-list", "--first-parent", beta, f"^{base}"))
    named = sorted(set(BUILT_ON.findall(git("log", "--first-parent", "--format=%B", beta, f"^{base}"))))
    merged, good, bad = set(split(git("rev-list", beta, f"^{base}"))) - set(own), [], []
    for commit in named:
        try:
            if commit not in merged:
                raise Unproven("it was not merged into this branch from another one, or main already has it")
            confirm(commit, base, ask)
            good.append(commit)
        except Unproven as e:
            bad.append((commit, str(e)))
        except (subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError) as e:
            bad.append((commit, f"GitHub's records can't be read ({type(e).__name__})"))
    return good, [f"{beta.removeprefix('refs/remotes/origin/')} says it is built on {c[:12]}. That doesn't count: {why}" for c, why in bad]


def written_on(beta, base, below, files, lines):
    """Which of these files and lines the commits made for this branch wrote, when their parents didn't have them. What was copied from
    here into the pull request stays beta work, although the pull request has it too."""
    outside = [beta, f"^{base}", *(f"^{c}" for c in below)]
    made = files.intersection(split(git("log", "-z", "--cc", "--format=", "--name-only", "--no-renames", "--diff-filter=A", *outside), "\0"))
    wrote = set()
    for one in split(git("log", "-p", "--cc", "--unified=0", "--no-color", "--no-ext-diff", "--no-renames", "--format=%x00%P", *outside, "--", ".", *BUILT), "\0"):
        parents, _, patch = one.partition("\n")
        plus = "+" * max(1, len(parents.split()))  # a merge has one column for each parent
        new = {x[len(plus):].strip() for x in patch.split("\n") if x.startswith(plus) and not x.startswith("+++ ")} & lines - wrote
        wrote |= {line for line in new if not any(known_in(p, line) for p in parents.split())}
    return made, wrote


def beta_refs():
    return split(git("for-each-ref", "--format=%(refname)", *REFS))


def check(base, head, betas=None, ask=records):
    """Returns the reasons to refuse."""
    betas = beta_refs() if betas is None else betas
    if not betas:
        return []
    fork = git("merge-base", base, head).strip()
    in_base = set(split(git("ls-tree", "-r", "-z", "--name-only", base), "\0"))
    commits, files, lines, claims = set(), set(), set(), []
    for beta in betas:
        start, (below, refused) = git("merge-base", base, beta).strip(), built_on(beta, base, ask)
        claims += refused
        commits |= set(split(git("rev-list", beta, f"^{base}", *(f"^{c}" for c in below))))
        new = set(split(git("diff", "-z", "--name-only", "--no-renames", "--diff-filter=A", start, beta), "\0")) - in_base
        added = added_lines(start, beta)
        if below:
            theirs = [new.intersection(split(git("ls-tree", "-r", "-z", "--name-only", c), "\0")) for c in below]
            lent = [added & added_lines(git("merge-base", base, c).strip(), c) for c in below]
            shared, said = set().union(*theirs), set().union(*lent)
            made, wrote = written_on(beta, base, below, shared, said)
            new, added = new - (shared - made), added - (said - wrote)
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
        return problems + claims
    copied = {line for line in added_lines(fork, head) & lines if not known_in(base, line)}
    if len(copied) >= COPIED and not TRAILER.search(git("log", "--format=%B", f"{base}..{head}")):
        problems.append(f"{len(copied)} lines first written on the beta branches. If main needs them too, add a line to a commit message: "
                        "Shared-with-beta: why")
        problems += claims
    return problems


if __name__ == "__main__":
    found = check(*sys.argv[1:3])
    print("\n- ".join(["This pull request would bring beta work into main:", *found]) if found else "No beta work found in this pull request.")
    if found:
        print("Is a commercial/ branch only built on this pull request? Then say so on that branch, not here. How: docs/BRANCHING_AND_RELEASE_STRATEGY.md")
    sys.exit(bool(found))
