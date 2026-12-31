"""The job list behind a careers page built with JavaScript (#120). A small site on this computer; no outside requests."""
import contextlib
import datetime as dt
import gzip
import importlib.util
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from jobwatcher import endpoints, website
from jobwatcher.acquisition import scan_context
from jobwatcher.base import CANCEL, LIMITER, SETTINGS, Stopped, part_of_run

SHELL = '<html><body><div id="root"></div><script src="/static/app.js"></script></body></html>'


def rows(first, count):
    return [{"title": f"Software Engineer {i}", "url": f"/careers/jobs/{i}-software-engineer", "location": {"name": "Toronto, ON"},
             "publishedAt": "2026-12-29T10:00:00Z"} for i in range(first, first + count)]


class Site:
    def __init__(self):
        self.pages, self.asked, self.headers = {}, [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                outer.asked.append(self.path)
                outer.headers.append(dict(self.headers))
                answer = outer.pages.get(parts.path)
                if callable(answer):
                    answer = answer({k: v[0] for k, v in parse_qs(parts.query).items()})
                status, kind, body, extra = answer if isinstance(answer, tuple) else (
                    (404, "text/plain", "", {}) if answer is None else
                    (200, "application/json", json.dumps(answer), {}) if isinstance(answer, (dict, list)) else
                    (200, "application/javascript" if parts.path.endswith(".js") else "text/html", answer, {}))
                data = body if isinstance(body, bytes) else body.encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                for name, value in extra.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def lists(self):
        return [p for p in self.asked if p.startswith("/api/")]


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setattr(website.safeweb, "ALLOW_PRIVATE", True)
    for key, value in dict(website_interval=0, website_pages={}, site_pages_per_run=15, rules=None).items():
        monkeypatch.setitem(SETTINGS, key, value)
    website._ROBOTS.clear()
    endpoints.new_run()
    LIMITER.blocked.clear()
    LIMITER.silent.clear()
    s = Site()
    s.pages["/careers"] = SHELL
    yield s
    s.server.shutdown()
    s.server.server_close()


def read(site, allow=True, progress=None, path="/careers"):
    site.asked.clear()
    with scan_context(progress, allow_public=allow) as scan:
        out = website.fetch_website(site.url + path)
        packed = {"provider": "website", "res": out}
        scan.attach(packed)
    return out, packed


def paged(total, size=10):
    return lambda q: {"results": rows((int(q.get("page", 1)) - 1) * size, min(size, max(0, total - (int(q.get("page", 1)) - 1) * size))), "total": total}


def test_the_list_a_script_loads_is_found_read_in_pages_and_never_called_complete(site):
    site.pages["/static/app.js"] = 'fetch(`/api/jobs?page=${n}`,{headers:h});track("/api/analytics/event")'
    site.pages["/api/jobs"] = paged(23)
    out, packed = read(site)
    assert len(out["jobs"]) == 23 and out["complete"] is False
    assert packed["metrics"]["outcome"] == "partial"  # so it never closes a job
    assert "found through the site's own job list" in out["note"]
    assert out["jobs"][0]["locations"] == ["Toronto, ON"] and out["jobs"][0]["posted"].date() == dt.date(2026, 12, 29)
    assert site.lists() == ["/api/jobs", "/api/jobs?page=2", "/api/jobs?page=3"]
    assert not any(k.lower() in ("cookie", "authorization", "x-api-key") for h in site.headers for k in h)
    # the next read goes straight to it, without the scripts
    _, again = read(site, progress=packed["progress"])
    assert "/static/app.js" not in site.asked and site.lists()[0] == "/api/jobs" and again["metrics"]["raw"] is None


def test_nothing_extra_is_asked_without_your_ok(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = {"jobs": rows(1, 3)}
    out, packed = read(site, allow=False)
    assert out["jobs"] == [] and "/static/app.js" not in site.asked and not site.lists()
    assert packed["metrics"]["outcome"] == "unsupported" and not packed["progress"].get("endpoint")


def test_a_page_that_already_lists_its_jobs_is_not_searched(site):
    site.pages["/careers"] = '<a href="/careers/jobs/1001-software-engineer">Software Engineer</a><script src="/static/app.js"></script>'
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    out, _ = read(site)
    assert len(out["jobs"]) == 1 and "/static/app.js" not in site.asked


def test_the_same_job_twice_is_one_job(site):
    site.pages["/static/app.js"] = 'fetch("/api/positions")'
    site.pages["/api/positions"] = {"data": {"items": rows(1, 4) + rows(2, 2)}}
    out, _ = read(site)
    assert len(out["jobs"]) == 4 == len({j["key"] for j in out["jobs"]})


@pytest.mark.parametrize("answer", [
    {"jobs": [{"id": 1, "title": "Software Engineer"}]},                                                    # no link: none is made up
    {"jobs": [{"title": "Software Engineer", "url": "https://elsewhere.example/careers/jobs/1001-x-y"}]},   # another site
    {"jobs": rows(1, 2) + [{"title": "Our values", "url": "/about"}]},                                      # another kind of list
    {"jobs": []},
    {"message": "login required"},
    (200, "application/json", "{not json", {}),
    (200, "text/html", json.dumps({"jobs": rows(1, 2)}), {}),
    (401, "application/json", json.dumps({"jobs": rows(1, 2)}), {}),
    (302, "application/json", "", {"Location": "http://169.254.169.254/latest/meta-data"}),
    (200, "application/json", json.dumps({"jobs": rows(1, 2), "pad": "x" * 2_100_000}), {}),
    (200, "application/json", gzip.compress(b'{"pad":"' + b"x" * 30_000_000 + b'"}'), {"Content-Encoding": "gzip"}),
])
def test_anything_but_a_plain_list_of_jobs_is_refused(site, answer):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = answer
    out, _ = read(site)
    assert out["jobs"] == [] and site.lists() == ["/api/jobs"]
    assert "found none it could use" in out["note"]


def test_requests_are_counted_for_a_company_and_for_a_run(site):
    site.pages["/careers"] = SHELL + "".join(f'<script src="/s{i}.js"></script>' for i in range(9))
    for i in range(9):
        site.pages[f"/s{i}.js"] = f'fetch("/api/v{i}/jobs")'
    site.pages["/static/app.js"] = "0"
    read(site)
    assert sum(p.endswith(".js") for p in site.asked) == endpoints.MAX_SCRIPTS
    assert len(site.lists()) == endpoints.MAX_ADDRESSES
    site.pages["/static/app.js"] = 'fetch("/api/jobs?page=1")'
    site.pages["/api/jobs"] = paged(400)
    out, _ = read(site)
    assert len(site.lists()) == endpoints.MAX_REQUESTS and len(out["jobs"]) == 50
    endpoints.new_run()
    for _ in range(endpoints.COMPANIES_A_RUN):
        assert endpoints._take_company()
    out, _ = read(site)
    assert not site.lists() and "didn't get to look" in out["note"]


def test_a_list_that_ignores_page_numbers_ends_at_once(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = {"jobs": rows(1, 5), "total": 50}
    out, _ = read(site)
    assert len(out["jobs"]) == 5 and len(site.lists()) == 2


def test_a_search_that_found_nothing_waits_longer_each_time(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    _, first = read(site)
    out, second = read(site, progress=first["progress"])
    assert not site.lists() and "/static/app.js" not in site.asked and "lately" in out["note"]
    key = next(k for k, v in first["progress"].items() if "misses" in v)
    assert first["progress"][key]["misses"] == 1
    late = {key: {"misses": 1, "until": "2026-01-01T00:00:00+00:00"}}
    _, third = read(site, progress=late)
    waits = dt.datetime.fromisoformat(third["progress"][key]["until"]) - dt.datetime.now(dt.timezone.utc)
    assert third["progress"][key]["misses"] == 2 and dt.timedelta(days=5) < waits < dt.timedelta(days=7)


def test_a_site_that_does_not_answer_is_tried_again_within_hours(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = (503, "application/json", "", {})
    out, packed = read(site)
    saved = next(v for v in packed["progress"].values() if "misses" in v)
    wait = dt.datetime.fromisoformat(saved["until"]) - dt.datetime.now(dt.timezone.utc)
    assert wait < dt.timedelta(hours=7) and saved["misses"] == 0 and "didn't answer" in out["note"]


def test_a_saved_list_that_moved_is_looked_for_again(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = {"jobs": rows(1, 2)}
    _, first = read(site)
    del site.pages["/api/jobs"]
    site.pages["/static/app.js"] = 'fetch("/api/v2/jobs")'
    site.pages["/api/v2/jobs"] = {"jobs": rows(1, 2)}
    out, _ = read(site, progress=first["progress"])
    assert len(out["jobs"]) == 2 and site.lists() == ["/api/jobs", "/api/v2/jobs"]


def test_robots_txt_is_followed(site):
    site.pages["/robots.txt"] = (200, "text/plain", "User-agent: *\nDisallow: /api/\n", {})
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'
    site.pages["/api/jobs"] = {"jobs": rows(1, 2)}
    out, _ = read(site)
    assert out["jobs"] == [] and not site.lists()


def test_a_known_job_system_named_in_the_scripts_is_read_by_its_own_reader(site, monkeypatch):
    site.pages["/static/app.js"] = 'const u="https://boards-api.greenhouse.io/v1/boards/acmeco/jobs";fetch("/api/jobs")'
    asked = []
    monkeypatch.setitem(website.FETCHERS, "greenhouse", lambda slug, *a: asked.append(slug) or website.result(slug, [
        {"key": "greenhouse:acmeco:1", "title": "Engineer", "locations": [], "url": "https://x", "posted": None, "text": ""}]))
    out, _ = read(site)
    assert asked == ["acmeco"] and out["switch_to"] == ("greenhouse", "acmeco") and not site.lists()


def test_your_ok_stays_with_the_site_you_gave_it_for(site):
    other = Site()
    try:
        site.pages["/careers"] = f'<a href="{other.url}/jobs/search">Search jobs</a>'
        other.pages["/jobs/search"] = SHELL
        other.pages["/static/app.js"] = 'fetch("/api/jobs")'
        other.pages["/api/jobs"] = {"jobs": rows(1, 2)}
        read(site)
        assert "/static/app.js" not in other.asked and not other.lists()
    finally:
        other.server.shutdown()
        other.server.server_close()


def test_stop_ends_it_at_once(site):
    site.pages["/static/app.js"] = 'fetch("/api/jobs")'

    def slow(_query):
        time.sleep(4)
        return {"jobs": rows(1, 2)}
    site.pages["/api/jobs"] = slow
    part_of_run(True, "test")
    try:
        CANCEL.clear()
        threading.Timer(0.6, CANCEL.set).start()
        started = time.monotonic()
        with pytest.raises(Stopped):
            read(site)
        assert time.monotonic() - started < 3.5
    finally:
        CANCEL.clear()
        part_of_run(False)


# ------------------------------------------------------------------ which addresses may be asked for
PAGE = "https://acme.example/careers"


@pytest.mark.parametrize("link", [
    "https://acme.example/api/jobs", "https://acme.example/api/v2/positions?department=5", "https://acme.example/data/openings.json",
    "https://acme.example/api/summer-2026-internship-list/jobs", "https://acme.example/api/jobs?cursor=eyJwYWdlIjoyfQ",
])
def test_plain_job_lists_on_the_same_site_are_usable(link):
    assert endpoints.usable(link, PAGE) == link


@pytest.mark.parametrize("link", [
    "http://acme.example/api/jobs", "https://api.acme.example/jobs", "https://acme.example.evil.test/api/jobs", "https://acme.example:8443/api/jobs",
    "https://user:pw@acme.example/api/jobs", "https://127.0.0.1/api/jobs", "https://[::1]/api/jobs", "https://acme.example/api/jobs?api_key=1",
    "https://acme.example/api/jobs?accessToken=1", "https://acme.example/api/login/jobs", "https://acme.example/api/jobs/apply",
    "https://acme.example/graphql/jobs", "https://acme.example/api/jobs/../../admin", "https://acme.example/static/jobs.js", "https://acme.example/api/teams",
    "https://acme.example/api/admin/jobs", f"https://acme.example/api/{'a1b2' * 8}/jobs", "https://acme.example/api/jobs?board=eyJhbGciOi",
    "https://acme.example/api/jobs?c=3f2b8c1d-77aa-4c1e-9e55-0a1b2c3d4e5f", "https://acme.example/api/jobs%2f..%2fusers", "file:///etc/jobs", "https://acme.example/api/jobs#x",
])
def test_other_addresses_are_never_asked_for(link):
    assert endpoints.usable(link, PAGE) is None


def test_values_filled_in_by_the_page_are_not_guessed():
    text = 'a(`/api/jobs/${id}`);b(`/api/jobs?team=${t}`);c(`/api/jobs?limit=20&offset=${o}`);d("\\/api\\/openings")'
    assert set(endpoints.addresses(text, PAGE)) == {"https://acme.example/api/jobs?limit=20", "https://acme.example/api/openings"}


def test_private_addresses_are_refused_when_connecting_too(monkeypatch):
    """The name looks public when checked and leads to this computer when connecting (DNS rebinding)."""
    import socket

    from jobwatcher import safeweb
    server = Site()
    try:
        port = server.server.server_address[1]
        monkeypatch.setattr(safeweb, "ALLOW_PRIVATE", False)
        monkeypatch.setattr(safeweb, "_looked_up", lambda host, port: ["93.184.216.34"])
        real = socket.getaddrinfo
        monkeypatch.setattr(socket, "getaddrinfo", lambda host, p, *a, **k: real("127.0.0.1", port, *a, **k))
        monkeypatch.setitem(SETTINGS, "website_interval", 0)
        reader = endpoints._Reader("http://rebind.example/careers", lambda link: True)
        with pytest.raises(endpoints._Refused, match="not a public address"):
            reader.list("http://rebind.example/api/jobs")
        assert server.asked == []
    finally:
        server.server.shutdown()
        server.server.server_close()


@pytest.mark.parametrize("where", ["headers", "body"])
def test_a_site_that_sends_one_byte_at_a_time_cannot_go_past_the_time_limit(site, monkeypatch, where):
    slow = socket.create_server(("127.0.0.1", 0))

    def serve():
        with contextlib.suppress(OSError):
            while True:
                conn = slow.accept()[0]
                with contextlib.suppress(OSError):
                    if where == "body":
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 5000\r\n\r\n")
                    for _ in range(400):
                        conn.sendall(b"x" if where == "headers" else b" ")
                        time.sleep(0.05)
    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(endpoints, "ANSWER_SECONDS", 0.5)
    page = f"http://127.0.0.1:{slow.getsockname()[1]}/careers"
    began = time.monotonic()
    with pytest.raises(endpoints._Refused):
        endpoints._Reader(page, lambda link: True).list(page.replace("/careers", "/api/jobs"))
    assert time.monotonic() - began < 3
    slow.close()


def test_a_long_wait_the_site_asked_for_is_not_waited_out(site):
    link = site.url + "/api/jobs"
    LIMITER.next_slot[website.HostLimiter.site(link)] = time.monotonic() + 600
    try:
        with pytest.raises(endpoints._Refused, match="slow down"):
            endpoints._Reader(site.url + "/careers", lambda link: True).list(link)
    finally:
        LIMITER.next_slot.clear()
    assert site.asked == []


def _report_module():
    path = Path(__file__).resolve().parent.parent / "install/validation/careers_report.py"
    spec = importlib.util.spec_from_file_location("careers_report", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("seen, expected", [
    ({"robots": True, "page_status": 200}, "robots_says_no"),
    ({"page_status": 403}, "refused"),
    ({"page_status": 429}, "asked_to_slow_down"),
    ({"page_status": 404}, "page_missing"),
    ({"page_status": 503}, "server_error"),
    ({"page_error": "dns"}, "name_not_found"),
    ({"page_error": "ConnectTimeout"}, "no_answer"),
    ({"error": "KeyError"}, "reader_failed"),
    ({"error": "BlockedAddress"}, "stopped_here"),
    ({"outcome": "empty_verified", "says_none": True}, "no_openings_confirmed"),
    ({"page_status": 200, "boards": ["lever"]}, "board_not_read"),
    ({"page_status": 200, "system": "ADP", "system_has_reader": True, "system_in": "page"}, "system_not_read"),
    ({"page_status": 200, "system": "Avature", "system_in": "page"}, "system_without_reader"),
    ({"page_status": 200, "sent_to": "home", "says_none": True}, "sent_to_home_page"),
    ({"page_status": 200, "sent_to": "elsewhere"}, "moved_to_another_site"),
    ({"page_status": 200, "job_data_in_page": True, "scripts_read": 3}, "in_page_not_understood"),
    ({"page_status": 200, "jobs_elsewhere": ["hr.example"]}, "jobs_on_another_site"),
    ({"page_status": 200, "says_none": True, "scripts_read": 3}, "page_says_no_openings"),
    ({"page_status": 200, "scripts_read": 2, "lists_not_understood": 1}, "list_not_understood"),
    ({"page_status": 200, "scripts_read": 2, "list_refusals": {"answered 401": 1}}, "list_refused"),
    ({"page_status": 200, "scripts_read": 2, "list_hosts": ["api.example"]}, "list_on_another_site"),
    ({"page_status": 200, "scripts_read": 2, "addresses_left_alone": 1}, "list_against_the_rules"),
    ({"page_status": 200, "scripts_elsewhere": 4}, "scripts_on_another_site"),
    ({"page_status": 200, "scripts_elsewhere": 4, "scripts_read": 1}, "no_list_address"),
    ({"page_status": 200, "script_refusals": {"no answer": 2}}, "scripts_not_read"),
    ({"page_status": 200}, "unknown"),
])
def test_the_report_says_why_a_site_gave_no_jobs(seen, expected):
    module = _report_module()
    why, sure = module.explain({"outcome": "unsupported", **seen})
    assert why == expected and why in module.REASONS and sure in ("seen", "likely")


def test_only_a_plain_sentence_counts_as_no_openings():
    said = _report_module().NONE_OPEN
    for yes in ("There are no open positions at this time.", "We are not currently hiring", "No current openings", "We do not have any vacancies at the moment"):
        assert said.search(yes), yes
    for no in ("No experience needed", "See our open positions", "There is no better job", "We have no dress code, and many open roles"):
        assert not said.search(no), no


def test_the_report_script_measures_before_and_after_on_a_local_site(tmp_path):
    """install/validation/careers_report.py, run as a person would, against two small sites on this computer."""
    root, home, temp = Path(__file__).resolve().parent.parent, tmp_path / "me", tmp_path / "temp"
    home.mkdir()
    temp.mkdir()
    (home / ".netrc").write_text("machine 127.0.0.1 login me password sentinel-login\n")
    a, b = Site(), Site()
    key = "a1b2" * 8  # looks like a key, so it has to be left out

    def run(name, *more):
        out = tmp_path / name
        done = subprocess.run([sys.executable, str(root / "install/validation/careers_report.py"), "--companies", str(listed), "--interval", "1", "--out", str(out), *more],
                              capture_output=True, text=True, timeout=120,
                              env={**os.environ, "PATHFINDER_ALLOW_PRIVATE_SITES": "1", "HOME": str(home), "TMPDIR": str(temp), "TEMP": str(temp), "TMP": str(temp),
                                   "SERPER_API_KEY": "sentinel-key"})
        text = out.read_text(encoding="utf-8") if out.exists() else ""
        assert "sentinel" not in text + done.stdout + done.stderr and not list(temp.glob("pathfinder-*"))
        return done, text, json.loads(text[text.index("{"):]) if text else None
    try:
        a.pages.update({"/careers": SHELL, "/static/app.js": 'fetch("/api/jobs")', "/api/jobs": {"jobs": rows(1, 3)}})
        b.pages["/careers"] = '<title>Careers at B</title><a href="/careers/jobs/1001-software-engineer">Software Engineer</a>'
        b.pages["/none/careers"] = "<title>N</title><p>Sentinel text. There are no open positions at this time.</p>"
        b.pages["/js/careers"] = '<div id="root"></div><script src="/static/other.js"></script><script src="https://cdn.example/x.js"></script>'
        b.pages["/static/other.js"] = 'fetch("https://api.jobs.example/v1/jobs?token=sentinel-token")'
        b.pages["/robots.txt"] = (200, "text/plain", "User-agent: *\nDisallow: /closed\n", {})
        listed = tmp_path / "list.csv"
        listed.write_text("company,board,slug,careers_url,enabled,status\n"
                          f"A,website,,{a.url}/careers?ref=secret,yes,ok\nB,website,,{b.url}/careers,yes,ok\n"
                          f"None,website,,{b.url}/none/careers,yes,ok\nJS,website,,{b.url}/js/careers,yes,ok\nGone,website,,{b.url}/gone,yes,not_found\n"
                          f"Closed,website,,{b.url}/closed/careers,yes,ok\n"
                          f"Off,website,,{b.url}/off,no,ok\n"
                          f"C,auto,,{b.url}/careers?ref=secret,yes,not_found\nD,auto,,{b.url}/{key}/gone,yes,not_found\nE,auto,,,yes,not_found\n", encoding="utf-8")
        before = listed.read_bytes()
        done, text, report = run("report.txt")
        assert done.returncode == 0, done.stderr
        totals, by = report["totals"], {e["company"]: e for e in report["careers_websites"]}
        assert totals["eligible_careers_websites"] == totals["finished"] == 6 and totals["stopped_by"].startswith("nothing")
        # what is found without the option is never counted as a gain, and a gain is checked with a read that has it off
        assert totals["without_the_option"]["companies_with_jobs"] == 1 and by["B"]["found"] == "only a few links, not confirmed" and "gained" not in by["B"]
        gain = totals["with_the_option"]
        assert (gain["companies_gained"], gain["jobs_gained"], gain["gains_that_the_plain_read_found_too"]) == (1, 3, 0)
        assert by["A"]["gained_by"] == "job list search: the site's own list" and by["A"]["without_the_option"]["jobs"] == by["A"]["jobs"] == 0
        assert gain["companies_it_was_tried_for"] == 3 and gain["extra_requests"] >= 3 and by["A"]["extra_requests"] >= 2
        assert (by["None"]["why"], by["JS"]["why"], by["Gone"]["why"], by["Closed"]["why"]) == (
            "page_says_no_openings", "list_on_another_site", "page_missing", "robots_says_no")
        assert by["JS"]["seen"]["list_hosts"] == ["api.jobs.example"] and by["JS"]["seen"]["scripts_elsewhere"] == 1
        assert "/closed/careers" not in b.asked and totals["no_jobs"]["companies"] == 4 and totals["no_jobs"]["could_not_be_read"] == 2 and totals["no_jobs"]["unresolved"] == 2
        assert [e["company"] for e in report["marked_not_found"]] == ["C", "D"] and totals["marked_not_found"]["answered"] == 1
        assert report["marked_not_found"][0]["title"] == "Careers at B" and "secret" not in text and key not in text and "(left out)" in text
        assert totals["marked_not_found"]["without_any_link"] == ["E"] and totals["not_reached"] == totals["interrupted"] == []
        assert not any("Authorization" in h or "Cookie" in h for h in a.headers + b.headers)  # the login in .netrc is never used
        assert listed.read_bytes() == before and not list(tmp_path.glob("*.part"))
        # the same name again is never written over, and a run that ends early still says what it did
        assert run("report.txt")[0].returncode == 2 and (tmp_path / "report.txt").read_text(encoding="utf-8") == text
        done, text, report = run("short.txt", "--max-requests", "8")
        assert done.returncode == 3 and report["totals"]["stopped_by"] == "the request limit"
        first = [e["company"] for e in report["careers_websites"] if e["finished"]]
        assert first and len(report["totals"]["interrupted"]) <= 1 and len(first) + len(report["totals"]["interrupted"]) + len(report["totals"]["not_reached"]) == 6
        # the rest can be read later, without asking the finished ones again
        a.asked.clear()
        b.asked.clear()
        done, text, report = run("rest.txt", "--continue-from", str(tmp_path / "short.txt"))
        assert done.returncode == 0 and report["totals"]["finished"] == 6 and sorted(e["company"] for e in report["careers_websites"]) == sorted(by)
        assert [e["company"] for e in report["careers_websites"] if e.get("from_earlier_run")] == first
        listed.write_text(listed.read_text(encoding="utf-8") + "F,auto,,,yes,ok\n", encoding="utf-8")
        assert run("mixed.txt", "--continue-from", str(tmp_path / "short.txt"))[0].returncode == 2  # another list: never mixed
        for wrong in (("--sample", "0"), ("--interval", "0"), ("--max-requests", "99999")):
            assert run("never.txt", *wrong)[0].returncode == 2
    finally:
        for s in (a, b):
            s.server.shutdown()
            s.server.server_close()
