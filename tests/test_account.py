"""The optional account: off unless this is the beta and a service is set, and never in the way of anything else."""
import base64
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from jobwatcher import account as accounts, channel, keys

ME = {"account_id": "a1", "display_name": "Ann", "email": None, "plan": "free", "plan_source": "", "plan_ends_at": None, "features": []}


class Services:
    """A pretend sign-in service and account service in one. Refresh tokens work once, like the real ones."""
    def __init__(self):
        self.woken = []
        self.mint = lambda n: f"access-token-{n}"
        self.calls, self.codes, self.good, self.refresh, self.count, self.down, self.answers, self.revoked = [], {}, set(), None, 0, False, {}, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                size = int(self.headers.get("Content-Length") or 0)
                status, body, extra = outer.handle(self.command, self.path, self.rfile.read(size).decode(), self.headers)
                raw = b"" if status == 204 else json.dumps(body).encode()
                self.send_response(status)
                for k, v in {"Content-Length": str(len(raw)), **extra}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tokens(self):
        self.count += 1
        access, self.refresh = self.mint(self.count), f"refresh-token-{self.count}"
        self.good = {access}
        return 200, {"access_token": access, "refresh_token": self.refresh, "expires_in": 900}, {}

    def handle(self, method, path, body, headers):
        u = urlsplit(path)
        if self.down:
            return 503, {"code": "down"}, {}
        if u.path.endswith("openid-configuration"):
            return 200, {"issuer": self.url, "authorization_endpoint": f"{self.url}/auth", "token_endpoint": f"{self.url}/token", "revocation_endpoint": f"{self.url}/revoke"}, {}
        form = {k: v[0] for k, v in parse_qs(body).items()} if u.path in ("/token", "/revoke") else {}
        if u.path == "/revoke":
            self.revoked.append(form["token"])
            return 200, {}, {}
        if u.path == "/token":
            if form["grant_type"] == "refresh_token":
                return self.tokens() if form["refresh_token"] == self.refresh else (400, {"error": "invalid_grant"}, {})
            want = self.codes.pop(form["code"], None)
            proof = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).rstrip(b"=").decode()
            return self.tokens() if want == (proof, form["redirect_uri"]) else (400, {"error": "invalid_grant"}, {})
        if u.path == "/healthz":  # wakes a sleeping service while someone signs in. Says nothing about them
            self.woken.append((method, u.query, headers.get("Authorization"), body or None))
            return 200, {"ok": True}, {}
        self.calls.append((method, u.path, json.loads(body) if body else None, headers.get("Idempotency-Key")))
        if headers.get("Authorization", "").removeprefix("Bearer ") not in self.good:
            return 401, {"code": "unauthenticated"}, {}
        return self.answers.get((method, u.path), {("GET", "/v1/me"): (200, ME, {}), ("POST", "/v1/account"): (201, ME, {}),
                                                   ("GET", "/v1/purchase/options"): (200, {"options": []}, {})}.get((method, u.path), (204, {}, {})))

    def browser(self, url, change=None):
        """Someone signs in on the page and is sent back to the app."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.asked = q
        code = f"code-{len(self.codes)}-{time.monotonic_ns()}"
        self.codes[code] = (q["code_challenge"], q["redirect_uri"])
        back = {"code": code, "state": q["state"], "iss": self.url, **(change or {})}
        return visit(f"{q['redirect_uri']}?{urlencode({k: v for k, v in back.items() if v is not None})}")


def visit(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


class Store:
    def __init__(self):
        self.saved = {}

    def get_password(self, service, name):
        return self.saved.get((service, name))

    def set_password(self, service, name, value):
        self.saved[service, name] = value

    def delete_password(self, service, name):
        del self.saved[service, name]


@pytest.fixture
def web(monkeypatch):
    s = Services()
    monkeypatch.setattr(channel, "BETA", True)
    monkeypatch.setenv("PATHFINDER_ACCOUNT_API", s.url)
    monkeypatch.setenv("PATHFINDER_ACCOUNT_ISSUER", s.url)
    s.store = Store()
    monkeypatch.setattr(keys, "_keyring", lambda: s.store)
    yield s
    s.server.shutdown()


def sign_in(web, me=None, change=None):
    done = threading.Event()
    me = me or accounts.Account()
    me.open_page = lambda url: threading.Thread(target=web.browser, args=(url, change)).start()
    me.start_sign_in(done.set)
    assert done.wait(10)
    return me


# ---------------------------------------------------------------- off by default
@pytest.mark.parametrize("beta, api, issuer", [
    (False, "https://a.example", "https://b.example"), (True, "", ""), (True, "https://a.example", ""), (True, "http://a.example", "https://b.example"),
    (True, "file:///etc/passwd", "https://b.example"), (True, "https://user:pw@a.example", "https://b.example")])
def test_it_is_off(monkeypatch, beta, api, issuer):
    monkeypatch.setattr(channel, "BETA", beta)
    monkeypatch.setenv("PATHFINDER_ACCOUNT_API", api)
    monkeypatch.setenv("PATHFINDER_ACCOUNT_ISSUER", issuer)
    me = accounts.Account(open_page=lambda url: pytest.fail("opened a page"))
    me.http.request = lambda *a, **k: pytest.fail("connected")
    monkeypatch.setattr(keys, "_keyring", lambda: pytest.fail("read the password store"))
    assert accounts.available() is False and me.status() == {"available": False}
    with pytest.raises(accounts.AccountProblem):
        me.call("GET", "/v1/me")


def test_an_installed_beta_knows_its_service_and_nothing_stands_in(monkeypatch, tmp_path, web):
    built = tmp_path / "account_service.json"
    monkeypatch.setattr(accounts, "BUILT_IN", built)
    for name in ("API", "ISSUER", "CLIENT"):
        monkeypatch.delenv(f"PATHFINDER_ACCOUNT_{name}", raising=False)
    for bad in (None, "", "[]", "{", '{"PATHFINDER_ACCOUNT_API": 5}', '{"PATHFINDER_ACCOUNT_API": "https://a.example"}'):
        if bad is not None:
            built.write_text(bad)
        assert not accounts.available(), bad
    built.write_text(json.dumps({"PATHFINDER_ACCOUNT_API": "https://api.example", "PATHFINDER_ACCOUNT_ISSUER": "https://id.example", "PATHFINDER_ACCOUNT_CLIENT": "client_1"}))
    assert accounts.available() and accounts.Account().client_id == "client_1"
    monkeypatch.setenv("PATHFINDER_ACCOUNT_API", web.url)
    assert accounts._service("PATHFINDER_ACCOUNT_API") == web.url, "a developer's own setting wins"
    monkeypatch.setenv("PATHFINDER_ACCOUNT_API", "")
    assert not accounts.available(), "and can turn it off"
    monkeypatch.delenv("PATHFINDER_ACCOUNT_API")
    monkeypatch.setattr(channel, "BETA", False)
    assert not accounts.available(), "never in the normal app"


def test_what_goes_into_an_installer_is_public(monkeypatch, tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("beta_account", Path(__file__).resolve().parents[1] / "packaging" / "beta_account.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    target = tmp_path / "account_service.json"
    monkeypatch.setattr(tool, "TARGET", target)
    for name in (*tool.NEEDED, *tool.OPTIONAL):
        monkeypatch.delenv(name, raising=False)
    target.write_text("left over")
    assert tool.main([]) == 0 and not target.exists()
    good = {"PATHFINDER_ACCOUNT_API": "https://api.example", "PATHFINDER_ACCOUNT_ISSUER": "https://id.example", "PATHFINDER_ACCOUNT_CLIENT": "client_1"}
    for name, value in good.items():
        monkeypatch.setenv(name, value)
    assert tool.main([]) == 0 and json.loads(target.read_text()) == good
    target.unlink()
    for name, value in (("API", "http://api.example"), ("API", "https://127.0.0.1"), ("API", "https://u:p@api.example"), ("CLIENT", "sk_" + "test_made_up"), ("RESOURCE", "whsec" + "_made_up"), ("PORT", "x")):
        with monkeypatch.context() as m:
            m.setenv(f"PATHFINDER_ACCOUNT_{name}", value)
            assert tool.main([]) == 1 and not target.exists() and value not in capsys.readouterr().err
    monkeypatch.delenv("PATHFINDER_ACCOUNT_ISSUER")
    assert tool.main([]) == 1, "half a configuration is a mistake, not a beta without accounts"


def test_a_sleeping_service_is_starting_not_gone(web, monkeypatch):
    me = sign_in(web)
    me.status()
    real, asleep = me.http.request, {"html": True}

    def request(method, url, **kw):
        if "/v1/" not in url:
            return real(method, url, **kw)
        if not asleep["html"]:
            raise accounts.requests.ReadTimeout
        r = accounts.requests.Response()
        r.status_code, r.headers["Content-Type"], r.raw = 200, "text/html", __import__("io").BytesIO(b"<title>Starting</title>")
        r.raw.read = lambda n, decode_content=False, _r=r.raw.read: _r(n)
        return r
    monkeypatch.setattr(me.http, "request", request)
    for asleep["html"] in (True, False):
        out = me.status()
        assert out["signed_in"] and out["offline"] and out["waking"] and "starting" in out["problem"] and out["profile"]["plan"] == "free", "the last known, to look at"
    with pytest.raises(accounts.AccountProblem):  # what is paid for is never given from what was known
        me.remind("r1", {"title": "t", "url": "https://jobs.example.test/1"}, "2027-01-01T09:00", "UTC")
    monkeypatch.setattr(accounts, "WAKING_SECONDS", 0)
    assert not me.status()["waking"], "asking by itself ends"
    monkeypatch.setattr(me.http, "request", real)
    assert me.status()["profile"]["plan"] == "free" and not me.waking


def test_signing_in_while_the_service_starts(web, monkeypatch):
    monkeypatch.setattr(accounts, "RETRY_SECONDS", 0)
    me, tries, awake, woken = accounts.Account(), [], threading.Event(), threading.Event()
    real = me.http.request

    def request(method, url, **kw):
        if "/healthz" in url:
            woken.set()
        if "/v1/" in url and not awake.is_set():
            tries.append(url)
            raise accounts.requests.ReadTimeout
        return real(method, url, **kw)
    monkeypatch.setattr(me.http, "request", request)
    sign_in(web, me)
    assert woken.wait(5), "asked to start as soon as the sign-in begins"
    assert len(tries) == 3 and "starting" in me.status()["problem"]
    awake.set()
    out = me.status()
    assert out["profile"]["plan"] == "free" and "deleted" not in out, "the account is made then, and nobody is told it was deleted"
    assert [c[:2] for c in web.calls if c[0] == "POST"] == [("POST", "/v1/account")]


def test_signed_out_asks_nobody_anything(web):
    out = accounts.Account().status()
    assert out["available"] and not out["signed_in"] and web.calls == []


# ---------------------------------------------------------------- signing in
def test_signing_in(web):
    me = sign_in(web)
    assert web.asked["code_challenge_method"] == "S256" and web.asked["redirect_uri"].startswith("http://127.0.0.1:") and len(web.asked["state"]) >= 32
    assert web.calls == [("POST", "/v1/account", None, None)]
    assert set(web.woken) <= {("GET", "", None, None)}, "waking the service says nothing about who is signing in"
    assert me.status()["profile"]["display_name"] == "Ann"
    assert web.store.saved == {(keys.SERVICE, accounts.STORED_AS): "refresh-token-1"}, "only the renewing key is kept"


def jwt_like(**claims):
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
    return f"{part({'alg': 'RS256'})}.{part(claims)}.signature-never-shown"


@pytest.mark.parametrize("why, wrong", [("audience", {"aud": "client_environment"}), ("issuer", {"iss": "https://elsewhere.example"}),
                                        ("client", {"client_id": "client_other"}), ("lifetime", {"exp": 90000}), ("service", {}), ("unreadable", None)])
def test_a_new_sign_in_that_the_service_turns_down_says_why(web, caplog, why, wrong):
    good = {"aud": accounts.RESOURCE, "iss": web.url, "client_id": "pathfinder-desktop", "iat": 0, "exp": 900, "sub": "user_private"}
    web.mint = lambda n: jwt_like(**{**good, **wrong}) if wrong is not None else f"opaque-{n}"
    web.answers["POST", "/v1/account"] = (401, {"code": "unauthenticated"}, {})
    me = sign_in(web)
    assert f"(reason: {why})" in me.problem and me.status()["signed_in"] is False and not web.store.saved
    assert f"reason {why}" in caplog.text and "signature-never-shown" not in caplog.text and "user_private" not in caplog.text


def test_the_sign_in_survives_a_restart_and_renews_once_each_time(web):
    sign_in(web)
    again = accounts.Account()
    assert again.status()["signed_in"] and web.store.saved[keys.SERVICE, accounts.STORED_AS] == "refresh-token-2"
    results = []
    again.good_until = 0
    threads = [threading.Thread(target=lambda: results.append(again.call("GET", "/v1/me"))) for _ in range(8)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(results) == 8 and web.count == 3, "eight requests at once share one renewal, because a second use would end the sign-in"


@pytest.mark.parametrize("change, says", [({"iss": "https://evil.example"}, "another sign-in service"), ({"code": "made-up"}, "didn't finish"),
                                          ({"code": None, "error": "access_denied"}, "cancelled")])
def test_a_bad_answer_signs_nobody_in(web, change, says):
    me = sign_in(web, change=change)
    assert says in me.status()["problem"] and not me.signed_in() and web.store.saved == {}


def test_other_pages_cannot_finish_or_break_a_sign_in(web):
    opened, done = [], threading.Event()
    me = accounts.Account(open_page=opened.append)
    me.start_sign_in(done.set)
    q = {k: v[0] for k, v in parse_qs(urlsplit(opened[0]).query).items()}
    at = q["redirect_uri"]
    for path, headers in ((f"{at}?code=x&state=wrong", {}), (at, {}), (f"{at}?error=access_denied", {}), (at.replace("/callback", "/other") + f"?code=x&state={q['state']}", {}),
                          (f"{at}?code=x&state={q['state']}", {"Host": "evil.example"}), (f"{at}?code=x&code=y&state={q['state']}", {})):
        assert visit(path, **headers)[0] == 400 and not done.is_set()
    status, page = web.browser(opened[0])
    assert status == 200 and "close this page" in page and q["state"] not in page
    assert done.wait(10) and me.signed_in()


def test_cancelling_and_starting_again(web):
    opened = []
    me = accounts.Account(open_page=opened.append)
    me.start_sign_in()
    assert me.status()["signing_in"]
    me.cancel_sign_in()
    assert not me.status()["signing_in"]
    sign_in(web, me)
    assert me.signed_in()


def test_without_a_password_store_nothing_is_written(web, monkeypatch, tmp_path):
    monkeypatch.setattr(keys, "_keyring", lambda: None)
    monkeypatch.setattr(keys, "_write_env", lambda *a: pytest.fail("wrote a file"))
    me = sign_in(web)
    assert me.status()["signed_in"] and me.status()["keeps"] is False
    assert not accounts.Account().signed_in(), "gone when the app closes"


# ---------------------------------------------------------------- ending it
def test_signing_out_works_offline_too(web):
    me = sign_in(web)
    me.sign_out()
    assert web.revoked == ["refresh-token-1"] and web.store.saved == {} and not me.signed_in()
    sign_in(web, me)
    web.down = True
    me.sign_out()
    assert web.store.saved == {} and not me.signed_in()


def test_a_sign_in_ended_elsewhere_is_noticed(web):
    me = sign_in(web)
    web.good, web.refresh = set(), "changed"
    out = me.status()
    assert out["signed_in"] is False and out["problem"] == "Sign in again." and web.store.saved == {}


def test_being_offline_does_not_sign_you_out(web):
    me = sign_in(web)
    web.down = True
    me.good_until = 0
    out = me.status()
    assert out["problem"] and web.store.saved
    assert out["signed_in"] and out["offline"] and out["profile"] is None, "signed in, only out of reach: no reason to ask for the sign-in again"
    web.down = False
    me.status()
    web.down = True
    me.good_until = 0
    assert me.status()["profile"]["plan"] == "free", "what it said last, to look at"
    web.down = False
    assert me.status()["profile"]["plan"] == "free"


# ---------------------------------------------------------------- using it
@pytest.mark.parametrize("url, opens", [("https://checkout.stripe.com/c/pay/x", True), ("https://billing.stripe.com/p/x", True), ("https://checkout.stripe.com.evil.example/x", False),
                                        ("http://checkout.stripe.com/x", False), ("https://x@checkout.stripe.com/", False), ("javascript:alert(1)", False), (None, False)])
def test_only_the_payment_page_is_opened(web, url, opens):
    me = sign_in(web)
    web.answers["POST", "/v1/purchase"] = (201, {"url": url}, {})
    opened = []
    me.open_page = opened.append
    if opens:
        me.buy("pass")
    else:
        with pytest.raises(accounts.AccountProblem, match="looked wrong"):
            me.buy("pass")
    assert opened == ([url] if opens else [])


JOB = {"title": "Engineer", "company": "Acme", "url": "https://jobs.example.com/1", "notes": "private", "status": "Interested"}
RID = "3f0c1f5e-3c1b-4c57-9d3b-111111111111"


def test_a_reminder_sends_four_things_only(web):
    me = sign_in(web)
    web.answers["POST", "/v1/reminders"] = (201, {"id": RID, "state": "scheduled"}, {})
    me.remind(RID, JOB, "2027-01-20T09:00", "America/Toronto")
    assert web.calls[-1][2] == {"id": RID, "title": "Engineer at Acme", "url": JOB["url"], "at": "2027-01-20T09:00", "zone": "America/Toronto"}
    me.remind(RID, {**JOB, "url": "javascript:alert(1)", "title": "x" * 500}, "2027-01-21T09:00", "UTC", version=3)
    method, path, body, _ = web.calls[-1]
    assert (method, path, body["url"], len(body["title"]), body["version"]) == ("PUT", f"/v1/reminders/{RID}", None, 160, 3) and "id" not in body


def test_refusals_are_plain_sentences(web):
    me = sign_in(web)
    for code, says in (("not_in_plan", "doesn't include"), ("no_verified_email", "email address you confirmed"), ("time_not_possible", "in the future"), ("<script>", "couldn't do that")):
        web.answers["POST", "/v1/reminders"] = (409, {"code": code, "detail": {}}, {})
        with pytest.raises(accounts.AccountProblem, match=says):
            me.remind(RID, JOB, "x", "y")


def saved(*urls):
    return [{"id": RID[:-1] + str(i), "url": u, "title": f"Job {i}", "saved_at": "2027-01-01T00:00:00+00:00"} for i, u in enumerate(urls)]


def test_a_saved_job_leaves_the_account_only_after_it_is_here(web):
    me, order = sign_in(web), []
    web.answers["GET", "/v1/inbox"] = (200, {"saved": saved("https://a.example/1", "https://a.example/2", "javascript:alert(1)")}, {})

    def keep(job):
        order.append(("kept", job["url"], [c[:2] for c in web.calls if c[0] == "DELETE"]))
        return True
    assert me.collect(keep) == {"added": 2, "known": 0}
    assert order == [("kept", "https://a.example/1", []), ("kept", "https://a.example/2", [("DELETE", f"/v1/inbox/{RID[:-1]}0")])]
    assert [c[1] for c in web.calls if c[0] == "DELETE"] == [f"/v1/inbox/{RID[:-1]}0", f"/v1/inbox/{RID[:-1]}1"], "what this version can't read is left alone"


def test_a_failure_here_leaves_the_job_in_the_account(web):
    me = sign_in(web)
    web.answers["GET", "/v1/inbox"] = (200, {"saved": saved("https://a.example/1")}, {})

    def full(job):
        raise OSError("disk full")
    with pytest.raises(OSError):
        me.collect(full)
    assert not [c for c in web.calls if c[0] == "DELETE"]


def test_after_a_deletion_nothing_comes_back_by_itself(web):
    web.answers["POST", "/v1/account"] = (409, {"code": "account_deleted"}, {})
    me = sign_in(web)
    assert me.status() == {**me.status(), "deleted": True, "signed_in": False} and web.calls[-1] == ("POST", "/v1/account", None, None)
    del web.answers["POST", "/v1/account"]
    me.register(again=True)
    assert web.calls[-1][2] == {"start_again": True} and me.status()["signed_in"]
    web.answers["GET", "/v1/me"] = (403, {"code": "no_account"}, {})
    assert me.status()["deleted"], "deleted on the web meanwhile"


def test_what_the_sign_in_asks_for(web, monkeypatch):
    sign_in(web)
    assert web.asked["resource"] == "https://api.pathfinder.test" and web.asked["scope"] == "openid offline_access"
    monkeypatch.setenv("PATHFINDER_ACCOUNT_RESOURCE", "https://api.example.test")
    sign_in(web)
    assert web.asked["resource"] == "https://api.example.test"


def test_a_fixed_port_for_services_that_need_one(web, monkeypatch):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        monkeypatch.setenv("PATHFINDER_ACCOUNT_PORT", str(port))
        with pytest.raises(accounts.AccountProblem, match="already in use"):
            accounts.Account(open_page=lambda u: None).start_sign_in()
    sign_in(web)
    assert web.asked["redirect_uri"] == f"http://127.0.0.1:{port}/callback"
    for bad in ("x", "99999"):
        monkeypatch.setenv("PATHFINDER_ACCOUNT_PORT", bad)
        with pytest.raises(accounts.AccountProblem):
            accounts.Account(open_page=lambda u: None).start_sign_in()


@pytest.fixture
def app(web, monkeypatch, tmp_path):
    """The app's own routes, signed in, with a tracker in a new folder."""
    from fastapi.testclient import TestClient
    from jobwatcher import server, tracked
    monkeypatch.setattr(server, "use_app_for_edits", lambda cfg: None)
    app = server.create_app("t", schedule=False)
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    tracked.add_job(cfg, "k1", {**JOB, "key": "k1", "open": True})
    sign_in(web, app.state.account)
    from jobwatcher import api_account
    real = api_account.add_job
    monkeypatch.setattr(api_account, "add_job", lambda _, key, job: real(cfg, key, job))
    monkeypatch.setattr(server.Files, "jobs", lambda self, _: tracked.load_jobs(cfg))
    with TestClient(app, headers={"X-Token": "t"}, base_url="http://127.0.0.1") as c:
        yield c, lambda: tracked.load_jobs(cfg)
    app.state.detach()


def test_the_routes_for_reminders(web, app):
    c, _ = app
    web.answers["POST", "/v1/reminders"] = (201, {"id": RID, "state": "scheduled"}, {})
    web.answers["GET", "/v1/reminders"] = (200, {"reminders": [{"id": RID}]}, {})
    good = {"id": RID, "key": "k1", "at": "2027-01-20T09:00", "zone": "UTC"}
    assert c.post("/api/account/reminders", json=good).json()["state"] == "scheduled" and "private" not in str(web.calls)
    assert c.get("/api/account/reminders").json() == {"reminders": [{"id": RID}]}
    for change, status in (({"key": "nope"}, 404), ({"id": "../../v1/me"}, 400), ({"version": "1"}, 400), ({"version": True}, 400)):
        assert c.post("/api/account/reminders", json={**good, **change}).status_code == status, change
    assert c.post("/api/account/reminders/cancel", json={"id": "../me"}).status_code == 400
    assert c.post("/api/account/reminders/cancel", json={"id": RID}).status_code == 200 and web.calls[-1][:2] == ("DELETE", f"/v1/reminders/{RID}")


def test_bringing_in_saved_jobs(web, app):
    c, jobs = app
    web.answers["GET", "/v1/inbox"] = (200, {"saved": saved("https://www.jobs.example.com/1/?utm_source=x", "https://acme.example/jobs?reference=7", "https://acme.example/jobs?reference=8", "https://b.example/#/job/1", "https://b.example/#/job/2", "https://b.example/#apply")}, {})
    assert c.get("/api/account/saved").json() == {"count": 6}
    assert c.post("/api/account/saved/collect").json() == {"added": 5, "known": 1}, "the first is k1 by another link"
    new = [j for k, j in jobs().items() if k.startswith("browser:")]
    assert {j["url"] for j in new} == {"https://acme.example/jobs?reference=7", "https://acme.example/jobs?reference=8", "https://b.example/#/job/1", "https://b.example/#/job/2", "https://b.example/#apply"} and {j["status"] for j in new} == {"Interested"}
    assert jobs()["k1"]["notes"] == "private", "what was here is not touched"
    assert c.post("/api/account/saved/collect").json() == {"added": 0, "known": 6}, "the account forgot to remove them: still no doubles"


def test_redirects_are_not_followed(web):
    me = sign_in(web)
    web.answers["GET", "/v1/me"] = (302, {}, {"Location": "https://evil.example/"})
    with pytest.raises(accounts.AccountProblem):
        me.call("GET", "/v1/me")


def test_tokens_never_reach_the_log_or_the_window(web, caplog):
    from jobwatcher.base import redact
    me = sign_in(web)
    assert "access-token-1" not in redact("Bearer access-token-1") and "refresh-token-1" not in redact("refresh-token-1")
    assert "token-1" not in json.dumps(me.status()) + caplog.text


def test_the_routes_are_off_in_the_stable_app(monkeypatch):
    from fastapi.testclient import TestClient
    from jobwatcher import server
    monkeypatch.setattr(server, "use_app_for_edits", lambda cfg: None)  # it would switch the tracker for every later test
    app = server.create_app("t", schedule=False)
    with TestClient(app, headers={"X-Token": "t"}, base_url="http://127.0.0.1") as c:
        assert c.get("/api/account").json() == {"available": False}
        assert c.post("/api/account/sign-in").status_code == 404 and c.post("/api/account/buy", json={"product": "x"}).status_code == 404
    app.state.detach()
