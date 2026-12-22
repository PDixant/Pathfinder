"""Read-only live check of three audit items against a small sample of public careers sites. Run it by hand only;
CI never runs it.

    python install/validation/live_validation.py                    # 3 Workday, 3 boards, 3 careers sites from companies.csv
    python install/validation/live_validation.py --max-requests 40 --sample 2 --out PATH

What it checks
- I05: each sampled Workday site is read twice, narrowed to Canada and in full, using Pathfinder's own reader. It
  reports how many postings only the full read found and how many of those say Remote.
- I06/I07: each sampled board is read with Pathfinder's evidence recorder. It reports pages read, the total the
  provider reported, the unique records received, and whether Pathfinder called the read complete.
- S02: for each sampled careers website, up to 2 listed postings have their own page checked (expected: present),
  plus one address on the same site that cannot exist (expected: gone or unknown, never present).

What it never does
- Reads your settings, my_companies.csv, postings.db or any other personal file: it uses a throwaway Pathfinder
  folder and the companies.csv shipped in this repository.
- Writes to any database, saves anything Pathfinder would use later, or changes a careers site.
- Uses paid APIs or web search, or sends anything but GET requests to public job pages (plus the POSTs Workday's
  public job search requires).
- Goes past --max-requests requests in total (default 60), or faster than one request every --interval seconds
  per site (default 2.0). It stops at the budget and reports what it had.
The report has public company names, counts and outcomes only, never posting contents.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import random
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # install/validation/ -> the Pathfinder source folder


class Budget:
    def __init__(self, limit):
        self.limit, self.used, self.lock = limit, 0, threading.Lock()

    def take(self):
        with self.lock:
            if self.used >= self.limit:
                return False
            self.used += 1
            return True


def install_budget(budget, Stopped):
    """Every HTTP request Pathfinder makes goes through requests.Session.request: count it, and stop at the budget."""
    import requests
    original = requests.Session.request

    def counted(self, method, url, *args, **kwargs):
        if not budget.take():
            raise Stopped("request budget reached")
        return original(self, method, url, *args, **kwargs)
    requests.Session.request = counted


def sample(rows, board, count, rng):
    picked = [r for r in rows if (r.get("board") or "").lower() == board and (r.get("enabled") or "yes") != "no"
              and (r.get("slug") or r.get("careers_url"))]
    rng.shuffle(picked)
    return picked[:count]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sample", type=int, default=3, help="companies per kind (default 3)")
    parser.add_argument("--max-requests", type=int, default=60)
    parser.add_argument("--interval", type=float, default=2.0, help="seconds between requests to one site")
    parser.add_argument("--seed", type=int, default=20261221, help="which companies are sampled (repeatable)")
    parser.add_argument("--out", type=Path, default=Path.home() / "Downloads" /
                        f"PathFinder-Live-Validation-{dt.datetime.now():%Y%m%d-%H%M%S}.txt")
    args = parser.parse_args(argv)

    home = Path(tempfile.mkdtemp(prefix="pathfinder-live-check-"))
    os.environ["JOBWATCHER_HOME"] = str(home)  # never your Pathfinder folder
    for key in [k for k in os.environ if k.endswith(("_API_KEY", "_TOKEN"))]:
        os.environ.pop(key)
    sys.path.insert(0, str(ROOT))
    from jobwatcher import acquisition, boards, website
    from jobwatcher.boards import FETCHERS
    from jobwatcher.base import SETTINGS, Stopped

    budget = Budget(args.max_requests)
    install_budget(budget, Stopped)
    SETTINGS.update(website_interval=args.interval, window_days=30.0, max_pages=5, website_pages={},
                    site_pages_per_run=3, rules=None, countries=None)
    rng = random.Random(args.seed)
    with (ROOT / "companies.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    report = {"started": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "budget": args.max_requests,
              "interval_seconds": args.interval, "seed": args.seed, "i05_workday": [], "i06_i07_boards": [],
              "s02_closure": []}

    def read(call):
        with acquisition.scan_context({}) as evidence:
            try:
                out = call()
            except Stopped:
                return None, evidence, "stopped at the request budget"
            except Exception as exc:  # reported, never raised: one site's failure must not end the check
                return None, evidence, f"{type(exc).__name__}"
            return out, evidence, None

    # I05: Workday narrowed vs in full
    for r in sample(rows, "workday", args.sample, rng):
        entry = {"company": r["company"]}
        SETTINGS["countries"] = {"canada"}
        narrow, ev_n, err_n = read(lambda: boards.fetch_workday(r["slug"]))
        SETTINGS["countries"] = None
        full, ev_f, err_f = read(lambda: boards.fetch_workday(r["slug"]))
        if narrow and full:
            n = {j["key"] for j in narrow["jobs"]}
            only_full = [j for j in full["jobs"] if j["key"] not in n]
            entry.update(narrowed=narrow.get("places_only"), narrow_jobs=len(n), full_jobs=len(full["jobs"]),
                         only_in_full=len(only_full),
                         only_in_full_remote=sum("remote" in " ".join(j["locations"]).lower() for j in only_full),
                         narrow_complete=narrow["complete"], full_complete=full["complete"])
        entry["errors"] = [e for e in (err_n, err_f) if e]
        report["i05_workday"].append(entry)

    # I06/I07: boards with their own pagination or totals
    for board in ("greenhouse", "lever", "ashby", "smartrecruiters"):
        for r in sample(rows, board, 1 if args.sample < 4 else 2, rng):
            out, ev, err = read(lambda: FETCHERS[board](r["slug"], None, False))
            entry = {"company": r["company"], "provider": board, "error": err}
            if out:
                entry.update(records=len(out["jobs"]), unique=len({j["key"] for j in out["jobs"]}), pages=ev.pages,
                             reported_total=ev.expected, invalid=ev.invalid, duplicates=ev.duplicates,
                             continuation=ev.continuation, complete=out["complete"])
                entry["consistent"] = (not out["complete"]) or (ev.expected in (None, entry["unique"]))
            report["i06_i07_boards"].append(entry)

    # S02: careers websites, a posting's own page
    for r in sample(rows, "website", args.sample, rng):
        out, ev, err = read(lambda: website.fetch_website(r["careers_url"]))
        entry = {"company": r["company"], "error": err, "listed": len(out["jobs"]) if out else 0,
                 "complete": bool(out and out["complete"]), "checks": []}
        for job in (out["jobs"] if out else [])[:2]:
            try:
                entry["checks"].append({"kind": "listed posting", "said": website.posting_page_state(job["url"])})
            except Stopped:
                break
        if out and out["jobs"]:
            fake = out["jobs"][0]["url"].split("?")[0].rstrip("/") + "-pathfinder-check-no-such-posting"
            try:
                entry["checks"].append({"kind": "address that cannot exist", "said": website.posting_page_state(fake)})
            except Stopped:
                pass
        entry["listed_present"] = sum(c["said"] == "present" for c in entry["checks"] if c["kind"] == "listed posting")
        entry["false_present"] = any(c["said"] == "present" for c in entry["checks"] if c["kind"] != "listed posting")
        report["s02_closure"].append(entry)

    report["requests_used"] = budget.used
    report["finished"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("PathFinder live validation (read-only, public careers sites from companies.csv)\n\n"
                        + json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{budget.used} requests used. Report: {args.out}")
    problems = [e for e in report["s02_closure"] if e.get("false_present")]
    problems += [e for e in report["i06_i07_boards"] if e.get("consistent") is False]
    return 1 if problems else 0


if __name__ == "__main__":
    started = time.monotonic()
    code = main()
    print(f"Finished in {time.monotonic() - started:.0f} s")
    raise SystemExit(code)
