"""Job-board readers (Greenhouse, Ashby, Lever, SmartRecruiters, Workable, Workday, Gem, BambooHR,
Breezy HR, Rippling), link recognition and board detection."""
from __future__ import annotations

from .base import *  # noqa: F401,F403
from .countries import country_of
from . import acquisition as _acq


# ----------------------------------------------------------------- job boards
# Each fetcher returns result(...) or None when the company has no board there.
# A job may carry text=None plus load_detail(), which fetches the description only
# when the title and location already match, to keep request counts low.

def _listing_rows(batch, key_of):
    """Keep identifiable jobs from a full-list endpoint, but don't trust a broken list for closure."""
    seen, rows, complete = set(), [], True
    invalid = duplicates = 0
    for row in batch:
        key = posting_id(key_of(row)) if isinstance(row, dict) else None
        if key is None or key in seen:
            invalid += int(key is None)
            duplicates += int(key is not None)
            complete = False
            continue
        seen.add(key)
        rows.append(row)
    if _acq.current():
        _acq.current().page(len(batch), invalid, duplicates)
    return rows, complete


def _validated_list(data, field, key_of):
    rows, complete = _listing_rows(data[field], key_of)
    for envelope in (data, data.get("meta"), data.get("pagination")):
        if not isinstance(envelope, dict):
            continue
        if any(envelope.get(k) for k in ("next", "nextPage", "hasMore", "has_more", "next_cursor")):
            complete = False
        for key in ("total", "totalCount", "total_count"):
            if key in envelope:
                count = listing_total(envelope[key])
                if _acq.current():
                    _acq.current().expected = count
                complete &= count == len(rows)
    return rows, complete


def _gh_detail(slug, job_id):
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs/{job_id}")
    if not isinstance(d, dict):
        return {}  # failed: leave the description empty so it is tried again next run
    return {"text": html_to_text(d.get("content", ""))}


def fetch_greenhouse(slug, host=None, auto=False):
    """The job list without descriptions (one small request: a big board's full descriptions run
    past 30 MB). Details are requested separately for likely matches."""
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return None
    rows, complete = _validated_list(data, "jobs", lambda j: j.get("id"))
    jobs = []
    for j in rows:
        locs = []
        name = (j.get("location") or {}).get("name")
        if name:
            locs.append(name)
        for office in j.get("offices") or []:
            for k in ("location", "name"):
                if office.get(k):
                    locs.append(office[k])
        jobs.append({
            "key": f"greenhouse:{slug}:{j.get('id')}", "title": j.get("title", ""), "locations": locs,
            "url": j.get("absolute_url", ""),
            # updated_at changes on every edit, so it is not used as a posting date
            "posted": parse_date(j.get("first_published")), "updated": j.get("updated_at"),
            "text": html_to_text(j["content"]) if j.get("content") else None,
            "load_detail": partial(_gh_detail, slug, j.get("id")),
        })
    return result(slug, jobs, complete=complete)


def _ashby_pay(job):
    """The yearly or hourly salary Ashby lists as structured data. Bonus and equity are left out."""
    for part in (job.get("compensation") or {}).get("summaryComponents") or []:
        if isinstance(part, dict) and part.get("compensationType") == "Salary":
            return {"min": part.get("minValue"), "max": part.get("maxValue"),
                    "currency": part.get("currencyCode"), "period": part.get("interval")}
    return None


def fetch_ashby(slug, host=None, auto=False):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug)}",
                    {"includeCompensation": "true"})
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return None
    rows, complete = _validated_list(data, "jobs", lambda j: j.get("id"))
    jobs = []
    for j in rows:
        if j.get("isListed") is False:
            continue
        locs = [j["location"]] if j.get("location") else []
        for sec in j.get("secondaryLocations") or []:
            if isinstance(sec, dict) and sec.get("location"):
                locs.append(sec["location"])
        pa = (j.get("address") or {}).get("postalAddress") or {}
        addr = ", ".join(x for x in (pa.get("addressLocality"), pa.get("addressRegion"),
                                     pa.get("addressCountry")) if x)
        if addr:
            locs.append(addr)
        jobs.append({
            "key": f"ashby:{slug}:{j.get('id')}", "title": j.get("title", ""), "locations": locs,
            "workplace": j.get("workplaceType") or ("remote" if j.get("isRemote") else None),
            "compensation": _ashby_pay(j),
            "url": j.get("jobUrl") or j.get("applyUrl", ""), "posted": parse_date(j.get("publishedAt")),
            "text": j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
        })
    return result(slug, jobs, complete=complete)


def _lever_pay(value):
    if not isinstance(value, dict):
        return None
    return {"min": value.get("min"), "max": value.get("max"), "currency": value.get("currency"),
            "period": value.get("interval")}


def _norm_lever(slug, postings):
    jobs = []
    for j in postings:
        cat = j.get("categories") or {}
        locs = [cat["location"]] if cat.get("location") else []
        locs.extend(l for l in (cat.get("allLocations") or []) if l)
        if j.get("country"):
            locs.append(COUNTRY_NAMES.get(j["country"], j["country"]))
        parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            parts.append(lst.get("text", ""))
            parts.append(html_to_text(lst.get("content", "")))
        parts.append(j.get("additionalPlain") or "")
        jobs.append({
            "key": f"lever:{slug}:{j.get('id')}", "title": j.get("text", ""), "locations": locs,
            "url": j.get("hostedUrl", ""), "posted": parse_date(j.get("createdAt")),
            "workplace": j.get("workplaceType"), "compensation": _lever_pay(j.get("salaryRange")),
            "text": " ".join(parts),
        })
    return jobs


def _lever_postings(host, slug):
    """Read a Lever board in pages. A full dump of a large board can exceed the JSON size cap."""
    def fetch(skip):
        data = get_json(f"{host}/v0/postings/{quote(slug)}", {"mode": "json", "limit": 100, "skip": skip})
        return (data, None) if isinstance(data, list) else None

    scan = scan_recent(fetch, lambda _: None, lambda row: row.get("id"), 100,
                       scope=("lever", host, slug), until_empty=True)
    return (list(scan[0].values()), scan[1]) if scan else None


def fetch_lever(slug, host=None, auto=False):
    empty_hosts = []
    hosts = [host] if host else LEVER_HOSTS
    for h in hosts:
        try:
            got = _lever_postings(h, slug)
        except RateLimited:
            raise
        except Exception:
            continue
        if got is None:
            continue
        data, paged_complete = got
        if data:
            return result(slug, _norm_lever(slug, data), host=h, complete=paged_complete)
        if not paged_complete:
            return result(slug, [], host=h, complete=False, partial=True)
        empty_hosts.append(h)
    if empty_hosts and not auto:
        complete = len(empty_hosts) == len(hosts)
        # Don't pin a region based on an empty response when the other couldn't be read.
        return result(slug, [], host=empty_hosts[0] if complete else None, complete=complete)
    return None


# --- SmartRecruiters
SR_API = "https://api.smartrecruiters.com/v1/companies"


def _sr_detail(slug, pid):
    d = get_json(f"{SR_API}/{quote(slug)}/postings/{pid}")
    if not isinstance(d, dict):
        return {}  # failed: leave the description empty so it is tried again next run
    sections = (d.get("jobAd") or {}).get("sections") or {}
    text = " ".join(html_to_text((sections.get(k) or {}).get("text", ""))
                    for k in ("jobDescription", "qualifications", "additionalInformation"))
    return {"text": text, "url": d.get("postingUrl")}


def fetch_smartrecruiters(slug, host=None, auto=False):
    base = f"{SR_API}/{quote(slug)}/postings"
    first = get_json(base, {"limit": 100, "offset": 0})
    if not isinstance(first, dict) or not isinstance(first.get("content"), list):
        if first is not None:
            _acq.failed("malformed")
        return None
    total = listing_total(first.get("totalFound"))
    if auto and not first["content"]:
        return None  # the API answers for any name, so an empty result proves nothing
    postings = {}
    now = dt.datetime.now(dt.timezone.utc)

    def page(extra, offset):
        data = first if (not extra and offset == 0) else get_json(base, {**extra, "limit": 100,
                                                                          "offset": offset})
        if not isinstance(data, dict) or not isinstance(data.get("content"), list):
            return None
        return data["content"], data.get("totalFound")

    def age(p):
        d = parse_date(p.get("releasedDate"))
        return (now - d).total_seconds() / 86400 if d else None

    if total is None or total <= 100 * SETTINGS["max_pages"] or _acq.current():
        scan = scan_recent(lambda o: page({}, o), lambda p: None, lambda p: p.get("id"), 100,
                           max_pages=SETTINGS["max_pages"], scope=("sr", slug))
        items, complete, ordered, pages = scan
        postings.update(items)
        note = scan_note(pages, True, complete)
    else:  # large employer: read newest first and stop once postings are older than the window
        items, complete, ordered, pages = scan_recent(lambda o: page({}, o), age,
                                                      lambda p: p.get("id"), 100)
        postings.update(items)
        if not ordered:
            for term in SETTINGS["search_terms"]:
                more = scan_recent(lambda o, t=term: page({"q": t}, o), lambda p: None,
                                   lambda p: p.get("id"), 100, max_pages=SETTINGS["max_pages"])
                if more:
                    postings.update(more[0])
        complete = False
        note = scan_note(pages, ordered, False)
    unsorted = not ordered and not complete

    jobs = []
    for pid, p in postings.items():
        if not pid:
            continue
        loc = p.get("location") or {}
        country = COUNTRY_NAMES.get((loc.get("country") or "").upper(), loc.get("country") or "")
        locs = [", ".join(x for x in (loc.get("city"), loc.get("region"), country) if x)]
        if loc.get("fullLocation"):
            locs.append(loc["fullLocation"])
        if loc.get("remote"):
            locs.append(f"Remote {country}".strip())
        jobs.append({
            "key": f"smartrecruiters:{slug}:{pid}", "title": p.get("name", ""),
            "locations": [l for l in locs if l],
            "structured_locations": [{"city": loc.get("city"), "subdivision": loc.get("region"), "country": country}],
            "workplace": "remote" if loc.get("remote") else None,
            "url": f"https://jobs.smartrecruiters.com/{slug}/{pid}",
            "posted": parse_date(p.get("releasedDate")), "text": None,
            "load_detail": partial(_sr_detail, slug, pid),
        })
    return result(slug, jobs, complete=complete, note=note, partial=unsorted)


# --- Workable
def fetch_workable(slug, host=None, auto=False):
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{quote(slug)}", {"details": "true"})
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return None
    def code_of(j):
        return j.get("shortcode") or j.get("code") or j.get("id")

    rows, complete = _validated_list(data, "jobs", code_of)
    jobs = []
    for j in rows:
        locs = []
        main = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        if main:
            locs.append(main)
        for l in j.get("locations") or []:
            s = ", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x)
            if s:
                locs.append(s)
        if j.get("telecommuting"):
            locs.append(f"Remote {j.get('country') or ''}".strip())
        code = code_of(j)
        jobs.append({
            "key": f"workable:{slug}:{code}", "title": j.get("title", ""), "locations": locs,
            "url": j.get("url") or j.get("shortlink") or f"https://apply.workable.com/{slug}/j/{code}/",
            "posted": parse_date(j.get("published_on") or j.get("created_at")),
            "workplace": "remote" if j.get("telecommuting") else None,
            "text": html_to_text(j.get("description", "")) + " " + html_to_text(j.get("requirements", "")),
        })
    return result(slug, jobs, complete=complete)


# --- Workday
WORKDAY_URL_RE = re.compile(
    r"(?:https?://)?([\w-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)")


def parse_workday(s):
    """Accepts a careers URL, 'tenant/wd5/site', or just 'tenant'."""
    s = s.strip()
    m = WORKDAY_URL_RE.match(s)
    if m:
        return m.group(1), m.group(2), m.group(3)
    parts = [p for p in s.split("/") if p]
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    return s, None, None


def _wd_cxs_tenant(tenant):
    """Workday host names keep hyphens, but the CXS path uses underscores: vhr-epri -> vhr_epri."""
    return (tenant or "").replace("-", "_")


def _wd_list(tenant, shard, site, term, offset, retries=3, only=None):
    url = f"https://{tenant}.{shard}.myworkdayjobs.com/wday/cxs/{_wd_cxs_tenant(tenant)}/{site}/jobs"
    return post_json(url, {"appliedFacets": only or {}, "limit": 20, "offset": offset, "searchText": term}, retries)


def _wd_filters(facets):
    """Every filter a Workday site offers, including the ones grouped under another."""
    for f in facets or []:
        if not isinstance(f, dict):
            continue
        values = [v for v in f.get("values") or [] if isinstance(v, dict)]
        if any(v.get("values") for v in values):
            yield from _wd_filters(values)
        elif f.get("facetParameter"):
            yield f["facetParameter"], [v for v in values if v.get("id")]


def workday_places(data, countries):
    """The site's own filter set to your countries, from its first page: {filter: [ids]}, {} when the site
    has no jobs there, or None to read everything. Used only when the filter clearly works: most of its
    choices are countries, and between them they cover every job. A choice that isn't a country
    ("Remote", "Global") is kept."""
    if not countries:
        return None
    total = listing_total(data.get("total")) or 0
    for name, values in _wd_filters(data.get("facets")):
        named = [(v, country_of(v.get("descriptor"))) for v in values]
        known = [c for _, c in named if c]
        if not known or len(known) * 2 < len(named) or sum(v.get("count") or 0 for v in values) < total:
            continue
        keep = [v["id"] for v, c in named if c is None or c in countries]
        if len(keep) == len(named):
            return None  # nothing to leave out
        return {name: keep} if keep else {}
    return None


def discover_workday(tenant, shard=None):
    """Find the career site name by trying the patterns most companies use."""
    t = tenant[:1].upper() + tenant[1:]
    sites = list(dict.fromkeys([
        "External", "Careers", "careers", tenant, t, f"{t}Careers", f"{tenant}careers",
        "External_Careers", "ExternalCareers", "External_Career_Site", "ExternalCareerSite",
        f"{t}_Careers", f"{t}External", "jobs", "Search"]))
    for sh in ([shard] if shard else WORKDAY_SHARDS):
        for site in sites:
            try:
                data = _wd_list(tenant, sh, site, "", 0, retries=1)
            except RateLimited:
                raise  # stop guessing for now; detection continues on a later run
            except requests.ConnectionError:
                break  # this tenant is not on this shard
            except Exception:
                continue
            if isinstance(data, dict) and "jobPostings" in data:
                return sh, site
    return None


def _wd_detail(base, tenant, site, path):
    d = get_json(f"{base}/wday/cxs/{_wd_cxs_tenant(tenant)}/{site}{path}")
    if not isinstance(d, dict):
        return {}  # failed: leave the description empty so it is tried again next run
    info = d.get("jobPostingInfo") or d
    locs = [info.get("location")] + list(info.get("additionalLocations") or [])
    country = (info.get("country") or {}).get("descriptor") if isinstance(info.get("country"), dict) else None
    if country:
        locs.append(country)
    return {"text": html_to_text(info.get("jobDescription", "")),
            "locations": [l for l in locs if l],
            "posted": parse_date(info.get("startDate")), "url": info.get("externalUrl")}


def fetch_workday(slug, host=None, auto=False):
    tenant, shard, site = parse_workday(slug)
    if not site:
        found = discover_workday(tenant, shard)
        if not found:
            return None
        shard, site = found
    base = f"https://{tenant}.{shard}.myworkdayjobs.com"

    first = _wd_list(tenant, shard, site, "", 0)
    if not isinstance(first, dict) or not isinstance(first.get("jobPostings"), list):
        if first is not None:
            _acq.failed("malformed")
        return None
    only = None  # the site's filter for your countries, once it's known to be worth using

    def page(term, offset):
        data = first if not (term or offset or only) else _wd_list(tenant, shard, site, term, offset, only=only)
        if not isinstance(data, dict) or not isinstance(data.get("jobPostings"), list):
            return None
        total = data.get("total")
        if offset and listing_total(total) == 0:
            total = None  # Workday can send a zero placeholder on continuation pages
        return data["jobPostings"], total

    # Read preference facets quickly, then periodically walk the full list.
    # The provider's display order cannot prove that later pages are stale.
    evidence = _acq.current()
    identity = ("workday", tenant, shard, site)
    # Labels are whole days and can disagree by one around midnight, hence tolerance=1.
    def scan():
        return scan_recent(lambda o: page("", o), lambda p: wd_age_days(p.get("postedOn")),
                           lambda p: p.get("externalPath"), 20, tolerance=1,
                           optional_total=True, scope=(*identity, only), max_pages=SETTINGS["max_pages"])

    # When the first page isn't enough, read on through jobs in your countries only.
    top = {p["externalPath"]: p for p in first["jobPostings"]
           if isinstance(p, dict) and isinstance(p.get("externalPath"), str) and p["externalPath"]}
    ages = [a for p in top.values() if (a := wd_age_days(p.get("postedOn"))) is not None]
    in_order = all(b >= a - 1 for a, b in zip(ages, ages[1:]))
    more = (listing_total(first.get("total")) or 0) > 20 and not (in_order and ages and ages[-1] > SETTINGS["window_days"])
    places = workday_places(first, SETTINGS.get("countries")) if more else None
    if evidence:
        state = evidence.state("wd-pass", identity)
        state["pass"] = (state.get("pass", 0) + 1) % 3
        if places == {} or not state["pass"]:
            places = None
        if places:
            evidence.page(len(first["jobPostings"]))
    # Interactive single-board checks have no durable cursor. Keep their quick
    # preview inexpensive, but never report that preview as complete.
    if places == {} or (not evidence and len(top) == 20 and in_order and ages and ages[-1] > SETTINGS["window_days"]):
        got = (dict(top), False, True, 1)
    else:
        only = places
        got = scan()
        if got is None and only:  # it wouldn't take the filter: read everything
            only = places = None
            got = scan()
    if got is None:
        return None
    postings, complete, ordered, pages = got
    for path, p in top.items():
        postings.setdefault(path, p)
    if not ordered and not complete:  # this site does not list newest first; add keyword searches as a backstop
        for term in SETTINGS["search_terms"]:
            more = scan_recent(lambda o, t=term: page(t, o), lambda p: None,
                               lambda p: p.get("externalPath"), 20, max_pages=SETTINGS["max_pages"],
                               optional_total=True, scope=(*identity, only, term))
            if more:
                for k, v in more[0].items():
                    postings.setdefault(k, v)
    note = scan_note(pages, ordered, complete) + (" Only jobs in your countries." if places is not None else "")
    canonical = f"{tenant}/{shard}/{site}"
    jobs = []
    for path, p in postings.items():
        loc = p.get("locationsText") or ""
        ambiguous = bool(re.match(r"^\d+\s+Locations?$", loc.strip(), re.I))
        jobs.append({
            "key": f"workday:{canonical}:{path}", "title": p.get("title", ""),
            "locations": [] if ambiguous or not loc else [loc],
            "url": f"{base}/en-US/{site}{path}", "posted": parse_relative(p.get("postedOn")),
            "text": None, "ambiguous_location": ambiguous or not loc,
            "load_detail": partial(_wd_detail, base, tenant, site, path),
        })
    out = result(canonical, jobs, complete=complete, note=note, partial=not ordered and not complete)
    out["places_only"] = places is not None  # jobs elsewhere weren't asked for, so they aren't gone
    return out


# --- Gem, BambooHR, Breezy HR and Rippling: public feeds their own careers pages load
def _page_detail(url):
    """A posting's description and date from its own page's standard job data (JSON-LD),
    or the page's text when it has none. {} when the page can't be read, so it's tried again."""
    from .website import get_page, jobs_on_page, parse_page  # website.py imports this module
    got = get_page(url)
    if not got:
        return {}
    parsed = parse_page(got[1])
    found = jobs_on_page(parsed, got[0])
    if found:
        return {k: found[0].get(k) for k in ("text", "posted", "workplace", "remote_regions", "compensation")}
    text = " ".join(" ".join(parsed.text).split())
    return {"text": text} if text else {}


def _with_remote(locs, remote, where=""):
    if remote and not any("remote" in l.lower() for l in locs):
        locs.append(f"Remote {where}".strip())
    return locs


def fetch_gem(slug, host=None, auto=False):
    """jobs.gem.com boards, through Gem's documented Job Board API (descriptions included)."""
    data = get_json(f"https://api.gem.com/job_board/v0/{quote(slug)}/job_posts/")
    if not isinstance(data, list):
        return None
    rows, complete = _listing_rows(data, lambda j: j.get("id"))
    jobs = []
    for j in rows:
        locs = []
        for name in [(j.get("location") or {}).get("name")] + [
                (o.get("location") or {}).get("name") or o.get("name") for o in j.get("offices") or []]:
            if name and name not in locs:
                locs.append(name)
        remote = str(j.get("location_type") or "").lower() == "remote"
        jobs.append({
            "key": f"gem:{slug}:{j.get('id')}", "title": j.get("title", ""),
            "locations": _with_remote(locs, remote, locs[0] if locs else ""),
            "url": j.get("absolute_url") or f"https://jobs.gem.com/{slug}/{j.get('id')}",
            "posted": parse_date(j.get("first_published_at") or j.get("created_at")),
            "workplace": j.get("location_type"),
            "text": j.get("content_plain") or html_to_text(j.get("content") or ""),
        })
    return result(slug, jobs, complete=complete)


def _bamboo_detail(slug, job_id):
    d = get_json(f"https://{slug}.bamboohr.com/careers/{job_id}/detail")
    job = ((d or {}).get("result") or {}).get("jobOpening") if isinstance(d, dict) else None
    if not isinstance(job, dict):
        return {}
    return {"text": html_to_text(job.get("description") or "").strip(), "posted": parse_date(job.get("datePosted"))}


def fetch_bamboohr(slug, host=None, auto=False):
    """{company}.bamboohr.com/careers: the list, then a description only for postings that could match."""
    if not re.fullmatch(r"[a-z0-9-]{1,63}", slug.lower()):
        return None
    data = get_json(f"https://{slug.lower()}.bamboohr.com/careers/list")
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return None
    rows, complete = _validated_list(data, "result", lambda j: j.get("id"))
    jobs = []
    for j in rows:
        where = j.get("atsLocation") or j.get("location") or {}
        loc = ", ".join(str(x) for x in (where.get("city"), where.get("state") or where.get("province"),
                                         where.get("country")) if x)
        remote = bool(j.get("isRemote")) or str(j.get("locationType")) == "1"
        jobs.append({
            "key": f"bamboohr:{slug.lower()}:{j.get('id')}", "title": j.get("jobOpeningName", ""),
            "locations": _with_remote([loc] if loc else [], remote, where.get("country") or ""),
            "url": f"https://{slug.lower()}.bamboohr.com/careers/{j.get('id')}",
            "posted": parse_date(j.get("datePosted")), "workplace": "remote" if remote else None,
            "text": None, "load_detail": partial(_bamboo_detail, slug.lower(), j.get("id")),
        })
    return result(slug.lower(), jobs, complete=complete)


def fetch_breezy(slug, host=None, auto=False):
    """{company}.breezy.hr: the board's JSON feed, then a description from the posting page."""
    if not re.fullmatch(r"[a-z0-9-]{1,63}", slug.lower()):
        return None
    data = get_json(f"https://{slug.lower()}.breezy.hr/json")
    if not isinstance(data, list):
        return None
    rows, complete = _listing_rows(data, lambda j: j.get("id") if j.get("url") else None)
    jobs = []
    for j in rows:
        locs, remote, country = [], False, ""
        for l in (j.get("locations") or []) + [j.get("location") or {}]:
            if not isinstance(l, dict):
                continue
            remote = remote or bool(l.get("is_remote"))
            country = country or ((l.get("country") or {}).get("name") or "")
            name = l.get("name")
            label = name if not name or not country or country in name else f"{name}, {country}"
            if label and label not in locs:
                locs.append(label)
        jobs.append({
            "key": f"breezy:{slug.lower()}:{j.get('id')}", "title": j.get("name", ""),
            "locations": _with_remote(locs, remote, country), "url": j["url"],
            "posted": parse_date(j.get("published_date")), "text": None,
            "load_detail": partial(_page_detail, j["url"]),
        })
    return result(slug.lower(), jobs, complete=complete)


def fetch_rippling(slug, host=None, auto=False):
    """ats.rippling.com boards. The feed lists each job once per place and has no descriptions
    or dates, so the posting page supplies those for jobs that could match."""
    data = get_json(f"https://api.rippling.com/platform/api/ats/v1/board/{quote(slug)}/jobs")
    if not isinstance(data, list):
        return None
    merged, complete = {}, True
    for j in data:
        key = posting_id(j.get("uuid")) if isinstance(j, dict) else None
        if key is None:
            complete = False
            continue
        job = merged.setdefault(key, {
            "key": f"rippling:{slug}:{j['uuid']}", "title": j.get("name", ""), "locations": [],
            "url": j.get("url") or f"https://ats.rippling.com/{slug}/jobs/{j['uuid']}", "posted": None,
            "text": None})
        place = (j.get("workLocation") or {}).get("label")
        if place and place not in job["locations"]:
            job["locations"].append(place)
    for job in merged.values():
        job["load_detail"] = partial(_page_detail, job["url"])
    if _acq.current():
        _acq.current().page(len(data), duplicates=len(data) - len(merged))
    return result(slug, list(merged.values()), complete=complete)


# --- Recognising job-board links
# Any job or board link from Greenhouse, Ashby, Lever, Workable, SmartRecruiters, Workday, Gem,
# BambooHR, Breezy HR or Rippling
# can be turned into (board, slug). Search results, careers pages and --add all use this.
NOT_SLUGS = {"embed", "v0", "v1", "v3", "api", "j", "jobs", "job", "careers", "search", "wday",
             "posting-api", "job-board", "postings", "companies", "widget", "accounts", "static",
             "assets", "favicon.ico", "robots.txt", "sitemap.xml", "apply", "login", "signup", "www"}
BOARD_URL_RE = re.compile(
    r"(?:https?:)?//[A-Za-z0-9.-]+\.(?:greenhouse\.io|ashbyhq\.com|lever\.co|workable\.com|"
    r"smartrecruiters\.com|myworkdayjobs\.com|gem\.com|bamboohr\.com|breezy\.hr|rippling\.com)[^\s\"'<>\\)]*")
LEVER_EMBED_RE = re.compile(r"accountName\s*[:=]\s*['\"]([\w.-]+)['\"]")


def _slug_ok(slug):
    slug = (slug or "").strip()
    if (not slug or slug.lower() in NOT_SLUGS or len(slug) > 80
            or not re.fullmatch(r"[\w .&'-]+", slug)):
        return None
    return slug


def board_from_url(url):
    """('greenhouse', 'acme') style tuple for a job-board link, or None."""
    if not url:
        return None
    url = url.strip().replace("\\/", "/")
    if url.startswith("//"):
        url = "https:" + url
    if "://" not in url:
        url = "https://" + url
    try:
        p = urlparse(url)
        host = (p.hostname or "").lower()
    except ValueError:
        return None
    segs = [unquote(x) for x in p.path.split("/") if x]
    query = parse_qs(p.query)

    def pick(provider, slug):
        slug = _slug_ok(slug)
        return (provider, slug) if slug else None

    if host == "greenhouse.io" or host.endswith(".greenhouse.io"):
        if query.get("for"):
            return pick("greenhouse", query["for"][0])
        if host.startswith("boards-api.") and len(segs) >= 3 and segs[:2] == ["v1", "boards"]:
            return pick("greenhouse", segs[2])
        if host.split(".")[0] in ("boards", "job-boards") and segs:
            return pick("greenhouse", segs[0])
        return None
    if host == "jobs.ashbyhq.com" and segs:
        return pick("ashby", segs[0])
    if host == "api.ashbyhq.com" and len(segs) >= 3 and segs[:2] == ["posting-api", "job-board"]:
        return pick("ashby", segs[2])
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and segs:
        return pick("lever", segs[0])
    if host.startswith("api.") and host.endswith("lever.co") and len(segs) >= 3 and segs[:2] == ["v0", "postings"]:
        return pick("lever", segs[2])
    if host == "apply.workable.com" and segs:
        if segs[0] == "api":
            if "accounts" in segs and segs.index("accounts") + 1 < len(segs):
                return pick("workable", segs[segs.index("accounts") + 1])
            return None
        return pick("workable", segs[0])
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and segs:
        return pick("smartrecruiters", segs[0])
    if host == "api.smartrecruiters.com" and len(segs) >= 3 and segs[:2] == ["v1", "companies"]:
        return pick("smartrecruiters", segs[2])
    if host.endswith(".myworkdayjobs.com"):
        parts = host.split(".")
        if len(parts) < 4 or not re.fullmatch(r"wd\d+", parts[1]):
            return None
        if segs[:2] == ["wday", "cxs"]:
            site = segs[3] if len(segs) >= 4 else None
        else:
            rest = segs[1:] if segs and re.fullmatch(r"[a-z]{2}-[A-Za-z]{2}", segs[0]) else segs
            site = rest[0] if rest else None
        if not site or site.lower() == "wday" or not re.fullmatch(r"[\w.-]{1,80}", site):
            return None  # site names like "Careers" or "jobs" are normal on Workday
        return "workday", f"https://{parts[0]}.{parts[1]}.myworkdayjobs.com/{site}"
    if host == "jobs.gem.com" and segs:
        return pick("gem", segs[0])
    if host == "api.gem.com" and len(segs) >= 3 and segs[:2] == ["job_board", "v0"]:
        return pick("gem", segs[2])
    sub_host = host.split(".")[0]
    if host.endswith(".bamboohr.com") and host.count(".") == 2 and sub_host not in ("www", "api", "help"):
        return pick("bamboohr", sub_host)
    if host.endswith(".breezy.hr") and host.count(".") == 2 and sub_host not in ("www", "app", "api", "help"):
        return pick("breezy", sub_host)
    if host == "ats.rippling.com" and segs:
        rest = segs[1:] if re.fullmatch(r"[a-z]{2}-[A-Za-z]{2}", segs[0]) else segs
        if rest and rest[0] == "embed" and len(rest) > 1:
            return pick("rippling", rest[1])
        return pick("rippling", rest[0]) if rest and rest[0] not in ("api", "embed") else None
    if host == "api.rippling.com" and "board" in segs and segs.index("board") + 1 < len(segs):
        return pick("rippling", segs[segs.index("board") + 1])
    return None


def board_key(provider, slug):
    """Comparable identity for a board, so 'Acme' and 'acme' count as the same one."""
    provider = (provider or "").lower()
    if provider == "workday":
        tenant, _, site = parse_workday(slug or "")
        return provider, (tenant or "").lower(), (site or "").lower()
    return provider, (slug or "").strip().lower()


def find_boards_in_html(text):
    """Job boards a careers page links to or embeds, most-mentioned first."""
    text = (text or "").replace("\\/", "/")
    votes, seen = Counter(), {}
    for m in BOARD_URL_RE.finditer(text):
        b = board_from_url(m.group(0))
        if b:
            votes[board_key(*b)] += 1
            seen.setdefault(board_key(*b), b)
    if "lever" in text.lower():
        for m in LEVER_EMBED_RE.finditer(text):
            b = ("lever", _slug_ok(m.group(1)))
            if b[1]:
                votes[board_key(*b)] += 1
                seen.setdefault(board_key(*b), b)
    if "rippling" in text.lower():
        for m in re.finditer(r"""data-job-board-id=["']([\w-]+)["']""", text, re.I):
            b = ("rippling", _slug_ok(m.group(1)))
            if b[1]:
                votes[board_key(*b)] += 1
                seen.setdefault(board_key(*b), b)
    return [seen[k] for k, _ in votes.most_common()]



FETCHERS = {"greenhouse": fetch_greenhouse, "ashby": fetch_ashby, "lever": fetch_lever,
            "smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable,
            "workday": fetch_workday, "gem": fetch_gem, "bamboohr": fetch_bamboohr,
            "breezy": fetch_breezy, "rippling": fetch_rippling}  # website.py adds "website"
AUTO_ORDER = ["greenhouse", "ashby", "lever", "smartrecruiters", "workable"]
# Guessed only for companies whose ats column names them; otherwise found from careers pages.
HINT_ONLY = ["gem", "bamboohr", "breezy", "rippling"]


def slug_variants(name):
    """The few spellings boards actually use: 'roserocket', 'rose-rocket', 'Rose Rocket'.
    'Jane (Jane App)' also tries 'janeapp'; 'Acme Inc.' also tries 'acme'."""
    base = re.sub(r"\s*\(.*?\)\s*", " ", name).strip() or name.strip()
    base = re.sub(r"[,.]?\s+(inc|ltd|llc|corp|corporation|limited)\.?$", "", base, flags=re.I).strip()
    paren = re.findall(r"\((.*?)\)", name)
    out = []
    pieces = [base] + ([x.strip() for x in base.split(" / ")] if " / " in base else [])
    for text in pieces + [p for p in paren if len(p) > 3 and p.lower() not in ("digital", "canada", "remote")]:
        low = text.lower()
        for v in (re.sub(r"[^a-z0-9]", "", low), re.sub(r"[^a-z0-9]+", "-", low).strip("-")):
            if v and v not in out:
                out.append(v)
    if name.strip() not in out and " " in name.strip() and "(" not in name:
        out.append(name.strip())  # Ashby keeps spaces: 'Rose Rocket'
    return out[:6]


ATS_HINTS = {"greenhouse": ["greenhouse"], "ashby": ["ashby"], "lever": ["lever"], "workable": ["workable"],
             "smartrecruiters": ["smartrecruiters"], "gem": ["gem"], "bamboohr": ["bamboohr"],
             "breezy": ["breezy"], "rippling": ["rippling"], "internal": [], "own": [], "workday": [], "icims": [],
             "taleo": [], "successfactors": [], "other": []}


def load_company(entry, state, only=None):
    """Return (provider, result) or None. Auto-detects the board for entries without a prefix.
    only: the job boards worth guessing for this company (from the ats column); None = all."""
    cache = state.setdefault("resolved", {})
    if entry in cache:
        c = cache[entry]
        r = FETCHERS[c["provider"]](c["slug"], c.get("host"))
        if r is not None:
            return c["provider"], r
        cache.pop(entry, None)  # board moved or closed; re-detect below

    if ":" in entry and entry.split(":", 1)[0] in FETCHERS:
        provider, slug = entry.split(":", 1)
        candidates = [(provider, slug, False)]
    else:
        variants = slug_variants(entry)
        # Workable and SmartRecruiters allow the fewest requests, so only the likeliest spelling
        # is tried there unless the company is known to use them.
        order = AUTO_ORDER if only is None else [p for p in AUTO_ORDER + HINT_ONLY if p in only]
        candidates = [(p, v, True) for p in order
                      for v in (variants if only or p not in ("workable", "smartrecruiters") else variants[:1])]

    for provider, slug, auto in candidates:
        if auto and guessing_paused(provider):
            continue
        try:
            r = FETCHERS[provider](slug, None, auto)
        except RateLimited:
            if not auto:
                raise  # a known board: pause the company and read it next run
            continue  # a guess isn't worth waiting for; companies known to use this site keep its allowance
        if r is not None:
            if r.get("switch_to"):  # a careers website that is really a job board
                provider = r["switch_to"][0]
            cache[entry] = {"provider": provider, "slug": r["slug"], "host": r.get("host")}
            return provider, r
    return None


GUESS_SITES = {"greenhouse": "greenhouse.io", "lever": "lever.co", "ashby": "ashbyhq.com",
               "workday": "myworkdayjobs.com", "smartrecruiters": "smartrecruiters.com", "workable": "workable.com",
               "gem": "gem.com", "bamboohr": "bamboohr.com", "breezy": "breezy.hr", "rippling": "rippling.com"}


def guessing_paused(provider):
    """Board-name guesses stop for a site the moment it asks to slow down, so its remaining
    allowance goes to companies known to use it. (Before this, guesses for unknown companies used
    up Workable's allowance and paused 205 companies in one run.)"""
    site = GUESS_SITES.get(provider)
    return bool(site) and (site in LIMITER.blocked or LIMITER.strikes[site] > 0)


def display_name(entry):
    name = entry.split(":", 1)[1] if ":" in entry else entry
    return name if any(c.isupper() for c in name) else name.replace("-", " ").title()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
