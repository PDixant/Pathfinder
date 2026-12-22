"""EXAMPLE ONLY. A synthetic model of the entitlement design in ../03-security-and-entitlements.md.

It is not Pathfinder code, is imported by nothing, opens no network connection and uses invented data.
It exists so the claim "a modified client cannot obtain paid server work" is tested, not asserted.
It does not cover refresh tokens, devices, alert delivery, checkout for passes or the admin site.

    python docs/research/commercialization/evidence/entitlement_model.py
"""
import hashlib
import secrets
import sqlite3
import tempfile
import threading
from pathlib import Path

PLANS = {"free": {}, "pro": {"alerts.away": None, "ai.fit": 300, "ai.tailor": 30, "ai.draft": 60}}
PAYING = {"active", "trialing"}  # past_due is handled by grace_until, see access()
GRACE = 7 * 86400
RESERVATION_TTL = 900
MONTH = 30 * 86400
RERUN_WINDOW = 600  # results are never stored, so a lost answer may be made again once, free, within 10 minutes


class Denied(Exception):
    def __init__(self, status, code):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


class FakeStripe:
    """Stands in for the billing provider. Holds the truth the server refetches."""
    def __init__(self):
        self.subs = {}


class Server:
    """Everything here runs on Pathfinder's server. The client only ever holds an opaque session token."""
    def __init__(self, path, stripe):
        self.path, self.stripe = path, stripe
        self.provider_calls = 0
        self.lock = threading.Lock()
        with self.db() as db:
            db.executescript("""
              CREATE TABLE account(id TEXT PRIMARY KEY, customer TEXT UNIQUE, suspended INT DEFAULT 0);
              CREATE TABLE session(token_hash TEXT PRIMARY KEY, account TEXT, expires REAL, revoked INT DEFAULT 0);
              CREATE TABLE subscription(account TEXT PRIMARY KEY, plan TEXT, status TEXT, period_start REAL,
                                        period_end REAL, grace_until REAL);
              CREATE TABLE grant_(account TEXT, target TEXT, kind TEXT, starts REAL, expires REAL);
              CREATE TABLE ledger(id TEXT PRIMARY KEY, account TEXT, feature TEXT, period REAL, state TEXT, at REAL,
                                  idem TEXT, reruns INT DEFAULT 0, UNIQUE(account, feature, idem));
              CREATE TABLE inbox(event_id TEXT PRIMARY KEY, handled INT DEFAULT 0);
              CREATE TABLE document(id TEXT PRIMARY KEY, account TEXT, body TEXT);""")

    def db(self):
        db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        return db

    # --- identity -------------------------------------------------------------------------------
    def sign_in(self, account, now, ttl=3600):
        token = secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO account(id) VALUES(?)", (account,))
            db.execute("INSERT INTO session VALUES(?,?,?,0)", (hashlib.sha256(token.encode()).hexdigest(), account, now + ttl))
        return token

    def caller(self, db, token, now):
        row = db.execute("SELECT * FROM session WHERE token_hash=?",
                         (hashlib.sha256(str(token).encode()).hexdigest(),)).fetchone()
        if not row or row["revoked"] or row["expires"] <= now:
            raise Denied(401, "unauthenticated")
        return row["account"]

    # --- policy: the one place that decides -------------------------------------------------------
    def access(self, db, account, feature, now):
        """Returns (allowed, limit, period_start). Precedence: suspend, revoke, grant, subscription, plan default."""
        if db.execute("SELECT suspended FROM account WHERE id=?", (account,)).fetchone()["suspended"]:
            return False, 0, 0
        # A grant targets a plan ("pro", from a pass or goodwill) or one feature.
        plans_with = [p for p, features in PLANS.items() if feature in features]
        grants = [g for g in db.execute("SELECT * FROM grant_ WHERE account=? AND starts<=? AND (expires IS NULL OR expires>?)",
                                        (account, now, now)) if g["target"] == feature or g["target"] in plans_with]
        if any(g["kind"] == "revoke" for g in grants):
            return False, 0, 0
        # A paying subscription sets the quota period. Pass and subscription together do not add up.
        sub = db.execute("SELECT * FROM subscription WHERE account=?", (account,)).fetchone()
        paid = bool(sub) and ((sub["status"] in PAYING and sub["period_end"] + GRACE > now)
                              or (sub["status"] == "past_due" and (sub["grace_until"] or 0) > now))
        if paid and feature in PLANS.get(sub["plan"], {}):
            return True, PLANS[sub["plan"]][feature], sub["period_start"]
        live = [g for g in grants if g["kind"] == "grant"]
        if live:  # quota renews every 30 days counted from the start of the grant
            start = min(g["starts"] for g in live)
            return True, PLANS["pro"].get(feature), start + (now - start) // MONTH * MONTH
        return False, 0, 0

    # --- a paid operation -------------------------------------------------------------------------
    def paid_call(self, token, feature, now, idem, claims=None, provider_fails=False, crash=False):
        """claims is whatever the client says about itself (plan, account, usage). It is never read."""
        db = self.db()
        account = self.caller(db, token, now)
        db.execute("BEGIN IMMEDIATE")
        allowed, limit, period = self.access(db, account, feature, now)
        if not allowed:
            db.execute("ROLLBACK")
            raise Denied(403, "entitlement_required")
        seen = db.execute("SELECT * FROM ledger WHERE account=? AND feature=? AND idem=?", (account, feature, idem)).fetchone()
        if seen and seen["state"] == "committed":
            if now - seen["at"] > RERUN_WINDOW or seen["reruns"]:
                db.execute("ROLLBACK")
                raise Denied(409, "already_completed")
            db.execute("UPDATE ledger SET reruns=1 WHERE id=?", (seen["id"],))
            db.execute("COMMIT")
            with self.lock:
                self.provider_calls += 1
            return "rerun, not charged"
        if seen and now - seen["at"] <= RESERVATION_TTL:
            db.execute("ROLLBACK")
            raise Denied(409, "in_progress")
        if seen:  # the worker died before finishing: the unit is free again and the same key may retry
            db.execute("DELETE FROM ledger WHERE id=?", (seen["id"],))
        used = db.execute("SELECT COUNT(*) FROM ledger WHERE account=? AND feature=? AND period=? AND "
                          "(state='committed' OR (state='reserved' AND at>?))",
                          (account, feature, period, now - RESERVATION_TTL)).fetchone()[0]
        if limit is not None and used >= limit:
            db.execute("ROLLBACK")
            raise Denied(429, "quota_exhausted")
        rid = secrets.token_hex(8)
        db.execute("INSERT INTO ledger(id,account,feature,period,state,at,idem) VALUES(?,?,?,?,'reserved',?,?)", (rid, account, feature, period, now, idem))
        db.execute("COMMIT")
        if crash:
            return "process died"
        if provider_fails:
            db.execute("DELETE FROM ledger WHERE id=?", (rid,))
            raise Denied(502, "provider_unavailable")
        with self.lock:
            self.provider_calls += 1  # the money-costing work, reachable only from here
        db.execute("UPDATE ledger SET state='committed' WHERE id=?", (rid,))
        return "done"

    def read_document(self, token, doc, now):
        db = self.db()
        account = self.caller(db, token, now)
        row = db.execute("SELECT body FROM document WHERE id=? AND account=?", (doc, account)).fetchone()
        if not row:
            raise Denied(404, "not_found")
        return row["body"]

    # --- billing events ---------------------------------------------------------------------------
    def webhook(self, event_id, customer, signature_ok, now):
        """The event only says 'look again'. State comes from the provider, so order and repeats do not matter."""
        if not signature_ok:
            raise Denied(400, "bad_signature")
        db = self.db()
        db.execute("BEGIN IMMEDIATE")
        if db.execute("INSERT OR IGNORE INTO inbox(event_id) VALUES(?)", (event_id,)).rowcount == 0:
            db.execute("ROLLBACK")
            return "duplicate"
        self.project(db, customer, now)
        db.execute("UPDATE inbox SET handled=1 WHERE event_id=?", (event_id,))
        db.execute("COMMIT")
        return "handled"

    def project(self, db, customer, now):
        account = db.execute("SELECT id FROM account WHERE customer=?", (customer,)).fetchone()
        sub = self.stripe.subs.get(customer)
        if account and sub:
            old = db.execute("SELECT status, grace_until FROM subscription WHERE account=?", (account["id"],)).fetchone()
            grace = None
            if sub["status"] == "past_due":  # one grace window per lapse; repeat events never extend it
                grace = old["grace_until"] if old and old["status"] == "past_due" else now + GRACE
            db.execute("INSERT OR REPLACE INTO subscription VALUES(?,?,?,?,?,?)",
                       (account["id"], sub["plan"], sub["status"], sub["start"], sub["end"], grace))


def expect(status, call):
    try:
        call()
    except Denied as exc:
        assert exc.status == status, f"wanted {status}, got {exc}"
        return
    raise AssertionError(f"wanted {status}, but the call succeeded")


def main():
    results = []

    def check(name):
        def run(fn):
            with tempfile.TemporaryDirectory() as folder:
                stripe = FakeStripe()
                server = Server(str(Path(folder) / "t.db"), stripe)
                now = 1_000_000.0
                with server.db() as db:
                    for who in ("free", "paid", "other"):
                        db.execute("INSERT INTO account(id, customer) VALUES(?,?)", (who, "cus_" + who))
                    db.execute("INSERT INTO document VALUES('doc1','paid','private')")
                stripe.subs["cus_paid"] = {"plan": "pro", "status": "active", "start": now, "end": now + 30 * 86400}
                server.webhook("evt_seed", "cus_paid", True, now)
                fn(server, stripe, now)
            results.append(name)
            print("PASS", name)
        return run

    @check("A01 modified client claiming Pro on a free account gets no paid work")
    def _(s, stripe, now):
        t = s.sign_in("free", now)
        expect(403, lambda: s.paid_call(t, "ai.fit", now, "a", claims={"plan": "pro", "account": "paid", "used": 0}))
        assert s.provider_calls == 0

    @check("A02 forged, expired and revoked tokens are refused")
    def _(s, stripe, now):
        expect(401, lambda: s.paid_call("made-up", "ai.fit", now, "a"))
        t = s.sign_in("paid", now, ttl=10)
        expect(401, lambda: s.paid_call(t, "ai.fit", now + 11, "a"))
        t = s.sign_in("paid", now)
        s.db().execute("UPDATE session SET revoked=1")
        expect(401, lambda: s.paid_call(t, "ai.fit", now, "a"))
        assert s.provider_calls == 0

    @check("A03 one account cannot read another account's object, or learn that it exists")
    def _(s, stripe, now):
        expect(404, lambda: s.read_document(s.sign_in("other", now), "doc1", now))
        assert s.read_document(s.sign_in("paid", now), "doc1", now) == "private"

    @check("A04 80 parallel calls against a limit of 30 do exactly 30 units of work")
    def _(s, stripe, now):
        t, out = s.sign_in("paid", now), []

        def go(i):
            try:
                out.append(s.paid_call(t, "ai.tailor", now, f"k{i}"))
            except Denied as exc:
                out.append(exc.code)
        threads = [threading.Thread(target=go, args=(i,)) for i in range(80)]
        [x.start() for x in threads]
        [x.join() for x in threads]
        assert s.provider_calls == 30 and out.count("quota_exhausted") == 50, (s.provider_calls, out)

    @check("A05 a retried request is charged once, may be redone once, then stops")
    def _(s, stripe, now):
        t = s.sign_in("paid", now)
        assert s.paid_call(t, "ai.fit", now, "same") == "done"
        assert s.paid_call(t, "ai.fit", now + 5, "same") == "rerun, not charged"
        expect(409, lambda: s.paid_call(t, "ai.fit", now + 6, "same"))
        assert s.db().execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 1

    @check("A06 duplicate, replayed and unsigned billing events change nothing")
    def _(s, stripe, now):
        assert s.webhook("evt_seed", "cus_paid", True, now) == "duplicate"
        expect(400, lambda: s.webhook("evt_forged", "cus_free", False, now))
        expect(403, lambda: s.paid_call(s.sign_in("free", now), "ai.fit", now, "a"))

    @check("A07 an old 'active' event arriving after cancellation does not restore access")
    def _(s, stripe, now):
        stripe.subs["cus_paid"]["status"] = "canceled"
        s.webhook("evt_canceled", "cus_paid", True, now)
        s.webhook("evt_active_but_late", "cus_paid", True, now)
        expect(403, lambda: s.paid_call(s.sign_in("paid", now), "ai.fit", now, "a"))

    @check("A08 past_due keeps access for one grace window that repeat events cannot extend")
    def _(s, stripe, now):
        stripe.subs["cus_paid"]["status"] = "past_due"
        s.webhook("evt_1", "cus_paid", True, now)
        s.webhook("evt_2", "cus_paid", True, now + 6 * 86400)
        t = s.sign_in("paid", now, ttl=GRACE * 2)
        assert s.paid_call(t, "ai.fit", now + 6 * 86400, "a") == "done"
        expect(403, lambda: s.paid_call(t, "ai.fit", now + GRACE + 1, "b"))

    @check("A09 a fake checkout success page changes nothing: only the provider's state does")
    def _(s, stripe, now):
        t = s.sign_in("free", now)  # the client was redirected to /billing/success?session_id=anything
        expect(403, lambda: s.paid_call(t, "ai.fit", now, "a", claims={"checkout": "success"}))

    @check("A10 lost webhooks fail closed after the period ends plus grace")
    def _(s, stripe, now):
        t = s.sign_in("paid", now, ttl=90 * 86400)
        assert s.paid_call(t, "alerts.away", now + 29 * 86400, "a") == "done"
        expect(403, lambda: s.paid_call(t, "alerts.away", now + 38 * 86400, "b"))

    @check("A11 suspension and an explicit revoke beat an active subscription and a grant")
    def _(s, stripe, now):
        t = s.sign_in("paid", now)
        db = s.db()
        db.execute("INSERT INTO grant_ VALUES('paid','ai.fit','grant',0,NULL)")
        db.execute("INSERT INTO grant_ VALUES('paid','ai.fit','revoke',0,NULL)")
        expect(403, lambda: s.paid_call(t, "ai.fit", now, "a"))
        db.execute("UPDATE account SET suspended=1 WHERE id='paid'")
        expect(403, lambda: s.paid_call(t, "alerts.away", now, "a"))

    @check("A12 a failed provider call returns the reserved unit")
    def _(s, stripe, now):
        t = s.sign_in("paid", now)
        for i in range(40):
            expect(502, lambda: s.paid_call(t, "ai.tailor", now, f"f{i}", provider_fails=True))
        assert s.paid_call(t, "ai.tailor", now, "ok") == "done"

    @check("A13 a 90-day pass gets a fresh quota every 30 days and ends by itself")
    def _(s, stripe, now):
        s.db().execute("INSERT INTO grant_ VALUES('free','pro','grant',?,?)", (now, now + 90 * 86400))
        t = s.sign_in("free", now, ttl=200 * 86400)
        for i in range(30):
            s.paid_call(t, "ai.tailor", now, f"m1-{i}")
        expect(429, lambda: s.paid_call(t, "ai.tailor", now + 10 * 86400, "m1-over"))
        assert s.paid_call(t, "ai.tailor", now + 31 * 86400, "m2") == "done"
        expect(403, lambda: s.paid_call(t, "ai.tailor", now + 91 * 86400, "after"))

    @check("A14 a pass bought during a subscription does not double the quota, and takes over when it ends")
    def _(s, stripe, now):
        s.db().execute("INSERT INTO grant_ VALUES('paid','pro','grant',?,?)", (now, now + 90 * 86400))
        t = s.sign_in("paid", now, ttl=200 * 86400)
        for i in range(30):
            s.paid_call(t, "ai.tailor", now, f"a{i}")
        expect(429, lambda: s.paid_call(t, "ai.tailor", now, "over"))
        stripe.subs["cus_paid"]["status"] = "canceled"
        s.webhook("evt_end", "cus_paid", True, now + 40 * 86400)
        assert s.paid_call(t, "ai.tailor", now + 40 * 86400, "later") == "done"

    @check("A15 a crash after reserving does not lose the unit or lock the request key")
    def _(s, stripe, now):
        t = s.sign_in("paid", now)
        s.paid_call(t, "ai.fit", now, "k", crash=True)
        expect(409, lambda: s.paid_call(t, "ai.fit", now + 10, "k"))
        assert s.paid_call(t, "ai.fit", now + RESERVATION_TTL + 1, "k") == "done"
        assert s.db().execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 1

    print(f"{len(results)} of 15 checks passed")
    assert len(results) == 15


if __name__ == "__main__":
    main()
