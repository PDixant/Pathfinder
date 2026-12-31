"""Finding the public job list behind a careers page that builds its list with JavaScript (issue #120).

Only for a company whose "Allow extra requests" switch is on, and only when the page itself, its own data and its sitemap
gave nothing. Nothing on the site is run. The page's own script files are searched, as text, for the address of its job list;
that address is asked for once, without cookies, keys or a login, and used only if the answer is plainly a list of jobs.

Limits for one company: 5 script files of 2 MB, 3 addresses, 5 requests for lists, 30 seconds. For one run: 30 companies.
A list found this way is never called complete, so it can add jobs but never closes one."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

import urllib3

from .base import *  # noqa: F401,F403
from . import acquisition as _acq, safeweb
from .boards import find_boards_in_html
from .safeweb import BlockedAddress, address_problem, guard

MAX_SCRIPTS, MAX_SCRIPT_BYTES = 5, 2_000_000
MAX_ADDRESSES, MAX_REQUESTS, MAX_LIST_BYTES = 3, 5, 2_000_000
MAX_JOBS = 500
SECONDS = 30.0        # for one company, scripts and lists together
ANSWER_SECONDS = 8.0  # for one answer
COMPANIES_A_RUN = 30
KEEP = dt.timedelta(days=7)       # a list that worked is asked for directly this long, then looked for again
RETRY = dt.timedelta(days=3)      # nothing found: not looked for again until then (doubles, up to 14 days)
RETRY_SOON = dt.timedelta(hours=6)  # the site didn't answer or asked us to slow down
JSON_TYPES = ("application/json", "application/ld+json", "text/json")
SCRIPT_TYPES = ("application/javascript", "text/javascript", "application/x-javascript", "application/ecmascript")

# An address written in a script: "/api/jobs?page=" or "https://acme.com/api/v2/positions".
QUOTED = re.compile(r"""["'`]((?:https?:)?/{1,2}[^"'`\s<>\\]{3,300})["'`]""")
LISTS = re.compile(r"/(?:jobs?|positions?|openings?|vacanc(?:y|ies)|opportunit(?:y|ies)|careers?|requisitions?|postings?|job[-_]?listings?)(?=[/._-]|$)", re.I)
# Never asked for, whatever else the address says: accounts, forms, tracking, and files that are not data.
NEVER = re.compile(r"/(?:auth\w*|log-?in|log-?out|sign-?\w+|oauth\w*|sso|session\w*|account\w*|users?|me|admin\w*|internal|private|candidates?|"
                   r"appl(?:y|ications?)|upload\w*|submit\w*|alerts?|subscri\w+|track\w*|analytics|events?|log|delete|update|create|graphql)(?=[/._?-]|$)|"
                   r"\.(?:js|mjs|css|map|html?|php|aspx?|png|jpe?g|gif|svg|webp|ico|woff2?|pdf|xml|txt|zip)$", re.I)
SECRET = re.compile(r"token|key|secret|auth|sig|session|pass|cred|email|user", re.I)
SECRETISH = re.compile(r"eyJ|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z|(?=(?:[^0-9]*[0-9]){4})(?=[^A-Za-z]*[A-Za-z])[A-Za-z0-9_=]{20,}\Z", re.I)  # looks like a key: a UUID, or long with letters and digits mixed
PAGERS = ("page", "offset", "cursor", "limit")
TITLES = ("title", "jobTitle", "job_title", "positionTitle", "name")
LINKS = ("url", "href", "path", "link", "absolute_url", "applyUrl", "jobUrl", "canonicalUrl")
PLACES = ("location", "locations", "city", "locationName", "location_name")
DATES = ("posted", "datePosted", "date_posted", "publishedAt", "published_at", "postedDate", "createdAt")
TOTALS = ("total", "totalCount", "total_count", "totalResults", "total_results", "totalHits", "count")

_run_lock = threading.Lock()
_run_used = 0


def new_run():
    """Called when a run starts: the budget for companies is per run."""
    global _run_used
    with _run_lock:
        _run_used = 0


def _take_company():
    global _run_used
    with _run_lock:
        if _run_used >= COMPANIES_A_RUN:
            return False
        _run_used += 1
        return True


@dataclass
class Found:
    """What the search came to. outcome: found, none, blocked, failed, waiting (tried lately) or run_full."""
    outcome: str
    jobs: list = field(default_factory=list)  # {title, url, locations, posted}
    board: tuple | None = None                # a known job system named in the site's own scripts
    more: bool = False                        # the site has more jobs than were read
    requests: int = 0


class _Refused(Exception):
    """This answer can't be used. .soon: worth trying again in hours, not days."""

    def __init__(self, why, soon=False):
        super().__init__(why)
        self.soon = soon


def _same_origin(link, source):
    a, b = urlparse(link), urlparse(source)
    return a.scheme == b.scheme and a.netloc.lower() == b.netloc.lower() and not a.username and not a.password


def usable(link, page):
    """The address to ask for, or None. On the page's own site only, over https, with no secret in it."""
    try:
        parts = urlparse(link)
        port = parts.port
    except ValueError:
        return None
    if not _same_origin(link, page) or parts.fragment or (parts.scheme != "https" and not safeweb.ALLOW_PRIVATE):
        return None
    if port not in (None, 443) and not safeweb.ALLOW_PRIVATE:
        return None
    if ".." in parts.path or "//" in parts.path or "%" in parts.path or "{" in link or ":" in parts.path:
        return None
    if not LISTS.search(parts.path) or NEVER.search(parts.path):
        return None
    query = parse_qs(parts.query, keep_blank_values=True)
    if len(query) > 4 or any(SECRET.search(name) for name in query):
        return None
    values = [v for name, found in query.items() if name.lower() not in PAGERS for v in found]
    if any(SECRETISH.match(piece) for piece in (*parts.path.split("/"), *values)):
        return None
    return link


def addresses(text, page):
    """Addresses of job lists written in a page or script, most likely first. A value filled in while the page runs
    (`/api/jobs?page=${n}`) is only accepted for paging, where the first page is asked for."""
    votes = Counter()
    for raw in QUOTED.findall((text or "").replace("\\/", "/")):
        raw = re.sub(r"([?&](?:page|offset|cursor))=\$\{[^}]*\}", r"\1=", raw)
        path, _, query = raw.partition("?")
        kept = []
        for part in query.split("&") if query else []:
            name, _, value = part.partition("=")
            if name.lower() in PAGERS and not value:
                continue  # the first page needs no number
            kept.append(part)
        link = usable(urljoin(page, path + ("?" + "&".join(kept) if kept else "")), page)
        if link and clean_path(link) != clean_path(page):
            votes[link] += 1

    def likely(link):
        path = urlparse(link).path.lower()
        return (("/api/" in path or path.endswith(".json")) * 2 + bool(re.search(r"(?:jobs|positions|openings|postings)(?:\.json)?/?$", path)),
                votes[link], -len(link))
    return sorted(votes, key=likely, reverse=True)


def clean_path(link):
    return urlparse(link).path.rstrip("/").lower()


def _within(seconds, request):
    """What request() returns, or a refusal once the time is up. It covers what a socket's own timeout doesn't: looking the
    name up, and headers that arrive a byte at a time. The request is left to end by itself and its answer is thrown away."""
    got, done, left = {}, threading.Event(), threading.Event()

    def work():
        try:
            got["answer"] = request()
        except BaseException as exc:  # handed to the caller below
            got["error"] = exc
        done.set()
        if left.is_set() and "answer" in got:
            got["answer"].close()
    threading.Thread(target=work, name="jobwatcher-list", daemon=True).start()
    ends = time.monotonic() + max(0.0, seconds)
    while not done.wait(0.1):
        if stopping() or time.monotonic() > ends:
            left.set()
            if done.is_set() and "answer" in got:
                got["answer"].close()
            if stopping():
                raise Stopped
            raise _Refused("out of time", soon=True)
    if "error" in got:
        raise got["error"]
    return got["answer"]


class _Reader:
    """One company's requests: its own session with nothing saved, counted, timed and polite."""

    def __init__(self, page, robots_allow):
        self.page, self.robots_allow = page, robots_allow
        self.lists = self.scripts = 0
        self.ends = time.monotonic() + SECONDS

    def get(self, link, kinds, limit):
        if time.monotonic() > self.ends:
            raise _Refused("out of time", soon=True)
        if address_problem(link) or not self.robots_allow(link):
            raise _Refused("not allowed")
        site = HostLimiter.site(link)
        if site in LIMITER.blocked or site in LIMITER.silent:
            raise _Refused("asked to slow down", soon=True)
        if LIMITER.next_slot.get(site, 0.0) > self.ends:
            raise _Refused("asked to slow down", soon=True)  # the wait alone would use up the time
        LIMITER.wait(site, SETTINGS["website_interval"])
        left = min(ANSWER_SECONDS, self.ends - time.monotonic())
        ends = time.monotonic() + left
        if left <= 0:
            raise _Refused("out of time", soon=True)
        try:
            with guard(requests.Session()) as alone:
                alone.trust_env = False
                response = _within(left, lambda: alone.get(
                    link, headers={"Accept": ", ".join(kinds), "User-Agent": USER_AGENT}, timeout=(3, 5), stream=True, allow_redirects=False))
                with response:
                    if response.status_code == 429:
                        LIMITER.cool_down(site, retry_after(response))
                        raise _Refused("asked to slow down", soon=True)
                    if response.status_code != 200:
                        raise _Refused(f"answered {response.status_code}", soon=response.status_code >= 500)
                    if response.headers.get("Content-Type", "").split(";")[0].strip().lower() not in kinds:
                        raise _Refused("not the kind of file expected")
                    body = bytearray()
                    # read1 gives what has arrived, so the time is checked however slowly it comes. Sizes are counted after unpacking.
                    while chunk := response.raw.read1(16_384, decode_content=True):
                        if stopping():
                            raise Stopped
                        body.extend(chunk)
                        if len(body) > limit or time.monotonic() > ends:
                            raise _Refused("too large or too slow")
                    return bytes(body)
        except BlockedAddress:
            raise _Refused("not a public address") from None
        except (requests.RequestException, urllib3.exceptions.HTTPError, OSError):
            raise _Refused("no answer", soon=True) from None

    def script(self, link):
        self.scripts += 1
        return self.get(link, SCRIPT_TYPES, MAX_SCRIPT_BYTES).decode("utf-8", "replace")

    def list(self, link):
        if self.lists >= MAX_REQUESTS:
            raise _Refused("out of requests", soon=True)
        self.lists += 1
        try:
            return json.loads(self.get(link, JSON_TYPES, MAX_LIST_BYTES))
        except (ValueError, RecursionError):
            raise _Refused("not readable data") from None


def _text(value):
    if isinstance(value, dict):
        value = next((value[k] for k in ("name", "label", "city", "title") if isinstance(value.get(k), str)), "")
    return " ".join(value.split())[:200] if isinstance(value, str) else ""


def _row(item, page, is_job):
    """One job from one object, or None. It has to carry a title and a link to a job page on the same site."""
    if not isinstance(item, dict):
        return None
    title = next((_text(item[k]) for k in TITLES if _text(item.get(k))), "")
    link = next((item[k].strip() for k in LINKS if isinstance(item.get(k), str) and item[k].strip()), "")
    if not title or not link:
        return None
    link = urljoin(page, link)
    if not _same_origin(link, page) or not is_job(link):
        return None
    places = next((item[k] for k in PLACES if item.get(k)), None)
    places = [p for p in map(_text, places if isinstance(places, list) else [places]) if p][:20]
    posted = next((parse_date(item[k]) for k in DATES if isinstance(item.get(k), str)), None)
    return {"title": title, "url": link, "locations": places, "posted": posted}


def jobs_in(data, page, is_job):
    """(jobs, total) from the first list in which every entry is a job, or ([], None). One entry that is something else
    means it's another kind of list."""
    total, stack, seen = None, [(data, 0)], 0
    while stack and seen < 5000:
        node, depth = stack.pop(0)
        seen += 1
        if isinstance(node, dict):
            if total is None:
                total = next((node[k] for k in TOTALS if isinstance(node.get(k), int) and not isinstance(node.get(k), bool)), None)
            if depth < 6:
                stack.extend((v, depth + 1) for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list) and node:
            rows = [_row(item, page, is_job) for item in node[:MAX_JOBS]]
            if all(rows):
                return rows, total
            if depth < 6:
                stack.extend((v, depth + 1) for v in node[:20] if isinstance(v, (dict, list)))
    return [], None


def _next(link, data, number, read):
    """The address of the next page: the one the answer gives, on the same path, or the next page number."""
    given = data.get("next") if isinstance(data, dict) else None
    if isinstance(given, str) and given:
        given = urljoin(link, given)
        return given if usable(given, link) and clean_path(given) == clean_path(link) else None
    parts = urlparse(link)
    query = [p for p in parts.query.split("&") if p and p.split("=")[0].lower() not in ("page", "offset")]
    by_offset = "offset" in {p.split("=")[0].lower() for p in parts.query.split("&")}
    return parts._replace(query="&".join([*query, f"offset={read}" if by_offset else f"page={number}"])).geturl()


def _read_list(reader, link, is_job):
    """Every page within the limits. (jobs, whether there is more)"""
    jobs, first, total = {}, link, None
    data = reader.list(link)
    rows, total = jobs_in(data, reader.page, is_job)
    number = 1
    while rows:
        before = len(jobs)
        for row in rows:
            jobs.setdefault(row["url"], row)
        if len(jobs) == before:
            break  # the site ignores page numbers
        given = isinstance(data, dict) and isinstance(data.get("next"), str) and data["next"]
        if len(jobs) >= MAX_JOBS or not (given or (total or 0) > len(jobs)):
            break
        number += 1
        link = _next(first if not given else link, data, number, len(jobs))
        if not link:
            break
        try:
            data = reader.list(link)
        except _Refused:
            return list(jobs.values()), True
        rows, _ = jobs_in(data, reader.page, is_job)
    return list(jobs.values())[:MAX_JOBS], bool(total and total > len(jobs))


def discover(page, text, scripts, careers, is_job, robots_allow, now=None):
    """Look for the job list behind this page. page: its final address. scripts: the src of its script files."""
    now = now or dt.datetime.now(dt.timezone.utc)
    evidence = _acq.current()
    saved = evidence.state("endpoint", careers) if evidence else {}
    known, until = saved.get("url"), parse_date(saved.get("until"))
    if not known and until and now < until:
        return Found("waiting")
    if not _take_company():
        return Found("run_full")
    reader = _Reader(page, robots_allow)
    soon = [False]

    def attempt(link):
        try:
            return _read_list(reader, link, is_job)
        except _Refused as why:
            soon[0] = soon[0] or why.soon
            log.debug("Job list address not used: %s", why)  # never the address: it can carry the site's own identifiers
            return [], False

    def done(link, jobs, more):
        saved.clear()
        saved.update(url=link, until=(now + KEEP).isoformat())
        return Found("found", jobs, more=more, requests=reader.lists + reader.scripts)

    tried = set()
    if known and until and now < until and usable(known, page):
        tried.add(known)
        jobs, more = attempt(known)
        if jobs:
            found = done(known, jobs, more)
            saved["until"] = until.isoformat()  # still looked for afresh once a week
            return found
    boards, links = [], addresses(text, page)
    for src in scripts[:40]:
        link = urljoin(page, src)
        if reader.scripts >= MAX_SCRIPTS:
            break
        if not _same_origin(link, page) or (urlparse(link).scheme != "https" and not safeweb.ALLOW_PRIVATE):
            continue
        try:
            code = reader.script(link)
        except _Refused as why:
            soon[0] = soon[0] or why.soon
            continue
        boards += [b for b in find_boards_in_html(code) if b not in boards]
        links += [a for a in addresses(code, page) if a not in links]
    if len(boards) == 1:  # one job system, named in the site's own code: its own reader does this better
        saved.clear()
        return Found("found", board=boards[0], requests=reader.lists + reader.scripts)
    for link in links[:MAX_ADDRESSES]:
        if link in tried:
            continue
        jobs, more = attempt(link)
        if jobs:
            return done(link, jobs, more)
    misses = int(saved.get("misses") or 0) + 1
    wait = RETRY_SOON if soon[0] else min(RETRY * 2 ** (misses - 1), dt.timedelta(days=14))
    saved.clear()
    saved.update(until=(now + wait).isoformat(), misses=0 if soon[0] else misses)
    return Found("failed" if soon[0] else "none", requests=reader.lists + reader.scripts)


__all__ = ["Found", "addresses", "discover", "jobs_in", "new_run", "usable"]
