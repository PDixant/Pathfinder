"""An optional Pathfinder account. Everything else in Pathfinder works without one, offline and signed out.

Nothing here runs, shows or connects unless this copy is Pathfinder Beta and an account service is set, in the environment or in
account_service.json, which only an installed beta has (packaging/beta_account.py). There is no address to fall back on:

    PATHFINDER_ACCOUNT_API      the account service, such as http://127.0.0.1:8080
    PATHFINDER_ACCOUNT_ISSUER   the sign-in service, such as http://127.0.0.1:9100
    PATHFINDER_ACCOUNT_CLIENT   this app's name there (pathfinder-desktop when left out)
    PATHFINDER_ACCOUNT_PORT     only if the sign-in service can't take any port: the one it knows, such as 47823
    PATHFINDER_ACCOUNT_RESOURCE what the sign-in is for, if the account service has another name than RESOURCE below

You sign in on the sign-in service's own page in your browser, so Pathfinder never sees your password. The answer comes back to a
one-time address on this computer, tied to this sign-in with PKCE and a random state (RFC 8252 and RFC 7636). Pathfinder keeps the
key that renews your sign-in in the computer's password store. Without a password store it is kept in memory and gone when you quit.

What an account includes is decided by the account service on every request. This file only shows it, so changing it gives nothing.
"""
from __future__ import annotations

import base64
import hashlib
import html
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from . import channel, keys as keystore
from .base import *  # noqa: F401,F403

STORED_AS = "PATHFINDER_ACCOUNT"
WAIT_SECONDS = 300
WAKING_SECONDS = 180   # how long a silent service may count as starting. After that it counts as out of reach
RETRY_SECONDS = 5
MAX_ANSWER = 1_000_000
RESOURCE = "https://api.pathfinder.test"  # a name both services know, not an address to visit (RFC 8707)
BUILT_IN = Path(__file__).with_name("account_service.json")  # addresses and public names, never a secret
PAGES = ("checkout.stripe.com", "billing.stripe.com")  # the only addresses a purchase may open
SAY = {
    "beta_full": "The beta is full right now. Everything on this computer keeps working.",
    "slow_down": "That was a lot of requests. Try again in a while.",
    "not_in_plan": "Your account doesn't include this.",
    "quota_exhausted": "You've used all of this for now.",
    "account_suspended": "This account is paused. Contact support.",
    "already_included": "Your account already includes this.",
    "cancel_subscription_first": "Cancel your subscription first, then delete the account.",
    "nothing_to_manage": "There is no purchase to manage yet.",
    "payment_page_unavailable": "The payment page isn't available right now. You were not charged.",
    "no_verified_email": "Reminders need an email address you confirmed when you signed in.",
    "time_not_possible": "Choose a time in the future, within two years.",
    "unknown_time_zone": "This computer's time zone isn't one the reminder service knows.",
    "too_many_reminders": "You have 200 reminders waiting. Cancel one first.",
    "reminder_changed": "This reminder changed somewhere else. Look at it again.",
    "no_such_reminder": "That reminder no longer exists.",
}


class AccountProblem(Exception):
    """The message is safe to show."""
    def __init__(self, text, code=""):
        super().__init__(text)
        self.code = code


class SignedOut(AccountProblem):
    def __init__(self, why=""):
        """why: only after a new sign-in that the service turned down, where signing in again changes nothing."""
        super().__init__(f"You signed in, but the account service didn't accept it (reason: {why}). Signing in again won't help until that is fixed."
                         if why else "Sign in again.", "signed_out")


def _set(name):
    """A setting from the environment, or else what this installed beta was built with."""
    if name in os.environ:
        return os.environ[name].strip()
    try:
        value = json.loads(BUILT_IN.read_text(encoding="utf-8")).get(name)
    except (OSError, ValueError, AttributeError):
        return ""
    return value.strip() if isinstance(value, str) else ""


def _service(name):
    """A service address: https anywhere, or http on this computer for development."""
    raw = _set(name).rstrip("/")
    u = urlsplit(raw)
    local = u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")
    if not raw or not (u.scheme == "https" and u.hostname or local) or u.username or u.query or u.fragment:
        return ""
    return raw


def available():
    return bool(channel.BETA and _service("PATHFINDER_ACCOUNT_API") and _service("PATHFINDER_ACCOUNT_ISSUER"))


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class Account:
    """One signed-in person in this running app."""

    def __init__(self, open_page=None):
        self.open_page = open_page or (lambda url: webbrowser.open(url, new=2))
        self.lock = threading.RLock()          # signing in, renewing and signing out take turns
        self.http = requests.Session()
        self.access, self.good_until, self.refresh_memory = "", 0.0, None
        self.discovered = None
        self.pending = None                    # the sign-in going on: {"cancel": Event, "port": int}
        self.problem = ""
        self.why = ""                          # why the service turned down a new sign-in. One of the words in _why, never a value
        self.waking = 0.0                      # since when the service has been starting. A test service sleeps when nobody uses it
        self.known = None                      # what the service last said, to show while it can't be reached. Decides nothing
        self.new = False                       # just signed in, and the service hasn't confirmed the account yet
        self.deleted = False                   # this sign-in's account was deleted, so a new one is made only when asked

    # ------------------------------------------------------------ talking to the services
    def _ask(self, method, url, **kw):
        """Returns (status, JSON). Never follows a redirect: that could carry the sign-in somewhere else."""
        try:
            with self.http.request(method, url, timeout=(5, 40), allow_redirects=False, stream=True, **kw) as r:
                body = r.raw.read(MAX_ANSWER + 1, decode_content=True)
                if len(body) > MAX_ANSWER:
                    raise AccountProblem("The account service sent too much.")
                if r.status_code == 204:
                    return 204, {}
                if "html" in r.headers.get("Content-Type", "") and url.startswith(_service("PATHFINDER_ACCOUNT_API") or "-"):
                    raise requests.ReadTimeout  # the host's own page while the service starts, never an answer of ours
                data = json.loads(body)
                if not isinstance(data, dict) or 300 <= r.status_code < 400:
                    raise ValueError
                return r.status_code, data
        except requests.ReadTimeout:
            raise AccountProblem("The account service is starting. This can take a minute. Everything else in Pathfinder works.", "waking") from None
        except (requests.RequestException, OSError):
            raise AccountProblem("Couldn't reach the account service. Everything else in Pathfinder still works.", "offline") from None
        except ValueError:
            raise AccountProblem("The account service gave an answer Pathfinder can't read.") from None

    def _provider(self):
        if not self.discovered:
            issuer = _service("PATHFINDER_ACCOUNT_ISSUER")
            status, d = self._ask("GET", f"{issuer}/.well-known/openid-configuration")
            same = lambda url: isinstance(url, str) and urlsplit(url)[:2] == urlsplit(issuer)[:2]  # noqa: E731
            if status != 200 or str(d.get("issuer", "")).rstrip("/") != issuer or not same(d.get("authorization_endpoint")) or not same(d.get("token_endpoint")):
                raise AccountProblem("The sign-in service isn't set up correctly.")
            self.discovered = d
        return self.discovered

    @property
    def client_id(self):
        return _set("PATHFINDER_ACCOUNT_CLIENT") or "pathfinder-desktop"

    @property
    def resource(self):
        return _set("PATHFINDER_ACCOUNT_RESOURCE") or RESOURCE

    # ------------------------------------------------------------ the saved sign-in
    def _saved(self):
        if self.refresh_memory is None:
            store = keystore._keyring()
            try:
                self.refresh_memory = (store.get_password(keystore.SERVICE, STORED_AS) if store else "") or ""
            except Exception:
                self.refresh_memory = ""
            remember_secret(self.refresh_memory)
        return self.refresh_memory

    def _save(self, token):
        """Password store or memory. Never a file."""
        self.refresh_memory = token
        store = keystore._keyring()
        if not store:
            return
        try:
            if token:
                store.set_password(keystore.SERVICE, STORED_AS, token)
            else:
                store.delete_password(keystore.SERVICE, STORED_AS)
        except Exception as exc:  # nothing to delete, or the store is locked: it stays in memory for this session
            log.debug("Account sign-in not changed in the password store (%s).", exc.__class__.__name__)

    def signed_in(self):
        return bool(self.access or self._saved())

    def _take(self, answer):
        access, renew = answer.get("access_token"), answer.get("refresh_token")
        if not isinstance(access, str) or not access:
            raise AccountProblem("Sign-in didn't finish.")
        remember_secret(access)
        self.access, self.good_until = access, time.monotonic() + max(0, min(int(answer.get("expires_in") or 0), 3600) - 30)
        if isinstance(renew, str) and renew:
            remember_secret(renew)
            self._save(renew)

    def _token(self):
        with self.lock:
            if self.access and time.monotonic() < self.good_until:
                return self.access
            saved = self._saved()
            if not saved:
                raise SignedOut(self.why)
            status, d = self._ask("POST", self._provider()["token_endpoint"],
                                  data={"grant_type": "refresh_token", "client_id": self.client_id, "refresh_token": saved})
            if status != 200:
                if d.get("error") == "invalid_grant":  # ended on another computer, too old, or used twice
                    self._forget()
                    raise SignedOut
                raise AccountProblem("The sign-in service isn't answering right now.", "offline")
            self._take(d)
            return self.access

    def _forget(self):
        self.access, self.good_until, self.known = "", 0.0, None
        self._save("")

    def call(self, method, path, body=None, key=None):
        """One request to the account service, renewing the sign-in at most once."""
        if not available():
            raise AccountProblem("Accounts aren't available in this copy.", "off")
        for last in (False, True):
            headers = {"Authorization": f"Bearer {self._token()}", **({"Idempotency-Key": key} if key else {})}
            status, d = self._ask(method, _service("PATHFINDER_ACCOUNT_API") + path, json=body, headers=headers)
            if status == 401 and not last:
                with self.lock:
                    self.good_until = 0.0
                continue
            break
        if status < 300:
            return d
        if status == 401:
            with self.lock:
                if self.access:
                    why = self._why()
                    log.warning("Sign-in refused by the account service: %s %s, http 401, reason %s.", method, "/".join(path.split("/")[:3]), why)
                    if self.new:
                        self.why = why
                self._forget()
            raise SignedOut(self.why)
        code = str(d.get("code") or "")
        raise AccountProblem(SAY.get(code, "The account service couldn't do that."), code)

    def _why(self):
        """A guess at why the sign-in was refused, from the parts of our own token that aren't secret. Returns one of these words and
        nothing from the token, which the service checks properly: this is only for the message and the log."""
        try:
            part = self.access.split(".")[1]
            c = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
            if self.resource not in (c["aud"] if isinstance(c["aud"], list) else [c["aud"]]):
                return "audience"    # the sign-in service has no resource indicator for this account service
            if str(c["iss"]).rstrip("/") != _service("PATHFINDER_ACCOUNT_ISSUER"):
                return "issuer"
            if self.client_id not in (c.get("client_id"), c.get("azp")):
                return "client"
            if not 0 < c["exp"] - c["iat"] <= 3600:
                return "lifetime"    # the service takes sign-ins that last an hour at most
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            return "unreadable"
        return "service"             # these parts look right, so the reason is at the account service

    # ------------------------------------------------------------ signing in
    def start_sign_in(self, done=lambda: None):
        """Opens the browser and waits in the background. `done` is called when it worked, failed, or was given up."""
        with self.lock:
            if self.pending:
                self.pending["cancel"].set()
            provider, self.problem, self.deleted, self.why = self._provider(), "", False, ""
            verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
            try:
                server = _Return(state, int(_set("PATHFINDER_ACCOUNT_PORT") or 0))
            except (OSError, ValueError, OverflowError):
                raise AccountProblem("The port for signing in is already in use. Close other sign-in windows and try again.") from None
            mine = self.pending = {"cancel": threading.Event(), "port": server.server_port}
        address = f"http://127.0.0.1:{server.server_port}/callback"
        query = {"response_type": "code", "client_id": self.client_id, "redirect_uri": address, "scope": "openid offline_access", "resource": self.resource, "prompt": "consent", "state": state,
                 "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"}

        def wait():
            problem = ""
            try:
                got = server.wait(mine["cancel"])
                if got and got.get("iss", provider["issuer"]) != provider["issuer"]:
                    raise AccountProblem("The answer came from another sign-in service, so Pathfinder ignored it.")
                if got and "code" in got:
                    status, d = self._ask("POST", provider["token_endpoint"], data={"grant_type": "authorization_code", "client_id": self.client_id,
                                                                                    "code": got["code"], "redirect_uri": address, "code_verifier": verifier})
                    if status != 200:
                        known = ("invalid_request", "invalid_client", "invalid_grant", "unauthorized_client", "invalid_target", "invalid_scope")
                        log.warning("Sign-in refused at the token exchange: http %d, %s.", status, d.get("error") if d.get("error") in known else "other")
                        raise AccountProblem("Sign-in didn't finish. Try again.")
                    with self.lock:
                        if mine["cancel"].is_set():
                            return
                        self._take(d)
                        self.new = True
                    self.register()
                elif got:
                    problem = "Sign-in was cancelled in the browser." if got.get("error") == "access_denied" else "Sign-in didn't finish. Try again."
                elif not mine["cancel"].is_set():
                    problem = "Nobody signed in within five minutes, so Pathfinder stopped waiting."
            except AccountProblem as exc:
                problem = str(exc)
            except Exception as exc:
                log.error("Sign-in failed (%s).", exc.__class__.__name__)
                problem = "Sign-in didn't finish. Try again."
            finally:
                with self.lock:
                    if self.pending is mine:
                        self.pending, self.problem = None, problem
                done()
        threading.Thread(target=wait, name="account-sign-in", daemon=True).start()
        threading.Thread(target=self._wake, name="account-wake", daemon=True).start()
        self.open_page(f"{provider['authorization_endpoint']}?{urlencode(query)}")

    def register(self, again=False):
        """The first time, this makes the account; after that it changes nothing. After a deletion it needs `again`."""
        for left in (2, 1, 0):  # asking twice makes one account, so a service that is still starting can be asked again
            try:
                self.call("POST", "/v1/account", {"start_again": True} if again else None)
                self.deleted = self.new = False
                return
            except AccountProblem as exc:
                if exc.code == "waking" and left:
                    time.sleep(RETRY_SECONDS)
                    continue
                if exc.code != "account_deleted":
                    raise
                self.deleted, self.new = True, False
                return

    def _wake(self):
        """Someone is signing in, so a service that sleeps when nobody uses it may as well start now. The answer doesn't matter."""
        try:
            self.http.request("GET", _service("PATHFINDER_ACCOUNT_API") + "/healthz", timeout=(5, 40), allow_redirects=False).close()
        except requests.RequestException:
            pass

    def cancel_sign_in(self):
        with self.lock:
            if self.pending:
                self.pending["cancel"].set()
                self.pending = None

    def sign_out(self, everywhere=False):
        """Ends the sign-in here even when offline. everywhere: on your other computers too, which needs a connection."""
        if everywhere:
            self.call("POST", "/v1/me/sign-out-everywhere")
        with self.lock:
            saved = self._saved()
            self._forget()
        if saved:
            try:
                end = self._provider().get("revocation_endpoint")
                if isinstance(end, str) and urlsplit(end)[:2] == urlsplit(_service("PATHFINDER_ACCOUNT_ISSUER"))[:2]:
                    self._ask("POST", end, data={"token": saved, "client_id": self.client_id})
            except AccountProblem:
                pass  # signed out here all the same

    # ------------------------------------------------------------ what the account can do
    def status(self):
        """For the screen. Asks the service only when someone is signed in."""
        if not available():
            return {"available": False}
        out = {"available": True, "signing_in": self.pending is not None, "signed_in": False, "problem": self.problem, "keeps": keystore._keyring() is not None}
        if self.signed_in() and self.deleted:
            return {**out, "deleted": True}
        if self.signed_in():
            try:
                if self.new:  # the service was still starting when the sign-in finished
                    self.register()
                    if self.deleted:
                        return {**out, "deleted": True}
                self.known = self.call("GET", "/v1/me")
                self.waking = 0.0
                out.update(signed_in=True, profile=self.known, options=self.call("GET", "/v1/purchase/options").get("options", []))
            except SignedOut as exc:
                out.update(signed_in=False, problem=str(exc))
            except AccountProblem as exc:
                if exc.code == "no_account":  # deleted on another computer or on the web
                    self.deleted = True
                    return {**out, "deleted": True}
                # Still signed in. Only the service is missing, so don't ask for the sign-in again.
                self.waking = (self.waking or time.monotonic()) if exc.code == "waking" else 0.0
                soon = bool(self.waking) and time.monotonic() - self.waking < WAKING_SECONDS  # the screen asks again by itself only this long
                out.update(signed_in=True, offline=exc.code in ("offline", "waking"), waking=soon, problem=str(exc), profile=self.known)
        return out

    def _open_payment(self, answer):
        url = answer.get("url")
        u = urlsplit(url if isinstance(url, str) else "")
        if u.scheme != "https" or u.hostname not in PAGES or u.port or u.username:
            raise AccountProblem("The payment page's address looked wrong, so Pathfinder didn't open it.")
        self.open_page(url)

    def buy(self, product):
        self._open_payment(self.call("POST", "/v1/purchase", {"product": product}, key=f"buy-{secrets.token_hex(12)}"))

    def manage(self):
        self._open_payment(self.call("POST", "/v1/purchase/manage"))

    def delete(self):
        self.call("DELETE", "/v1/me")
        self.sign_out()

    # ------------------------------------------------------------ reminders and jobs saved from the browser
    def reminders(self):
        return self.call("GET", "/v1/reminders").get("reminders", [])

    def remind(self, rid, job, at, zone, version=None):
        """Sends the job's title, company and address and the time, and nothing else. The same id again makes no second reminder."""
        title = " at ".join(x for x in (str(job.get("title") or ""), str(job.get("company") or "")) if x)[:160] or "A job"
        url = str(job.get("url") or "")
        body = {"title": title, "url": url if re.fullmatch(r"https?://[^\s]{1,1990}", url) else None, "at": at, "zone": zone}
        if version is None:
            return self.call("POST", "/v1/reminders", {**body, "id": rid})
        return self.call("PUT", f"/v1/reminders/{rid}", {**body, "version": version})

    def cancel_reminder(self, rid):
        return self.call("DELETE", f"/v1/reminders/{rid}")

    def collect(self, keep):
        """Brings in the jobs saved from the browser. keep(job) returns only once the job is in the tracker on this computer; after
        that it is removed from the account. If anything stops halfway, the rest stays there, and what is here already is not added twice."""
        added = known = 0
        for item in self.call("GET", "/v1/inbox").get("saved", []):
            url, rid = str(item.get("url") or ""), str(item.get("id") or "")
            if not re.fullmatch(r"https?://[^\s]{1,1990}", url) or not re.fullmatch(r"[0-9a-f-]{36}", rid):
                continue  # not something this version understands: leave it where it is
            if keep({"url": url, "title": " ".join(str(item.get("title") or "").split())[:300], "saved_at": str(item.get("saved_at") or "")[:40]}):
                added += 1
            else:
                known += 1
            self.call("DELETE", f"/v1/inbox/{rid}")
        return {"added": added, "known": known}


class _Return(HTTPServer):
    """The one-time address on this computer that the browser comes back to."""
    allow_reuse_address = False

    def __init__(self, state, port=0):
        self.state, self.got = state, None
        super().__init__(("127.0.0.1", port), _ReturnPage)
        self.timeout = 0.5

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(5)  # a connection that says nothing must not hold up the real one
        return conn, addr

    def handle_error(self, request, client_address):
        pass  # a broken connection from the browser; keep waiting

    def wait(self, cancel, seconds=WAIT_SECONDS):
        end = time.monotonic() + seconds
        try:
            while self.got is None and not cancel.is_set() and time.monotonic() < end:
                self.handle_request()
            return self.got
        finally:
            self.server_close()


class _ReturnPage(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items() if len(v) == 1}
        ours = (u.path == "/callback" and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and secrets.compare_digest(q.get("state", "").encode(), self.server.state.encode()) and ("code" in q or "error" in q))
        if ours:
            self.server.got = q
        text = "You can close this page and go back to Pathfinder." if ours else "This page doesn't belong to a sign-in."
        body = f"<!doctype html><meta charset=utf-8><title>Pathfinder</title><p>{html.escape(text)}</p>".encode()
        self.send_response(200 if ours else 400)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", "default-src 'none'"), ("Connection", "close")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # the address holds the sign-in code
