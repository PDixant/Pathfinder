"""Companies' own careers websites: robots.txt, page parsing, JSON-LD and microdata job postings."""
from __future__ import annotations

from . import acquisition as _acq, endpoints, safeweb
from .base import *  # noqa: F401,F403
from .boards import *  # noqa: F401,F403


# --- Reading web pages (companies' own careers sites)
_ROBOTS = {}
_ROBOTS_LOCK = threading.Lock()
_PAGES_LOCK = threading.Lock()  # guards the cache of job pages already read


PAGE_TIMEOUT = 10  # seconds a careers site gets to start answering, and to keep sending
PAGE_SECONDS = 20  # and to send one whole page
SHORT_WAIT = 10  # a site asking for a longer pause than this is left for the next run instead
PAGE_REFRESH = dt.timedelta(days=1)
PAGE_RETRY = dt.timedelta(hours=6)
_GENERIC_JOB_LABEL = re.compile(r"^(?:(?:view|see|read|open|apply(?: for)?|learn)(?:\s+(?:the|this|more|about|now))*(?:\s+(?:job|role|position|opportunity|details|posting))?|(?:job|role|position|opportunity|details|posting)|apply now)$", re.I)


def get_page(url, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
             max_bytes=MAX_PAGE_BYTES, retries=2):
    """(final_url, text) for an ordinary web page, or None if it cannot be read.
    Shares the polite per-site spacing and 429 handling used for the job boards.
    Raises BlockedAddress for an address that isn't a public website (see safeweb.py)."""
    site = HostLimiter.site(url)
    for attempt in range(retries):
        last = attempt == retries - 1
        if site in LIMITER.blocked:
            _acq.failed("rate_limited")
            raise RateLimited(f"{site} asked to slow down")
        if in_run() and site in LIMITER.silent:
            return None  # it didn't answer a moment ago, so a run doesn't wait for it again
        LIMITER.wait(site, SETTINGS["website_interval"])
        web = session()
        try:
            r = unless_stopped(lambda: web.get(url, headers={"Accept": accept}, timeout=PAGE_TIMEOUT, stream=True))
            if r.status_code == 429:
                _acq.failed("rate_limited")
                r.close()
                if in_run() and site not in HostLimiter.SITES and retry_after(r) > SHORT_WAIT:
                    # One company's own site: a run leaves it for next time rather than wait minutes for it
                    LIMITER.blocked.add(site)
                    emit("rate_limited", site=site, seconds=0)
                    raise RateLimited(f"{site} asked to slow down")
                LIMITER.cool_down(site, retry_after(r))
                LIMITER.refused(site)
                if last:
                    raise RateLimited(f"{site} asked to slow down")
                continue
            LIMITER.accepted(site)
            if r.status_code >= 400:
                _acq.http_failure(r.status_code)
            if r.status_code >= 500:
                r.close()
                if last:
                    return None
                pause(3)
                continue
            if r.status_code >= 400:
                r.close()
                return None
            body, began = bytearray(), time.monotonic()
            for chunk in r.iter_content(65536):
                if stopping():
                    r.close()
                    raise Stopped
                body.extend(chunk)
                if time.monotonic() - began > PAGE_SECONDS:
                    r.close()
                    raise requests.Timeout(f"{site} was still sending after {PAGE_SECONDS} seconds")
                if len(body) > max_bytes:
                    _acq.failed("partial")
                    if _acq.current():
                        _acq.current().incomplete = True
                    break  # salvage the prefix, never authorize closure
            r.close()
        except requests.RequestException as exc:
            if last:
                _acq.failed("retryable")
                if isinstance(exc, (requests.Timeout, requests.ConnectionError)) and site not in HostLimiter.SITES:
                    LIMITER.silent.add(site)
                return None
            pause(2)
            continue
        raw = bytes(body)
        if url.lower().endswith(".gz") or raw[:2] == b"\x1f\x8b":
            try:
                raw = gunzip_capped(raw, max_bytes * 4)
            except (OSError, zlib.error, TooBig):
                return None
        charset = re.search(r"charset=([\w-]+)", r.headers.get("Content-Type", ""), re.I)
        try:
            text = raw.decode(charset.group(1) if charset else "utf-8", errors="replace")
        except LookupError:
            text = raw.decode("utf-8", errors="replace")
        return r.url, text
    return None


def robots_for(url):
    """The site's robots.txt rules (read once per run). A missing file allows everything."""
    p = urlparse(url)
    origin = f"{p.scheme}://{p.netloc}"
    with _ROBOTS_LOCK:
        if origin in _ROBOTS:
            return _ROBOTS[origin]
    rules = RobotFileParser()
    try:
        evidence = _acq.current()
        previous = evidence.failure if evidence else None
        got = get_page(origin + "/robots.txt", accept="text/plain,*/*", max_bytes=500_000)
        if evidence and evidence.failure == "not_found":
            evidence.failure = previous
        rules.parse(got[1].splitlines() if got and "<html" not in got[1][:500].lower() else [])
    except BlockedAddress:
        rules.parse(["User-agent: *", "Disallow: /"])  # not a public website: nothing there is read
    with _ROBOTS_LOCK:
        _ROBOTS[origin] = rules
    return rules


def robots_allow(url):
    return robots_for(url).can_fetch(USER_AGENT, url)


MAX_DATA_BYTES = 2_000_000  # inline page data read per page; a larger application state is left unread
DATA_TITLE_KEYS = ("title", "jobTitle", "job_title", "name", "positionTitle")
DATA_URL_KEYS = ("url", "href", "path", "link", "absolute_url", "applyUrl", "jobUrl", "canonicalUrl", "slug")


def data_links(parsed, max_links=500):
    """I02: (link, title) pairs from the page's inline JSON data, for careers pages that build their job list with
    JavaScript but ship the list itself in the page (Next.js __NEXT_DATA__ and the like). Only objects that carry
    both a title and a link are taken; the links then go through the same job-link, same-site, robots and per-run
    caps as ordinary links. Nothing on the page is executed and nothing else is requested."""
    out = []

    def walk(node, depth=0):
        if len(out) >= max_links or depth > 40:
            return
        if isinstance(node, dict):
            title = next((node[k] for k in DATA_TITLE_KEYS if isinstance(node.get(k), str) and node[k].strip()), None)
            link = next((node[k] for k in DATA_URL_KEYS if isinstance(node.get(k), str) and node[k].strip()), None)
            if title and link and ("/" in link or link.startswith("http")):
                out.append((link.strip(), " ".join(title.split())[:200]))
            for value in node.values():
                walk(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                walk(value, depth + 1)
    for block in parsed.data:
        try:
            walk(json.loads(block))
        except (ValueError, RecursionError):
            continue
    return out


class PageParser(HTMLParser):
    """Collects what the careers reader needs from a page: links with their text,
    JSON-LD blocks, schema.org microdata for job postings, and the visible text."""
    WANTED = {"title", "datePosted", "description", "addressLocality", "addressRegion",
              "addressCountry", "validThrough", "jobLocation"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
            "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.jsonld, self.text = [], [], []
        self.data = []  # I02: the page's own inline JSON data (Next.js and similar), read as data, never run
        self._data_size = 0
        self.micro = {}
        self.has_microdata_job = False
        self.base = None
        self.next_page = None
        self.feeds = []
        self.scripts = []  # addresses of the page's script files, never run
        self._a = None
        self._script = None
        self._skip = 0
        self._captures = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link") and a.get("href"):
            rel = (a.get("rel") or "").lower().split()
            if "next" in rel:
                self.next_page = a["href"]
            if "alternate" in rel and a.get("type") in ("application/json", "application/ld+json"):
                self.feeds.append(a["href"])
        if tag == "base" and a.get("href") and not self.base:
            self.base = a["href"]
        if tag == "a" and a.get("href"):
            self._a = [a["href"], []]
        if tag == "script":
            kind = (a.get("type") or "").lower()
            if a.get("src"):
                self.scripts.append(a["src"])
            self._script = [] if "ld+json" in kind else None
            self._data = [] if kind == "application/json" and not a.get("src") else None
            self._skip += 1
        elif tag in ("style", "noscript", "template"):
            self._skip += 1
        if "jobposting" in (a.get("itemtype") or "").lower():
            self.has_microdata_job = True
        prop = a.get("itemprop")
        if prop in self.WANTED and prop not in self.micro:
            if a.get("content") or a.get("datetime"):
                self.micro[prop] = a.get("content") or a.get("datetime")
            elif tag not in self.VOID:
                self._captures.append([prop, tag, 0, []])
        for cap in self._captures:
            if cap[1] == tag:
                cap[2] += 1

    def handle_endtag(self, tag):
        if tag == "a" and self._a is not None:
            self.links.append((self._a[0], " ".join(" ".join(self._a[1]).split())))
            self._a = None
        if tag == "script":
            if self._script is not None:
                self.jsonld.append("".join(self._script))
            if getattr(self, "_data", None) is not None:
                block = "".join(self._data)
                if self._data_size + len(block) <= MAX_DATA_BYTES:
                    self.data.append(block)
                    self._data_size += len(block)
            self._script = self._data = None
            self._skip = max(0, self._skip - 1)
        elif tag in ("style", "noscript", "template"):
            self._skip = max(0, self._skip - 1)
        for cap in list(self._captures):
            if cap[1] == tag:
                cap[2] -= 1
                if cap[2] <= 0:
                    self.micro.setdefault(cap[0], " ".join(" ".join(cap[3]).split()))
                    self._captures.remove(cap)

    def handle_data(self, data):
        if self._script is not None:
            self._script.append(data)
            return
        if getattr(self, "_data", None) is not None:
            self._data.append(data)
            return
        if self._skip:
            return
        self.text.append(data)
        if self._a is not None:
            self._a[1].append(data)
        for cap in self._captures:
            cap[3].append(data)


def parse_page(text):
    parser = PageParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # a badly broken page still yields whatever was read before the error
        pass
    return parser


def _as_list(x):
    return x if isinstance(x, list) else ([] if x is None else [x])


def _names(x):
    out = []
    for item in _as_list(x):
        if isinstance(item, dict):
            item = item.get("name") or item.get("addressCountry") or ""
        if item:
            out.append(COUNTRY_NAMES.get(str(item).upper(), str(item)))
    return out


def _walk_jsonld(node, found):
    if isinstance(node, list):
        for item in node:
            _walk_jsonld(item, found)
    elif isinstance(node, dict):
        kinds = [str(t).lower() for t in _as_list(node.get("@type"))]
        if "jobposting" in kinds:
            found.append(node)
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            if key in node:
                _walk_jsonld(node[key], found)


def posted_from(value):
    """A posting date. A bare date ('2026-11-20') is read as the end of that day, so a job
    posted late in the evening is not mistaken for one that is a day older."""
    if isinstance(value, str) and re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\s*", value):
        d = dt.datetime.fromisoformat(value.strip()).replace(hour=23, minute=59, tzinfo=dt.timezone.utc)
        return min(d, dt.datetime.now(dt.timezone.utc))
    return parse_date(value)


def job_from_jsonld(jp, page_url):
    locs = []
    for place in _as_list(jp.get("jobLocation")):
        if isinstance(place, str):
            locs.append(place)
            continue
        if not isinstance(place, dict):
            continue
        addr = place.get("address")
        if isinstance(addr, str):
            locs.append(addr)
        elif isinstance(addr, dict):
            parts = [addr.get("addressLocality"), addr.get("addressRegion")] + _names(addr.get("addressCountry"))
            joined = ", ".join(str(x) for x in parts if x)
            if joined:
                locs.append(joined)
        elif place.get("name"):
            locs.append(str(place["name"]))
    remote = "telecommute" in str(jp.get("jobLocationType", "")).lower()
    where = []
    if remote:
        where = _names(jp.get("applicantLocationRequirements"))
        locs.append("Remote" + (f" - {', '.join(where)}" if where else ""))
    text_parts = [str(jp.get("description") or "")]
    for k in ("qualifications", "responsibilities", "skills", "experienceRequirements"):
        if isinstance(jp.get(k), str):
            text_parts.append(jp[k])
    title = html_to_text(str(jp.get("title") or jp.get("name") or "")).strip()
    url = jp.get("url") if isinstance(jp.get("url"), str) and jp["url"].startswith("http") else page_url
    salary = jp.get("baseSalary")
    value = salary.get("value") if isinstance(salary, dict) else None
    pay = None
    if isinstance(value, dict):
        pay = {"currency": salary.get("currency"), "period": value.get("unitText"),
               "min": value.get("minValue", value.get("value")), "max": value.get("maxValue", value.get("value"))}
    return {"title": " ".join(title.split()), "posted": posted_from(jp.get("datePosted")),
            "workplace": "remote" if remote else None, "remote_regions": where, "compensation": pay,
            "locations": [" ".join(l.split()) for l in locs if l and l.strip()],
            "text": html_to_text(" ".join(text_parts)), "url": url,
            "expired": (parse_date(jp.get("validThrough")) or dt.datetime.max.replace(
                tzinfo=dt.timezone.utc)) < dt.datetime.now(dt.timezone.utc)}


def _jsonld_postings(parsed):
    found = []
    for block in parsed.jsonld:
        block = re.sub(r"^\s*(?:<!--|/[/*]\s*<!\[CDATA\[(?:\s*\*/)?)|(?:-->|/[/*]\s*\]\]>(?:\s*\*/)?)\s*$", "",
                       block.strip())  # some sites wrap the data in comment or CDATA markers
        try:
            _walk_jsonld(json.loads(block, strict=False), found)
        except ValueError:
            continue
    return found


def jobs_on_page(parsed, page_url):
    """Job postings a page publishes in standard form (JSON-LD, or microdata as a fallback)."""
    jobs = [job_from_jsonld(jp, page_url) for jp in _jsonld_postings(parsed)]
    if not jobs and parsed.has_microdata_job and parsed.micro.get("title"):
        m = parsed.micro
        loc = ", ".join(x for x in (m.get("addressLocality"), m.get("addressRegion"),
                                    COUNTRY_NAMES.get(str(m.get("addressCountry", "")).upper(),
                                                      m.get("addressCountry"))) if x)
        jobs.append({"title": m["title"], "posted": posted_from(m.get("datePosted")),
                     "locations": [loc] if loc else ([m["jobLocation"]] if m.get("jobLocation") else []),
                     "text": m.get("description") or " ".join(" ".join(parsed.text).split()),
                     "url": page_url, "expired": False})
    return [j for j in jobs if j["title"] and not j["expired"]]


def posting_page_state(url):
    """S02: what a posting's own page says about it, for a posting a careers site's (never complete) list stopped
    showing. "gone": the page answers 404/410, or its own JobPosting data has passed its validThrough date.
    "present": the page still publishes a current JobPosting. None: anything else (a redirect to the careers page, an
    error, a page with no job data, robots.txt says no): no evidence either way, so the posting stays unverified.
    Uses the same polite, address-checked fetch as every careers read; never follows anything else on the page."""
    try:
        if not robots_allow(url):
            return None
    except BlockedAddress:
        return None
    with _acq.scan_context() as evidence:  # its own evidence: a failure here says nothing about the company's list
        try:
            got = get_page(url, retries=1)
        except BlockedAddress:
            return None
        if got is None:
            return "gone" if evidence.failure == "not_found" else None
    final, text = got
    postings = _jsonld_postings(parse_page(text))
    if not postings:
        return None
    now = dt.datetime.now(dt.timezone.utc)
    states = {"gone" if (parse_date(jp.get("validThrough")) or now + dt.timedelta(days=1)) < now else "present"
              for jp in postings}
    return states.pop() if len(states) == 1 else None


JOB_PATH_RE = re.compile(r"/(?:jobs?|careers?|positions?|openings?|opportunit(?:y|ies)|"
                         r"vacanc(?:y|ies)|requisitions?|roles?|postings?|apply)(?:[/?#_-]|$)", re.I)
TRACKING_PARAMS = re.compile(r"^(?:utm_\w+|gh_src|source|src|ref|lever-source|lever-origin|trk)$", re.I)


def _site_of(host):
    # Strip only a conventional presentation subdomain. Never infer employer
    # ownership from two labels such as co.uk or shared hosting providers.
    name = (host or "").lower().rstrip(".")
    prefix, _, rest = name.partition(".")
    return rest if prefix in {"www", "jobs", "careers"} and "." in rest else name


def _same_origin(link, source):
    target, base = urlparse(link), urlparse(source)
    return (target.scheme == base.scheme and target.netloc.lower() == base.netloc.lower()
            and target.scheme in ("http", "https") and not target.username and not target.password)


def clean_url(url):
    p = urlparse(url)
    query = "&".join(x for x in p.query.split("&") if x and not TRACKING_PARAMS.match(x.split("=")[0]))
    return p._replace(fragment="", query=query).geturl()


def looks_like_job_link(url, careers_url):
    p, c = urlparse(url), urlparse(careers_url)
    if p.scheme not in ("http", "https") or _site_of(p.hostname) != _site_of(c.hostname):
        return False
    path = p.path.rstrip("/")
    if p.username or p.password:
        return False
    ids = {"jobid", "job", "job_id", "requisitionid", "postingid", "positionid", "vacancyid", "gh_jid"}
    if any(k.lower() in ids or (k.lower() == "id" and JOB_PATH_RE.search(path)) for k in parse_qs(p.query)):
        return True
    if not path or path == c.path.rstrip("/") or not JOB_PATH_RE.search(path + "/"):
        return False
    last = path.split("/")[-1]
    return (bool(re.search(r"\d{3,}", path)) or last.count("-") >= 2 or last.count("_") >= 2
            or bool(re.fullmatch(r"(?=.*\d)[\w-]{5,}", last)))


def title_from_url(url):
    """'.../jobs/12345/Senior-Software-Engineer' or '.../job/senior-software-engineer/12345'
    -> 'Senior Software Engineer'. Empty when the link has no words in it."""
    for seg in reversed([x for x in urlparse(url).path.split("/") if x]):
        words = re.sub(r"[-_+]+|\d+|\.html?$", " ", unquote(seg)).split()
        if len([w for w in words if len(w) > 1]) >= 2:
            return " ".join(words)
    return ""


def sitemap_entries(xml):
    """[(kind, url, lastmod)] from a sitemap or sitemap index."""
    out = []
    kind = "index" if "<sitemapindex" in xml[:3000] else "url"
    for block in re.findall(r"<(?:url|sitemap)\b.*?</(?:url|sitemap)>", xml, re.S | re.I):
        loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block, re.S | re.I)
        mod = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block, re.S | re.I)
        if loc:
            out.append((kind, html.unescape(loc.group(1)), parse_date(mod.group(1)) if mod else None))
    return out


def _rotate(rows, start):
    at = start % len(rows) if rows else 0
    return rows[at:] + rows[:at]


def sitemap_job_links(careers_url, robots, max_files=3, max_urls=5000):
    """Job links (url, lastmod) from the careers site's sitemaps."""
    p = urlparse(careers_url)
    origin = f"{p.scheme}://{p.netloc}"
    todo = [u for u in (robots.site_maps() or []) if _same_origin(u, careers_url)]
    todo = todo or [origin + "/sitemap.xml"]
    evidence = _acq.current()
    progress = evidence.state("sitemaps", careers_url) if evidence else {}
    index = progress.get("index", 0)
    progress["index"] = index + 1
    todo = _rotate(todo, index)
    links, read = {}, 0
    visited = set()
    while todo and read < max_files and len(links) < max_urls:
        url = todo.pop(0)
        if url in visited or not robots.can_fetch(USER_AGENT, url):
            continue
        visited.add(url)
        before = evidence.failure if evidence else None
        try:
            got = get_page(url, accept="application/xml,text/xml,*/*", max_bytes=10_000_000)
        except BlockedAddress as exc:
            log.info("Sitemap skipped: %s", exc)
            continue
        read += 1
        if evidence and evidence.failure == "not_found":
            evidence.failure = before  # many sites have no sitemap; that isn't the careers page missing
        if not got:
            continue
        entries = sitemap_entries(got[1])
        children = [e for e in entries if e[0] == "index"]
        if children:
            jobby = [e for e in children if re.search(r"job|career|position|posting|vacanc", e[1], re.I)]
            candidates = [e[1] for e in (jobby or children) if _same_origin(e[1], careers_url)]
            todo = _rotate(candidates, index * max(1, max_files - 1))[:max_files] + todo
            continue
        for _, loc, mod in _rotate(entries, index * max_urls):
            if len(links) >= max_urls:
                break
            if _same_origin(loc, careers_url) and looks_like_job_link(loc, careers_url):
                links.setdefault(clean_url(loc), mod)
    return links


# A link to where the jobs are listed, by its words or its address: "Search jobs", "View all
# openings", /search-jobs, /search-results and the like.
JOB_SEARCH_TEXT = re.compile(r"\b(search|view|see|browse|find|explore|all|current|open)\b.{0,20}\b(jobs?|openings?|"
                             r"positions?|roles?|opportunit(?:y|ies)|vacanc(?:y|ies))\b|"
                             r"\bcareers? at\b|\bcareer opportunities\b", re.I)
JOB_SEARCH_PATH = re.compile(r"/(search-jobs|search-results|job-search|jobs/search|careers/search|searchjobs|"
                             r"search/jobs|jobsearch|open-positions|openings|current-openings|all-jobs|"
                             r"go/view-all-jobs)\b", re.I)


def job_search_link(parsed, page_url):
    """The page this careers page sends you to for its job list, if it isn't this page: a link on
    the same site, or on a job system's own site."""
    base = parsed.base or page_url
    here = clean_url(page_url).rstrip("/")
    best = None
    for href, label in parsed.links:
        link = clean_url(urljoin(base, href))
        p = urlparse(link)
        if p.scheme not in ("http", "https") or link.rstrip("/") == here:
            continue
        same_site = _site_of(p.hostname) == _site_of(urlparse(page_url).hostname)
        on_system = board_from_url(link) is not None or any(
            (p.hostname == m or (p.hostname or "").endswith("." + m)) for m in ("myworkdayjobs.com", "icims.com", "avature.net", "jobvite.com",
                                               "successfactors", "taleo.net", "oraclecloud.com", "adp.com",
                                               "eightfold.ai", "phenompeople.com", "applytojob.com",
                                               "applytojobs.ca", "teamtailor.com", "ultipro.com",
                                               "ultipro.ca", "paylocity.com", "recruitee.com",
                                               "pinpointhq.com", "comeet.com", "comeet.co",
                                               "dayforcehcm.com"))
        by_path = bool(JOB_SEARCH_PATH.search(p.path + "/"))
        if not (same_site or on_system):
            continue
        by_words = bool(JOB_SEARCH_TEXT.search(label or ""))
        if on_system or by_path:
            return link
        if by_words and best is None:
            best = link
    return best


def _listing_pages(parsed, final, evidence):
    """Follow at most two explicit same-origin next links, never arbitrary navigation."""
    current, page = parsed, final
    seen = {clean_url(final)}
    for _ in range(2):
        href = current.next_page or next((href for href, label in current.links
                                          if label.strip().lower() in ("next", "next page", "next ›")), None)
        if not href:
            return
        link = clean_url(urljoin(current.base or page, href))
        if not _same_origin(link, final) or link in seen or not robots_allow(link):
            return
        seen.add(link)
        try:
            got = get_page(link)
        except (RateLimited, BlockedAddress):
            evidence.incomplete = True
            return
        if not got or not _same_origin(got[0], final):
            evidence.incomplete = True
            return
        page, html_text = got
        current = parse_page(html_text)
        parsed.links.extend((urljoin(current.base or page, href), label) for href, label in current.links)
        parsed.jsonld.extend(current.jsonld)
    if current.next_page:
        evidence.incomplete = True


def _public_feed(parsed, final):
    """Opt-in, schema.org only. No scripting, credentials, guessed paths or redirects."""
    if safeweb.ALLOW_PRIVATE or urlparse(final).scheme != "https":
        return []
    for href in parsed.feeds[:8]:
        link = urljoin(final, href)
        parts = urlparse(link)
        if (not _same_origin(link, final) or parts.query or parts.fragment or
                not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/){0,4}(?:jobs|openings|careers)(?:\.json(?:ld)?)?", parts.path)):
            continue
        if address_problem(link) or not robots_allow(link):
            _acq.failed("blocked")
            return []
        site = HostLimiter.site(link)
        if site in LIMITER.blocked:
            _acq.failed("rate_limited")
            return []
        LIMITER.wait(site, SETTINGS["website_interval"])
        try:
            with guard(requests.Session()) as isolated:
                isolated.trust_env = False
                response = unless_stopped(lambda: isolated.get(
                    link, headers={"Accept": "application/ld+json, application/json", "User-Agent": USER_AGENT},
                    timeout=(3, 5), stream=True, allow_redirects=False))
                with response:
                    if response.status_code != 200:
                        if response.status_code == 429:
                            LIMITER.cool_down(site, retry_after(response))
                        _acq.http_failure(response.status_code)
                        return []
                    if response.headers.get("Content-Type", "").split(";")[0].strip().lower() not in (
                            "application/json", "application/ld+json"):
                        _acq.failed("malformed")
                        return []
                    start = time.monotonic()
                    body = bytearray()
                    for chunk in response.iter_content(16_384):
                        if stopping():
                            raise Stopped
                        if len(body) + len(chunk) > 512_000 or time.monotonic() - start > 8:
                            _acq.failed("partial")
                            return []
                        body.extend(chunk)
            found = []
            _walk_jsonld(json.loads(body), found)
            jobs = []
            for raw in found[:100]:
                job = job_from_jsonld(raw, link)
                if (job["title"] and job["url"] != link and not job["expired"]
                        and _same_origin(job["url"], final) and not address_problem(job["url"], resolve=False)):
                    jobs.append(job)
            if not jobs:
                _acq.failed("malformed")
            return jobs
        except BlockedAddress:
            _acq.failed("blocked")
        except requests.RequestException:
            _acq.failed("retryable")
        except (ValueError, TypeError, RecursionError):
            _acq.failed("malformed")
        return []
    return []


def _search_note(search):
    """What looking for the site's own job list came to, for the company's details. Empty when it wasn't allowed."""
    return {"none": " Pathfinder also looked for the site's own job list and found none it could use.",
            "failed": " Pathfinder also looked for the site's own job list, but the site didn't answer; it tries again in a few hours.",
            "waiting": " Pathfinder looked for the site's own job list lately and tries again later.",
            "run_full": " Pathfinder didn't get to look for the site's own job list this run.",
            }.get(search.outcome if search else "", "")


def fetch_website(url, host=None, auto=False, _hop=0, _seen=None, _agreed=None):
    """A company's own careers site. If the page is really a Greenhouse, Lever, Ashby,
    Workable, SmartRecruiters or Workday board, that board is read instead (and the company is
    switched to it). Otherwise job pages that publish standard job details are read, a few new
    ones per run, with bounded refreshes and retries."""
    careers = url.strip()
    if "://" not in careers:
        careers = "https://" + careers
    seen = set() if _seen is None else _seen
    marker = clean_url(careers)
    _agreed = _agreed or careers  # the address you allowed extra requests for: never carried to another site
    if marker in seen or _hop > 2:
        return None
    seen.add(marker)
    problem = address_problem(careers)
    if problem:
        raise BlockedAddress(f"Careers page not read: {problem}")
    if not robots_allow(careers):
        _acq.failed("blocked")
        return result(careers, [], complete=False,
                      note="The site's robots.txt asks automated tools not to read this page, so it is skipped.")
    page = get_page(careers)
    if page is None:
        return None
    final, text = page

    def switch_board(provider, slug):
        r = FETCHERS[provider](slug, None, False)
        if r is None:
            return None
        r["switch_to"] = (provider, r["slug"])
        r["note"] = (f"The careers page uses {provider.title()}, so its board is now read directly. "
                     + (r.get("note") or "")).strip()
        return r

    direct = board_from_url(final)
    if direct:
        switched = switch_board(*direct)
        if switched is not None:
            return switched

    from .systems import detect, read as read_system
    system = detect(careers, final, text)
    if system and system[0] == "icims":  # the jobs are in an iCIMS frame; read the frame's search page
        page = get_page(system[1]["search"])
        if page is not None:
            final, text = page
    elif system:
        r = read_system(system[0], system[1], careers)
        if r is not None:
            return r

    if not direct:
        for provider, slug in find_boards_in_html(text)[:2]:
            switched = switch_board(provider, slug)
            if switched is not None:
                return switched

    rules = SETTINGS.get("rules")
    title_ok = rules.title_ok if rules else (lambda t: True)
    cache = SETTINGS.setdefault("website_pages", {})  # shared by worker threads; see _PAGES_LOCK
    # Each careers site gets its own key space, even when two share a host name.
    prefix = f"website:{urlparse(careers).netloc}:{hashlib.sha1(careers.encode()).hexdigest()[:6]}:"
    now = dt.datetime.now(dt.timezone.utc)

    def key_for(link):
        return prefix + hashlib.sha1(clean_url(link).encode("utf-8")).hexdigest()[:16]

    parsed = parse_page(text)
    evidence = _acq.current()
    if evidence:
        _listing_pages(parsed, final, evidence)
    jobs = {}
    for j in jobs_on_page(parsed, final):  # some careers pages list every job as structured data
        if j["url"] and j["url"] != final:
            jobs[key_for(j["url"])] = {**j, "key": key_for(j["url"])}

    candidates = {}  # url -> (title, lastmod)
    base = parsed.base or final
    from_data = data_links(parsed)
    for href, label in parsed.links + from_data:
        link = clean_url(urljoin(base, href))
        if looks_like_job_link(link, final) and link not in candidates:
            candidates[link] = (label, None)
    if not jobs and len(candidates) < 3 and _hop < 2:
        # Nothing to read here: follow the page's "Search jobs" link (one step) and read that instead.
        nxt = job_search_link(parsed, final)
        if nxt and robots_allow(nxt):
            r = fetch_website(nxt, host, auto, _hop=_hop + 1, _seen=seen, _agreed=_agreed)
            hop_note = (r or {}).get("note") or ""
            if r is not None and (r.get("jobs") or r.get("switch_to") or hop_note.startswith("Read through")):
                r["note"] = ("Jobs read from another page linked from the careers page. " + hop_note).strip()
                return r
    used_sitemap = False
    if not jobs and len(candidates) < 10:
        # Big employers list every job page in their sitemap so search engines find them, and the
        # job pages carry the standard job details, even when the job list itself needs JavaScript.
        used_sitemap = True
        for link, mod in sitemap_job_links(final, robots_for(final)).items():
            candidates.setdefault(link, ("", mod))

    listed, search = {}, None  # what the site's own job list said about each link; how looking for that list went
    if not jobs and not candidates and evidence and evidence.allow_public and _same_origin(final, _agreed):
        for job in _public_feed(parsed, final):
            key = key_for(job["url"])
            jobs[key] = {**job, "key": key}
        if not jobs:
            search = endpoints.discover(final, text, parsed.scripts, _agreed, lambda link: looks_like_job_link(link, final), robots_allow)
            if search.board:
                switched = switch_board(*search.board)
                if switched is not None and switched.get("jobs"):
                    return switched
                search = None
            else:
                for row in search.jobs:
                    link = clean_url(row["url"])
                    candidates.setdefault(link, (row["title"], None))
                    listed[link] = row
    to_read = []
    for link, (label, mod) in candidates.items():
        key = key_for(link)
        if key in jobs:
            continue
        slug_title = title_from_url(link)
        title = next((t for t in (label, slug_title) if len(t) > 3 and title_ok(t)), None)
        # Keep known unrelated titles out of the detail queue, but read opaque links.
        opaque = not slug_title and (not label.strip() or bool(_GENERIC_JOB_LABEL.fullmatch(label.strip())))
        if not title and not opaque:
            if evidence and (slug_title or label) and label.lower() != "team":
                # Listing evidence alone can be reviewed without requesting unrelated detail pages.
                said = listed.get(link) or {}
                jobs[key] = {"key": key, "title": label or slug_title, "locations": said.get("locations") or [],
                             "url": link, "text": None, "posted": said.get("posted")}
            continue
        preferred = bool(title)
        title = title or "Unverified job title"
        with _PAGES_LOCK:
            known = cache.get(key)
        said = listed.get(link) or {}
        placeholder = {"key": key, "title": (known or {}).get("t") or title,
                       "posted": parse_date((known or {}).get("p")) or said.get("posted"),
                       "locations": (known or {}).get("l") or said.get("locations") or [], "url": link, "text": None}
        checked = parse_date((known or {}).get("checked"))
        ttl = PAGE_REFRESH if (known or {}).get("t") and not (known or {}).get("retry") else PAGE_RETRY
        if checked and now - checked < ttl:
            jobs[key] = placeholder
            continue
        # Sitemap modification dates determine priority, not eligibility.
        to_read.append((checked is None, preferred, mod or dt.datetime.min.replace(tzinfo=dt.timezone.utc),
                        link, key, placeholder, known))
    to_read.sort(key=lambda entry: entry[:4], reverse=True)
    if evidence and to_read:
        # A constantly changing head must not starve opaque links and due retries.
        queue = evidence.state("details", careers)
        turn = queue.get("turn", 0)
        queue["turn"] = turn + 1
        if turn % 2:
            due = sorted(to_read, key=lambda e: ((e[6] or {}).get("checked") or "", e[3]))
            first = _rotate(due, turn // 2)[0]
            to_read.remove(first)
            to_read.insert(0, first)
    read = no_data = left = 0
    fresh = {}
    for _, _, _, link, key, placeholder, known in to_read:
        if read >= SETTINGS["site_pages_per_run"]:
            jobs[key] = placeholder
            left += 1
            continue
        try:
            if not robots_allow(link):
                continue
            got = get_page(link)
        except BlockedAddress as exc:
            log.info("Job page skipped: %s", exc)
            continue
        except RateLimited:
            read = SETTINGS["site_pages_per_run"]
            jobs[key] = placeholder
            left += 1
            continue
        except Stopped:
            with _PAGES_LOCK:
                for k, previous in fresh.items():
                    if previous is None:
                        cache.pop(k, None)
                    else:
                        cache[k] = previous
            raise
        read += 1
        fresh[key] = known
        found = jobs_on_page(parse_page(got[1]), got[0]) if got else []
        if found:
            j = found[0]
            for field in ("posted", "locations"):
                j[field] = j[field] or placeholder[field]
            with _PAGES_LOCK:
                cache[key] = {"t": j["title"], "p": j["posted"].isoformat() if j["posted"] else None,
                              "l": j["locations"], "checked": now.isoformat()}
            jobs[key] = {**j, "key": key, "url": link}
        else:
            no_data += 1
            with _PAGES_LOCK:
                cache[key] = {**(known or {}), "checked": now.isoformat(), "retry": True}
            jobs[key] = placeholder

    # A bounded traversal cannot prove that an omitted page disappeared.
    with _PAGES_LOCK:
        cutoff = now - dt.timedelta(days=30)
        for key in [k for k in cache if k.startswith(prefix) and k not in jobs]:
            stamp = parse_date(cache[key].get("checked"))
            if not stamp or stamp < cutoff:
                del cache[key]

    system = None
    if not jobs:
        from .systems import system_name
        system = system_name(final, text)
        note = (f"Its careers page runs on {system}, which loads the jobs in your browser, so Pathfinder can't "
                "read them yet; check it directly." if system else
                "No job links found on the careers page. It probably loads jobs with JavaScript, "
                "which this script cannot read; check it directly.") + _search_note(search)
    else:
        how = " (found through the site's own job list)" if listed else " (sitemap)" if used_sitemap else ""
        note = (f"Careers website{how}: {len(jobs)} relevant job "
                f"link{'s' if len(jobs) != 1 else ''}, {read} page{'s' if read != 1 else ''} read this run"
                + (f", {no_data} without job details" if no_data else "")
                + (f", {left} more left for the next runs" if left else "") + ".")
    out = [{k: j.get(k) for k in ("key", "title", "locations", "url", "posted", "text",
                                    "workplace", "remote_regions", "compensation")}
           for j in jobs.values()]
    res = result(careers, out, complete=False, note=note, partial=left > 0 or no_data > 0 or bool(listed) or any(j.get("title") == "Unverified job title" for j in out))
    if system:
        res["system"] = system
    return res




FETCHERS["website"] = fetch_website


__all__ = [n for n in list(globals()) if not n.startswith("__")]
