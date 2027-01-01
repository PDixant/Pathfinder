"""Keeping Pathfinder up to date: the app tells you when there's a newer version on GitHub, and its
Update button installs it and restarts.

Only a published release is a new version: never a draft, a prerelease, or work on the main branch that hasn't
been released. A copy that is already newer than the latest release waits for the next one, and is never taken
back. (JOBWATCHER_UPDATE_BRANCH makes a copy follow a branch instead, for testing.)

How a copy updates depends on how it was set up:
  git        a clone of the repository: updating is a fast-forward to the release's commit, which has to be
             on the main branch of the configured Pathfinder repository.
  download   a folder from GitHub's "Download ZIP": the release's commit is compared with the one this
             folder has, and updating downloads that commit and copies its files over Pathfinder's own.
             Your files (settings, company list, data, keys) are never in a download.
  installed  Windows, from PathfinderSetup.exe: a signed update when this build trusts a key (packaged.py), else notifications.
  portable   Windows, from PathfinderPortable.zip: the same, replacing the folder and keeping the previous one.
When an update changes the packages Pathfinder needs, they're installed as the app starts again.

Source ZIPs are compared with the reviewed commit's Git tree before installation. Individual file
replacements are atomic, and a journal allows rollback if replacing the full set is interrupted.
"""
from __future__ import annotations

import base64
import contextlib
import subprocess
import tempfile

from .base import *  # noqa: F401,F403
from . import channel, news, packaged, update_archive as archive
from .config import find_git, make_my_copies

OFFICIAL_REPO = APP_REPO_URL.removeprefix("https://github.com/")
FORMER_REPOS = ("PDixant/findJobApplications",)


def _update_repo(value):
    name = value.strip().rstrip("/")
    if not name or name.casefold() in {slug.casefold() for slug in (OFFICIAL_REPO, *FORMER_REPOS)}:
        return OFFICIAL_REPO
    return name


REPO = _update_repo(os.environ.get("JOBWATCHER_UPDATE_REPO", ""))
if REPO != OFFICIAL_REPO:
    log.warning("Updates come from %s instead of %s (JOBWATCHER_UPDATE_REPO is set).", REPO, OFFICIAL_REPO)
FOLLOW = os.environ.get("JOBWATCHER_UPDATE_BRANCH", "").strip()  # a branch to follow instead of releases
BRANCH = FOLLOW or "main"  # the branch a clone tracks, and that a release has to be on
if FOLLOW:
    log.warning("Updates come from the %s branch, not from releases (JOBWATCHER_UPDATE_BRANCH is set).", FOLLOW)
RELEASE_REF = "refs/jobwatcher/release"  # where a clone keeps the release it fetched, apart from your own tags
ROOT = SOURCE_DIR  # the Pathfinder folder being updated
CHECK_EVERY = dt.timedelta(hours=3)
SHARED_FILES = ("config.toml", "companies.csv")  # yours are copies of these, so they can be put back
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
MAX_ZIP_BYTES, MAX_API_BYTES = 80_000_000, 4_000_000
CHECK_LOCK = threading.Lock()
SHA = re.compile(r"[0-9a-f]{40}\Z")
TAG = re.compile(r"v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\Z", re.ASCII)


class UpdateProblem(Exception):
    """Updating can't go ahead; the message says why and what to do."""


def version_file():
    """Which commit a downloaded folder has (a clone knows from git)."""
    return ROOT / ".jobwatcher-version"


def cache_path():
    key = hashlib.sha256(os.fsencode(ROOT.resolve()) + b"\0" + f"{REPO}/{FOLLOW or 'releases'}".encode()).hexdigest()[:20]
    return BASE / ".app_window" / f"update-{key}.json"


def packages_flag():
    return ROOT / ".jobwatcher-update-packages"


def kind():
    if getattr(sys, "frozen", False):
        # The installer leaves its uninstaller beside the app; the portable ZIP has none.
        return "installed" if (Path(sys.executable).parent / "unins000.exe").exists() else "portable"
    return "git" if (ROOT / ".git").exists() else "download"


def _version(text):
    return tuple(int(x) for x in re.findall(r"\d+", str(text))[:3])


def _github(path, *, required=False):
    """Optional release notes can fail without invalidating a successful check."""
    try:
        body = bytearray()
        with contextlib.closing(requests.get(f"https://api.github.com/{path}", timeout=10, stream=True,
                                            allow_redirects=False, headers={"Accept": "application/vnd.github+json",
                                                                            "User-Agent": USER_AGENT})) as r:
            if r.status_code != 200:
                if r.status_code == 429 or (r.status_code == 403 and
                        (r.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in r.headers)):
                    raise UpdateProblem("GitHub's API rate limit was reached. Try checking again later.")
                if 300 <= r.status_code < 400:
                    raise UpdateProblem(f"GitHub redirected the update request. Check the repository name ({REPO}).")
                raise UpdateProblem(f"GitHub returned HTTP {r.status_code} while checking {REPO}. Try again later.")
            for block in r.iter_content(archive.CHUNK):
                if len(body) + len(block) > MAX_API_BYTES:
                    raise UpdateProblem("GitHub's update response was too large to verify.")
                body.extend(block)
        obj = json.loads(body)
        if not isinstance(obj, dict):
            raise ValueError
        return obj
    except UpdateProblem:
        if required:
            raise
    except requests.RequestException:
        if required:
            raise UpdateProblem("Couldn't reach GitHub to check for updates. Try again later.") from None
    except ValueError:
        if required:
            raise UpdateProblem("GitHub returned an invalid update response.") from None


def git(*args, timeout=60):
    """git in the Pathfinder folder, never asking for a password or opening a console window."""
    exe = find_git()
    if not exe:
        raise UpdateProblem("Pathfinder can't find git. Install Git from git-scm.com, or update this folder "
                            "with GitHub Desktop (Fetch origin, then Pull origin).")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_SSH_COMMAND": "ssh -o BatchMode=yes"}
    try:
        return subprocess.run([exe, "-C", str(ROOT), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=env, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise UpdateProblem("git took too long to answer (is the internet connection slow?).") from None
    except OSError as exc:
        raise UpdateProblem(f"git couldn't run ({exc.__class__.__name__}).") from None


def _out(result):
    return (result.stdout or "").strip()


def _change(sha, date, message):
    lines = (message or "").strip().splitlines()
    return {"sha": sha[:7], "date": date, "message": lines[0][:200] if lines else ""}


def _worth_showing(changes):
    """Commits without the merges, whose messages say nothing to anyone using the app."""
    return [c for c in changes if c["message"] and not re.match(r"Merge (pull request|branch|remote-tracking)", c["message"])]


def changelog_at(ref):
    """CHANGELOG.md as it is on GitHub at this commit or tag."""
    body = _github(f"repos/{REPO}/contents/CHANGELOG.md?ref={ref}")
    try:
        return base64.b64decode(body["content"]).decode("utf-8")
    except (TypeError, KeyError, ValueError):
        return ""


# ----------------------------------------------------------------- checking
def _release():
    """The latest published release: its tag, and the commit GitHub has for that tag. GitHub leaves drafts and
    prereleases out of releases/latest; they're refused here as well."""
    body = _github(f"repos/{REPO}/releases/latest", required=True)
    tag = body.get("tag_name")
    if not isinstance(tag, str) or not TAG.fullmatch(tag) or body.get("draft") or body.get("prerelease"):
        raise UpdateProblem("GitHub didn't return a stable release tagged vMAJOR.MINOR.PATCH.")
    return tag, _source(f"tags/{tag}")


def _source(ref):
    """The commit that GitHub has for this branch, tag or commit."""
    commit = _github(f"repos/{REPO}/commits/{ref}", required=True)
    tree = ((commit.get("commit") or {}).get("tree") or {}).get("sha")
    if any(not isinstance(x, str) or not SHA.fullmatch(x) for x in (commit.get("sha"), tree)):
        raise UpdateProblem("GitHub didn't supply a valid source revision.")
    return commit


def _still_latest(reviewed):
    """Nothing is installed from a release that was withdrawn or replaced after you saw it."""
    if not FOLLOW:
        tag, commit = _release()
        if (tag, commit["sha"]) != (reviewed.get("release"), reviewed["target"]):
            raise UpdateProblem("The latest release changed since you reviewed it. Check again before applying.")


def _official_origin(url):
    names = (REPO, *FORMER_REPOS) if REPO == OFFICIAL_REPO else (REPO,)
    allowed = [start + name for name in names
               for start in ("https://github.com/", "git@github.com:", "ssh://git@github.com/")]
    return url.rstrip("/").removesuffix(".git").casefold() in {entry.casefold() for entry in allowed}


def _git_upstream():
    url = _out(git("config", "--get-all", "remote.origin.url"))
    upstream = f"refs/remotes/origin/{BRANCH}"
    if (not _official_origin(url)
            or _out(git("rev-parse", "--symbolic-full-name", "@{u}")) != upstream
            or git("check-ref-format", upstream).returncode):
        raise UpdateProblem("This checkout does not track Pathfinder's update branch. Update it with Git.")
    # Never fetch code from a former name that could be reused. Preserve the clone's transport.
    source = "origin"
    if REPO == OFFICIAL_REPO:
        for old in FORMER_REPOS:
            address = url.rstrip("/").removesuffix(".git")
            if address.casefold().endswith(old.casefold()):
                source = address[:-len(old)] + OFFICIAL_REPO + ".git"
    return upstream, source


def _precedes(older, newer):
    """Whether one commit is in the other's history. A clone made with --depth lacks the history, so GitHub is asked."""
    if git("merge-base", "--is-ancestor", older, newer).returncode == 0:
        return True
    if _out(git("rev-parse", "--is-shallow-repository")) != "true":
        return False
    return _github(f"repos/{REPO}/compare/{older}...{newer}", required=True).get("status") in ("ahead", "identical")


def _fetch(upstream, tag=None):
    """Bring the tracked branch, and this release, up to date here. Returns the commit to update to."""
    ref, source = upstream
    wanted = [f"+refs/heads/{BRANCH}:{ref}", *([f"+refs/tags/{tag}:{RELEASE_REF}"] if tag else [])]
    fetched = git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules", source, *wanted)
    if fetched.returncode:
        raise UpdateProblem("Git couldn't download the Pathfinder update. Check your connection and try again.")
    latest = _out(git("rev-parse", "--verify", f"{RELEASE_REF if tag else ref}^{{commit}}"))
    if not SHA.fullmatch(latest):
        raise UpdateProblem("Git didn't return a valid update revision.")
    if tag and not _precedes(latest, _out(git("rev-parse", "--verify", f"{ref}^{{commit}}"))):
        raise UpdateProblem(f"Release {tag} isn't on Pathfinder's {BRANCH} branch, so it can't be installed.")
    return latest


def _check_git(current):
    head = _out(git("rev-parse", "HEAD"))
    date = _out(git("log", "-1", "--format=%cI"))
    upstream = _git_upstream()
    tag, commit = (None, None) if FOLLOW else _release()
    latest = _fetch(upstream, tag)
    if tag and latest != commit["sha"]:
        raise UpdateProblem(f"Git and GitHub don't agree on what release {tag} is. Try again later.")
    behind = int(_out(git("rev-list", "--count", f"{head}..{latest}")) or 0)
    ahead = int(_out(git("rev-list", "--count", f"{latest}..{head}")) or 0)
    if tag and (_version(tag) < _version(current) or (behind and ahead and _precedes(latest, head))):
        behind = 0  # this copy is already newer than the release: wait for the next one
    log_ = _out(git("log", "--format=%H%x1f%cI%x1f%s", "-n", "30", f"{head}..{latest}")) if behind else ""
    changes = [_change(*line.split("\x1f", 2)) for line in log_.splitlines() if line.count("\x1f") == 2]
    problem = None
    if behind and ahead:
        problem = ("This folder and GitHub each have new commits. Use Git to reconcile the branches "
                   "before updating, then check again.")
    return {"commit": head[:7], "date": date, "latest": tag or latest[:7], "newer": behind > 0, "behind": behind,
            "target": latest if behind and not ahead else None, "base_commit": head, "release": tag,
            "changelog": git("show", f"{latest}:CHANGELOG.md").stdout if behind else "",
            "changes": changes, "can_update": behind > 0 and not ahead, "problem": problem,
            "url": f"https://github.com/{REPO}/compare/{head[:12]}...{latest[:12]}" if behind and not ahead else None}


def _newest_code_time():
    """When this folder's code was last written. A folder unzipped from GitHub keeps each file's
    commit time, so this is about when its version was made."""
    times = [p.stat().st_mtime for p in (ROOT / "jobwatcher").glob("*.py")]
    return dt.datetime.fromtimestamp(max(times), dt.timezone.utc) if times else None


def _check_download(current):
    mine = _local_version()
    tag, latest = (None, _source(BRANCH)) if FOLLOW else _release()
    sha, info = latest["sha"], latest["commit"]
    when = (info.get("committer") or {}).get("date")
    out = {"commit": (mine.get("commit") or "")[:7] or None, "date": mine.get("date"), "latest": tag or sha[:7],
           "target": sha, "base_commit": mine.get("commit"), "tree": info["tree"]["sha"], "target_date": when, "release": tag,
           "url": f"https://github.com/{REPO}/releases/tag/{tag}" if tag else f"https://github.com/{REPO}/commits/{BRANCH}"}
    if tag and _version(tag) < _version(current):  # this copy has a version that isn't released yet
        return {**out, "newer": False, "behind": 0, "changes": []}
    if mine.get("commit"):
        if mine["commit"] == sha:
            return {**out, "newer": False, "behind": 0, "changes": []}
        compare = _github(f"repos/{REPO}/compare/{mine['commit']}...{sha}", required=True)
        if tag and compare.get("status") == "behind":  # already newer than the release: wait for the next one
            return {**out, "newer": False, "behind": 0, "changes": []}
        if compare.get("status") != "ahead":
            return {**out, "newer": False, "can_update": False,
                    "problem": "Couldn't verify that GitHub's source is newer than this folder."}
        commits = list(reversed(compare.get("commits") or []))[:30]
        changes = [_change(c["sha"], ((c.get("commit") or {}).get("committer") or {}).get("date"),
                           (c.get("commit") or {}).get("message")) for c in commits]
        return {**out, "newer": True, "behind": compare.get("ahead_by") or len(changes), "changes": changes,
                "can_update": True, "url": compare.get("html_url") or out["url"], "changelog": changelog_at(sha)}
    # A folder from before updates were tracked: compare its files' age with GitHub's latest.
    code_time, remote = _newest_code_time(), parse_date(when)
    newer = bool(remote and (code_time is None or remote - code_time > dt.timedelta(minutes=10)))
    return {**out, "newer": newer, "behind": None, "can_update": newer, "changelog": changelog_at(sha) if newer else "",
            "changes": [_change(sha, when, info.get("message"))] if newer else []}


def _local_version():
    mine = load_json(version_file(), {})
    if (not isinstance(mine, dict) or ("commit" in mine and
            (not isinstance(mine["commit"], str) or not SHA.fullmatch(mine["commit"])))):
        raise UpdateProblem("This folder's source version marker is invalid. No update was applied.")
    return mine


def _signed_offer(current, how, info):
    """Turn a release notice into an update this copy can install, if its signed description checks out."""
    if not packaged.ready():
        return info
    try:
        found = packaged.offer(current, "installer" if how == "installed" else "portable")
        if info.get("latest") not in (None, f"v{found['version']}"):
            raise packaged.Refused("The signed update and the latest release don't agree. Try again later.")
    except packaged.Refused as exc:
        return {**info, "can_update": False, "problem": str(exc) if info.get("newer") or info.get("latest") is None else None}
    return {**info, "latest": f"v{found['version']}", "newer": True, "can_update": True, "problem": None,
            "target": found["version"], "tree": found["manifest"], "base_commit": current}


def _check_beta(current, how):
    """A beta copy follows signed beta prereleases only, never the stable release."""
    info = {"latest": None, "newer": False, "changes": [], "changelog": "", "can_update": False, "problem": None}
    if not packaged.ready():
        return {**info, "problem": channel.NO_UPDATES}
    try:
        tag, version = packaged.newest_beta(packaged.trust())
        if not tag or packaged.version_tuple(version) <= packaged.version_tuple(current):
            return info
    except packaged.Refused as exc:
        return {**info, "problem": str(exc)}
    return _signed_offer(current, how, info)


def _check_release(current, how):
    if packaged.BETA:
        return _check_beta(current, how)
    if (packaged.trust() or {}).get("local"):  # a test build asks its own test server and never GitHub
        return _signed_offer(current, how, {"latest": None, "newer": False, "changes": [], "changelog": ""})
    body = _github(f"repos/{REPO}/releases/latest", required=True)
    latest = body.get("tag_name") or ""
    if not isinstance(latest, str) or not TAG.fullmatch(latest) or body.get("draft") or body.get("prerelease"):
        raise UpdateProblem("GitHub didn't return a stable release tagged vMAJOR.MINOR.PATCH.")
    newer = _version(latest) > _version(current)
    changes, behind = [], None
    if newer:  # every change between your version's tag and the new one, newest first
        compare = _github(f"repos/{REPO}/compare/v{current}...{latest}") or {}
        commits = list(reversed(compare.get("commits") or []))[:30]
        changes = [_change(c["sha"], ((c.get("commit") or {}).get("committer") or {}).get("date"),
                           (c.get("commit") or {}).get("message")) for c in commits]
        behind = compare.get("ahead_by") or (len(changes) or None)
        changes = changes or [_change("", body.get("published_at"), body.get("name") or latest)]
    info = {"latest": latest, "newer": newer, "url": f"https://github.com/{REPO}/releases/tag/{latest}" if newer else None,
            "can_update": False, "problem": "Verified Windows update artifacts are not available." if newer else None,
            "behind": behind, "changes": changes, "changelog": changelog_at(latest) if newer else ""}
    return _signed_offer(current, how, info) if newer else info


def check(current, force=False):
    """Is there a newer Pathfinder? Asks GitHub at most every few hours unless forced."""
    current = packaged.current_version(current)
    with CHECK_LOCK:
        return _check(current, force)


def _check(current, force):
    data = load_json(cache_path(), {})
    how = kind()
    data = data if isinstance(data, dict) else {}
    checked = parse_date(data.get("checked")) if isinstance(data.get("checked"), str) else None
    fresh = (data.get("kind") == how and data.get("current") == current and checked and
             dt.timedelta() <= dt.datetime.now(dt.timezone.utc) - checked < CHECK_EVERY)
    # A manual pull can change HEAD without changing the release number.
    if fresh and not force and how == "git":
        try:
            _git_upstream()
            head = _out(git("rev-parse", "--verify", "HEAD"))
            fresh = bool(head and head == data.get("base_commit"))
        except UpdateProblem:
            fresh = False
    if force or not fresh:
        try:
            found = (_check_git(current) if how == "git" else _check_download(current) if how == "download"
                     else _check_release(current, how))
        except UpdateProblem as exc:
            found = {"newer": False, "problem": str(exc)}
        # What's new in plain words, for the versions after this one; commit messages only when there's none.
        fresh_news = news.since(found.pop("changelog", "") or "", current)
        found["changes"] = _worth_showing(found.get("changes") or [])
        data = {"news": fresh_news, "version": fresh_news[0]["version"] if fresh_news else None,
                "newer": False, "behind": None, "changes": [], "can_update": False, "problem": None, "url": None,
                "commit": None, "date": None, "latest": None, **found, "kind": how,
                "current": current, "checked": dt.datetime.now(dt.timezone.utc).isoformat()}
        cache_path().parent.mkdir(parents=True, exist_ok=True)
        _atomic_cache(data)
    if LAST_UPDATE["problem"] and how in ("installed", "portable"):
        data = {**data, "problem": " ".join(x for x in (LAST_UPDATE["problem"], data.get("problem")) if x)}
    return {**data, "current": current, "installed": how in ("installed", "portable")}


def _atomic_cache(data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache_path().parent, delete=False) as file:
        tmp = Path(file.name)
        json.dump(data, file)
    try:
        replace_file(tmp, cache_path())
    finally:
        tmp.unlink(missing_ok=True)


class ReviewedUpdate:
    """Compatibility for the existing UI, which doesn't echo the revision that it showed.

    Once this server has shown two different targets, a legacy request is ambiguous even if
    the latest check was forced. A future client can echo the exact target it displayed.
    """
    def __init__(self):
        self.lock = threading.Lock()
        self.shown = None
        self.ambiguous = False

    def check(self, current, force, supports_target=False):
        with self.lock:
            info = check(current, force)
            if info.get("can_update") and info.get("target"):
                identity = _identity(info)
                self.ambiguous |= self.shown is not None and _identity(self.shown) != identity
                self.shown = info = {**info, "review_id": hashlib.sha256(repr(identity).encode()).hexdigest()}
            if self.ambiguous and not supports_target and info.get("can_update"):
                return {**info, "can_update": False, "problem": "The update target changed. Reopen Pathfinder and review it again."}
            return info

    def target(self, expected=None):
        with self.lock:
            if not self.shown or (self.ambiguous and expected is None) or (
                    expected is not None and expected != self.shown["review_id"]):
                raise UpdateProblem("Check for updates and review the current version before applying it. "
                                    "If the target changed, reopen Pathfinder first.")
            return self.shown


def _identity(info):
    return tuple(info.get(key) for key in ("kind", "target", "base_commit", "tree", "release"))


# ----------------------------------------------------------------- updating
def apply(save_changes=False, step=lambda text: None, *, reviewed=None, before_install=lambda: None):
    """Bring this folder up to date. Returns what changed; the app then restarts to use it (or, for
    the installed app, closes while the checked installer puts the new version in and reopens it). save_changes: you said
    yes to keeping copies of program files you edited, and updating anyway. step(text) is told what's
    happening, in words for the window."""
    how = kind()
    if how in ("portable", "installed") and not packaged.ready():
        raise UpdateProblem("Verified Windows update artifacts are unavailable. This copy cannot update in-app.")
    if not reviewed or not reviewed.get("can_update") or reviewed.get("kind") != how:
        raise UpdateProblem("Check for updates and review the version before applying it.")
    if how in ("portable", "installed"):
        return _apply_packaged(reviewed, how, step, before_install)
    try:
        with _source_lock(), RunLock():
            return _apply(reviewed, save_changes, step, before_install)
    except Busy:
        raise UpdateBusy("A scan, company edit or update is in progress. Try again when it finishes.") from None
    except archive.ArchiveProblem as exc:
        raise UpdateProblem(str(exc)) from exc
    except OSError as exc:
        raise UpdateProblem(f"Pathfinder couldn't access an update file ({exc.__class__.__name__}).") from exc


def _apply_packaged(reviewed, how, step, before_install):
    """Prepare a signed update while the app is open. result["finish"] is run after it closes."""
    try:
        with packaged.lock(), RunLock():
            step("Checking the update's signature")
            found = packaged.offer(reviewed["current"], "installer" if how == "installed" else "portable")
            if (found["version"], found["manifest"]) != (reviewed["target"], reviewed["tree"]):
                raise UpdateProblem("The update changed since you reviewed it. Check again before applying.")
            plan = packaged.prepare(found, how, reviewed["current"], step)
            try:
                before_install()
            except BaseException:
                packaged.clean_up(plan)
                raise
    except Busy:
        raise UpdateBusy("A scan, company edit or update is in progress. Try again when it finishes.") from None
    except packaged.Refused as exc:
        raise UpdateProblem(str(exc)) from None
    except OSError as exc:
        raise UpdateProblem(f"Pathfinder couldn't prepare the update ({exc.__class__.__name__}). Nothing changed.") from exc
    _forget_check()
    return {"from": reviewed["current"], "to": found["version"], "files": 1, "packages": False, "installer": True,
            "finish": lambda: packaged.finish(plan)}


def _forget_check():
    """The update is ready or done by now, so this never fails it. Windows refuses while the window reads the file."""
    try:
        cache_path().unlink(missing_ok=True)
    except OSError:
        log.warning("Couldn't clear the old update check; applied revision will still be checked before applying again.")


def _source_lock():
    return RunLock(archive.regular_target(ROOT, ".jobwatcher-update.lock"))


LAST_UPDATE = {"problem": None}  # the packaged app: why its last update didn't finish, for the Updates page


def recover_before_launch():
    if kind() in ("installed", "portable"):
        from . import __version__
        with contextlib.suppress(OSError):
            LAST_UPDATE["problem"] = packaged.after_start(__version__)
            if LAST_UPDATE["problem"]:
                log.warning("%s", LAST_UPDATE["problem"])
        return
    try:
        with _source_lock(), RunLock():
            archive.recover(ROOT)
            install_packages_if_needed()  # a failed repair leaves its marker for the next launch
    except Busy:
        if (ROOT / archive.TRANSACTION).exists() or packages_flag().exists():
            raise UpdateProblem("An update or scan is in progress. Wait for it to finish before reopening Pathfinder.") from None
    except (archive.ArchiveProblem, OSError) as exc:
        raise UpdateProblem(str(exc)) from exc


def running_target():
    if kind() == "git":
        return _out(git("rev-parse", "HEAD"))
    if kind() == "download":
        return _local_version().get("commit")
    from . import __version__
    return packaged.current_version(__version__)  # the packaged app: its version is its target


def _apply(reviewed, save_changes, step, before_install):
    step("Making sure your settings and company list are safe")
    if reviewed["kind"] == "git":
        result = _apply_git(reviewed, save_changes, step, before_install)
    else:
        result = _apply_download(reviewed, step, before_install)
    _forget_check()
    _mark_pending(result)
    log.info("Updated Pathfinder from %s to %s.", result.get("from") or "an older version", result["to"])
    return result


def _mark_pending(result):
    """The next start finishes this update before anything else loads (see jobwatcher/maintenance.py): it waits for
    this copy to exit, backs up postings.db, installs and removes packages if needed, and checks the result."""
    from . import maintenance
    try:
        target = archive.regular_target(ROOT, maintenance.PENDING)
        target.write_text(json.dumps({"to": result.get("to"), "packages": bool(result.get("packages"))}),
                          encoding="utf-8")
    except (OSError, archive.ArchiveProblem):
        log.warning("Couldn't record the update for the next start; packages are still installed then if needed.")


class ChangedCode(UpdateProblem):
    """Program files were edited here. The update waits for a yes, then keeps copies and carries on."""


class UpdateBusy(UpdateProblem):
    """Another operation owns the shared run lock."""


def _changed_files():
    """Pathfinder's own files that differ from git's copy, as (path, index/worktree status)."""
    status = git("status", "--porcelain", "-z", "--no-renames", "--untracked-files=no")
    if status.returncode != 0:
        raise UpdateProblem("Can't check this folder's Git changes. Update it with Git instead.")
    return [(entry[3:], entry[:2]) for entry in (status.stdout or "").split("\0") if len(entry) > 3]


def _is_program(name):
    """Whether an edit to this file could be somebody's own work on Pathfinder. Documents and pictures
    aren't: other programs touch those (a sync service, an image viewer), and the app doesn't run on them."""
    path = Path(name)
    return not (path.parts[0] == "docs" or path.suffix.lower() in (".md", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf")
                or name == "LICENSE")


def _from_another_version(name):
    """Whether this file is exactly one git already has, from an older or newer Pathfinder."""
    from .config import _published
    return (ROOT / name).exists() and _published(ROOT, name)


def _same_as_new(name, sha):
    """Whether a file already here is the very one the update brings."""
    here = git("hash-object", "--", name)
    return here.returncode == 0 and here.stdout.strip() == _out(git("rev-parse", f"{sha}:{name}"))


def _set_aside(names, folder):
    """Copy these files into folder (git ignores it). Returns the folder when anything was copied."""
    kept = None
    for name in names:
        source = ROOT / name
        if source.is_file():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, folder / name)
            kept = folder
    return kept


def _apply_git(reviewed, save_changes, step, before_install):
    upstream = _git_upstream()
    git_dir = Path(_out(git("rev-parse", "--absolute-git-dir")))
    if any((git_dir / name).exists() for name in
           ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "sequencer", "index.lock")):
        raise UpdateProblem("A Git operation is in progress. Finish it in Git before updating.")
    if _out(git("config", "--bool", "core.sparseCheckout")) == "true":
        raise UpdateProblem("This sparse checkout must be updated with Git.")
    old = _out(git("rev-parse", "HEAD"))
    target = reviewed["target"]
    if old != reviewed.get("base_commit") or old == target or not SHA.fullmatch(target):
        raise UpdateProblem("This checkout changed since you reviewed the update. Check it again.")
    step("Downloading the new version from GitHub")
    _still_latest(reviewed)
    if _fetch(upstream, reviewed.get("release")) != target:
        raise UpdateProblem("GitHub's revision changed since you reviewed it. Check again before applying.")
    if git("merge-base", "--is-ancestor", old, target).returncode:
        raise UpdateProblem("This checkout can't fast-forward to the reviewed update. Update it with Git.")
    incoming = git("diff", "--name-only", "--no-renames", "-z", old, target)
    if incoming.returncode:
        raise UpdateProblem("Git couldn't verify the reviewed revision.")
    changed = [name for name in incoming.stdout.split("\0") if name]
    tree = git("ls-tree", "-r", "-z", target)
    if tree.returncode:
        raise UpdateProblem("Git couldn't verify the reviewed revision's files.")
    seen = set()
    for entry in tree.stdout.split("\0"):
        if not entry:
            continue
        meta, name = entry.split("\t", 1)
        key = tuple(map(archive._key, archive.safe_name(name)))
        if key in seen or not archive.source_file(name) or not meta.startswith(("100644 blob ", "100755 blob ")):
            raise UpdateProblem("The reviewed Git revision contains unsupported or private paths.")
        seen.add(key)
    for name in changed:
        archive.regular_target(ROOT, name)
    changed_here = _changed_files()
    if any(status != " M" for _, status in changed_here):
        raise UpdateProblem("This folder has staged changes or deleted files. Update with Git after saving "
                            "those changes; Pathfinder hasn't changed your files.")
    dirty = [name for name, _ in changed_here]
    for name in dirty:
        archive.regular_target(ROOT, name)
    others = [d for d in dirty if d not in SHARED_FILES]
    mine = [d for d in others if not _from_another_version(d)]
    code = [d for d in mine if _is_program(d)]
    if code and not save_changes:
        listed = ", ".join(code[:3]) + (f" and {len(code) - 3} more" if len(code) > 3 else "")
        raise ChangedCode(f"Pathfinder's program files were changed on this computer: {listed}. Updating puts the new version "
                          "in their place. Copies of yours are saved first.")
    added_paths = git("diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", old, target)
    if added_paths.returncode:
        raise UpdateProblem("Git couldn't check which files the update adds.")
    added = [n for n in added_paths.stdout.split("\0") if n and (ROOT / n).exists()]
    # Git's index is clean at this point. Keep exact working bytes of all paths we touch,
    # including shared-file migration outputs, until the fast-forward has succeeded.
    migrating = any(n in SHARED_FILES for n in dirty)
    personal = [MY_SETTINGS, MY_COMPANIES, *(f"{name}.your-edits" for name in SHARED_FILES)] if migrating else []
    for name in personal:
        archive.regular_target(ROOT, name)
    packages = _packages_changed(changed, lambda ref: git("show", f"{ref}:pyproject.toml").stdout, old, target)
    prior_flag = _flag_snapshot()
    step("Putting the new version in place")
    folder = Path(tempfile.mkdtemp(prefix="pathfinder-", suffix=".your-edits", dir=ROOT))
    backup = folder / "rollback"
    saved = dirty + added + personal
    absent = [name for name in saved if not (ROOT / name).exists()]
    _set_aside(saved, backup)
    try:
        before_install()
        if packages:
            _mark_packages()
        kept = _set_aside(mine + [n for n in added if not _same_as_new(n, target)], folder)
        if migrating:
            from .config import keep_shared_file_edits, make_my_copies as make_copies_in
            make_copies_in(ROOT)
            keep_shared_file_edits(ROOT, force=True)
        for i in range(0, len(dirty), 50):
            if git("--literal-pathspecs", "checkout", "--quiet", old, "--", *dirty[i:i + 50]).returncode:
                raise UpdateProblem("Git couldn't prepare locally edited files.")
        for name in added:
            (ROOT / name).unlink()
        merged = git("merge", "--ff-only", "--quiet", "--no-autostash", "--no-overwrite-ignore", target, timeout=300)
        if merged.returncode or _out(git("rev-parse", "HEAD")) != target:
            raise UpdateProblem("Git couldn't put the reviewed update in place.")
    except Exception as exc:
        if _out(git("rev-parse", "HEAD")) != old:
            raise UpdateProblem(f"The Git operation did not finish normally. Local backups are in {folder}.") from exc
        _restore_flag(prior_flag)
        try:
            if backup.exists():
                shutil.copytree(backup, ROOT, dirs_exist_ok=True)
            for name in absent:
                (ROOT / name).unlink(missing_ok=True)
        except OSError:
            raise UpdateProblem(f"Couldn't restore local files. Backups are retained in {folder}.") from exc
        shutil.rmtree(folder, ignore_errors=True)
        raise
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)
    if kept:
        log.info("Kept copies of %d changed files in %s before updating.", len(mine) + len(added), kept.name)
    else:
        shutil.rmtree(folder, ignore_errors=True)
    return {"from": old[:7], "to": target[:7], "files": len(changed), "packages": packages}


def _packages_changed(changed, contents, old, new):
    # The source installer/repair uses project metadata, not the parallel development requirements.
    return "pyproject.toml" in changed and not _only_the_version(contents(old), contents(new))


def _flag_snapshot():
    try:
        return packages_flag().read_bytes()
    except FileNotFoundError:
        return None


def _restore_flag(prior):
    flag = packages_flag()
    if prior is None:
        flag.unlink(missing_ok=True)
    else:
        flag.write_bytes(prior)


def _mark_packages():
    flag = archive.regular_target(ROOT, packages_flag().name)
    flag.parent.mkdir(parents=True, exist_ok=True)
    # Mark before modifying code so a crash cannot leave newer code without a repair attempt.
    with flag.open("a", encoding="utf-8") as file:
        file.write("pending\n")
        file.flush()
        archive._fsync_fd(file.fileno())


def _only_the_version(old, new):
    """Whether two pyproject.toml differ in nothing but Pathfinder's own version number, which needs no
    packages installed."""
    def rest(text):
        return re.sub(r'(?m)^version = "[^"]*"$', "", text or "")
    return bool(old) and rest(old) == rest(new)


def _download(url, path, limit, timeout=120):
    """Stream from codeload, without following a redirect outside the reviewed URL."""
    try:
        deadline = time.monotonic() + timeout
        with contextlib.closing(requests.get(url, timeout=(10, 15), stream=True, allow_redirects=False,
                                            headers={"User-Agent": USER_AGENT})) as r, path.open("xb") as file:
            if r.status_code != 200:
                raise UpdateProblem("GitHub didn't return the requested archive directly.")
            for block in r.iter_content(archive.CHUNK):
                limit -= len(block)
                if limit < 0:
                    raise UpdateProblem("The ZIP download exceeded its size limit.")
                if time.monotonic() > deadline:
                    raise UpdateProblem("The ZIP download exceeded its time limit.")
                file.write(block)
    except requests.RequestException as exc:
        raise UpdateProblem(f"The download didn't work ({exc.__class__.__name__}). Try again in a minute.") from None


def _apply_download(reviewed, step, before_install):
    archive.recover(ROOT)
    previous = _local_version()
    old, sha, tree = previous.get("commit"), reviewed["target"], reviewed["tree"]
    if (old != reviewed.get("base_commit") or old == sha or not SHA.fullmatch(sha) or not SHA.fullmatch(tree)):
        raise UpdateProblem("This folder changed since you reviewed the update. Check it again.")
    _still_latest(reviewed)
    # Query the immutable commit, not the current branch tip, and verify its recorded tree.
    commit = _github(f"repos/{REPO}/commits/{sha}") or {}
    if commit.get("sha") != sha or ((commit.get("commit") or {}).get("tree") or {}).get("sha") != tree:
        raise UpdateProblem("GitHub didn't return the reviewed commit and source tree.")
    manifest = _github(f"repos/{REPO}/git/trees/{tree}?recursive=1")
    if not manifest or manifest.get("sha") != tree:
        raise UpdateProblem("GitHub didn't return the reviewed source manifest.")
    expected = archive.manifest(manifest)
    step("Downloading the new version from GitHub")
    work = ROOT / archive.TRANSACTION
    work.mkdir(mode=0o700)
    try:
        path, stage = work / "source.zip", work / "new"
        _download(f"https://codeload.github.com/{REPO}/zip/{sha}", path, MAX_ZIP_BYTES)
        archive.extract(path, stage, sha, expected)
        path.unlink()
        changes, edits = archive.plan(ROOT, expected, previous.get("files"))

        def metadata(folder):
            file = folder / "pyproject.toml"
            if file.is_file() and file.stat().st_size <= 1_000_000:
                return file.read_text(encoding="utf-8", errors="replace")
            return ""

        packages = _packages_changed({rel for rel, _ in changes}, metadata, ROOT, stage)
        for name in (*SHARED_FILES, MY_SETTINGS, MY_COMPANIES):
            archive.regular_target(ROOT, name)
        prior_flag = _flag_snapshot()
        before_install()
        make_my_copies()
        if packages:
            _mark_packages()
        step("Putting the new version in place")
        try:
            archive.install(ROOT, work, changes, edits, {"commit": sha, "date": reviewed["target_date"],
                                                          "files": {name: blob[0] for name, blob in expected.items()}})
        except Exception:
            _restore_flag(prior_flag)
            raise
    finally:
        if work.exists() and not (work / "journal.json").exists():
            archive.recover(ROOT)
    return {"from": (old or "")[:7] or None, "to": sha[:7], "files": len(changes), "packages": packages}


def remove_retired_packages(env=None):
    """pystray and Pillow from earlier versions, removed only from a positively identified Pathfinder environment
    (jobwatcher/retired.py decides). Skipped while this process has either loaded, so a running copy never loses
    files it uses. Best effort: never fails the update."""
    if "pystray" in sys.modules:
        log.info("Left pystray and Pillow in place: this process still uses them.")
        return False
    if "PIL" in sys.modules and sys.platform == "win32":
        # openpyxl loads Pillow when it is installed, and Windows keeps a running program's files locked.
        log.info("Pathfinder no longer uses pystray or Pillow. Windows keeps Pillow's files in use while Pathfinder "
                 "runs, so they are removed before the app loads, the next time an update is finished.")
        return False
    try:  # run by path, not as part of the jobwatcher package, so the cleanup itself never loads Pillow
        done = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("retired.py"))], capture_output=True,
                              text=True, env=env, creationflags=NO_WINDOW, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return False
    for line in (done.stdout or "").splitlines():
        if line.strip():
            log.info("%s", line.strip())
    return True


def install_packages_if_needed():
    """After an update that changed Pathfinder's packages: install them, as the app starts again
    (before, Windows would refuse to replace files the running app had open)."""
    legacy = BASE / ".app_window" / "update-packages"
    flags = [p for p in (packages_flag(), legacy) if p.exists()]
    if not flags or getattr(sys, "frozen", False) or os.environ.get("PATHFINDER_MAINTENANCE_RAN"):
        return False  # jobwatcher.maintenance already tried this start; it tries again at the next one
    if sys.prefix == sys.base_prefix:
        log.warning("Pathfinder was updated and needs new packages, but it isn't running from its own "
                    "environment. Double-click Install Pathfinder to install them.")
        return False
    extras = "app,extras"
    manifest = Path(sys.prefix) / "jobwatcher-install.json"
    try:
        if json.loads(manifest.read_text(encoding="utf-8")).get("minimal") is True:
            extras = "app"
    except (OSError, ValueError, AttributeError):
        pass  # Older installs and manually created environments have no install-mode record.
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-q", "-e",
           f"{ROOT}[{extras}]"]
    env = {**os.environ, "PIP_CACHE_DIR": str(Path(sys.prefix) / "pip-cache")}
    log.info("Installing the packages this version of Pathfinder needs...")
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, env=env, creationflags=NO_WINDOW, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("Couldn't install the new packages (%s). Pathfinder will retry the next time it starts.",
                    exc.__class__.__name__)
        return False
    if done.returncode != 0:
        log.warning("Couldn't install the new packages: %s Double-click Install Pathfinder to finish the update.",
                    (done.stderr or done.stdout or "").strip()[-400:])
        return False
    remove_retired_packages(env)
    for flag in flags:
        flag.unlink(missing_ok=True)
    return True


__all__ = ["check", "apply", "install_packages_if_needed", "remove_retired_packages", "kind", "UpdateProblem", "ChangedCode", "REPO", "BRANCH", "OFFICIAL_REPO"]
