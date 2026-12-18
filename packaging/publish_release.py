"""Reconcile a tested source release. Invoked only by the gated release workflow."""
import json
import os
import re
import subprocess
import sys

TAG = re.compile(r"v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z", re.ASCII)


def version(tag):
    match = TAG.fullmatch(tag)
    return tuple(map(int, match.groups())) if match else None


def plan(tag, sha, head, tags, releases):
    """Return whether to create a release with a new/existing tag, or leave GitHub unchanged."""
    if sha != head:
        return "stale"
    requested = version(tag)
    if requested is None:
        raise ValueError("Invalid source release version.")
    if any((version(name) or ()) > requested for name in tags.keys() | releases.keys()):
        return "older"
    if tag in releases:
        if releases[tag].get("draft") or releases[tag].get("prerelease"):
            return "manual"
        if tag not in tags:
            raise ValueError(f"{tag} has a release but no tag; reconcile it manually.")
        return "released"
    if tag in tags:
        if tags[tag] != sha:
            raise ValueError(f"{tag} already points to a different commit; reconcile it manually.")
        return "existing-tag"
    return "new-tag"


def _gh(*args):
    return subprocess.check_output(["gh", *args], text=True, timeout=90)


def _all(endpoint):
    for page in json.loads(_gh("api", "--paginate", "--slurp", endpoint)):
        yield from page


def main(notes):
    repo, tag, sha = os.environ["GH_REPO"], "v" + os.environ["VERSION"], os.environ["COMMIT"]
    if not version(tag) or not re.fullmatch(r"[a-f0-9]{40}", sha):
        raise ValueError("The workflow did not provide a valid release identity.")
    base = f"repos/{repo}"
    tags = {item["name"]: item["commit"]["sha"] for item in _all(f"{base}/tags?per_page=100")}
    releases = {item["tag_name"]: item for item in _all(f"{base}/releases?per_page=100")}
    # Read main after the other lookups so a delayed workflow can't mark an old version latest.
    head = json.loads(_gh("api", f"{base}/branches/main"))["commit"]["sha"]
    action = plan(tag, sha, head, tags, releases)
    if action not in ("new-tag", "existing-tag"):
        print(f"No source release for {tag}: {action}.")
        return
    verify = ["--verify-tag"] if action == "existing-tag" else []
    _gh("release", "create", tag, "--repo", repo, "--target", sha, *verify, "--title", os.environ["TITLE"],
        "--notes-file", notes, "--latest")


if __name__ == "__main__":
    main(sys.argv[1])
