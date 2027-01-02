"""Shared imports, paths, constants and small helpers used by every part of Pathfinder."""
from __future__ import annotations


import argparse
import csv
import datetime as dt
import gzip
import hashlib
import html
import json
import logging
import os
import re
import shutil
import sqlite3
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import partial
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

try:
    import requests
    from openpyxl import Workbook, load_workbook
    from openpyxl.formatting.rule import FormulaRule
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError as exc:  # pragma: no cover
    sys.exit(f"Missing dependency: {exc.name}\nRun: pip install requests openpyxl")

from . import acquisition as _acq
from .safeweb import (MAX_JSON_BYTES, MAX_PAGE_BYTES, BlockedAddress, TooBig, address_problem, gunzip_capped,  # noqa: F401
                      guard, read_capped)

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

# The app's name, who made it, and where it lives. It was called Job Watcher at first: the package,
# the jobwatcher command, the data folders and the name your keys are saved under keep that name, so
# nothing you've set up has to move.
APP_NAME = "Pathfinder"
APP_AUTHOR = "Dixant Patel"
APP_REPO_URL = "https://github.com/PDixant/Pathfinder"
APP_ID = "PDixant.Pathfinder"  # Windows groups the taskbar button by this, with Pathfinder's own icon
OLD_APP_NAMES = ("Job Watcher",)

# The folder that holds your settings (my_settings.toml), company list (my_companies.csv) and data:
#   JOBWATCHER_HOME if set; otherwise the source folder when running from it (as always);
#   otherwise, for the installed app, the user's app-data folder, set up with the defaults.
SOURCE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_FILES = ("about_me.example.md", ".env.example", "resume_rules.example.md")
# config.toml and companies.csv are the settings and company list everyone starts from (they are in
# git). Yours are my_settings.toml and my_companies.csv, made from them the first time: Pathfinder
# only ever writes yours, and git ignores them.
MY_SETTINGS, MY_COMPANIES = "my_settings.toml", "my_companies.csv"


def user_data_dir():
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "JobWatcher"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Job Watcher"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "jobwatcher"


def find_home(env=None, source=SOURCE_DIR, frozen=None):
    env = os.environ.get("JOBWATCHER_HOME") if env is None else env
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if env:
        return Path(env)
    if not frozen and (source / "job_watcher.py").exists():
        return source
    return user_data_dir()


def defaults_dir():
    """Where the starting config.toml and companies.csv come from."""
    bundled = getattr(sys, "_MEIPASS", None)
    return Path(bundled) / "defaults" if bundled else SOURCE_DIR


def set_up_home(home):
    """Create the data folder and copy in the default settings and company list if missing."""
    home.mkdir(parents=True, exist_ok=True)
    source = defaults_dir()
    if source.resolve() == home.resolve():
        return
    for name in DEFAULT_FILES:
        if not (home / name).exists() and (source / name).exists():
            shutil.copy2(source / name, home / name)


BASE = find_home()
if BASE != SOURCE_DIR and not os.environ.get("JOBWATCHER_HOME"):
    set_up_home(BASE)  # the installed app: first launch gets the example files
CONFIG_PATH = BASE / MY_SETTINGS  # yours
SHARED_CONFIG_PATH = BASE / "config.toml"  # the shipped starting point
LEGACY_CONFIG_PATH = BASE / "config.json"
ENV_PATH = BASE / ".env"
STATE_PATH = BASE / "job_watcher_state.json"
LOG_PATH = BASE / "job_watcher.log"

# Interested (Dec 2026 redesign): a triage decision between seeing a job and applying. It is not an application.
STATUSES = ["New", "Interested", "Applied", "Interviewing", "Offer", "Rejected", "Skipped", "Old"]
APPLICATION_STATUSES = frozenset(("Applied", "Interviewing", "Offer", "Rejected"))
# Outreach column: you pick Email (and later Sent / Replied); outreach.py sets the others.
OUTREACH = ["Email", "Prepared", "No contact", "Sent", "Follow-up", "Replied"]
OUTREACH_COLORS = {"Email": "FFF2CC", "Prepared": "DDEBF7", "No contact": "EDEDED", "Sent": "E4DFEC",
                   "Follow-up": "FCE4D6", "Replied": "C6EFCE"}
STATUS_COLORS = {
    "New": ("FFF2CC", "7F6000"),
    "Interested": ("E2EFDA", "375623"),
    "Applied": ("DDEBF7", "1F4E79"),
    "Interviewing": ("E4DFEC", "5B2C83"),
    "Offer": ("C6EFCE", "006100"),
    "Rejected": ("F8CBAD", "843C0C"),
    "Skipped": ("D9D9D9", "404040"),
    "Old": ("EDEDED", "595959"),
}
LEVEL_COLORS = {"Senior/Lead": "FFE699", "Mid": "E2EFDA", "Unlabelled": None}
TIER_COLORS = {"A": "C6EFCE", "B": "FFF2CC", "C": "F8CBAD"}
LEVER_HOSTS = ["https://api.lever.co", "https://api.eu.lever.co", "https://api.ca.lever.co"]
WORKDAY_SHARDS = ["wd1", "wd3", "wd5", "wd12", "wd10", "wd103", "wd108"]
COUNTRY_NAMES = {"CA": "Canada", "US": "United States", "IN": "India", "GB": "United Kingdom"}
MANUAL_BOARDS = {"other", "manual", "own"}
USER_AGENT = "job-watcher/2.0 (personal job search)"

# Filled from config at the start of each run
SETTINGS = {"search_terms": ["software engineer", "software developer", "frontend", "full stack",
                             "web developer"],
            "max_pages": 10, "window_days": 1.0, "unsorted_pages": 25, "hard_max_pages": 100,
            "backoff": 30,
            # Minimum seconds between requests to the same site, shared by all worker threads.
            "host_intervals": {"workable.com": 2.0, "smartrecruiters.com": 0.5, "myworkdayjobs.com": 0.5,
                               "lever.co": 1.0,  # api.lever.co's robots.txt asks for about a second
                               "ashbyhq.com": 0.3, "greenhouse.io": 0.2,
                               "api.search.brave.com": 1.1, "default": 0.3},
            # Companies' own careers websites get more room than the job-board APIs.
            "website_interval": 1.0,
            "career_sites": True, "site_pages_per_run": 15, "rules": None,
            "countries": None,  # the countries your places are in, when they're all known
            # How often to re-guess board names for a company with no board found (None = always).
            "guess_every": None}

log = logging.getLogger("job_watcher")
_local = threading.local()


def session():
    """One HTTP session per worker thread. It reads only public websites (see safeweb.py)."""
    if not hasattr(_local, "s"):
        s = guard(requests.Session())
        s.headers.update({"User-Agent": USER_AGENT,
                          "Accept": "application/json", "Accept-Language": "en-US"})
        _local.s = s
    return _local.s



# ----------------------------------------------------------------- stopping a run
CANCEL = threading.Event()  # set it to stop the run that's going


class Stopped(BaseException):
    """You stopped the run. Raised at the next wait or request, so the board being read is left for the
    next run. Not an Exception on purpose: code that carries on after a failed request would otherwise
    take the board as read, and its unread postings as taken down.
    sent: a request had already gone out when you stopped, so it may have been charged."""

    def __init__(self, sent=False):
        super().__init__("the run was stopped")
        self.sent = sent


def part_of_run(on=True, run_id=None):
    """Marks this thread as doing a run's work, so Stop reaches it. Anything else the app is doing
    (adding a company, say) carries on when a run is stopped."""
    _local.in_run = on
    _local.run_id = run_id if on else None


def run_event_id():
    return getattr(_local, "run_id", None)


def in_run():
    return getattr(_local, "in_run", False)


def stopping():
    return getattr(_local, "in_run", False) and CANCEL.is_set()


def pause(seconds):
    """time.sleep that ends the moment you stop the run."""
    if not getattr(_local, "in_run", False):
        time.sleep(seconds)
    elif CANCEL.wait(seconds):
        raise Stopped


def never_sent(exc):
    """Whether a failed request certainly didn't reach the service. After any other failure it may have been charged:
    a timeout while waiting for the answer says nothing about that."""
    cause = getattr(exc.args[0] if exc.args else None, "reason", None)
    return (isinstance(exc, (requests.ConnectTimeout, requests.exceptions.ProxyError))
            or type(cause).__name__ in ("NewConnectionError", "NameResolutionError", "ConnectTimeoutError")
            or "CERTIFICATE_VERIFY_FAILED" in str(exc))


def unless_stopped(request):
    """What request() returns, without waiting for a slow site once you stop the run: the request is
    left to end by itself and its answer is thrown away."""
    if not getattr(_local, "in_run", False):
        return request()
    if CANCEL.is_set():
        raise Stopped
    got, done, left = {}, threading.Event(), threading.Event()

    def work():
        try:
            got["answer"] = request()
        except BaseException as exc:  # handed to the run's own thread below
            got["error"] = exc
        done.set()
        if left.is_set() and hasattr(got.get("answer"), "close"):
            got["answer"].close()

    threading.Thread(target=work, name="jobwatcher-request", daemon=True).start()
    while not done.wait(0.2):
        if CANCEL.is_set():
            left.set()
            raise Stopped(sent=True)
    if "error" in got:
        raise got["error"]
    return got["answer"]


# ----------------------------------------------------------------- helpers
def compile_terms(terms):
    """Whole-word, case-insensitive matchers. Short all-caps terms (BC, ON, CA) are case-sensitive."""
    out = []
    for term in terms:
        term = term.strip()
        if not term:
            continue
        flags = 0 if (term.isupper() and len(term) <= 3) else re.IGNORECASE
        pattern = r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        out.append((term, re.compile(pattern, flags)))
    return out


def any_match(matchers, text):
    return any(p.search(text) for _, p in matchers)


def all_matches(matchers, text):
    return [t for t, p in matchers if p.search(text)]


def parse_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value / 1000 if value > 1e11 else value, tz=dt.timezone.utc)
    s = str(value).strip().replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        # Older Python versions accept fewer fractional second formats.
        if "." not in s:
            return None
        try:
            d = dt.datetime.fromisoformat(re.sub(r"\.\d+", "", s))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def parse_relative(text):
    """Workday's 'Posted Today', 'Posted Yesterday', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'.
    Workday only reports whole days, so 'Yesterday' is placed just inside a 24-hour window,
    and an open-ended '30+ Days' is treated as older than 30 days."""
    if not text:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    t = text.lower()
    if "today" in t or "just" in t:
        return now
    m = re.search(r"(\d+)\+?\s*hour", t)
    if m:
        return now - dt.timedelta(hours=int(m.group(1)))
    if "yesterday" in t:
        return now - dt.timedelta(hours=23)
    m = re.search(r"(\d+)(\+?)\s*day", t)
    if m:
        return now - dt.timedelta(days=int(m.group(1)) + (1 if m.group(2) else 0))
    return None


def wd_age_days(text):
    """Whole days since posting from Workday's label. '30+ Days Ago' counts as 31."""
    if not text:
        return None
    t = text.lower()
    if "today" in t or "just" in t or "hour" in t:
        return 0
    if "yesterday" in t:
        return 1
    m = re.search(r"(\d+)(\+?)\s*day", t)
    return int(m.group(1)) + (1 if m.group(2) else 0) if m else None


TAG_RE = re.compile(r"<[^>]+>")


def html_to_text(s):
    if not s:
        return ""
    s = html.unescape(s)  # Greenhouse content arrives HTML-escaped
    return html.unescape(TAG_RE.sub(" ", s))


class RateLimited(Exception):
    """A site asked us to slow down. The board is skipped quietly and retried next run."""


class HostLimiter:
    """Spaces out requests to each site across all worker threads, and pauses a site
    entirely when it answers 429 Too Many Requests."""
    SITES = ("myworkdayjobs.com", "lever.co", "greenhouse.io", "ashbyhq.com",
             "smartrecruiters.com", "workable.com", "gem.com", "bamboohr.com", "breezy.hr", "rippling.com")

    def __init__(self):
        self.lock = threading.Lock()
        self.next_slot = {}
        self.counts = Counter()
        self.blocked = set()  # sites that kept refusing this run; left alone until the next run
        self.silent = set()  # careers sites that didn't answer twice running: not asked again this run
        self.strikes = Counter()

    def reset(self):
        with self.lock:
            self.counts.clear()
            self.blocked.clear()
            self.silent.clear()
            self.strikes.clear()

    def refused(self, site):
        """Three refusals from a site, from any board, and it is left alone for this run."""
        with self.lock:
            self.strikes[site] += 1
            if self.strikes[site] >= 3:
                self.blocked.add(site)

    def accepted(self, site):
        with self.lock:
            self.strikes[site] = 0

    @classmethod
    def site(cls, url):
        host = urlparse(url).hostname or ""
        return next((s for s in cls.SITES if host == s or host.endswith("." + s)), host)

    def wait(self, site, default_gap=None):
        intervals = SETTINGS["host_intervals"]
        gap = intervals.get(site, intervals.get("default", 0.3) if default_gap is None else default_gap)
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next_slot.get(site, 0.0))
            self.next_slot[site] = slot + gap
            self.counts[site] += 1
        if slot > now:
            pause(slot - now)
        elif stopping():
            raise Stopped

    def cool_down(self, site, seconds):
        with self.lock:
            self.next_slot[site] = max(self.next_slot.get(site, 0.0), time.monotonic() + seconds)
        emit("rate_limited", site=site, seconds=round(seconds))


LIMITER = HostLimiter()


def retry_after(response):
    value = response.headers.get("Retry-After", "")
    try:
        seconds = float(value)
    except ValueError:
        seconds = SETTINGS["backoff"]
    return max(5.0, min(seconds, 300.0))


def _request(method, url, params=None, body=None, retries=3):
    """JSON request. Returns None on 4xx. On 429 waits as asked, then gives up with RateLimited."""
    site = HostLimiter.site(url)
    for attempt in range(retries):
        last = attempt == retries - 1
        if site in LIMITER.blocked:
            _acq.failed("rate_limited")
            raise RateLimited(f"{site} asked to slow down")  # no request sent
        LIMITER.wait(site)
        web = session()
        try:
            if method == "POST":
                r = unless_stopped(lambda: web.post(url, json=body, timeout=25, stream=True))
            else:
                r = unless_stopped(lambda: web.get(url, params=params, timeout=25, stream=True))
        except requests.RequestException:
            if last:
                _acq.failed("retryable")
                raise
            pause(2)
            continue
        if r.status_code == 429:
            r.close()
            LIMITER.cool_down(site, retry_after(r))  # every thread holds off this site
            LIMITER.refused(site)
            if last:
                _acq.failed("rate_limited")
                raise RateLimited(f"{site} asked to slow down")
            continue
        LIMITER.accepted(site)
        if r.status_code >= 500:
            r.close()
            if last:
                _acq.failed("retryable")
                r.raise_for_status()
            pause(5)
            continue
        if r.status_code >= 400:
            _acq.http_failure(r.status_code)
            r.close()
            return None
        if "json" not in r.headers.get("Content-Type", ""):
            r.close()
            if last:
                _acq.failed("malformed")
                return None
            pause(2)
            continue
        try:
            return json.loads(unless_stopped(lambda: read_capped(r, MAX_JSON_BYTES)))
        except TooBig as exc:
            _acq.failed("malformed")
            raise requests.RequestException(str(exc)) from None
        except ValueError:
            _acq.failed("malformed")
            return None
    return None


def get_json(url, params=None):
    return _request("GET", url, params=params)


def post_json(url, body, retries=3):
    return _request("POST", url, body=body, retries=retries)


def result(slug, jobs, host=None, complete=True, note="", partial=False):
    """What reading one board found. partial: some of its jobs could have been missed this run (a list
    not in date order, or careers pages left for the next run); the note says why."""
    if _acq.current() and any(not (row.get("title") or "").strip() for row in jobs):
        _acq.current().incomplete = True
        complete, partial = False, True
    return {"slug": slug, "jobs": jobs, "host": host, "complete": complete, "note": note, "partial": partial}


def listing_total(value):
    """A provider's count, not a missing or malformed value coerced to zero."""
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 12:
        value = int(value)
    return value if type(value) is int and value >= 0 else None


def posting_id(value):
    if (type(value) is int and value >= 0) or (isinstance(value, str) and value.strip()):
        return str(value)
    return None


def scan_recent(fetch_page, age_days, key_of, page_size, tolerance=0.05, max_pages=None,
                *, scope="listing", optional_total=False, until_empty=False):
    """Scan a bounded offset window. Return (items, complete, ordered, pages) or None.

    Age affects ordering hints only. Offset pages can move between requests, so a
    resumed batch never authorizes closure, even if its final page reaches the total.
    Retry from the start after the tail. Persist no IDs, URLs or search terms.
    """
    evidence = _acq.current()
    cursor = evidence.state("offset-v1", scope, page_size) if evidence else {}
    offset = cursor.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 10_000_000:
        offset = 0
    resumed = offset > 0
    ordered, oldest, items = True, -1.0, {}
    consistent = not resumed
    total = cursor.get("expected") if resumed else None
    limit = min(max_pages or SETTINGS["hard_max_pages"], SETTINGS["hard_max_pages"])
    pages = 0
    # Re-read a fresh head when continuing; never skip the continuation on a one-page budget.
    head = resumed and limit > 1
    if evidence and resumed:
        evidence.incomplete = True
    for _ in range(limit):
        at = 0 if head else offset
        try:
            got = fetch_page(at)
        except (requests.RequestException, RateLimited) as exc:
            _acq.failed("rate_limited" if isinstance(exc, RateLimited) else "retryable")
            if not pages:
                raise
            got = None
        if not got or not isinstance(got[0], list):
            if evidence and not evidence.failure:
                _acq.failed("malformed")
            if cursor.get("retries", 0) >= 2:
                cursor.clear()  # expired offset
            else:
                cursor["retries"] = cursor.get("retries", 0) + 1
            if not pages:
                return None
            break
        batch, reported = got
        pages += 1
        actual = listing_total(reported)
        if not resumed and pages == 1:
            total = actual
        changed = actual != total and not (optional_total and reported is None)
        if changed or len(batch) > page_size:
            consistent = False
        invalid = duplicates = 0
        for row in batch:
            key = posting_id(key_of(row)) if isinstance(row, dict) else None
            if key is None:
                invalid += 1
                continue
            if key in items:
                duplicates += 1
                continue
            items[key] = row
            age = age_days(row)
            if age is not None:
                ordered &= age >= oldest - tolerance
                oldest = max(oldest, age)
        if evidence:
            evidence.page(len(batch), invalid, duplicates, actual)
        if invalid or duplicates:
            consistent = False
        if head:
            head = False
            if changed:
                total = actual
                offset = len(batch)
            if not batch or (total is not None and len(batch) >= total):
                cursor.clear()
                break
            continue
        offset += len(batch)
        if not batch or (total is not None and offset >= total) or (
                total is None and not until_empty and len(batch) < page_size):
            cursor.clear()
            complete = consistent and (len(items) == total or (until_empty and not batch))
            return items, complete, ordered, pages
        if duplicates + invalid == len(batch):
            cursor.clear()
            break
        cursor.update(offset=offset, expected=total, retries=0)
    if evidence and cursor.get("offset"):
        evidence.continuation = True
    return items, False, ordered, pages


def scan_note(pages, ordered, complete):
    if complete:
        return f"Read the full list ({pages} page{'s' if pages != 1 else ''})."
    if ordered:
        return f"Read {pages} page{'s' if pages != 1 else ''}; the full list wasn't verified."
    return (f"List is not in date order: read {pages} pages plus keyword searches. "
            "Very new postings further down could be missed.")



# ----------------------------------------------------------------- state
def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except json.JSONDecodeError:
        log.warning("%s is corrupted; starting fresh", path.name)
        return default


def replace_file(tmp, path, wait=3.0):
    """os.replace, retried for a few seconds. On Windows a file cannot be replaced while another
    program is reading it (the desktop app, a backup or sync tool), so a short wait usually wins."""
    deadline = time.monotonic() + wait
    while True:
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.2)


def read_steadily(file):
    """Its bytes. On Windows, a file can't be opened for a moment while it is replaced."""
    for _ in range(50):
        try:
            return file.read_bytes()
        except PermissionError:
            time.sleep(0.01)
    return file.read_bytes()


def save_json(path, data):
    # Every writer has a copy of its own. With one name for all, two saving at once (the app and a scan from the command
    # line, which no lock here can hold apart) could leave a mix of both, and the next start would begin with an empty state.
    tmp = path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        replace_file(tmp, path, wait=15.0)  # losing the state file would lose a whole run
    finally:
        tmp.unlink(missing_ok=True)  # only still there when saving failed


def to_local_naive(iso):
    d = parse_date(iso)
    return d.astimezone().replace(tzinfo=None) if d else None



def norm_name(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())





# ----------------------------------------------------------------- progress, cancel, run lock
# A run reports what it is doing as events. The command line logs them; the desktop app
# streams them to its window. Listeners are called on the thread that emits.
_LISTENERS = []
_LISTENERS_LOCK = threading.Lock()


def on_event(listener):
    """Register listener(kind, data). Returns it, so it can be used as a decorator."""
    with _LISTENERS_LOCK:
        _LISTENERS.append(listener)
    return listener


def off_event(listener):
    with _LISTENERS_LOCK:
        if listener in _LISTENERS:
            _LISTENERS.remove(listener)


def emit(kind, **data):
    if run_id := run_event_id():
        data.setdefault("run_id", run_id)
    with _LISTENERS_LOCK:
        listeners = tuple(_LISTENERS)
    for listener in listeners:
        try:
            listener(kind, data)
        except Exception:  # a broken listener must never stop a run
            log.exception("Progress listener failed")


class RunLock:
    """Only one run (or one change to companies.csv) at a time, across processes: the scheduled
    task, a terminal and the desktop app all share it. The operating system releases the lock
    if the process holding it dies, so a crash never leaves it stuck."""

    def __init__(self, path=None):
        self.path = Path(path or BASE / "job_watcher.lock")
        self.handle = None

    def acquire(self):
        handle = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self):
        if not self.handle:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_UN)
        except OSError:
            pass
        self.handle.close()
        self.handle = None

    def __enter__(self):
        if not self.acquire():
            raise Busy("Another Pathfinder run is in progress (the app, a terminal or the "
                       "scheduled task). Try again when it finishes.")
        return self

    def __exit__(self, *exc):
        self.release()


class ConfigError(Exception):
    """A setting the script cannot use. The message says what to fix."""


class Busy(Exception):
    """A run already holds the lock."""


# ----------------------------------------------------------------- keep secrets out of logs
SECRET_NAMES = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "SERPER_API_KEY", "BRAVE_API_KEY",
                "SERPAPI_API_KEY", "HUNTER_API_KEY", "GMAIL_APP_PASSWORD", "NTFY_TOPIC", "AMPLITUDE_API_KEY")
_SECRET_PARAM = re.compile(r"((?:api_key|apikey|token|key|password)=)[^&\s\"']+", re.I)
# The same values as request headers or in a printed dict, the app's own address, and the shapes of
# keys this process was never told about (one being tried out, or another process's).
_SECRET_HEADER = re.compile(r"((?:x-api-key|x-goog-api-key|x-subscription-token|x-token|authorization)"
                            r"[\"']?\s*[:=]\s*[\"']?(?:(?:bearer|basic)\s+)?)[^\s\"',;}]+", re.I)
_SECRET_FRAGMENT = re.compile(r"([#&?]events=)[^&\s\"']+", re.I)
_SECRET_SHAPE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{30,})")
_RUNTIME_SECRETS = []


def remember_secret(value):
    """Keep a process secret so later log lines can redact it. Never logs the value."""
    value = str(value or "").strip()
    if len(value) >= 6 and value not in _RUNTIME_SECRETS:
        _RUNTIME_SECRETS.append(value)


def redact(text):
    """The text with API keys, passwords and app tokens replaced by ****."""
    text = str(text)
    for name in SECRET_NAMES:
        value = os.environ.get(name, "").strip()
        if len(value) >= 6:
            text = text.replace(value, "****")
            if name == "GMAIL_APP_PASSWORD":
                text = text.replace(value.replace(" ", ""), "****")
    for value in _RUNTIME_SECRETS:
        text = text.replace(value, "****")
    for pattern in (_SECRET_PARAM, _SECRET_HEADER, _SECRET_FRAGMENT):
        text = pattern.sub(r"\1****", text)
    return _SECRET_SHAPE.sub("****", text)


class Redact(logging.Filter):
    """Every log line passes through redact(), so a key can never land in job_watcher.log or the
    app's Activity screen, even from a library's debug output."""

    def filter(self, record):
        message = record.getMessage()
        clean = redact(message)
        if clean != message:
            record.msg, record.args = clean, None
        if record.exc_info:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return True


def guard_logs(*handlers):
    for h in handlers or logging.getLogger().handlers:
        if not any(isinstance(f, Redact) for f in h.filters):
            h.addFilter(Redact())


__all__ = [n for n in list(globals()) if not n.startswith("__")]
