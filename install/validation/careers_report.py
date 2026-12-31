"""Read-only report on companies' own careers websites, for issues #44 and #120. Run it by hand on your own computer;
CI never runs it.

    python install/validation/careers_report.py                 # 30 careers sites, and every company marked not found
    python install/validation/careers_report.py --sample 298 --max-requests 4000     # all of them: this takes long

What it does
- Reads a sample of careers websites from the companies.csv in this repository twice: as Pathfinder reads them today, and,
  where that found no jobs, again with "Allow extra requests" on. The report has jobs, requests and seconds for both.
- Opens the careers page of each company marked not_found and says whether it answered, and where it ended up.

What it never does
- Reads your settings, my_companies.csv, postings.db, keys or any other personal file: it uses a throwaway folder.
- Saves anything Pathfinder would use later. It follows robots.txt, asks each site at most once every --interval seconds, and
  stops at --max-requests. Then, or when you press Ctrl+C, the report says what was and wasn't read, and the exit code is 3.
The report has company names, page addresses without anything after "?", counts and outcomes. No posting contents."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import logging
import os
import random
import re
import shutil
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=between(int, 1, 1000), default=30, help="careers websites to read (default 30)")
    parser.add_argument("--max-requests", type=between(int, 1, 10_000), default=600)
    parser.add_argument("--interval", type=between(float, 1.0, 60.0), default=1.5, help="seconds between requests to one site (1 or more)")
    parser.add_argument("--seed", type=int, default=20261230, help="which companies are sampled (repeatable)")
    parser.add_argument("--companies", type=Path, default=ROOT / "companies.csv", help="another list in the same format")
    parser.add_argument("--out", type=Path, default=Path.home() / "Downloads" /
                        f"PathFinder-Careers-Report-{dt.datetime.now():%Y%m%d-%H%M%S}.txt")
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out} exists already. Nothing is written over: choose another name.")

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
    SETTINGS.update(website_interval=args.interval, window_days=30.0, website_pages={}, site_pages_per_run=2, rules=None, countries=None)
    endpoints.COMPANIES_A_RUN = args.sample
    endpoints.new_run()

    def read(url, allow):
        before, began, error, out = budget.used, time.monotonic(), None, None
        with acquisition.scan_context({}, allow_public=allow) as scan:
            try:
                out = website.fetch_website(url)
            except Stopped:
                raise
            except Exception as exc:  # reported, never raised: one site's failure must not end the report
                error = type(exc).__name__
            packed = {"provider": "website", "res": out, "error": error}
            scan.attach(packed)
        jobs = len((out or {}).get("jobs") or [])
        # Zero jobs is not proof of a JavaScript page: the outcome says whether the site refused, failed or showed none.
        return {"jobs": jobs, "outcome": packed["metrics"]["outcome"], "error": error, "requests": budget.used - before,
                "seconds": round(time.monotonic() - began, 1), "read_as": ((out or {}).get("switch_to") or [""])[0]}

    with args.companies.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    websites = [r for r in rows if r["board"] == "website" and r["careers_url"].startswith("http") and r["enabled"] != "no"]
    picked = sample(websites, "website", args.sample, random.Random(args.seed))
    marked = [r for r in rows if r["status"] == "not_found"]
    unlinked = [r["company"] for r in marked if not r["careers_url"].startswith("http")]
    marked = [r for r in marked if r["careers_url"].startswith("http")]
    sites, links, stopped, began = [], [], "", time.monotonic()
    try:
        for r in picked:
            entry = {"company": r["company"], "finished": False}
            sites.append(entry)
            entry["today"] = read(r["careers_url"], False)
            if not entry["today"]["jobs"] and entry["today"]["outcome"] not in ("blocked", "rate_limited", "retryable"):
                entry["with_extra_requests"] = read(r["careers_url"], True)
            entry["finished"] = True
            print(f"  {len(sites)} of {len(picked)}  {r['company']}", flush=True)
        for r in marked:
            entry = {"company": r["company"], "link": plain(r["careers_url"]), "answered": False, "why": "interrupted"}
            links.append(entry)
            with acquisition.scan_context({}) as scan:
                try:
                    if website.robots_allow(r["careers_url"]):
                        got = website.get_page(r["careers_url"], retries=1)
                        if got:
                            title = re.search(r"<title[^>]*>(.*?)</title>", got[1], re.I | re.S)
                            entry.pop("why")
                            entry.update(answered=True, ended_at=plain(got[0]), title=" ".join((title.group(1) if title else "").split())[:120])
                        else:
                            entry["why"] = scan.failure
                    else:
                        entry["why"] = "robots.txt asks not to be read"
                except Stopped:
                    raise
                except Exception as exc:
                    entry["why"] = type(exc).__name__
    except Stopped:
        stopped = "the request limit"
    except KeyboardInterrupt:
        stopped = "you"

    started, sites = sites, [s for s in sites if "today" in s]
    shared = Counter(plain(r["careers_url"]).rstrip("/").lower() for r in websites)
    second = [s for s in sites if "with_extra_requests" in s]
    gained = [s for s in second if s["with_extra_requests"]["jobs"]]
    totals = {
        "careers_websites_in_the_list": len(websites), "chosen": len(picked), "read": len(sites), "stopped_by": stopped or "nothing: it finished",
        "not_reached": [r["company"] for r in picked[len(started):]], "interrupted": [s["company"] for s in started if not s["finished"]],
        "requests_allowed": args.max_requests, "requests_used": budget.used, "minutes": round((time.monotonic() - began) / 60, 1),
        "seconds_between_requests_to_one_site": args.interval,
        "outcomes_today": dict(Counter(s["today"]["outcome"] for s in sites)),
        "companies_with_jobs_today": sum(bool(s["today"]["jobs"]) for s in sites),
        "tried_with_extra_requests": len(second), "companies_recovered": len(gained),
        "jobs_recovered": sum(s["with_extra_requests"]["jobs"] for s in gained),
        "recovered_through": dict(Counter(s["with_extra_requests"]["read_as"] or "own list" for s in gained)),
        "still_nothing": len(second) - len(gained),
        # Told apart, so that a site that said no is not counted as one that needs a browser
        "still_nothing_by_outcome": dict(Counter(s["with_extra_requests"]["outcome"] for s in second if not s["with_extra_requests"]["jobs"])),
        "failed_with": dict(Counter(s["today"]["error"] for s in sites if s["today"]["error"])),
        "websites_with_the_same_address_as_another": sum(n - 1 for n in shared.values()),
        "requests_today": sum(s["today"]["requests"] for s in sites),
        "extra_requests": sum(s["with_extra_requests"]["requests"] for s in second),
        "seconds_today": round(sum(s["today"]["seconds"] for s in sites)),
        "extra_seconds": round(sum(s["with_extra_requests"]["seconds"] for s in second)),
        "marked_not_found_without_any_link": len(unlinked), "not_found_links_checked": len(links), "not_found_links_not_reached": len(marked) - len(links), "not_found_links_that_answered": sum(e["answered"] for e in links),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as file:
        file.write("PathFinder careers website report (read-only)\n"
                        "Zero jobs does not prove a JavaScript page. An answer does not prove a working careers page: read its title.\n"
                   "Each site with no jobs is read a second time some seconds later, so a small part of the difference can be the site changing.\n\n"
                   + json.dumps({"totals": totals, "careers_websites": started, "marked_not_found": links, "marked_not_found_without_any_link": unlinked},
                                indent=2) + "\n")
    print(f"{budget.used} requests used. Report: {args.out}")
    return 3 if stopped else 0  # 3: the report is there, but it covers only part


if __name__ == "__main__":
    raise SystemExit(main())
