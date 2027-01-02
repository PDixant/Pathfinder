"""The Outreach screen: contacts, drafts written with Claude, .eml and Gmail drafts, follow-ups.

It reuses outreach.py (Hunter, contact ranking, the writing rules, building messages), so the
app and `python outreach.py` behave the same. Drafts are kept in postings.db. Nothing is ever
sent: you send each email from your own mail app.
"""
from __future__ import annotations

import base64
import calendar
import imaplib
import math
import ssl
import subprocess
import threading

from .base import *  # noqa: F401,F403
from . import ai, contacts
from .keys import open_verified_imap
from .tracked import Meter, saved_state, connect, load_jobs, edit_job, update_job

EXECUTIVE = re.compile(r"\b(ceo|cto|cfo|coo|cio|cpo|cmo|chief|co-?founder|founder|president|chair(man|woman)?|"
                       r"board|vp|vice president|svp|evp|general manager|managing director)\b|talent intelligence", re.I)
WAITING = ("Email", "Prepared", "No contact")
LOOKING = set()  # companies being looked up now or next, so Jobs can show it
LOOKUP = threading.Lock()  # one Hunter lookup at a time, so two never spend a credit on the same company


class OutreachProblem(Exception):
    """Something the person can fix; the message says how."""


def _out():
    import outreach  # the top-level outreach.py
    return outreach


# ----------------------------------------------------------------- reading
def _rows(cfg):
    from .companies import load_company_rows
    return {r["company"]: r for r in load_company_rows(cfg)}


def _text_of(cfg, key):
    db = connect(cfg)
    try:
        row = db.execute("SELECT text FROM postings WHERE key=?", (key,)).fetchone()
    except sqlite3.Error:
        return ""
    finally:
        db.close()
    return zlib.decompress(row[0]).decode("utf-8") if row and row[0] else ""


def drafts(cfg, company=None):
    db = connect(cfg)
    try:
        sql, args = "SELECT * FROM drafts", ()
        if company:
            sql, args = sql + " WHERE company=?", (company,)
        return [{**dict(r), "job_keys": json.loads(r["job_keys"] or "[]")} for r in db.execute(sql + " ORDER BY id", args)]
    finally:
        db.close()


def _cache():
    return load_json(_out().CACHE_PATH, {})


def _cache_key(row, jd_text):
    domain = _out().domain_for(row, jd_text)
    return (domain or "company:" + row["company"]).lower(), domain


def people(emails):
    """Everyone Hunter found, with what kind of contact they are and whether they're an executive."""
    out = []
    for e in emails:
        address = (e.get("value") or "").strip()
        status = (e.get("verification") or {}).get("status")
        if not address or status == "invalid":
            continue
        position = e.get("position") or e.get("position_raw") or ""
        name = " ".join(x for x in (e.get("first_name"), e.get("last_name")) if x)
        o = _out()
        kind = ("recruiter" if o.RECRUITER.search(position) else "engineering leader" if o.LEADER.search(position)
                else "founder" if o.FOUNDER.search(position)
                else "team inbox" if e.get("type") == "generic" or not name else "other")
        out.append({"name": name or address.split("@")[0], "position": position, "email": address, "kind": kind,
                    "executive": bool(EXECUTIVE.search(position)), "confidence": e.get("confidence") or 0,
                    "verification": status or "not checked", "linkedin": e.get("linkedin") or ""})
    return out


def suggested(emails, wanted):
    """The default picks: the usual ranking, leaving executives out unless nobody else is found."""
    o = _out()
    regular = [e for e in emails if not EXECUTIVE.search(e.get("position") or e.get("position_raw") or "")]
    picks = o.rank_contacts(regular, wanted) or o.rank_contacts(emails, wanted)
    return [p["email"] for p in picks]


def _skipped_role(job):
    """A role you marked Skipped. It stays out of the outreach queue until you ask for it."""
    return (job.get("status") or "").casefold() == "skipped"


def overview(cfg, include_skipped=False):
    """Every company with outreach to do, grouped by stage, newest work first.

    Skipped roles are left out unless include_skipped is set. Returns (companies, skipped_roles).
    skipped_roles counts every skipped role that would otherwise be in the queue, so the screen can
    offer Show skipped even when those companies are absent.
    """
    now = dt.datetime.now(dt.timezone.utc)
    jobs = load_jobs(cfg)
    rows = _rows(cfg)
    cache, known = _cache(), looked_up(cfg)
    days = int(cfg["outreach"]["follow_up_after_days"])
    wanted = int(cfg["outreach"]["contacts_per_company"])
    by_company = {}
    skipped_at = {}
    for d in drafts(cfg):
        by_company.setdefault(d["company"], {"drafts": [], "jobs": {}})["drafts"].append(d)
    for j in jobs.values():
        o = j.get("outreach") or ""
        if not (o and (o in WAITING or o in ("Sent", "Follow-up", "Replied") or j["company"] in by_company)):
            continue
        if _skipped_role(j):
            skipped_at[j["company"]] = skipped_at.get(j["company"], 0) + 1
            if not include_skipped:
                continue
        by_company.setdefault(j["company"], {"drafts": [], "jobs": {}})["jobs"][j["key"]] = j
    out = []
    for company, item in by_company.items():
        js = list(item["jobs"].values())
        if not js and not item["drafts"]:
            continue
        sent = [j for j in js if j.get("outreach") == "Sent"]
        due = [j for j in sent if not j.get("outreach_followup") and parse_date(j.get("outreach_sent"))
               and now - parse_date(j["outreach_sent"]) >= dt.timedelta(days=days)]
        open_drafts = [d for d in item["drafts"] if d["status"] in ("draft", "opened")]
        if any(j.get("outreach") == "Replied" for j in js) and not open_drafts:
            stage = "replied"
        elif open_drafts:
            stage = "drafts"
        elif due:
            stage = "follow_up"
        elif any(j.get("outreach") in WAITING for j in js):
            stage = "to_write"
        else:
            stage = "sent"
        row = rows.get(company, {"company": company})
        jd = _text_of(cfg, js[0]["key"]) if js else ""
        key, domain = _cache_key(row, jd)
        hit = known.get(company) or cache.get(key)
        contacts = None
        if _fresh(hit, now):
            contacts = {"people": people(hit.get("emails") or []), "suggested": suggested(hit.get("emails") or [], wanted),
                        "domain": hit.get("domain") or domain, "pattern": hit.get("pattern"), "fetched": hit["fetched"],
                        "error": hit.get("error")}
        out.append({
            "company": company, "stage": stage, "domain": domain, "contacts": contacts,
            "linkedin": _out().linkedin_links(company),
            "jobs": sorted(({k: j.get(k) for k in ("key", "title", "url", "status", "outreach", "posted", "region",
                                                   "outreach_sent", "applied")} for j in js),
                           key=lambda j: j.get("posted") or "", reverse=True),
            "drafts": item["drafts"], "follow_up_due": [j["key"] for j in due], "skipped": skipped_at.get(company, 0),
            "updated": max([d["updated"] or "" for d in item["drafts"]] + [j.get("outreach_sent") or "" for j in js] + [""])})
    order = {"follow_up": 0, "to_write": 1, "drafts": 2, "sent": 3, "replied": 4}
    out.sort(key=lambda c: (order[c["stage"]], c["company"].lower()))
    return out, sum(skipped_at.values())


# ----------------------------------------------------------------- contacts
def find_contacts(cfg, company, auto=False):
    """Ask Hunter for people at the company (one credit, then cached for 60 days). auto marks a
    lookup made after a run, which is what the daily share counts."""
    LOOKING.add(company)
    try:
        with LOOKUP:
            return _find_contacts(cfg, company, auto)
    finally:
        LOOKING.discard(company)


def _find_contacts(cfg, company, auto):
    o = _out()
    key_value = os.environ.get("HUNTER_API_KEY", "").strip()
    if not key_value:
        raise OutreachProblem("Add your Hunter key in Settings, under Connections then Keys and accounts, to find contacts.")
    now = dt.datetime.now(dt.timezone.utc)
    jobs = [j for j in load_jobs(cfg).values() if j["company"] == company]
    cache = _cache()
    domain = website_of(cfg, company)
    key = (domain or "company:" + company).lower()
    state = saved_state(STATE_PATH)
    hunter = o.Hunter(key_value, state, float(cfg["outreach"]["monthly_hunter_credit_limit"]), now, Meter("hunter"))
    try:
        body = hunter.domain_search(domain=domain, company=None if domain else company,
                                    departments=cfg["outreach"]["departments"])
        if (not body.get("emails") and cfg["outreach"]["departments"] and not body.get("error")
                and hunter.others_worth_a_credit(domain, None if domain else company)):
            pattern = body.get("pattern")
            body = hunter.domain_search(domain=domain, company=None if domain else company)
            body["pattern"] = body.get("pattern") or pattern
    except o.OutreachError as exc:
        raise OutreachProblem(f"Hunter: {exc}") from None
    finally:
        _save_hunter_usage(hunter)
    cache[key] = {"fetched": now.isoformat(), "domain": body.get("domain") or domain,
                  "organization": body.get("organization"), "pattern": body.get("pattern"),
                  "emails": body.get("emails") or [], "error": body.get("error"),
                  "company": company, "by_name": not domain, "auto": auto}
    o.OUT.mkdir(parents=True, exist_ok=True)
    save_json(o.CACHE_PATH, cache)
    if not cache[key]["emails"]:
        for j in jobs:
            if j.get("outreach") == "Email":
                update_job(cfg, j["key"], {"outreach": "No contact"})
    return cache[key]


# ----------------------------------------------------------------- without spending a credit
def _company_texts(cfg, company, first=None):
    """This company's tracked postings, the one you're looking at first."""
    keys = [k for k, j in load_jobs(cfg).items() if j["company"] == company]
    keys.sort(key=lambda k: k != first)
    return [_text_of(cfg, k) for k in keys[:40]]


def website_of(cfg, company, texts=None):
    """The company's domain: the one you typed, else its website or careers page in the company list,
    else its own domain in its postings. None: not known."""
    db = connect(cfg)
    try:
        row = db.execute("SELECT domain FROM my_websites WHERE company=?", (company,)).fetchone()
    finally:
        db.close()
    if row:
        return row["domain"]
    listed = _out().domain_for(_rows(cfg).get(company, {"company": company}), "")
    if listed and not contacts.careers_only(listed, company):
        return listed
    for text in _company_texts(cfg, company) if texts is None else texts:
        domain = contacts.domain_in(text, company)
        if domain:
            return domain
    return None


def set_website(cfg, company, value):
    domain = contacts.clean_domain(value)
    if not domain:
        raise OutreachProblem("That doesn't look like a website. Type it like acme.com.")
    db = connect(cfg)
    try:
        with db:
            db.execute("INSERT INTO my_websites (company, domain) VALUES (?, ?) ON CONFLICT(company) DO UPDATE SET "
                       "domain=excluded.domain", (company, domain))
    finally:
        db.close()
    return domain


def my_contacts(cfg):
    """company -> the people you added there yourself, newest first."""
    db = connect(cfg)
    try:
        rows = db.execute("SELECT * FROM my_contacts ORDER BY added DESC").fetchall()
    finally:
        db.close()
    out = {}
    for r in rows:
        out.setdefault(r["company"], []).append({
            "name": r["name"], "position": r["position"], "email": r["email"], "kind": r["kind"], "executive": False,
            "confidence": 0, "verification": r["verification"], "linkedin": "", "source": "you"})
    return out


def merge_people(mine, posted, hit):
    """Everyone to write to at a company, one entry for each address, best first: people you added,
    people named in a posting, whoever Hunter suggests, then shared inboxes and the rest."""
    found = [{**p, "source": "hunter"} for p in people((hit or {}).get("emails") or [])]
    picks = suggested((hit or {}).get("emails") or [], 2)
    posted = [contacts.from_posting(a) for a in posted]

    def place(p):
        if p["verification"] == "invalid":
            return 9
        if p["source"] == "you":
            return 0
        lowered = [x.lower() for x in picks]
        if p["email"].lower() in lowered:
            return 2 + lowered.index(p["email"].lower())
        if p["source"] == "posting":
            return 1 if p["kind"] != "team inbox" else 5
        return 6
    out = {}
    for p in [*mine, *found, *posted]:
        out.setdefault(p["email"].lower(), p)
    return sorted(out.values(), key=place)


def _trusted_default(p):
    if p["verification"] == "invalid":
        return False
    if p["source"] == "you" or p["verification"] == "valid":
        return True
    if p["source"] == "posting":
        return False  # named in a posting: pick the address yourself before a draft goes out
    if p["source"] == "hunter" and p["kind"] in ("other", "team inbox"):
        return False
    return p["source"] == "hunter"


def best_person(everyone):
    """The one the Jobs table offers, or None. Hunter's also-rans aren't offered without you choosing."""
    for p in everyone:
        if _trusted_default(p):
            return p
    return None


def _resume_attach_allowed(person, resume):
    if not resume.exists():
        return False
    if person.get("source") == "you" or person.get("verification") == "valid":
        return True
    return False


def card(everyone, hit):
    """What the Jobs table shows for a match. None: nobody known yet, and Hunter hasn't been asked."""
    best = best_person(everyone)
    if not best:
        return {"state": "none"} if hit is not None else None
    return {"state": "found", "by_name": best["source"] == "hunter" and bool((hit or {}).get("by_name")),
            "looked_up": hit is not None,
            **{k: best[k] for k in ("name", "position", "email", "kind", "verification", "executive", "source")}}


def people_at(cfg, company, key=None):
    """(everyone to write to, Hunter's answer or None, the company's domain or None)."""
    texts = _company_texts(cfg, company, key)
    posted = [a for t in texts for a in contacts.posting_emails(t)]
    hit = looked_up(cfg).get(company)
    domain = website_of(cfg, company, texts) or (hit or {}).get("domain")
    return merge_people(my_contacts(cfg).get(company, []), posted, hit), hit, domain


def guess_addresses(cfg, key, name):
    """The likely addresses of someone whose name you found yourself, for example on LinkedIn."""
    company = load_jobs(cfg)[key]["company"]
    everyone, hit, domain = people_at(cfg, company, key)
    own = [p for p in everyone if domain and p["email"].lower().endswith("@" + domain) and p["verification"] != "invalid"
           and (p["source"] != "you" or p["verification"] == "valid")]
    pattern = (hit or {}).get("pattern") or contacts.format_of(own)
    return {"domain": domain, "addresses": contacts.guesses(name, domain, pattern)}


def add_person(cfg, key, name, position, address):
    """Keep a person you found yourself. The address is one Pathfinder worked out, or one you typed."""
    company = load_jobs(cfg)[key]["company"]
    name, address = " ".join((name or "").split())[:120], (address or "").strip().lower()
    if not name:
        raise OutreachProblem("Type the person's name.")
    if not contacts.EMAIL.fullmatch(address):
        raise OutreachProblem("That isn't an email address.")
    position = " ".join((position or "").split())[:120]
    o = _out()
    kind = ("recruiter" if o.RECRUITER.search(position) else "engineering leader" if o.LEADER.search(position)
            else "founder" if o.FOUNDER.search(position) else "added by you")
    db = connect(cfg)
    try:
        with db:
            db.execute("INSERT INTO my_contacts (company, email, name, position, kind, verification, added) VALUES (?,?,?,?,?,?,?) "
                       "ON CONFLICT(company, email) DO UPDATE SET name=excluded.name, position=excluded.position, "
                       "kind=excluded.kind, added=excluded.added",
                       (company, address, name, position, kind, "not checked", dt.datetime.now(dt.timezone.utc).isoformat()))
    finally:
        db.close()


def remove_person(cfg, key, address):
    db = connect(cfg)
    try:
        with db:
            db.execute("DELETE FROM my_contacts WHERE company=? AND email=?", (load_jobs(cfg)[key]["company"], address.lower()))
    finally:
        db.close()


def check_person(cfg, key, address):
    """Ask Hunter whether an address you added works (half a credit)."""
    company, address = load_jobs(cfg)[key]["company"], address.lower()
    if address not in [p["email"] for p in my_contacts(cfg).get(company, [])]:
        raise OutreachProblem("Add the person first.")
    key_value = os.environ.get("HUNTER_API_KEY", "").strip()
    if not key_value:
        raise OutreachProblem("Add your Hunter key in Settings, under Connections then Keys and accounts, to check an address.")
    o = _out()
    hunter = o.Hunter(key_value, saved_state(STATE_PATH), float(cfg["outreach"]["monthly_hunter_credit_limit"]),
                      dt.datetime.now(dt.timezone.utc), Meter("hunter"))
    try:
        status = hunter.verify(address)
    except o.OutreachError as exc:
        raise OutreachProblem(f"Hunter: {exc}") from None
    finally:
        _save_hunter_usage(hunter)
    if not status:
        raise OutreachProblem("Hunter couldn't check that address. Try again later.")
    db = connect(cfg)
    try:
        with db:
            db.execute("UPDATE my_contacts SET verification=? WHERE company=? AND email=?", (status, company, address))
    finally:
        db.close()
    return status


def _fresh(hit, now):
    return bool(hit) and now - parse_date(hit["fetched"]) < dt.timedelta(days=_out().CACHE_DAYS)


def looked_up(cfg):
    """company name -> what Hunter said about it, for every company looked up in the last 60 days.
    Entries from before companies were noted are found by their domain or name."""
    now = dt.datetime.now(dt.timezone.utc)
    cache = {k: h for k, h in _cache().items() if _fresh(h, now)}
    out = {h["company"]: h for h in sorted(cache.values(), key=lambda h: h["fetched"]) if h.get("company")}
    if any(not h.get("company") for h in cache.values()):
        for company, row in _rows(cfg).items():
            if company not in out:
                hit = cache.get(_cache_key(row, "")[0])
                if hit and not hit.get("company"):
                    out[company] = hit
    return out


def best_contact(hit, wanted=2):
    """The person to write to first, for the Jobs table. None: never looked up."""
    if hit is None:
        return None
    emails = hit.get("emails") or []
    picks = suggested(emails, wanted)
    best = next((p for p in people(emails) if picks and p["email"] == picks[0]), None)
    if not best:
        return {"state": "none"}
    return {"state": "found", "by_name": bool(hit.get("by_name")),
            **{k: best[k] for k in ("name", "position", "email", "kind", "verification", "executive")}}


def daily_share(cfg, now=None):
    """How many credits the lookups after runs may still use today: what's left this month,
    split over the days left in it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    local = now.astimezone()
    used = saved_state(STATE_PATH).get("hunter", {}).get("credits_by_month", {}).get(local.strftime("%Y-%m"), 0)
    left = float(cfg["outreach"]["monthly_hunter_credit_limit"]) - used
    today = sum(1 for h in _cache().values() if h.get("auto") and h.get("emails")
                and parse_date(h["fetched"]).astimezone().date() == local.date())
    days = calendar.monthrange(local.year, local.month)[1] - local.day + 1
    return int(max(0, min(left, math.ceil((left + today) / days) - today)))


AUTO_DAYS = 3  # matches older than this are left for you to look up
AUTO_TRIES = 12  # companies asked about after one run; asking is free when Hunter knows nobody


def find_after_run(cfg, score_of=None, on_each=None):
    """Look up people for your newest matches, best match first, one lookup per company, within
    today's share of your credits. Returns the companies where somebody was found."""
    if not cfg["outreach"]["find_after_runs"] or not os.environ.get("HUNTER_API_KEY", "").strip():
        return []
    now = dt.datetime.now(dt.timezone.utc)
    share, known = daily_share(cfg, now), looked_up(cfg)
    best = {}
    for j in load_jobs(cfg).values():
        found = parse_date(j.get("found"))
        if (j.get("open") and (j.get("status") or "New") in ("New", "Applied") and not j.get("outreach")
                and found and now - found <= dt.timedelta(days=AUTO_DAYS) and j["company"] not in known):
            rank = (score_of(j["key"]) if score_of else 0, j["found"])
            best[j["company"]] = max(best.get(j["company"], rank), rank)
    out, line = [], sorted(best, key=best.get, reverse=True)[:AUTO_TRIES]
    waiting = set()
    try:
        _look_up(cfg, line, share, waiting, out, on_each)
    finally:
        LOOKING.difference_update(waiting)
        if on_each:
            on_each(None)  # whatever was still waiting isn't any more
    if best:
        log.info("Recruiters: found people at %d of %d new companies. %d more lookups today.",
                 len(out), len(best), max(0, share - len(out)))
    return out


def _look_up(cfg, line, share, waiting, out, on_each):
    for i, company in enumerate(line):
        if len(out) >= share:
            break
        LOOKING.difference_update(waiting)  # show the ones today's share still reaches
        waiting.clear()
        waiting.update(line[i:i + share - len(out)])
        LOOKING.update(waiting)
        if on_each:
            on_each(company)
        run = RunLock()
        if not run.acquire():
            break  # a run started: it looks people up again when it finishes
        run.release()  # only a check; holding it would stop you from starting a run
        try:
            hit = find_contacts(cfg, company, auto=True)
        except OutreachProblem as exc:
            log.warning("Recruiters: stopped looking. %s", exc)
            break
        if hit["emails"]:
            out.append(company)


def credits(cfg):
    """What choosing who to look up needs to know: credits left, and a fair number for today."""
    month = dt.datetime.now().strftime("%Y-%m")
    used = saved_state(STATE_PATH).get("hunter", {}).get("credits_by_month", {}).get(month, 0)
    limit = float(cfg["outreach"]["monthly_hunter_credit_limit"])
    return {"key_set": bool(os.environ.get("HUNTER_API_KEY", "").strip()), "left": int(max(0, limit - used)),
            "limit": int(limit), "today": daily_share(cfg), "auto": bool(cfg["outreach"]["find_after_runs"])}


def find_many(cfg, companies, on_each=None):
    """Look up the companies you picked, in your order, until done or Hunter says no. One credit
    each, like looking them up one by one. Returns {asked, found, problem}."""
    waiting, asked, found, problem = set(companies), 0, 0, ""
    LOOKING.update(waiting)
    try:
        for company in companies:
            try:
                hit = looked_up(cfg).get(company) or find_contacts(cfg, company)
            except OutreachProblem as exc:
                problem = str(exc)
                break
            waiting.discard(company)
            LOOKING.discard(company)
            asked += 1
            found += best_contact(hit)["state"] == "found"
            if on_each:
                on_each(company)
    finally:
        LOOKING.difference_update(waiting)
    return {"asked": asked, "found": found, "problem": problem}


def start_drafts(cfg, keys):
    """A starting email to the best person at each picked match's company. One per company, about
    the first match picked there, and none to a person you've a draft for or have written to."""
    jobs = load_jobs(cfg)
    busy = {d["to_email"].lower() for d in drafts(cfg)}
    made, done = [], set()
    for key in keys:
        job = jobs.get(key)
        if not job or job["company"] in done:
            continue
        best = best_person(people_at(cfg, job["company"], key)[0])
        if not best or best["email"].lower() in busy:
            continue
        done.add(job["company"])
        busy.add(best["email"].lower())
        made.append(start_draft(cfg, key, best["email"]))
    return made


def for_job(cfg, key):
    """Everything the Message window needs about one match."""
    job = load_jobs(cfg)[key]
    company = job["company"]
    everyone, hit, domain = people_at(cfg, company, key)
    mine = drafts(cfg, company)
    return {"company": company, "looking": hit is None and company in LOOKING,
            "people": everyone, "domain": domain,
            "contacts": hit and {"domain": hit.get("domain"), "by_name": bool(hit.get("by_name")), "fetched": hit["fetched"],
                                 "error": hit.get("error")},
            "linkedin": _out().linkedin_links(company),
            "drafts": [d for d in mine if d["status"] in ("draft", "opened") and key in d["job_keys"]],
            "written": [{k: d[k] for k in ("to_email", "to_name", "sent", "status")} for d in mine
                        if d["status"] in ("sent", "replied")]}


def start_draft(cfg, key, address):
    """A short starting email for one person about one match, without Claude. It says only what
    Pathfinder knows: the role, whether you applied, and skills from your resume the posting asks for."""
    from .filters import Rules
    from .skills import mentioned
    o = _out()
    job = load_jobs(cfg)[key]
    company = job["company"]
    known = {p["email"].lower(): p for p in people_at(cfg, company, key)[0]}
    person = known.get(address.lower().strip())
    if not person:
        raise OutreachProblem("Pick one of the people found at this company.")
    try:
        name = o.name_from_about(o.load_about_me(cfg))
    except o.OutreachError:
        name = ""
    name = "" if name == "the job seeker" else name
    resume, _tailored = o.resume_for(cfg, company)
    unnamed = person["kind"] == "team inbox" or "@" in person["name"]
    first = "there" if unnamed else person["name"].split()[0]
    title = _tidy(job["title"])
    applied = (job.get("status") or "New") in ("Applied", "Interviewing", "Offer")
    skills = mentioned(Rules(cfg).resume, f"{title}\n{_text_of(cfg, key)}")[:3]
    asks = skills[0] if len(skills) == 1 else f"{', '.join(skills[:-1])} and {skills[-1]}" if skills else ""
    lines = [f"Hi {first},",
             f"I {'applied for' if applied else 'am interested in'} the {title} role at {company}: {job.get('url', '')}"]
    if asks:
        lines.append(f"The posting asks for {asks}, which I work with.")
    lines.append("Could you tell me whether my background looks like a fit, or point me to the right person to ask?"
                 + (" My resume is attached." if resume.exists() else ""))
    lines.append("Thank you," + (f"\n{name}" if name else ""))
    attach = ""
    if _resume_attach_allowed(person, resume):
        attach = resume.relative_to(BASE).as_posix() if BASE in resume.parents else str(resume)
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()
    db = connect(cfg)
    try:
        with db:
            draft_id = db.execute(
                "INSERT INTO drafts (company, job_keys, to_email, to_name, position, kind, subject, body, linkedin_note,"
                " attach, follow_up, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (company, json.dumps([key]), person["email"], person["name"], person["position"], person["kind"],
                 f"{title} at {company}" + (f" - {name}" if name else ""), "\n\n".join(lines), "", attach, 0, "draft",
                 stamp, stamp)).lastrowid
    finally:
        db.close()
    if not job.get("outreach") or job["outreach"] in ("Email", "No contact"):
        update_job(cfg, key, {"outreach": "Prepared", "outreach_prepared": stamp})
    return get_draft(cfg, draft_id)


def _save_hunter_usage(hunter):
    """Hunter credits are counted in job_watcher_state.json, like outreach.py does. Each was noted when it was spent."""
    try:
        hunter.meter.close()
    except OSError as exc:
        log.warning("Couldn't note the Hunter credits used (%s): %s", exc.__class__.__name__, hunter.meter.months)


# ----------------------------------------------------------------- writing with Claude
def _rules(follow_up, name):
    o = _out()
    text = o.FOLLOW_UP_INSTRUCTIONS if follow_up else o.INSTRUCTIONS
    start = text.index("## Rules")
    section = text[start:text.index("\n---", start)]
    return section.replace("{name}", name)


def write_drafts(cfg, company, emails, follow_up=False, key=None):
    """Draft one email per chosen contact with Claude, using your about-me file, your resume and
    the job descriptions, under the same rules your Claude agent follows. Saves them as drafts.
    key: write about this match only, whatever its Outreach says."""
    o = _out()
    try:
        ai._key(cfg)
    except ai.AIProblem as exc:
        raise OutreachProblem(str(exc)) from None
    if not ai.consented(cfg):
        raise OutreachProblem(ai.CONSENT_NEEDED)
    try:
        about = o.load_about_me(cfg)
    except o.OutreachError as exc:
        raise OutreachProblem(str(exc)) from None
    name = o.name_from_about(about)
    now = dt.datetime.now(dt.timezone.utc)
    all_jobs = [j for j in load_jobs(cfg).values() if j["company"] == company]
    if key:
        jobs = [j for j in all_jobs if j["key"] == key]
    elif follow_up:
        jobs = [j for j in all_jobs if j.get("outreach") == "Sent"]
    else:
        jobs = [j for j in all_jobs if j.get("outreach") in WAITING] or all_jobs
    if not jobs:
        raise OutreachProblem(f"No jobs at {company} are marked for outreach.")
    previous = {d["to_email"].lower(): d for d in drafts(cfg, company) if d["status"] in ("sent", "replied")}

    contacts = []
    if follow_up:
        for address in emails:
            d = previous.get(address.lower())
            contacts.append({"email": address, "name": d["to_name"] if d else "", "position": d["position"] if d else "",
                             "kind": d["kind"] if d else ""})
    else:
        row = _rows(cfg).get(company, {"company": company})
        hit = looked_up(cfg).get(company) or _cache().get(_cache_key(row, _text_of(cfg, jobs[0]["key"]))[0]) or {}
        known = {p["email"].lower(): p for p in [*people(hit.get("emails") or []), *people_at(cfg, company, key)[0]]}
        for address in emails:
            contacts.append(known.get(address.lower()) or {"email": address, "name": "", "position": "", "kind": "other"})
        _verify(cfg, contacts, now)
    if not contacts:
        raise OutreachProblem("Pick at least one person to write to.")

    resume, _tailored = o.resume_for(cfg, company)
    job_text = []
    for j in jobs:
        desc = _text_of(cfg, j["key"])[:6000] or "(description not saved; write from the title)"
        job_text.append(f"Job ID: {o.job_id(j)}\nLink: {j.get('url', '')}\n"
                        f"Tracker status: {j.get('status') or 'New'}\nPosted: {(j.get('posted') or '')[:10]}\n"
                        + ai.posting_block(j, desc))
    lines = [f"Write {'a follow-up' if follow_up else 'an email'} to each of these people at {company}:"]
    for c in contacts:
        lines.append(f"- {c.get('name') or 'unknown name'} <{c['email']}>, {c.get('position') or 'role unknown'}"
                     f" ({c.get('kind') or 'contact'})")
        if follow_up and c["email"].lower() in previous:
            p = previous[c["email"].lower()]
            lines.append(f"  Original email, subject \"{p['subject']}\":\n  {p['body']}")
    lines += ["", "## The role(s)", *job_text, "", f"## About {name}", about,
              "", "Return every email with the save_drafts tool. Also write a LinkedIn connection note "
              "(under 300 characters) for each person."]
    content = []
    if resume.exists() and resume.suffix.lower() == ".pdf" and resume.stat().st_size < 4_500_000:
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                       "data": base64.b64encode(resume.read_bytes()).decode()},
                        "title": f"{name}'s resume"})
    content.append({"type": "text", "text": "\n".join(lines)})
    system = (f"You write short, factual recruiting emails for {name}, who reviews and sends every one "
              f"themselves. Follow these rules exactly.\n\n{_rules(follow_up, name)}\n\n{ai.UNTRUSTED}")
    tool = ai.tool_def("save_drafts", "Save the drafted emails.",
                       {"type": "object", "required": ["emails"], "properties": {"emails": {
                           "type": "array", "items": {"type": "object", "required": ["to", "subject", "body", "linkedin_note"],
                                                      "properties": {"to": {"type": "string"}, "subject": {"type": "string"},
                                                                     "body": {"type": "string"},
                                                                     "linkedin_note": {"type": "string"}}}}}})
    payload = {"model": cfg["outreach"].get("model") or "claude-sonnet-5-5", "max_tokens": 4000, "system": system,
               "tools": [tool], "tool_choice": {"type": "auto"},
               "messages": [{"role": "user", "content": content}]}
    try:
        written = ai.request_tool(cfg, payload, timeout=120).get("emails") or []
    except ai.AIProblem as exc:
        raise OutreachProblem(str(exc)) from None

    by_email = {c["email"].lower(): c for c in contacts}
    attach = "" if follow_up or not resume.exists() else (
        resume.relative_to(BASE).as_posix() if BASE in resume.parents else str(resume))
    stamp = now.isoformat()
    made = []
    db = connect(cfg)
    try:
        with db:
            for e in written:
                c = by_email.get(str(e.get("to", "")).lower().strip())
                if not c:
                    continue
                subject = _tidy(e.get("subject", ""))
                if follow_up and not subject.lower().startswith("re:") and c["email"].lower() in previous:
                    subject = "Re: " + previous[c["email"].lower()]["subject"]
                cur = db.execute(
                    "INSERT INTO drafts (company, job_keys, to_email, to_name, position, kind, subject, body,"
                    " linkedin_note, attach, follow_up, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (company, json.dumps([j["key"] for j in jobs]), c["email"], c.get("name", ""), c.get("position", ""),
                     c.get("kind", ""), subject, _tidy(e.get("body", "")), _tidy(e.get("linkedin_note", "")), attach,
                     1 if follow_up else 0, "draft", stamp, stamp))
                made.append(cur.lastrowid)
    finally:
        db.close()
    if not made:
        raise OutreachProblem("Claude didn't return drafts for the people you picked. Try again.")
    if not follow_up:
        for j in jobs:
            if j.get("outreach") in ("Email", "No contact") or (key and not j.get("outreach")):
                update_job(cfg, j["key"], {"outreach": "Prepared", "outreach_prepared": stamp})
    return [d for d in drafts(cfg, company) if d["id"] in made]


def _verify(cfg, contacts, now):
    if not cfg["outreach"]["verify_emails"]:
        return
    todo = [c for c in contacts if c.get("verification") not in ("valid", "invalid") and c.get("kind") != "team inbox"
            and c.get("source") != "posting"]
    key_value = os.environ.get("HUNTER_API_KEY", "").strip()
    if not todo or not key_value:
        return
    o = _out()
    state = saved_state(STATE_PATH)
    hunter = o.Hunter(key_value, state, float(cfg["outreach"]["monthly_hunter_credit_limit"]), now, Meter("hunter"))
    try:
        for c in todo:
            try:
                status = hunter.verify(c["email"])
            except o.OutreachError:
                break
            if status:
                c["verification"] = status
    finally:
        _save_hunter_usage(hunter)
    bad = [c["email"] for c in contacts if c.get("verification") == "invalid"]
    if bad:
        raise OutreachProblem(f"Hunter says these addresses don't work: {', '.join(bad)}. Pick someone else.")


def _tidy(text):
    """The rules ask for no em dashes; take out any that slip through."""
    return re.sub(r"\s*\u2014\s*", ", ", str(text or "")).strip()


# ----------------------------------------------------------------- after writing
def get_draft(cfg, draft_id):
    found = [d for d in drafts(cfg) if d["id"] == draft_id]
    if not found:
        raise KeyError(draft_id)
    return found[0]


def edit_draft(cfg, draft_id, fields):
    get_draft(cfg, draft_id)
    allowed = {k: str(v) for k, v in fields.items() if k in ("subject", "body", "linkedin_note", "to_email", "to_name")}
    if not allowed:
        raise OutreachProblem("Send subject, body or linkedin_note.")
    db = connect(cfg)
    try:
        with db:
            sets = ", ".join(f"{k}=?" for k in allowed)
            db.execute(f"UPDATE drafts SET {sets}, updated=? WHERE id=?",
                       (*allowed.values(), dt.datetime.now(dt.timezone.utc).isoformat(), draft_id))
    finally:
        db.close()
    return get_draft(cfg, draft_id)


def delete_draft(cfg, draft_id):
    get_draft(cfg, draft_id)
    db = connect(cfg)
    try:
        with db:
            db.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
    finally:
        db.close()


def _set_status(cfg, draft_id, status, sent=False):
    db = connect(cfg)
    try:
        with db:
            now = dt.datetime.now(dt.timezone.utc).isoformat()
            db.execute("UPDATE drafts SET status=?, updated=?" + (", sent=?" if sent else "") + " WHERE id=?",
                       (status, now, now, draft_id) if sent else (status, now, draft_id))
    finally:
        db.close()


def _message_fields(cfg, d):
    attachment = _out().approved_resume(cfg, d.get("company", ""), d.get("attach"))
    return {"to": d["to_email"], "to_name": d["to_name"], "subject": d["subject"], "body": d["body"],
            "attach": attachment}


def write_eml(cfg, draft_id):
    """An .eml file that opens as an unsent draft in Outlook, Windows Mail or Thunderbird."""
    o = _out()
    d = get_draft(cfg, draft_id)
    folder = o.OUT / "drafts" / o.slugify(d["company"], 40)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{d['id']:04d}_{o.slugify(d['to_name'] or d['to_email'].split('@')[0], 30)}.eml"
    try:
        path.write_bytes(o.build_message(_message_fields(cfg, d), "", unsent=True).as_bytes())
    except o.OutreachError as exc:
        raise OutreachProblem(str(exc)) from None
    if d["status"] == "draft":
        _set_status(cfg, draft_id, "opened")
    return path


def open_in_mail_app(cfg, draft_id):
    path = write_eml(cfg, draft_id)
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606  (opens with your default mail app)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError as exc:
        raise OutreachProblem(f"Saved {path.name}, but no mail app opened it ({exc}). Open it from {path.parent}.") from None
    return path


def gmail_draft(cfg, draft_id):
    """Put the email in your Gmail Drafts folder, resume attached (needs the Gmail app password)."""
    o = _out()
    d = get_draft(cfg, draft_id)
    address = os.environ.get("GMAIL_ADDRESS", "").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not (address and password):
        raise OutreachProblem("Add your Gmail address and app password in Settings, under Connections then Keys and accounts.")
    server = cfg["outreach"]["imap_server"]
    try:
        msg = o.build_message(_message_fields(cfg, d), address)
    except o.OutreachError as exc:
        raise OutreachProblem(str(exc)) from None
    try:
        imap = open_verified_imap(server, timeout=30)
        imap.login(address, password)
    except ssl.SSLCertVerificationError:
        raise OutreachProblem("Couldn't verify the mail server. No password was sent.") from None
    except (imaplib.IMAP4.error, OSError) as exc:
        raise OutreachProblem(f"Could not sign in to {server} ({exc}). Check the app password.") from None
    try:
        mailbox = o.drafts_mailbox(imap, cfg["outreach"]["drafts_folder"])
        status, _ = imap.append(f'"{mailbox}"', "\\Draft", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        if status != "OK":
            raise OutreachProblem("Gmail refused the draft.")
    except o.OutreachError as exc:
        raise OutreachProblem(str(exc)) from None
    finally:
        try:
            imap.logout()
        except Exception:  # noqa: S110
            pass
    if d["status"] == "draft":
        _set_status(cfg, draft_id, "opened")
    return mailbox


def mark_sent(cfg, draft_id):
    """You sent it: the jobs move to Sent (starting the follow-up clock), or Follow-up for a follow-up."""
    d = get_draft(cfg, draft_id)
    _set_status(cfg, draft_id, "sent", sent=True)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    for key in d["job_keys"]:
        try:
            if d["follow_up"]:
                update_job(cfg, key, {"outreach": "Follow-up", "outreach_followup": now})
            else:
                edit_job(cfg, key, {"outreach": "Sent"})
        except KeyError:
            pass
    return get_draft(cfg, draft_id)


def mark_replied(cfg, company):
    for d in drafts(cfg, company):
        if d["status"] == "sent":
            _set_status(cfg, d["id"], "replied")
    for j in load_jobs(cfg).values():
        if j["company"] == company and j.get("outreach") in ("Sent", "Follow-up", "Prepared"):
            edit_job(cfg, j["key"], {"outreach": "Replied"})


# ----------------------------------------------------------------- without an API key: packets
def packets(cfg):
    o = _out()
    if not o.OUT.exists():
        return []
    return [{"folder": p.relative_to(BASE).as_posix(), "has_emails": (p / "emails.json").exists(),
             "name": p.name} for p in sorted(o.OUT.iterdir(), reverse=True) if p.is_dir() and (p / "INSTRUCTIONS.md").exists()]


def import_packet(cfg, folder):
    """Load the emails.json your Claude agent wrote into the app as drafts."""
    o = _out()
    try:
        candidate = BASE / folder
        path = candidate.resolve(strict=True)
        email_file = path / "emails.json"
        if (candidate.is_symlink() or path.parent != o.OUT.resolve()
                or not (path / "INSTRUCTIONS.md").is_file() or email_file.is_symlink()
                or not email_file.is_file()):
            raise OutreachProblem("Choose a completed outreach packet from Pathfinder's packet list.")
        if email_file.stat().st_size > 2_000_000:
            raise OutreachProblem("That outreach packet is larger than 2 MB.")
        _, emails = o.load_emails(path)
    except o.OutreachError as exc:
        raise OutreachProblem(str(exc)) from None
    except (OSError, ValueError, RuntimeError):
        raise OutreachProblem("Choose a completed outreach packet from Pathfinder's packet list.") from None
    jobs = load_jobs(cfg).values()
    stamp = dt.datetime.now(dt.timezone.utc).isoformat()
    db = connect(cfg)
    try:
        with db:
            for e in emails:
                company = e.get("company") or ""
                keys = [j["key"] for j in jobs if j["company"] == company and j.get("outreach") in (*WAITING, "Sent")]
                try:
                    attach = o.approved_resume(cfg, company, e.get("attach"))
                except o.OutreachError as exc:
                    raise OutreachProblem(str(exc)) from None
                db.execute(
                    "INSERT INTO drafts (company, job_keys, to_email, to_name, subject, body, linkedin_note, attach,"
                    " follow_up, status, created, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (company, json.dumps(keys), e["to"], e.get("to_name", ""), e["subject"], e["body"],
                     e.get("linkedin_note", ""), attach,
                     1 if str(e["subject"]).lower().startswith("re:") else 0, "draft", stamp, stamp))
    finally:
        db.close()
    return len(emails)


__all__ = [n for n in list(globals()) if not n.startswith("__")]
