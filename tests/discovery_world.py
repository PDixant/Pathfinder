"""One Pathfinder run in a process of its own, against a made-up internet.

    python tests/discovery_world.py world.json

Everything between the settings file and the saved state is the real code. Only three things are made up: the
answers of other computers (at requests.Session.request), the clock a run starts with, and what goes wrong.
The last line printed is the report. test_discovery_lifecycle.py and discovery_profile.py drive this.

world.json:
  now      when the run starts
  search   {part of a query: [[link, title], ...]}, or "429" to refuse every search
  boards   {"greenhouse:acme": [[id, title, place], ...]}, or a number for the HTTP status of that board
  listing  the open company list: {provider: [slug, ...]}
  run      arguments for run_once
  patience seconds to wait for a state that another process keeps busy
  csv      "locked": another program has the company list open. "full": no room left on the disk
  die      where the process is killed: csv:before, csv:after, state:before, state:after (the first save of
           each), state2:before, state2:after (the second), search2 (while the second search is out), or the
           name of a phase of the run
  edit     {"phase": name, "rows": [{...}], "remove": [...], "set": {company: {...}}}: someone changes the company
           list in another program when that phase starts
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

# PATHFINDER_CODE: the checkout to run, for comparing two with the same made-up internet (discovery_profile.py).
sys.path[:0] = [str(Path(__file__).resolve().parent),
                os.environ.get("PATHFINDER_CODE") or str(Path(__file__).resolve().parent.parent)]


def main():
    world = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    from fixture_isolation import isolate_test_process
    isolate_test_process()
    os.environ["SERPER_API_KEY"] = "" if world.get("no_key") else "made-up"

    import requests
    import jobwatcher as jw
    from jobwatcher import base, companies, runner, tracked

    sent, boards = Counter(), world.get("boards") or {}

    def answer(status, body=None):
        r = requests.Response()
        r.status_code = status
        r.raw = io.BytesIO(json.dumps(body).encode())
        r.headers["Content-Type"] = "application/json"
        r.headers["Retry-After"] = "0"
        return r

    def request(self, method, url, **kw):
        host, path = urlparse(url).hostname, urlparse(url).path
        if host == "google.serper.dev":
            sent["search"] += 1
            if world.get("die") == f"search{sent['search']}":
                os._exit(9)
            found = world.get("search") or {}
            if found == "429":
                return answer(429)
            query, page = kw["json"]["q"], kw["json"]["page"]
            hits = [h for part, hits in found.items() if part in query for h in hits] if page == 1 else []
            return answer(200, {"organic": [{"link": link, "title": title} for link, title in hits]})
        if host == "raw.githubusercontent.com":
            sent["list"] += 1
            return answer(200, {"boards": world["listing"]}) if world.get("listing") else answer(404)
        m = (re.match(r"/v1/boards/([^/]+)/jobs(/.+)?$", path) if host == "boards-api.greenhouse.io" else
             re.match(r"/posting-api/job-board/([^/]+)()$", path) if host == "api.ashbyhq.com" else None)
        if not m:
            sent["other"] += 1
            return answer(404)
        provider, slug = "greenhouse" if "greenhouse" in host else "ashby", m.group(1)
        if m.group(2):
            sent["detail"] += 1
            return answer(200, {"content": "React and TypeScript."})
        sent[f"{provider}:{slug}"] += 1
        jobs = boards.get(f"{provider}:{slug}", 404)
        if isinstance(jobs, int):
            return answer(jobs)
        if provider == "ashby":
            return answer(200, {"jobs": [{"id": i, "title": t, "location": p, "publishedAt": world["now"],
                                          "descriptionPlain": "React"} for i, t, p in jobs]})
        return answer(200, {"jobs": [{"id": i, "title": t, "location": {"name": p}, "first_published": world["now"],
                                      "absolute_url": f"https://example.com/{i}"} for i, t, p in jobs]})

    requests.Session.request = request
    base.LIMITER.cool_down = lambda site, seconds: base.emit("rate_limited", site=site, seconds=0)
    base.pause = lambda seconds: None

    cfg = jw.load_config()
    for section, values in (world.get("settings") or {}).items():
        cfg[section] = {**cfg[section], **values} if isinstance(values, dict) else values
    cfg["host_min_interval_seconds"] = {s: 0 for s in (*base.HostLimiter.SITES, "google.serper.dev", "default",
                                                       "raw.githubusercontent.com")}
    cfg["website_seconds_between_requests"] = 0

    die, saves = world.get("die", ""), Counter()

    def dying(name, save):
        def wrapped(*args, **kw):
            saves[name] += 1
            at = name + (str(saves[name]) if saves[name] > 1 else "")
            if die == f"{at}:before":
                os._exit(9)
            out = save(*args, **kw)
            if die == f"{at}:after":
                os._exit(9)
            return out
        return wrapped

    def replace(tmp, path, *args, _real=companies.replace_file, **kw):
        if world.get("csv") == "locked":
            raise PermissionError(13, "open in another program", str(path))
        if world.get("csv") == "full":
            raise OSError(28, "No space left on device")
        return _real(tmp, path, *args, **kw)

    companies.replace_file = dying("csv", replace)
    # The state itself. What waits beside it is saved with the same function.
    save, save_state = tracked.save_json, dying("state", tracked.save_json)
    tracked.save_json = lambda path, data: (save_state if path == tracked.STATE_PATH else save)(path, data)
    if world.get("patience") is not None:
        tracked.StateEditLock.PATIENCE = world["patience"]

    if world.get("patience"):  # for a state that another process keeps busy
        tracked.StateEditLock.PATIENCE = world["patience"]

    events = []

    def heard(kind, data):
        if kind == "phase" and data["name"] == die:
            os._exit(9)
        edit = world.get("edit")
        if kind == "phase" and edit and data["name"] == edit["phase"]:
            path = companies.companies_path(cfg)
            with open(path, newline="", encoding="utf-8-sig") as f:
                rows = [r for r in csv.DictReader(f) if r["company"] not in edit.get("remove", ())]
            for r in rows:
                r.update(edit.get("set", {}).get(r["company"], {}))
            rows += edit.get("rows", [])
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
                w.writeheader()
                w.writerows(rows)
        if kind in ("company_added", "phase", "companies_unsaved", "companies_recovered"):
            events.append([kind, data.get("company") or data.get("name") or data.get("count")])

    base.on_event(heard)
    summary, error = {}, ""
    try:
        runner.run_once(cfg, started=dt.datetime.fromisoformat(world["now"]), summary=summary, **(world.get("run") or {}))
    except Exception as exc:  # noqa: BLE001 - what the run said is what the test is about
        error = f"{type(exc).__name__}: {exc}"
    print(json.dumps({"sent": sent, "events": events, "summary": summary, "error": error}, default=str))


if __name__ == "__main__":
    main()
