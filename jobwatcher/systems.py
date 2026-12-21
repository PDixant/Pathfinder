"""Readers for big employers' own job systems, which load their jobs with JavaScript so the
careers page itself shows nothing readable: Amazon, Oracle Cloud (Oracle Recruiting), Eightfold
(Microsoft and others), iCIMS, ADP Workforce Now, Phenom, JazzHR, Jobvite, Teamtailor, UKG,
Paylocity, SAP SuccessFactors, Recruitee, Pinpoint, Comeet and Dayforce. The careers-site reader tries these first; when one doesn't
fit a site, it carries on exactly as before. Pages on other systems are named (system_name),
so you can see why a company's jobs can't be read.
"""
from __future__ import annotations

from .base import *  # noqa: F401,F403

ORACLE = re.compile(r"https://([\w.-]+\.oraclecloud\.com)/hcmUI/CandidateExperience/([a-z]{2}(?:-[A-Z]{2})?)/sites/([\w-]+)")
ORACLE_HOST = re.compile(r"https://([\w.-]+\.oraclecloud\.com)")
ORACLE_SITE = re.compile(r"/([a-z]{2}(?:-[A-Z]{2})?)/sites/([\w-]+)")
EIGHTFOLD_DOMAIN = re.compile(r"""["']?domain["']?\s*[:=]\s*["']([a-z0-9.-]+\.[a-z]{2,})["']""", re.I)
ICIMS = re.compile(r"https://([\w-]+(?:-[\w-]+)*\.icims\.com)", re.I)
ADP = re.compile(r"https://workforcenow\.adp\.com/mascsr/default/mdf/recruitment/recruitment\.html\?[^\s\"'<>]*", re.I)
ADP_API = "https://workforcenow.adp.com/mascsr/default/careercenter/public/events/staffing/v1/job-requisitions"
JAZZHR = re.compile(r"https://([\w-]+\.(?:applytojob\.com|applytojobs\.ca))", re.I)
PHENOM_LOCALE = re.compile(r"/(global|[a-z]{2})/([a-z]{2})(?:/|$)", re.I)
JOBVITE = re.compile(r"https://jobs\.jobvite\.com/([\w-]+)", re.I)
TEAMTAILOR = re.compile(r"https://([\w-]+\.teamtailor\.com)", re.I)
UKG = re.compile(r"https://recruiting\.ultipro\.(?:com|ca)/([\w]+)/JobBoard/([\w-]+)", re.I)
PAYLOCITY = re.compile(r"https://(?:\d+)?recruiting\.paylocity\.com/recruiting/jobs/All/([\w-]+)(?:/[\w-]+)?", re.I)
RECRUITEE = re.compile(r"https://([\w-]+)\.recruitee\.com", re.I)
PINPOINT = re.compile(r"https://([\w-]+)\.pinpointhq\.com", re.I)
COMEET = re.compile(r"https://(?:www\.)?comeet\.(?:com|co)/jobs/([\w-]+)/([\d.]+)", re.I)
DAYFORCE = re.compile(r"https://jobs\.dayforcehcm\.com/(?:([a-z]{2}-[A-Z]{2})/)?([\w-]+)/([\w-]+)", re.I)
PHENOM_MARKS = ("phenompeople", "cdn.phenom.com", "phenompeople.com")

# How to recognise the job system behind a careers page, by a mark in its address or HTML.
# The first match wins, so the more specific marks come first.
SYSTEM_MARKS = [
    ("Workday", "myworkdayjobs.com"), ("Phenom", "phenompeople"), ("Phenom", "cdn.phenom.com"),
    ("Radancy", "tbcdn.talentbrew.com"), ("Radancy", "talentbrew"), ("Radancy", "radancy"),
    ("SAP SuccessFactors", "rmkcdn.successfactors.com"), ("SAP SuccessFactors", "successfactors"),
    ("SAP SuccessFactors", "jobs.sap.com"), ("Avature", "avature.net"), ("Avature", "avature"),
    ("ADP", "workforcenow.adp.com"), ("ADP", "myjobs.adp.com"), ("iCIMS", "icims.com"), ("Jobvite", "jobvite.com"),
    ("Taleo", "taleo.net"), ("Oracle", "oraclecloud.com"), ("Eightfold", "eightfold.ai"),
    ("Paylocity", "paylocity.com"), ("UKG", "ultipro.com"), ("UKG", "ultipro.ca"), ("UKG", "ukg.com"), ("Dayforce", "dayforcehcm.com"),
    ("JazzHR", "applytojob.com"), ("Teamtailor", "teamtailor.com"), ("Personio", "personio."),
    ("Recruitee", "recruitee.com"), ("Pinpoint", "pinpointhq.com"), ("Comeet", "comeet."),
    ("Freshteam", "freshteam.com"), ("Zoho Recruit", "zohorecruit"), ("Bullhorn", "bullhorn"),
    ("Jibe", "jibeapply.com"), ("Cornerstone", "csod.com"), ("Paycom", "paycomonline"),
    ("Dover", "app.dover.com"), ("Welcome to the Jungle", "welcometothejungle"), ("Notion page", "notion.site"),
]


def system_name(url, html):
    """The job system a careers page is built on, by name, or None."""
    hay = f"{url} {(html or '')[:400000]}".lower()
    return next((name for name, mark in SYSTEM_MARKS if mark in hay), None)


def detect(careers, final, html):
    """(name, details) when the careers page belongs to a job system we can read, else None."""
    host = (urlparse(final).hostname or "").lower()
    if host.endswith("amazon.jobs"):
        return "amazon", {}
    m = ORACLE.search(final) or ORACLE.search(html or "")
    if m:
        return "oracle", {"host": m.group(1), "lang": m.group(2), "site": m.group(3)}
    custom = _oracle_custom(final, html)
    if custom:
        return "oracle", custom
    hay = html_lib_unescape(html or "")
    if "eightfold" in hay.lower() or host.endswith("eightfold.ai"):
        q = parse_qs(urlparse(final).query).get("domain")
        dm = q[0] if q else (EIGHTFOLD_DOMAIN.search(hay) or [None, None])[1]
        if not dm:
            group = re.search(r"""_EF_GROUP_ID\s*=\s*["']([^"']+)["']""", hay)
            dm = group.group(1) if group else None
        if dm:
            return "eightfold", {"base": f"{urlparse(final).scheme}://{urlparse(final).netloc}", "domain": dm}
    m = ICIMS.search(final) if host.endswith("icims.com") else ICIMS.search(html or "")
    if m:
        return "icims", {"search": f"https://{m.group(1)}/jobs/search?ss=1&in_iframe=1"}
    m = ADP.search(final) or ADP.search(html or "")
    if m:
        q = parse_qs(urlparse(html_lib_unescape(m.group(0))).query)
        if q.get("cid"):
            return "adp", {"cid": q["cid"][0], "cc": (q.get("ccId") or ["19000101_000001"])[0],
                           "lang": (q.get("lang") or ["en_US"])[0]}
    blob = f"{final} {hay}"
    if any(mark in blob.lower() for mark in PHENOM_MARKS):
        parsed = urlparse(final)
        return "phenom", {"base": f"{parsed.scheme}://{parsed.netloc}", "locale": _phenom_locale(final)}
    m = JAZZHR.search(blob)
    if m:
        return "jazzhr", {"board": f"https://{m.group(1)}/apply"}
    m = JOBVITE.search(blob)
    if m and m.group(1).lower() not in {"jobs", "job", "careers"}:
        return "jobvite", {"slug": m.group(1)}
    m = TEAMTAILOR.search(blob)
    if m:
        return "teamtailor", {"host": m.group(1)}
    m = UKG.search(blob)
    if m:
        return "ukg", {"board": m.group(0).rstrip("/")}
    m = PAYLOCITY.search(blob)
    if m:
        return "paylocity", {"board": m.group(0)}
    m = RECRUITEE.search(blob)
    if m:
        return "recruitee", {"slug": m.group(1)}
    m = PINPOINT.search(blob)
    if m:
        return "pinpoint", {"slug": m.group(1)}
    m = COMEET.search(final) or COMEET.search(blob)
    if m:
        return "comeet", {"board": f"https://www.comeet.com/jobs/{m.group(1)}/{m.group(2)}"}
    m = DAYFORCE.search(final) or DAYFORCE.search(blob)
    if m and m.group(2).lower() not in {"api", "jobs"}:
        locale = m.group(1) or "en-US"
        return "dayforce", {"board": f"https://jobs.dayforcehcm.com/{locale}/{m.group(2)}/{m.group(3)}",
                            "namespace": m.group(2), "site": m.group(3), "locale": locale}
    if "successfactors" in blob.lower() or "jobTitle-link" in hay:
        parsed = urlparse(final)
        return "successfactors", {"base": f"{parsed.scheme}://{parsed.netloc}"}
    return None


def _phenom_locale(url):
    """Phenom job pages live under a locale path such as /us/en, /ca/en or /global/en."""
    m = PHENOM_LOCALE.search(urlparse(url).path)
    return f"/{m.group(1).lower()}/{m.group(2).lower()}" if m else "/us/en"


def _oracle_custom(final, html):
    """Oracle Recruiting on a company domain, such as jobs.nokia.com/en/sites/CX_1."""
    site = ORACLE_SITE.search(final or "")
    host = ORACLE_HOST.search(html_lib_unescape(html or ""))
    if site and host:
        return {"host": host.group(1), "lang": site.group(1), "site": site.group(2)}
    return None


def read(name, info, careers):
    """result() for the job system, or None to fall back to the ordinary careers-site reader."""
    try:
        if name == "amazon":
            return amazon(careers)
        if name == "oracle":
            return oracle(careers, **info)
        if name == "eightfold":
            return eightfold(careers, **info)
        if name == "adp":
            return adp(careers, **info)
        if name == "phenom":
            return phenom(careers, **info)
        if name == "jazzhr":
            return jazzhr(careers, **info)
        if name == "jobvite":
            return jobvite(careers, **info)
        if name == "teamtailor":
            return teamtailor(careers, **info)
        if name == "ukg":
            return ukg(careers, **info)
        if name == "paylocity":
            return paylocity(careers, **info)
        if name == "successfactors":
            return successfactors(careers, **info)
        if name == "recruitee":
            return recruitee(careers, **info)
        if name == "pinpoint":
            return pinpoint(careers, **info)
        if name == "comeet":
            return comeet(careers, **info)
        if name == "dayforce":
            return dayforce(careers, **info)
    except RateLimited:
        raise
    except Exception as exc:  # an unexpected answer: the ordinary reader takes over
        log.debug("%s reader could not read %s: %s", name, careers, exc)
    return None


def _date(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        return dt.datetime.fromtimestamp(value / (1000 if value > 1e11 else 1), dt.timezone.utc)
    for fmt in ("%B %d, %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            pass
    return parse_date(value)


# ----------------------------------------------------------------- Amazon
def amazon(careers):
    jobs = {}
    for term in SETTINGS["search_terms"][:6]:
        for offset in range(0, 300, 100):
            data = get_json("https://www.amazon.jobs/en/search.json",
                            {"base_query": term, "result_limit": 100, "offset": offset, "sort": "recent"})
            batch = (data or {}).get("jobs") or []
            for j in batch:
                jid = str(j.get("id_icims") or j.get("id") or "")
                if not jid:
                    continue
                place = j.get("normalized_location") or j.get("location") or ""
                text = "\n\n".join(html_to_text(j.get(f) or "") for f in
                                   ("description", "basic_qualifications", "preferred_qualifications") if j.get(f))
                jobs[jid] = {"key": f"amazon:{jid}", "title": j.get("title", ""), "locations": [place] if place else [],
                             "url": "https://www.amazon.jobs" + (j.get("job_path") or f"/en/jobs/{jid}"),
                             "posted": _date(j.get("posted_date")), "text": text or None}
            if len(batch) < 100:
                break
    if not jobs:
        return None
    return result(careers, list(jobs.values()), complete=False,
                  note=f"Read through Amazon's job search ({len(jobs)} recent postings for your search terms).")


# ----------------------------------------------------------------- Oracle Cloud
def oracle(careers, host, lang, site):
    api = f"https://{host}/hcmRestApi/resources/latest"

    def page(offset):
        data = get_json(f"{api}/recruitingCEJobRequisitions", {
            "onlyData": "true", "expand": "requisitionList.secondaryLocations",
            "finder": f"findReqs;siteNumber={site},limit=200,offset={offset},sortBy=POSTING_DATES_DESC"})
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
            return None
        item = items[0]
        return item.get("requisitionList"), listing_total(item.get("TotalJobsCount"))

    scan = scan_recent(page, lambda _: None, lambda r: r.get("Id"), 200, max_pages=5)
    if scan is None:
        return None
    requisitions, complete, _, _ = scan
    jobs = []
    for rid, r in requisitions.items():
        places = [r.get("PrimaryLocation") or ""] + [s.get("Name", "") for s in r.get("secondaryLocations") or []]
        jobs.append({"key": f"oracle:{host}:{rid}", "title": r.get("Title", ""),
                     "locations": [p for p in places if p], "posted": _date(r.get("PostedDate")),
                     "url": f"https://{host}/hcmUI/CandidateExperience/{lang}/sites/{site}/job/{rid}", "text": None,
                     "load_detail": partial(_oracle_detail, api, site, rid)})
    return result(careers, jobs, host=host, complete=complete, partial=not complete,
                  note="Read through Oracle Recruiting.")


def _oracle_detail(api, site, rid):
    data = get_json(f"{api}/recruitingCEJobRequisitionDetails",
                    {"expand": "all", "onlyData": "true", "finder": f'ById;Id="{rid}",siteNumber={site}'})
    item = ((data or {}).get("items") or [{}])[0]
    parts = [item.get(f) for f in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")]
    text = "\n\n".join(html_to_text(p) for p in parts if p)
    return {"text": text} if text else {}


# ----------------------------------------------------------------- Eightfold
def eightfold(careers, base, domain):
    api = f"{base}/api/apply/v2/jobs"

    def page(start):
        data = get_json(api, {"domain": domain, "start": start, "num": 100, "sort_by": "timestamp"})
        if not isinstance(data, dict):
            return None
        return data.get("positions"), listing_total(data.get("count"))

    scan = scan_recent(page, lambda _: None, lambda r: r.get("id"), 100, max_pages=10)
    if scan is None:
        return None
    positions, complete, _, _ = scan
    jobs = []
    for pid, p in positions.items():
        places = p.get("locations") or ([p["location"]] if p.get("location") else [])
        desc = html_to_text(p.get("job_description") or "")
        jobs.append({"key": f"eightfold:{domain}:{pid}", "title": p.get("name", ""), "locations": places,
                     "posted": _date(p.get("t_create")),
                     "url": p.get("canonicalPositionUrl") or f"{base}/careers/job/{pid}",
                     "text": desc or None,
                     "load_detail": None if desc else partial(_eightfold_detail, api, domain, pid)})
    return result(careers, jobs, complete=complete, partial=not complete, note="Read through Eightfold.")


def _eightfold_detail(api, domain, pid):
    data = get_json(f"{api}/{pid}", {"domain": domain}) or {}
    return {"text": html_to_text(data["job_description"])} if data.get("job_description") else {}



# ----------------------------------------------------------------- ADP Workforce Now
def html_lib_unescape(text):
    return html.unescape(text)


def adp(careers, cid, cc, lang):
    """ADP Workforce Now career centres (workforcenow.adp.com/.../recruitment.html?cid=...): the
    public list the page itself loads. Descriptions come one job at a time, only for jobs that
    could match."""
    params = {"cid": cid, "lang": lang, "locale": lang}
    jobs, seen, skip = [], set(), 0
    expected, consistent, complete = None, True, False
    page_url = ("https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html"
                f"?cid={quote(cid)}&ccId={quote(cc)}&lang={quote(lang)}&type=MP&selectedMenuKey=CurrentOpenings")
    for _ in range(10):
        data = get_json(ADP_API, {**params, "$top": 100, "$skip": skip})
        if not isinstance(data, dict):
            return None if skip == 0 else result(careers, jobs, complete=False)
        batch = data.get("jobRequisitions")
        if not isinstance(batch, list):
            return None if skip == 0 else result(careers, jobs, complete=False)
        meta = data.get("meta")
        total = listing_total(meta.get("totalNumber")) if isinstance(meta, dict) else None
        if total is None or len(batch) > 100:
            consistent = False
        elif expected is None:
            expected = total
        elif total != expected:
            consistent = False
        for j in batch:
            jid = posting_id(j.get("itemID")) if isinstance(j, dict) else None
            if jid is None or jid in seen:
                consistent = False
                continue
            seen.add(jid)
            places = []
            for loc in j.get("requisitionLocations") or []:
                name = (loc.get("nameCode") or {}).get("shortName")
                addr = loc.get("address") or {}
                where = ", ".join(x for x in (addr.get("cityName"),
                                              (addr.get("countrySubdivisionLevel1") or {}).get("codeValue"),
                                              (addr.get("country") or {}).get("codeValue") or addr.get("countryCode"))
                                  if isinstance(x, str) and x)
                for p in (where, name):
                    if p and p not in places:
                        places.append(p)
            jobs.append({"key": f"adp:{cid}:{jid}", "title": j.get("requisitionTitle", ""), "locations": list(dict.fromkeys(places)),
                         "url": f"{page_url}&jobId={quote(str(jid))}", "posted": parse_date(j.get("postDate")),
                         "text": None, "load_detail": partial(_adp_detail, cid, lang, jid)})
        skip += len(batch)
        # A page cap, missing total, or changed/overlapping pages are not proof that
        # an unseen requisition was removed.
        if consistent and skip == expected:
            complete = True
            break
        if not batch or (not consistent and len(batch) < 100) or (expected is not None and skip > expected):
            break
    return result(careers, jobs, complete=complete)


def _adp_detail(cid, lang, jid):
    d = get_json(f"{ADP_API}/{quote(str(jid))}", {"cid": cid, "lang": lang, "locale": lang})
    if not isinstance(d, dict):
        return {}
    return {"text": html_to_text(d.get("requisitionDescription") or "").strip()}


def _page(url):
    from .website import get_page
    return get_page(url)


# ----------------------------------------------------------------- Phenom
def phenom(careers, base, locale="/us/en"):
    jobs, seen, start, total = [], set(), 0, None
    keywords = (parse_qs(urlparse(careers).query).get("keywords") or [""])[0].strip()
    tokens = [w for w in re.findall(r"[a-z0-9]+", keywords.lower()) if len(w) > 2]
    body = {
        "lang": "en_global", "deviceType": "desktop", "country": "global",
        "pageName": "search-results", "ddoKey": "refineSearch", "from": 0, "jobs": True,
        "counts": True, "size": 50, "siteType": "external", "keywords": keywords,
        "global": True, "selected_fields": {},
    }
    scanned = 0
    for _ in range(20):
        data = post_json(f"{base.rstrip('/')}/widgets", {**body, "from": start})
        refine = data.get("refineSearch") if isinstance(data, dict) else None
        batch = ((refine or {}).get("data") or {}).get("jobs") if isinstance(refine, dict) else None
        if not isinstance(batch, list):
            return None if start == 0 else result(careers, jobs, complete=False)
        if total is None:
            total = listing_total(refine.get("totalHits"))
        for j in batch:
            jid = posting_id(j.get("jobId") or j.get("reqId")) if isinstance(j, dict) else None
            if jid is None or jid in seen:
                continue
            seen.add(jid)
            scanned += 1
            if tokens and not all(tok in json.dumps(j).lower() for tok in tokens):
                continue
            loc = j.get("location") or j.get("cityStateCountry") or ""
            job_url = f"{base.rstrip('/')}{locale}/job/{jid}"
            jobs.append({
                "key": f"phenom:{urlparse(base).netloc}:{jid}", "title": j.get("title", ""),
                "locations": [loc] if loc else [], "posted": _date(j.get("postedDate") or j.get("dateCreated")),
                "url": job_url, "text": None,
                "load_detail": partial(_page_detail, job_url),
            })
        start += len(batch)
        if not batch or (total is not None and start >= total) or len(batch) < 50:
            break
    complete = total is not None and scanned >= total
    return result(careers, jobs, complete=complete, partial=not complete, note="Read through Phenom.")


# ----------------------------------------------------------------- JazzHR
def jazzhr(careers, board):
    page = _page(board if board.endswith("/apply") else board.rstrip("/") + "/apply")
    if page is None:
        page = _page(board)
    if page is None:
        return None
    final, text = page
    jobs, seen = [], set()
    for m in re.finditer(r'href=["\']([^"\']*?/apply/([\w]+)/[^"\']+)["\'][^>]*>(.*?)</a>', text, re.I | re.S):
        url, jid, title = m.group(1), m.group(2), html_to_text(m.group(3)).strip()
        if jid in seen or not title:
            continue
        seen.add(jid)
        if url.startswith("/"):
            url = f"{urlparse(final).scheme}://{urlparse(final).netloc}{url}"
        jobs.append({"key": f"jazzhr:{jid}", "title": title, "locations": [], "url": url,
                     "posted": None, "text": None, "load_detail": partial(_page_detail, url)})
    if jobs or re.search(r"no job openings", text, re.I):
        return result(careers, jobs, complete=True, note="Read through JazzHR.")
    return None


# ----------------------------------------------------------------- Jobvite
def jobvite(careers, slug):
    page = _page(f"https://jobs.jobvite.com/{slug}/jobs")
    if page is None:
        return None
    final, text = page
    jobs, seen = [], set()
    for m in re.finditer(rf'href=["\']([^"\']*/{re.escape(slug)}/job/([\w]+))["\'][^>]*>(.*?)</a>', text, re.I | re.S):
        url, jid, title = m.group(1), m.group(2), html_to_text(m.group(3)).strip()
        if jid in seen or not title:
            continue
        seen.add(jid)
        if url.startswith("/"):
            url = f"https://jobs.jobvite.com{url}"
        jobs.append({"key": f"jobvite:{slug}:{jid}", "title": title, "locations": [], "url": url,
                     "posted": None, "text": None, "load_detail": partial(_page_detail, url)})
    return result(careers, jobs, complete=True, note="Read through Jobvite.") if jobs else None


# ----------------------------------------------------------------- Teamtailor
def teamtailor(careers, host):
    page = _page(f"https://{host}/jobs.rss")
    if page is None:
        return None
    _, text = page
    jobs = []
    for block in re.findall(r"<item>(.*?)</item>", text, re.S | re.I):
        title = html_to_text((re.search(r"<title>(.*?)</title>", block, re.S | re.I) or [None, ""])[1]).strip()
        link = ((re.search(r"<link>(.*?)</link>", block, re.S | re.I) or [None, ""])[1]).strip()
        posted = parse_date(((re.search(r"<pubDate>(.*?)</pubDate>", block, re.S | re.I) or [None, ""])[1]).strip())
        if title and link:
            jobs.append({"key": f"teamtailor:{host}:{link}", "title": title, "locations": [],
                         "url": link, "posted": posted, "text": None,
                         "load_detail": partial(_page_detail, link)})
    return result(careers, jobs, complete=True, note="Read through Teamtailor.") 


# ----------------------------------------------------------------- UKG
def ukg(careers, board):
    jobs, seen, skip, total = [], set(), 0, None
    api = board.rstrip("/") + "/JobBoardView/LoadSearchResults"
    for _ in range(10):
        data = post_json(api, {
            "opportunitySearch": {"Top": 50, "Skip": skip, "QueryString": "",
                                  "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}]},
            "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [],
                              "Skills": [], "hasNoLicenses": False, "SkippedSkills": []},
        })
        batch = data.get("opportunities") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            return None if skip == 0 else result(careers, jobs, complete=False)
        if total is None:
            total = listing_total(data.get("totalCount") or data.get("TotalCount"))
        for j in batch:
            jid = posting_id(j.get("Id")) if isinstance(j, dict) else None
            if jid is None or jid in seen:
                continue
            seen.add(jid)
            places = []
            for loc in j.get("Locations") or []:
                addr = loc.get("Address") or {}
                place = ", ".join(x for x in (addr.get("City"), (addr.get("State") or {}).get("Code"),
                                              (addr.get("Country") or {}).get("Name")) if x)
                if place:
                    places.append(place)
            url = f"{board.rstrip('/')}/OpportunityDetail?opportunityId={jid}"
            jobs.append({"key": f"ukg:{jid}", "title": j.get("Title", ""), "locations": list(dict.fromkeys(places)),
                         "posted": parse_date(j.get("PostedDate")), "url": url, "text": None,
                         "load_detail": partial(_page_detail, url)})
        skip += len(batch)
        if not batch or (total is not None and skip >= total) or len(batch) < 50:
            break
    complete = total is not None and len(jobs) >= total
    return result(careers, jobs, complete=complete, partial=not complete, note="Read through UKG.")


# ----------------------------------------------------------------- Paylocity
def paylocity(careers, board):
    page = _page(board)
    if page is None:
        return None
    final, text = page
    m = re.search(r"window\.pageData\s*=\s*(\{.*?\});\s*</script>", text, re.S)
    if not m:
        return None
    try:
        payload = json.loads(m.group(1))
    except ValueError:
        return None
    jobs = []
    host = urlparse(final).netloc
    for j in payload.get("Jobs") or []:
        jid = posting_id(j.get("JobId")) if isinstance(j, dict) else None
        if jid is None:
            continue
        loc = j.get("LocationName") or ""
        url = f"https://{host}/Recruiting/Jobs/Details/{jid}"
        jobs.append({"key": f"paylocity:{jid}", "title": j.get("JobTitle", ""),
                     "locations": [loc] if loc else [], "posted": parse_date(j.get("PublishedDate")),
                     "url": url, "text": html_to_text(j.get("Description") or "") or None})
    return result(careers, jobs, complete=True, note="Read through Paylocity.") if jobs else None


# ----------------------------------------------------------------- SAP SuccessFactors
def successfactors(careers, base):
    jobs, seen = [], set()
    for start in range(0, 250, 25):
        url = f"{base.rstrip('/')}/search/" + (f"?startrow={start}" if start else "")
        page = _page(url)
        if page is None:
            return None if start == 0 else result(careers, jobs, complete=False)
        _, text = page
        batch = 0
        for m in re.finditer(r'href=["\']([^"\']*?/job/[^"\']+)["\'][^>]*class="[^"]*jobTitle-link[^"]*"[^>]*>(.*?)</a>', text, re.I | re.S):
            link, title = m.group(1), html_to_text(m.group(2)).strip()
            if not title:
                continue
            if link.startswith("/"):
                link = base.rstrip("/") + link
            key = link.split("?")[0]
            if key in seen:
                continue
            seen.add(key)
            batch += 1
            jobs.append({"key": f"successfactors:{key}", "title": title, "locations": [],
                         "url": link, "posted": None, "text": None,
                         "load_detail": partial(_page_detail, link)})
        if batch == 0:
            # Some SuccessFactors pages put the class before the href.
            for m in re.finditer(r'class="[^"]*jobTitle-link[^"]*"[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', text, re.I | re.S):
                link, title = m.group(1), html_to_text(m.group(2)).strip()
                if link.startswith("/"):
                    link = base.rstrip("/") + link
                key = link.split("?")[0]
                if not title or key in seen:
                    continue
                seen.add(key)
                batch += 1
                jobs.append({"key": f"successfactors:{key}", "title": title, "locations": [],
                             "url": link, "posted": None, "text": None,
                             "load_detail": partial(_page_detail, link)})
        if batch < 25:
            break
    return result(careers, jobs, complete=False, partial=True, note="Read through SAP SuccessFactors.") if jobs else None


# ----------------------------------------------------------------- Recruitee
def recruitee(careers, slug):
    data = get_json(f"https://{slug}.recruitee.com/api/offers/")
    offers = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(offers, list):
        return None
    jobs = []
    for j in offers:
        jid = posting_id(j.get("id")) if isinstance(j, dict) else None
        if jid is None:
            continue
        loc = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        url = j.get("careers_url") or j.get("careers_apply_url") or f"https://{slug}.recruitee.com/o/{j.get('slug') or jid}"
        posted = parse_date(str(j.get("published_at") or j.get("created_at") or "").replace(" UTC", "+00:00"))
        jobs.append({"key": f"recruitee:{slug}:{jid}", "title": j.get("title", ""),
                     "locations": [loc] if loc else [], "posted": posted,
                     "url": url, "text": html_to_text(j.get("description") or "") or None})
    return result(careers, jobs, complete=True, note="Read through Recruitee.")


# ----------------------------------------------------------------- Pinpoint
def pinpoint(careers, slug):
    data = get_json(f"https://{slug}.pinpointhq.com/postings.json")
    batch = data.get("data") if isinstance(data, dict) else None
    if not isinstance(batch, list):
        data = get_json(f"https://{slug}.pinpointhq.com/jobs.json")
        batch = data.get("data") if isinstance(data, dict) else data if isinstance(data, list) else None
    if not isinstance(batch, list):
        return None
    jobs = []
    for j in batch:
        jid = posting_id(j.get("id") or j.get("job_id")) if isinstance(j, dict) else None
        if jid is None:
            continue
        loc = j.get("location")
        if isinstance(loc, dict):
            loc = loc.get("name") or loc.get("city") or ""
        url = j.get("url") or f"https://{slug}.pinpointhq.com/postings/{jid}"
        text = html_to_text(j.get("description") or "") or None
        jobs.append({"key": f"pinpoint:{slug}:{jid}", "title": j.get("title", ""),
                     "locations": [loc] if loc else [], "posted": parse_date(j.get("published_at") or j.get("created_at")),
                     "url": url, "text": text})
    return result(careers, jobs, complete=True, note="Read through Pinpoint.")


# ----------------------------------------------------------------- Comeet
def _comeet_positions(html):
    """Comeet embeds every open position in COMPANY_POSITIONS_DATA on the board page."""
    mark = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*", html or "")
    if not mark:
        return None
    try:
        data, _ = json.JSONDecoder().raw_decode(html[mark.end():])
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def comeet(careers, board):
    page = _page(board)
    if page is None:
        return None
    _, text = page
    positions = _comeet_positions(text)
    if positions is None:
        return None
    jobs = []
    for j in positions:
        jid = posting_id(j.get("uid") or j.get("id")) if isinstance(j, dict) else None
        if jid is None:
            continue
        loc = j.get("location") or {}
        place = loc.get("name") if isinstance(loc, dict) else loc
        if isinstance(loc, dict) and loc.get("is_remote"):
            place = f"Remote {place}".strip() if place else "Remote"
        details = ((j.get("custom_fields") or {}).get("details") or []) if isinstance(j.get("custom_fields"), dict) else []
        text_bits = [html_to_text(d.get("value") or "") for d in details if isinstance(d, dict)]
        url = j.get("url_comeet_hosted_page") or j.get("url_active_page") or f"{board.rstrip('/')}/{jid}"
        jobs.append({"key": f"comeet:{jid}", "title": j.get("name", ""),
                     "locations": [place] if place else [], "posted": parse_date(j.get("time_updated")),
                     "url": url, "text": " ".join(t for t in text_bits if t) or None})
    return result(careers, jobs, complete=True, note="Read through Comeet.")


# ----------------------------------------------------------------- Dayforce
def dayforce(careers, board, namespace, site, locale="en-US"):
    csrf = get_json("https://jobs.dayforcehcm.com/api/auth/csrf")
    token = csrf.get("csrfToken") if isinstance(csrf, dict) else None
    if not token:
        return None
    jobs, seen, start, total = [], set(), 0, None
    consistent = True
    while start < 500:
        LIMITER.wait("jobs.dayforcehcm.com")
        web = session()
        try:
            reply = unless_stopped(lambda s=start: web.post(
                f"https://jobs.dayforcehcm.com/api/geo/{quote(namespace)}/jobposting/search",
                json={"clientNamespace": namespace, "jobBoardCode": site, "cultureCode": locale,
                      "paginationStart": s, "pageSize": 25},
                headers={"X-CSRF-TOKEN": token, "Accept": "application/json", "Content-Type": "application/json"},
                timeout=25))
        except requests.RequestException:
            return None if start == 0 else result(careers, jobs, complete=False, partial=True, note="Dayforce read interrupted; full coverage not verified.")
        if reply.status_code == 429:
            raise RateLimited("jobs.dayforcehcm.com asked to slow down")
        if reply.status_code >= 400 or "json" not in reply.headers.get("Content-Type", ""):
            return None if start == 0 else result(careers, jobs, complete=False, partial=True, note="Dayforce read interrupted; full coverage not verified.")
        try:
            data = reply.json()
        except ValueError:
            return None if start == 0 else result(careers, jobs, complete=False, partial=True, note="Dayforce read interrupted; full coverage not verified.")
        batch = data.get("jobPostings") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            return None if start == 0 else result(careers, jobs, complete=False, partial=True, note="Dayforce read interrupted; full coverage not verified.")
        page_total = listing_total(data.get("maxCount"))
        if page_total is None:
            page_total = listing_total(data.get("count"))
        if start == 0:
            total = page_total
        elif page_total is not None and page_total != total:
            consistent = False
        if len(batch) > 25:
            consistent = False
        before = len(seen)
        for j in batch:
            jid = posting_id(j.get("jobPostingId")) if isinstance(j, dict) else None
            if jid is None or jid in seen:
                consistent = False
                continue
            seen.add(jid)
            locs = []
            for loc in j.get("postingLocations") or []:
                place = loc.get("formattedAddress") if isinstance(loc, dict) else loc
                if place:
                    locs.append(place)
            if j.get("hasVirtualLocation"):
                locs.append("Remote")
            jobs.append({"key": f"dayforce:{namespace}:{jid}", "title": (j.get("jobTitle") or "").strip(),
                         "locations": locs, "posted": parse_date(j.get("postingStartTimestampUTC")),
                         "url": f"{board.rstrip('/')}/jobs/{jid}",
                         "text": html_to_text(j.get("jobDescription") or "") or None})
        if not batch or len(seen) == before or (total is not None and len(seen) >= total) or len(batch) < 25:
            break
        start += 25
    complete = consistent and total is not None and len(seen) == total
    return result(careers, jobs, complete=complete, partial=not complete,
                  note="Read through Dayforce." if complete else "Read through Dayforce; full coverage not verified.")


def _page_detail(url):
    page = _page(url)
    if not page:
        return {}
    return {"text": html_to_text(page[1])}


__all__ = ["detect", "read"]
