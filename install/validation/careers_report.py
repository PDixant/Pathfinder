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
  stops at --max-requests.
The report has company names, page addresses without anything after "?", counts and outcomes. No posting contents."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import random
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_validation import ROOT, Budget, install_budget, sample  # noqa: E402


def plain(url):
    p = urlsplit(url or "")
    return f"{p.scheme}://{p.hostname or ''}{p.path}" if p.scheme else ""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=int, default=30, help="careers websites to read (default 30)")
    parser.add_argument("--max-requests", type=int, default=600)
    parser.add_argument("--interval", type=float, default=1.5, help="seconds between requests to one site")
    parser.add_argument("--seed", type=int, default=20261230, help="which companies are sampled (repeatable)")
    parser.add_argument("--companies", type=Path, default=ROOT / "companies.csv", help="another list in the same format")
    parser.add_argument("--out", type=Path, default=Path.home() / "Downloads" /
                        f"PathFinder-Careers-Report-{dt.datetime.now():%Y%m%d-%H%M%S}.txt")
    args = parser.parse_args(argv)

    os.environ["JOBWATCHER_HOME"] = tempfile.mkdtemp(prefix="pathfinder-careers-report-")  # never your Pathfinder folder
    for key in [k for k in os.environ if k.endswith(("_API_KEY", "_TOKEN"))]:
        os.environ.pop(key)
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
    sites, links, stopped = [], [], False
    try:
        for r in sample(websites, "website", args.sample, random.Random(args.seed)):
            entry = {"company": r["company"], "today": read(r["careers_url"], False)}
            if not entry["today"]["jobs"] and entry["today"]["outcome"] not in ("blocked", "rate_limited", "retryable"):
                entry["with_extra_requests"] = read(r["careers_url"], True)
            sites.append(entry)
            print(f"  {len(sites)} of {min(args.sample, len(websites))}  {r['company']}", flush=True)
        for r in rows:
            if r["status"] != "not_found" or not r["careers_url"].startswith("http"):
                continue
            entry = {"company": r["company"], "link": plain(r["careers_url"]), "answered": False}
            with acquisition.scan_context({}) as scan:
                try:
                    if website.robots_allow(r["careers_url"]):
                        got = website.get_page(r["careers_url"], retries=1)
                        if got:
                            title = re.search(r"<title[^>]*>(.*?)</title>", got[1], re.I | re.S)
                            entry.update(answered=True, ended_at=plain(got[0]), title=" ".join((title.group(1) if title else "").split())[:120])
                        else:
                            entry["why"] = scan.failure
                    else:
                        entry["why"] = "robots.txt asks not to be read"
                except Stopped:
                    raise
                except Exception as exc:
                    entry["why"] = type(exc).__name__
            links.append(entry)
    except Stopped:
        stopped = True

    second = [s for s in sites if "with_extra_requests" in s]
    gained = [s for s in second if s["with_extra_requests"]["jobs"]]
    totals = {
        "careers_websites_in_the_list": len(websites), "read": len(sites), "stopped_at_the_request_limit": stopped,
        "outcomes_today": dict(Counter(s["today"]["outcome"] for s in sites)),
        "companies_with_jobs_today": sum(bool(s["today"]["jobs"]) for s in sites),
        "tried_with_extra_requests": len(second), "companies_recovered": len(gained),
        "jobs_recovered": sum(s["with_extra_requests"]["jobs"] for s in gained),
        "recovered_through": dict(Counter(s["with_extra_requests"]["read_as"] or "own list" for s in gained)),
        "still_nothing": len(second) - len(gained),
        "requests_today": sum(s["today"]["requests"] for s in sites),
        "extra_requests": sum(s["with_extra_requests"]["requests"] for s in second),
        "seconds_today": round(sum(s["today"]["seconds"] for s in sites)),
        "extra_seconds": round(sum(s["with_extra_requests"]["seconds"] for s in second)),
        "not_found_links_checked": len(links), "not_found_links_that_answered": sum(e["answered"] for e in links),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("PathFinder careers website report (read-only)\n"
                        "Zero jobs does not prove a JavaScript page. An answer does not prove a working careers page: read its title.\n\n"
                        + json.dumps({"totals": totals, "careers_websites": sites, "marked_not_found": links}, indent=2) + "\n", encoding="utf-8")
    print(f"{budget.used} requests used. Report: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
