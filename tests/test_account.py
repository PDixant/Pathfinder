"""The optional account: off unless this is the beta and a service is set, and never in the way of anything else."""
import base64
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from jobwatcher import account as accounts, channel, keys

ME = {"account_id": "a1", "display_name": "Ann", "email": None, "plan": "free", "plan_source": "", "plan_ends_at": None, "features": []}


class Services:
    """A pretend sign-in service and account service in one. Refresh tokens work once, like the real ones."""
    def __init__(self):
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
            do_GET = do_POST = do_PATCH = do_DELETE = answer

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tokens(self):
        self.count += 1
        access, self.refresh = f"access-token-{self.count}", f"refresh-token-{self.count}"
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


def test_signed_out_asks_nobody_anything(web):
    out = accounts.Account().status()
    assert out["available"] and not out["signed_in"] and web.calls == []


# ---------------------------------------------------------------- signing in
def test_signing_in(web):
    me = sign_in(web)
    assert web.asked["code_challenge_method"] == "S256" and web.asked["redirect_uri"].startswith("http://127.0.0.1:") and len(web.asked["state"]) >= 32
    assert web.calls == [("POST", "/v1/account", None, None)]
    assert me.status()["profile"]["display_name"] == "Ann"
    assert web.store.saved == {(keys.SERVICE, accounts.STORED_AS): "refresh-token-1"}, "only the renewing key is kept"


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
    assert me.status()["problem"] and web.store.saved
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


def test_a_summary_sends_the_text_only_and_trying_again_is_the_same_request(web):
    me = sign_in(web)
    web.answers["POST", "/v1/lab/summary"] = (200, {"summary": "short", "charged": True, "rerun": False}, {})
    assert me.summarize("a long posting")["summary"] == me.summarize("a long posting ")["summary"] == "short"
    a, b = web.calls[-2:]
    assert a == b and a[2] == {"text": "a long posting"} and 8 <= len(a[3]) <= 64
    with pytest.raises(accounts.AccountProblem, match="no description"):
        me.summarize("   ")


def test_refusals_are_plain_sentences(web):
    me = sign_in(web)
    web.answers["POST", "/v1/lab/summary"] = (403, {"code": "not_in_plan", "detail": {}}, {})
    with pytest.raises(accounts.AccountProblem, match="doesn't include"):
        me.summarize("text")
    web.answers["POST", "/v1/lab/summary"] = (500, {"code": "<script>"}, {})
    with pytest.raises(accounts.AccountProblem, match="couldn't do that"):
        me.summarize("text")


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
