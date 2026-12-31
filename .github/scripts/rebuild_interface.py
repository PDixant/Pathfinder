"""Add the new build of the interface to a pull request in which Dependabot raised its npm packages.

    python .github/scripts/rebuild_interface.py --ask      # may this be done, and for which ui/?
    python .github/scripts/rebuild_interface.py DIR        # put that build on the branch

Dependabot changes ui/package.json and its lock file. The app ships what is built from them, so its pull requests always failed until
someone built the interface. The tests of the pull request have just built it, without any rights, to compare it. This takes those
files. It never installs a package or runs anything that came with one, and the tests build and compare it all again afterwards.

It does this only for a branch that Dependabot made and that changes nothing but those two files.
"""
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync_prod_beta import BUILT, Stop, gh, git, holds, note, output, put_interface  # noqa: E402

BRANCH = re.compile(r"dependabot/npm_and_yarn/ui/[A-Za-z0-9@._/-]+")
ONLY = {"ui/package.json", "ui/package-lock.json"}
# With the last words Dependabot may still bring its branch up to date, over this commit. Then this runs again.
MESSAGE = "Rebuild the interface with the new packages\n\n[dependabot skip]"


def allowed(branch, sha):
    """The hash of the ui/ to build, if this is a plain update of packages by Dependabot and the branch is still there."""
    if not BRANCH.fullmatch(branch) or ".." in branch or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise Stop("This is not a branch that Dependabot made for the interface.")
    now = git("ls-remote", "origin", f"refs/heads/{branch}").stdout.split("\t")[0]
    if now != sha:
        return None
    git("fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{branch}:refs/rebuilt", "+refs/heads/main:refs/remotes/origin/main")
    changed = set(git("diff", "--name-only", "--no-renames", f"origin/main...{sha}").stdout.splitlines())
    if not changed or changed - ONLY:
        raise Stop(f"This pull request changes more than the packages, or nothing: {', '.join(sorted(changed - ONLY)[:5]) or 'no files'}. Build it by hand.")
    return holds(sha, "ui")


def was_built(run, ui, sha):
    """Whether the tests of exactly this commit kept a build of this ui/. They don't if they failed for another reason, or if main
    has another ui/ by now: they test the branch merged with main."""
    kept = gh("GET", f"actions/runs/{int(run)}/artifacts?name=interface-{ui}")["artifacts"]
    return any(a["name"] == f"interface-{ui}" and not a["expired"] and a["workflow_run"]["head_sha"] == sha for a in kept)


def main(args):
    branch, sha = os.environ["BRANCH"], os.environ["SHA"]
    ui = allowed(branch, sha)
    if not ui:
        return note("The branch has a newer commit by now. Its own tests bring this back.")
    if args == ["--ask"]:
        if was_built(os.environ["RUN"], ui, sha):
            return output(ui=ui)
        return note("The tests failed for another reason than an old build, or `main` has a newer `ui/`. Read them, or bring the branch up to date.")
    with tempfile.TemporaryDirectory() as tmp:
        tree = os.path.join(tmp, "branch")
        git("worktree", "add", "--quiet", "--detach", tree, sha)
        try:
            put_interface(tree, args[0])
            if not git("diff", "--cached", "--quiet", check=False, cwd=tree).returncode:
                return note(f"`{BUILT}` is right already, so something else failed. Read the tests.")
            git("commit", "--quiet", "-m", MESSAGE, cwd=tree)
            commit = git("rev-parse", "HEAD", cwd=tree).stdout.strip()
        finally:
            git("worktree", "remove", "--force", tree, check=False)
    git("push", "origin", f"{commit}:refs/heads/{branch}")  # no force: refused if the branch moved meanwhile
    return note(f"Added the new build to `{branch}` as {commit[:12]}. Next, on the pull request: **Approve workflows to run**.")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Stop as problem:
        note(f"Stopped: {problem}")
        sys.exit(1)
