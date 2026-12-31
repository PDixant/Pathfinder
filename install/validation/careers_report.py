"""Read-only report on companies' own careers websites, for issues #44 and #120. Run it by hand on your own computer;
CI never runs it.

    python install/validation/careers_report.py                                       # 30 careers sites
    python install/validation/careers_report.py --sample 1000 --max-requests 4000     # all of them: about an hour
    python install/validation/careers_report.py ... --continue-from EARLIER.txt       # only what that run didn't finish

What it does
- Reads each careers website in the list once, with "Allow extra requests" on, and notes which part of Pathfinder found the jobs.
  That option only matters after everything else found nothing (website.fetch_website), so one read says both what Pathfinder
  finds without it and what each of its two parts adds: the public feed reader, which is older, and the job list search (#120).
  Whatever either part finds is checked with a second read that has the option off.
- Where no jobs were found, says why, from the pages that were read anyway, and what would help. "seen" is a fact, "likely" a guess.
- Opens the careers page of each company marked not_found and says whether it answered, and where it ended up.

What it never does
- Reads your settings, my_companies.csv, postings.db, keys or any other personal file: it uses a throwaway folder.
- Saves anything Pathfinder would use later. It follows robots.txt, asks each site at most once every --interval seconds, doesn't
  try again where a site refused, and stops at --max-requests. The report is saved after every company, so it also survives a
  closed window. If it covers only part, the exit code is 3.
The report has company names, host names, page addresses without anything after "?", counts and reasons. No posting contents, no
page text and no script text."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import logging
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_validation import ROOT, Budget, install_budget, sample  # noqa: E402


# What a program needs to start and to reach the network, and nothing else. A proxy is kept so that it is respected: Pathfinder
# doesn't read job sites through one, and then the report says so.
KEEP_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL", "PYTHONUTF8", "PYTHONIOENCODING",
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "PATHFINDER_ALLOW_PRIVATE_SITES"}
KEYLIKE = re.compile(r"eyJ|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z|(?=(?:[^0-9]*[0-9]){4})(?=[^A-Za-z]*[A-Za-z])[A-Za-z0-9_=]{20,}\Z", re.I)


def plain(url):
    """An address without a login, query or fragment, and without any part of the path that looks like a key."""
    p = urlsplit(url or "")
    return f"{p.scheme}://{p.hostname or ''}" + "/".join("(left out)" if KEYLIKE.match(x) else x for x in p.path.split("/")) if p.scheme else ""


def between(kind, low, high):
    def read(text):
        value = kind(text)
        if not low <= value <= high:
            raise argparse.ArgumentTypeError(f"use a number from {low} to {high}")
        return value
    return read


# Why a careers website gave no jobs: what it means, and what would help.
REASONS = {
    "no_openings_confirmed": ("Its job system answered and has no jobs", "nothing: it works"),
    "page_says_no_openings": ("The page says there are no openings. A page can also say that before its list has loaded", "nothing, or a look by hand"),
    "page_missing": ("The careers link doesn't exist any more (404 or 410)", "a corrected link"),
    "name_not_found": ("The website's name doesn't exist", "a corrected link"),
    "sent_to_home_page": ("The careers link leads to a home page", "a corrected link"),
    "moved_to_another_site": ("The careers link leads to another website", "a corrected link"),
    "board_not_read": ("A job board that Pathfinder reads is named there, but it gave nothing", "an existing reader"),
    "system_not_read": ("It uses a job system that Pathfinder reads, but that gave nothing here", "an existing reader"),
    "jobs_on_another_site": ("The page links to jobs on another website", "a corrected link or an existing reader"),
    "system_without_reader": ("It uses a job system that Pathfinder has no reader for", "a reader for that system"),
    "in_page_not_understood": ("Job data is in the page itself, but wasn't understood", "a small fix to the page reader"),
    "reader_failed": ("Pathfinder's own reader ended with an error", "a small fix to the page reader"),
    "list_not_understood": ("The site's own job list answered, but isn't a list this understands", "a change to the job list search"),
    "list_refused": ("The site's own job list didn't give an answer that can be used", "unknown"),
    "list_against_the_rules": ("A job list address was found, but the safety rules don't allow asking for it", "nothing: left alone"),
    "list_on_another_site": ("The scripts name a job list on another website", "a corrected link or an existing reader"),
    "scripts_on_another_site": ("The page's scripts are on another website, so they weren't searched", "a browser, maybe"),
    "scripts_not_read": ("The page's scripts didn't answer or were too large", "unknown"),
    "no_list_address": ("The page is built by scripts, and no job list address was found in them", "a browser, maybe"),
    "search_not_run": ("The job list search didn't get to this one", "a second run"),
    "robots_says_no": ("robots.txt asks programs not to read it", "nothing: left alone"),
    "refused": ("The site refused (401 or 403)", "nothing: left alone"),
    "asked_to_slow_down": ("The site asked to slow down (429)", "nothing: left alone"),
    "server_error": ("The site answered with an error (5xx)", "a second run"),
    "no_answer": ("The site didn't answer in time, or the connection failed", "a second run"),
    "stopped_here": ("Pathfinder's own address check stopped it: a private address, or a proxy on this computer", "a look by hand"),
    "unknown": ("Nothing seen explains it", "unknown"),
}
SOCIAL = ("linkedin.", "facebook.", "twitter.", "x.com", "instagram.", "youtube.", "glassdoor.", "tiktok.", "google.", "apple.com")
NONE_OPEN = re.compile(r"\b(?:no|not have any|n[o']t any|any)\s+(?:(?:current(?:ly)?|open|available|active|new|job|vacant)\s+){0,3}"
                       r"(?:positions?|openings?|vacanc(?:y|ies)|roles?|jobs?|opportunities)\b[^.<]{0,40}\b(?:at this time|at the moment|right now|currently|available|open)\b|"
                       r"\bnot (?:currently |actively )?hiring\b|\bno (?:current |open )(?:positions|openings|vacancies|roles)\b", re.I)


def explain(s):
    """(reason, "seen" or "likely") for a careers website that gave no jobs, from what was noted about it."""
    if s.get("robots"):
        return "robots_says_no", "seen"
    first, status = s.get("page_error"), s.get("page_status")
    if s["outcome"] == "rate_limited" or status == 429:
        return "asked_to_slow_down", "seen"
    if s.get("error") == "BlockedAddress":
        return "stopped_here", "seen"
    if first:
        return ("name_not_found" if first == "dns" else "no_answer"), "seen"
    for codes, reason in (((401, 403), "refused"), ((404, 410), "page_missing")):
        if status in codes:
            return reason, "seen"
    if status and status >= 500:
        return "server_error", "seen"
    if s.get("error"):
        return "reader_failed", "seen"
    if s["outcome"] == "empty_verified":
        return "no_openings_confirmed", "seen"
    if s.get("boards"):
        return "board_not_read", "seen"
    if s.get("system"):
        return ("system_not_read" if s.get("system_has_reader") else "system_without_reader"), "seen" if s.get("system_in") == "page" else "likely"
    if s.get("sent_to") == "home":
        return "sent_to_home_page", "seen"
    if s.get("sent_to") == "elsewhere":
        return "moved_to_another_site", "seen"
    if s.get("job_data_in_page"):
        return "in_page_not_understood", "seen"
    if s.get("jobs_elsewhere"):
        return "jobs_on_another_site", "likely"
    if s.get("says_none"):
        return "page_says_no_openings", "likely"
    if s.get("links_not_taken", 0) >= 3:
        return "in_page_not_understood", "likely"
    if s.get("search") in ("waiting", "run_full"):
        return "search_not_run", "seen"
    if s.get("lists_not_understood"):
        return "list_not_understood", "likely"
    if s.get("list_refusals"):
        return "list_refused", "seen"
    if s.get("list_hosts"):
        return "list_on_another_site", "likely"
    if s.get("addresses_left_alone"):
        return "list_against_the_rules", "likely"
    if s.get("script_refusals") and not s.get("scripts_read"):
        return "scripts_not_read", "seen"
    if s.get("scripts_elsewhere") and not s.get("scripts_read"):
        return "scripts_on_another_site", "likely"
    if s.get("scripts_read"):
        return "no_list_address", "likely"
    return "unknown", "seen"


class Watch:
    """Notes what Pathfinder's own reader does while it reads one website. It changes nothing about the reading."""

    def __init__(self, budget):
        import requests
        from jobwatcher import boards, endpoints, systems, website
        self.budget, self.website, self.endpoints, self.systems, self.boards = budget, website, endpoints, systems, boards
        self.robots_read = set()  # websites whose robots.txt answered
        self.start("")
        ask, page, feed, find = requests.Session.request, website.get_page, website._public_feed, endpoints.discover
        script, listed, jobs_in = endpoints._Reader.script, endpoints._Reader.list, endpoints.jobs_in

        def asked(session, method, url, *a, **k):
            try:
                r = ask(session, method, url, *a, **k)
            except requests.RequestException as exc:
                said = str(exc)
                self.answers[url] = (None, "dns" if "NameResolution" in said or "getaddrinfo" in said else type(exc).__name__)
                raise
            self.answers[url] = (r.status_code, None)
            if url.endswith("/robots.txt"):
                self.robots_read.add(urlsplit(url).netloc)
            return r

        def got_page(url, *a, **k):
            got = page(url, *a, **k)
            if not url.endswith("/robots.txt") and "xml" not in str(k.get("accept", ""))[:16]:
                self.first = self.first or url
                if got:
                    self.pages.append((url, *got))
            return got

        def timed(name, work):
            def run(*a, **k):
                used, began, self.inside = budget.used, time.monotonic(), name
                try:
                    out = work(*a, **k)
                finally:
                    self.inside = None
                    self.extra_requests += budget.used - used
                    self.extra_seconds += time.monotonic() - began
                if name == "search":
                    if out.outcome != "waiting" or not self.search:  # a second page of the same site waits for the first one's answer
                        self.search = out.outcome
                    if out.jobs or out.board:
                        self.path = "job list search: a job board named in the scripts" if out.board else "job list search: the site's own list"
                elif out:
                    self.path = "public feed (already in Pathfinder)"
                return out
            return run

        def noted(work, refused, then):
            def run(reader, link):
                try:
                    out = work(reader, link)
                except endpoints._Refused as why:
                    refused[str(why)] += 1  # one of a few fixed sentences, never an address
                    raise
                then(out, reader.page)
                return out
            return run

        def rows_in(*a, **k):
            out = jobs_in(*a, **k)
            self.lists_read += 1
            self.lists_not_understood += not out[0]
            return out
        requests.Session.request = asked
        website.get_page, website._public_feed, endpoints.discover = got_page, timed("feed", feed), timed("search", find)
        endpoints._Reader.script = lambda reader, link: noted(script, self.script_refusals, self.look_in)(reader, link)
        endpoints._Reader.list = lambda reader, link: noted(listed, self.list_refusals, lambda *_: None)(reader, link)
        endpoints.jobs_in = rows_in

    def start(self, careers):
        self.careers, self.first, self.inside, self.path, self.search = careers, None, None, "", None
        self.answers, self.pages = {}, []
        self.extra_requests = self.extra_seconds = self.lists_read = self.lists_not_understood = self.scripts_read = self.left_alone = 0
        self.script_refusals, self.list_refusals, self.list_hosts, self.script_boards, self.script_systems = Counter(), Counter(), Counter(), set(), Counter()
        self.graphql = False

    def look_in(self, code, page):
        """What one of the page's script files names. The text itself is not kept."""
        self.scripts_read += 1
        self.graphql = self.graphql or "/graphql" in code
        self.script_boards.update(p for p, _ in self.boards.find_boards_in_html(code))
        low = code.lower()
        self.script_systems.update({name for name, mark in self.systems.SYSTEM_MARKS if re.search(rf"[/.\"'`]{re.escape(mark)}", low)})
        for raw in set(self.endpoints.QUOTED.findall(code.replace("\\/", "/"))):
            link = self.website.urljoin(page, raw)
            p = urlsplit(link)
            if not self.endpoints.LISTS.search(p.path) or re.search(r"\.(?:js|css|png|jpe?g|svg|webp|html?)$", p.path, re.I):
                continue
            if not self.endpoints._same_origin(link, page):
                if re.search(r"/api/|api\.|\.json|/v\d+/", link, re.I) and "." in (p.hostname or ""):
                    self.list_hosts[p.hostname] += 1
            elif re.search(r"/api/|\.json", p.path, re.I) and not self.endpoints.usable(link, page):
                self.left_alone += 1

    def notes(self, out, outcome, error):
        """What was seen of a website that gave no jobs: counts, host names and names of job systems."""
        web, parsed = self.website, [(asked, final, text, self.website.parse_page(text)) for asked, final, text in self.pages]
        status, failure = self.answers.get(self.first or self.careers, (None, None))
        robots = "robots.txt asks" in ((out or {}).get("note") or "")
        if robots and urlsplit(self.careers).netloc not in self.robots_read:
            robots, error = False, "BlockedAddress"  # Pathfinder also says that when it wasn't allowed to ask for robots.txt itself
        s = {"outcome": outcome, "error": error, "page_status": status, "page_error": None if self.pages else failure,
             "robots": robots, "search": self.search, "graphql": self.graphql,
             "scripts_read": self.scripts_read, "script_refusals": dict(self.script_refusals), "list_refusals": dict(self.list_refusals),
             "lists_read": self.lists_read, "lists_not_understood": self.lists_not_understood, "addresses_left_alone": self.left_alone,
             "list_hosts": [h for h, _ in self.list_hosts.most_common(4)]}
        boards, elsewhere, home = set(self.script_boards), Counter(), web._site_of(urlsplit(self.careers).hostname)
        s["links_not_taken"] = s["scripts_here"] = s["scripts_elsewhere"] = 0
        for n, (asked, final, text, page) in enumerate(parsed):
            boards.update(p for p, _ in self.boards.find_boards_in_html(text))
            if n == 0:
                here, was, now = web._site_of(urlsplit(final).hostname), urlsplit(asked).path.strip("/"), urlsplit(final).path.strip("/")
                s["sent_to"] = "elsewhere" if here != home else "home" if was and now in ("", "en", "home", "index.html") else None
                s["ended_at"] = plain(final)
            system = self.systems.system_name(final, text)
            if system and not s.get("system"):
                s.update(system=system, system_in="page")
            own = {src for src in page.scripts}
            here = sum(self.endpoints._same_origin(web.urljoin(final, src), final) for src in own)
            s["scripts_here"] += here
            s["scripts_elsewhere"] += len(own) - here
            words = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>|<[^>]+>", " ", text)
            s["says_none"] = s.get("says_none", False) or bool(NONE_OPEN.search(" ".join(words.split())))
            s["words_on_page"] = max(s.get("words_on_page", 0), len(words.split()))
            s["job_data_in_page"] = s.get("job_data_in_page", False) or '"JobPosting"' in text or self.jobs_in_data(page) >= 3
            under, taken = urlsplit(final).path.rstrip("/") + "/", set()
            frames = re.findall(r"""<iframe[^>]+src=["']([^"']+)""", text, re.I)
            for href, label in page.links + [(f, "jobs") for f in frames]:
                link = web.clean_url(web.urljoin(page.base or final, href))
                p = urlsplit(link)
                host = p.hostname or ""
                if p.scheme not in ("http", "https") or any(x in host for x in SOCIAL):
                    continue
                if web._site_of(host) != web._site_of(urlsplit(final).hostname):
                    if web.JOB_SEARCH_TEXT.search(label or "") or re.search(r"\b(?:jobs?|careers?|recruit\w*|hr|ats|talent|apply)\b", host + p.path, re.I):
                        elsewhere[host] += 1
                elif under != "/" and p.path.startswith(under) and web.JOB_PATH_RE.search(p.path) and not web.looks_like_job_link(link, final):
                    taken.add(link)
            s["links_not_taken"] = max(s["links_not_taken"], len(taken))
        if not s.get("system") and self.script_systems:
            s.update(system=self.script_systems.most_common(1)[0][0], system_in="scripts")
        s["system_has_reader"] = s.get("system") in READERS
        s["boards"], s["jobs_elsewhere"] = sorted(boards), [h for h, _ in elsewhere.most_common(4)]
        return {k: v for k, v in s.items() if v or k == "outcome"}

    @staticmethod
    def jobs_in_data(page):
        """How many entries of the page's own data look like jobs: a title and a place, department or date."""
        found, stack = 0, []
        for block in page.data[:20]:
            try:
                stack.append(json.loads(block))
            except (ValueError, RecursionError):
                continue
        for _ in range(50_000):
            if not stack:
                break
            node = stack.pop()
            if isinstance(node, dict):
                keys = {str(k).lower() for k in node}
                found += bool(keys & {"title", "jobtitle", "job_title", "positiontitle"} and keys & {"department", "employmenttype", "employment_type", "jobid", "job_id", "requisitionid", "dateposted"})
                stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
            elif isinstance(node, list):
                stack.extend(v for v in node if isinstance(v, (dict, list)))
        return found


# Job systems of systems.SYSTEM_MARKS that systems.read or a board reader can read.
READERS = {"Workday", "Phenom", "SAP SuccessFactors", "ADP", "iCIMS", "Jobvite", "Oracle", "Eightfold", "Paylocity", "UKG", "Dayforce", "JazzHR",
           "Teamtailor", "Recruitee", "Pinpoint", "Comeet"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=between(int, 1, 1000), default=30, help="careers websites to read (default 30)")
    parser.add_argument("--max-requests", type=between(int, 1, 10_000), default=600)
    parser.add_argument("--interval", type=between(float, 1.0, 60.0), default=1.5, help="seconds between requests to one site (1 or more)")
    parser.add_argument("--seed", type=int, default=20261230, help="which companies are sampled (repeatable)")
    parser.add_argument("--companies", type=Path, default=ROOT / "companies.csv", help="another list in the same format")
    parser.add_argument("--companies-commit", metavar="SHA", help="read companies.csv as it is in this commit of this repository")
    parser.add_argument("--continue-from", type=Path, metavar="REPORT", help="an earlier report: read only what it didn't finish, and keep the rest of it")
    parser.add_argument("--out", type=Path, default=Path.home() / "Downloads" /
                        f"PathFinder-Careers-Report-{dt.datetime.now():%Y%m%d-%H%M%S}.txt")
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} exists already. Nothing is written over: choose another name.")

    def git(*command):
        return subprocess.run(["git", "-C", str(ROOT), *command], capture_output=True)
    if args.companies_commit:
        got = git("show", f"{args.companies_commit}:companies.csv")
        if got.returncode:
            parser.error(f"companies.csv of commit {args.companies_commit} can't be read here")
        data = got.stdout
    else:
        data = args.companies.read_bytes()
    code = git("rev-parse", "HEAD").stdout.decode().strip()
    changed = git("status", "--porcelain", "--untracked-files=no").stdout.strip()
    args.made_from = {"code_commit": (code or "unknown") + (" with changes" if changed else ""), "companies_commit": args.companies_commit or "",
                      "companies_sha256": hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()}
    args.rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline="")))
    args.earlier = None
    if args.continue_from:
        try:
            text = args.continue_from.read_text(encoding="utf-8")
            args.earlier = json.loads(text[text.index("\n{"):])
            same = args.earlier["made_from"] == args.made_from
        except (OSError, ValueError, KeyError, TypeError):
            parser.error(f"{args.continue_from} is not a report of this version")
        if not same:
            parser.error("That report was made with another list or another version of the code. Their numbers can't be mixed")

    home = tempfile.mkdtemp(prefix="pathfinder-careers-report-")  # never your Pathfinder folder
    keep = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    os.environ.clear()  # no keys, no logins, and no path to your own files, for anything this script loads
    os.environ.update(keep, JOBWATCHER_HOME=home, **{k: home for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME")})
    try:
        return report(args)
    finally:
        logging.shutdown()
        shutil.rmtree(home, ignore_errors=True)


def report(args):
    sys.path.insert(0, str(ROOT))
    from jobwatcher import acquisition, endpoints, website
    from jobwatcher.base import SETTINGS, Stopped

    budget = Budget(args.max_requests)
    install_budget(budget, Stopped)
    watch = Watch(budget)
    SETTINGS.update(website_interval=args.interval, window_days=30.0, site_pages_per_run=2, rules=None, countries=None)
    endpoints.COMPANIES_A_RUN = 10_000  # each company here is looked at once
    endpoints.new_run()
    others = Counter()  # job links of every company, to say when a gain isn't new

    def read(url, allow):
        SETTINGS["website_pages"] = {}  # nothing remembered from another read
        error, out = None, None
        watch.start(url)
        with acquisition.scan_context({}, allow_public=allow) as scan:
            try:
                out = website.fetch_website(url)
            except Stopped:
                raise
            except Exception as exc:  # reported, never raised: one site's failure must not end the report
                error = type(exc).__name__
            packed = {"provider": "website", "res": out, "error": error}
            scan.attach(packed)
        return out, packed["metrics"]["outcome"], error

    def look(row, entry):
        url, before, began = row["careers_url"], budget.used, time.monotonic()
        out, outcome, error = read(url, True)
        jobs, path = (out or {}).get("jobs") or [], watch.path
        links = {plain(j.get("url")) + "?" + urlsplit(j.get("url") or "").query for j in jobs}
        entry.update(outcome=outcome, requests=budget.used - before - watch.extra_requests, seconds=round(time.monotonic() - began - watch.extra_seconds, 1))
        if watch.search or watch.extra_requests:
            entry.update(job_list_search=watch.search or "not reached", extra_requests=watch.extra_requests, extra_seconds=round(watch.extra_seconds, 1))
        if not jobs:
            seen = watch.notes(out, outcome, error)
            why, sure = explain(seen)
            entry.update(jobs=0, why=why, how_sure=sure, seen=seen)
            return
        opened = sum(bool(j.get("text")) for j in jobs)
        through = ((out or {}).get("switch_to") or [""])[0] or ("job system" if ((out or {}).get("note") or "").startswith("Read through") else "")
        entry["read_as"] = through or "links and job pages"
        entry["job_pages_opened"] = opened
        if path:  # found only with the option on: read again with it off, which has to find nothing
            entry.update(jobs=0, gained=len(jobs), gained_by=path, already_listed_by_another_company=sum(others[x] > 0 for x in links),
                         look_at=[plain(j.get("url")) for j in jobs[:3]])
            both, used, began = entry["requests"] + watch.extra_requests, budget.used, time.monotonic()
            took = entry["seconds"] + entry["extra_seconds"]
            out, outcome, error = read(url, False)
            entry["without_the_option"] = {"jobs": len((out or {}).get("jobs") or []), "outcome": outcome}
            entry.update(requests=budget.used - used, seconds=round(time.monotonic() - began, 1))
            entry.update(extra_requests=max(0, both - entry["requests"]), extra_seconds=round(max(0, took - entry["seconds"]), 1))
        else:
            entry["jobs"] = len(jobs)
            # A link or two that nobody opened is no proof that the job list was read.
            entry["found"] = "job list" if through or opened or len(jobs) > 3 else "only a few links, not confirmed"
        others.update(links)

    rows = args.rows
    websites = [r for r in rows if r["board"] == "website" and r["careers_url"].startswith("http") and r["enabled"] != "no"]
    picked = sample(websites, "website", args.sample, random.Random(args.seed))
    chosen = {(r["company"], r["careers_url"]) for r in picked}
    marked = [r for r in rows if r["status"] == "not_found" and (r["company"], r["careers_url"]) not in chosen]
    unlinked = [r["company"] for r in marked if not r["careers_url"].startswith("http")]
    marked = [r for r in marked if r["careers_url"].startswith("http")]
    sites = [dict(e, from_earlier_run=True) for e in (args.earlier or {}).get("careers_websites", []) if e["finished"]]
    links = [dict(e, from_earlier_run=True) for e in (args.earlier or {}).get("marked_not_found", []) if e["why"] != "interrupted"]
    done, linked = {e["company"] for e in sites}, {e["company"] for e in links}
    began = time.monotonic()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.open("x", encoding="utf-8").close()

    def save(stopped):
        finished = [e for e in sites if e["finished"]]
        nothing = [e for e in finished if not e["jobs"] and not e.get("gained")]
        gained = [e for e in finished if e.get("gained")]
        searched = [e for e in finished if "job_list_search" in e]
        read_names = {e["company"] for e in sites}
        why = Counter(e["why"] for e in nothing)
        away = sum(why[k] for k in ("robots_says_no", "refused", "asked_to_slow_down", "server_error", "no_answer", "name_not_found", "page_missing", "stopped_here"))
        totals = {
            "stopped_by": stopped or "nothing: it finished", "eligible_careers_websites": len(websites), "chosen": len(picked), "finished": len(finished),
            "not_reached": [r["company"] for r in picked if r["company"] not in read_names], "interrupted": [e["company"] for e in sites if not e["finished"]],
            "requests_allowed": args.max_requests, "requests_this_time": budget.used, "minutes_this_time": round((time.monotonic() - began) / 60, 1),
            "seconds_between_requests_to_one_site": args.interval,
            "without_the_option": {
                "companies_with_jobs": sum(bool(e["jobs"]) for e in finished),
                "of_those_only_a_few_unconfirmed_links": sum(e.get("found", "").startswith("only") for e in finished),
                "requests": sum(e["requests"] for e in finished), "seconds": round(sum(e["seconds"] for e in finished))},
            "with_the_option": {
                "companies_it_was_tried_for": len(searched), "companies_gained": len(gained), "jobs_gained": sum(e["gained"] for e in gained),
                "gained_by": dict(Counter(e["gained_by"] for e in gained)),
                "gains_that_the_plain_read_found_too": sum(bool(e["without_the_option"]["jobs"]) for e in gained),
                "gained_jobs_already_listed_by_another_company": sum(e["already_listed_by_another_company"] for e in gained),
                "extra_requests": sum(e["extra_requests"] for e in searched), "extra_seconds": round(sum(e["extra_seconds"] for e in searched))},
            "no_jobs": {"companies": len(nothing), "could_not_be_read": away, "confirmed_no_openings": why["no_openings_confirmed"],
                        "unresolved": len(nothing) - away - why["no_openings_confirmed"],
                        "why": {k: {"companies": n, "seen": sum(e["how_sure"] == "seen" for e in nothing if e["why"] == k), "meaning": REASONS[k][0], "would_help": REASONS[k][1]}
                                for k, n in why.most_common()},
                        "would_help": dict(Counter(REASONS[e["why"]][1] for e in nothing).most_common())},
            "marked_not_found": {"checked": len(links), "answered": sum(e["answered"] for e in links), "not_reached": len(marked) - len(links), "without_any_link": unlinked},
        }
        text = ("PathFinder careers website report, version 2 (read-only)\n"
                "An answer does not prove a working careers page: read its title. \"likely\" is a guess from what was seen, not a fact.\n\n"
                + json.dumps({"made_from": args.made_from, "totals": totals, "careers_websites": sites, "marked_not_found": links}, indent=1) + "\n")
        part = args.out.with_name(args.out.name + ".part")
        part.write_text(text, encoding="utf-8")
        for wait in (0, 0.2, 1):  # Windows: something may be looking at the file for a moment
            time.sleep(wait)
            try:
                os.replace(part, args.out)
                break
            except PermissionError:
                continue

    stopped = ""
    try:
        for r in picked:
            if r["company"] in done:
                continue
            entry = {"company": r["company"], "link": plain(r["careers_url"]), "finished": False}
            sites.append(entry)
            look(r, entry)
            entry["finished"] = True
            save("still running, or the window was closed")
            said = f"{entry['jobs']} jobs" if entry["jobs"] else f"{entry['gained']} jobs, only with the option" if entry.get("gained") else entry["why"].replace("_", " ")
            print(f"  {len(sites)} of {len(picked)}  {r['company']}: {said}", flush=True)
        for r in marked:
            if r["company"] in linked:
                continue
            entry = {"company": r["company"], "link": plain(r["careers_url"]), "answered": False, "why": "interrupted"}
            links.append(entry)
            watch.start(r["careers_url"])
            with acquisition.scan_context({}):
                try:
                    if website.robots_allow(r["careers_url"]):
                        got = website.get_page(r["careers_url"], retries=1)
                        if got:
                            title = re.search(r"<title[^>]*>(.*?)</title>", got[1], re.I | re.S)
                            entry.update(answered=True, why="", ended_at=plain(got[0]), title=" ".join((title.group(1) if title else "").split())[:120])
                        else:
                            entry["why"] = explain(watch.notes(None, "unresolved", None))[0]
                    else:
                        entry["why"] = "robots_says_no" if urlsplit(r["careers_url"]).netloc in watch.robots_read else "stopped_here"
                except Stopped:
                    raise
                except website.RateLimited:
                    entry["why"] = "asked_to_slow_down"
                except Exception as exc:
                    entry["why"] = type(exc).__name__
            print(f"  not-found link {len(links)} of {len(marked)}  {r['company']}: {'answered' if entry['answered'] else entry['why'].replace('_', ' ')}", flush=True)
            save("still running, or the window was closed")
    except Stopped:
        stopped = "the request limit"
    except KeyboardInterrupt:
        stopped = "you"
    links[:] = [e for e in links if e["why"] != "interrupted"]
    save(stopped)
    print(f"{budget.used} requests used. Report: {args.out}")
    return 3 if stopped else 0  # 3: the report is there, but it covers only part


if __name__ == "__main__":
    raise SystemExit(main())
