"""Adapter contracts for the audit items I06 (capped reads keep a continuation), I07 (completeness has to be proved by
the provider's own count, with unique valid records) and N02 (every location is kept).

Each paginated system adapter is driven by a fictional provider built from its request shape. The same scenarios run
against every one: a full read that matches the reported total; a total that changes between pages; a page that fails
mid-read; repeated or unidentifiable records; a read capped by the page budget; and a posting in three cities. A read
counts as complete only in the first scenario, and only a complete read may close postings missing from it.
Nothing here contacts a provider.
"""
import datetime as dt
from types import SimpleNamespace

import pytest

import jobwatcher as jw
from jobwatcher import acquisition, boards, systems
from jobwatcher.store import PostingStore

CITIES = ["Toronto", "Vancouver", "Ottawa"]


def _rows(start, count, prefix="j"):
    return [{"n": f"{prefix}{i}", "cities": CITIES if i == 0 else ["Toronto"]} for i in range(start, start + count)]


# Each provider: how to call the adapter, how it pages, and how one fictional record looks on the wire.
def _adp_record(r):
    return {"itemID": r["n"], "requisitionTitle": "Developer", "requisitionLocations": [
        {"address": {"cityName": c, "countrySubdivisionLevel1": {"codeValue": "ON"}, "country": {"codeValue": "CA"}}}
        for c in r["cities"]]}


def _ukg_record(r):
    return {"Id": r["n"], "Title": "Developer", "Locations": [
        {"Address": {"City": c, "State": {"Code": "ON"}, "Country": {"Name": "Canada"}}} for c in r["cities"]]}


def _phenom_record(r):
    return {"jobId": r["n"], "title": "Developer", "location": r["cities"][0],
            "multi_location": r["cities"][1:]}


def _oracle_record(r):
    return {"Id": r["n"], "Title": "Developer", "PrimaryLocation": r["cities"][0],
            "secondaryLocations": [{"Name": c} for c in r["cities"][1:]]}


def _eightfold_record(r):
    return {"id": r["n"], "name": "Developer", "locations": r["cities"], "job_description": "<p>Build.</p>"}


def _dayforce_record(r):
    return {"jobPostingId": r["n"], "jobTitle": "Developer", "postingLocations": [{"formattedAddress": c} for c in r["cities"]]}


PROVIDERS = {
    # name: (page size, page budget, how a page is asked for, answer envelope, record, call)
    "adp": (100, 10, "get", lambda batch, total: {"jobRequisitions": batch, "meta": {"totalNumber": total}}, _adp_record,
            lambda: systems.adp("https://careers.example.test", "fixture", "cc", "en_US")),
    "ukg": (50, 10, "post", lambda batch, total: {"opportunities": batch, "totalCount": total}, _ukg_record,
            lambda: systems.ukg("https://careers.example.test", "https://recruiting.example.test/F/JobBoard/b")),
    "phenom": (50, 20, "post", lambda batch, total: {"refineSearch": {"totalHits": total, "data": {"jobs": batch}}}, _phenom_record,
               lambda: systems.phenom("https://careers.example.test/", "https://careers.example.test")),
    "oracle": (200, 5, "get", lambda batch, total: {"items": [{"requisitionList": batch, "TotalJobsCount": total}]}, _oracle_record,
               lambda: systems.oracle("https://careers.example.test", "fixture.example.test", "en", "CX")),
    "eightfold": (100, 10, "get", lambda batch, total: {"positions": batch, "count": total}, _eightfold_record,
                  lambda: systems.eightfold("https://careers.example.test", "https://fixture.example.test", "fixture.test")),
    "dayforce": (25, 20, "dayforce", lambda batch, total: {"jobPostings": batch, "maxCount": total}, _dayforce_record,
                 lambda: systems.dayforce("https://jobs.example.test/fx", "https://jobs.example.test/fx", "fx", "CANDIDATEPORTAL")),
}


def _offset(name, method, args, kwargs):
    """The offset each provider asks for, from its own request shape."""
    if name == "adp":
        return (args[1] if len(args) > 1 else kwargs.get("params") or {}).get("$skip", 0)
    if name == "ukg":
        return args[1]["opportunitySearch"]["Skip"]
    if name == "phenom":
        return args[1]["from"]
    if name == "oracle":
        finder = (args[1] if len(args) > 1 else {})["finder"]
        return int(finder.split("offset=")[1].split(",")[0])
    if name == "eightfold":
        return (args[1] if len(args) > 1 else {})["start"]
    if name == "dayforce":
        return kwargs["json"]["paginationStart"]
    raise AssertionError(name)


class Provider:
    """A fictional provider serving `rows`, reporting `total` (a function of the page number), optionally failing or
    repeating a record on one page."""
    def __init__(self, name, rows, total=None, fail_page=None, repeat_page=None, nameless_page=None):
        self.name, self.rows = name, rows
        self.size, _, self.how, self.envelope, self.record, self.call = PROVIDERS[name]
        self.total = total or (lambda page: len(rows))
        self.fail_page, self.repeat_page, self.nameless_page = fail_page, repeat_page, nameless_page
        self.pages = 0

    def answer(self, offset):
        page = self.pages
        self.pages += 1
        if page == self.fail_page:
            return None
        batch = [self.record(r) for r in self.rows[offset:offset + self.size]]
        if page == self.repeat_page and batch:
            batch[-1] = dict(batch[0])
        if page == self.nameless_page and batch:
            batch[-1] = {k: v for k, v in batch[-1].items() if k not in ("itemID", "Id", "jobId", "id", "jobPostingId")}
        return self.envelope(batch, self.total(page))

    def install(self, monkeypatch):
        def get(*args, **kwargs):
            if "csrf" in str(args[0]):
                return {"csrfToken": "fixture"}
            return self.answer(_offset(self.name, "get", args, kwargs))

        def post(*args, **kwargs):
            return self.answer(_offset(self.name, "post", args, kwargs))

        class Web:
            def post(_, url, **kwargs):
                data = self.answer(_offset(self.name, "dayforce", (url,), kwargs))
                if data is None:
                    return SimpleNamespace(status_code=500, headers={"Content-Type": "text/html"}, json=lambda: None)
                return SimpleNamespace(status_code=200, headers={"Content-Type": "application/json"}, json=lambda: data)
        monkeypatch.setattr(systems, "get_json", get)
        monkeypatch.setattr(systems, "post_json", post)
        monkeypatch.setattr(systems, "session", lambda: Web())
        monkeypatch.setattr(systems.LIMITER, "wait", lambda *a, **k: None)
        monkeypatch.setattr(systems, "unless_stopped", lambda f: f())

    def read(self, progress=None):
        with acquisition.scan_context(progress or {}) as evidence:
            out = self.call()
            return out, evidence


def _two_pages_and_a_bit(name):
    size = PROVIDERS[name][0]
    return _rows(0, size * 2 + 3)


@pytest.mark.parametrize("name", list(PROVIDERS))
def test_full_read_matching_the_reported_total_is_complete_and_keeps_every_city(monkeypatch, name):
    rows = _two_pages_and_a_bit(name)
    site = Provider(name, rows)
    site.install(monkeypatch)
    out, evidence = site.read()
    assert out["complete"] is True, name
    assert len(out["jobs"]) == len(rows) and site.pages == 3
    first = next(j for j in out["jobs"] if j["key"].endswith(":j0") or j["key"].endswith("j0"))
    for city in CITIES:  # N02: all three cities reach the rules
        assert any(city in place for place in first["locations"]), (name, first["locations"])


@pytest.mark.parametrize("name", list(PROVIDERS))
@pytest.mark.parametrize("trouble", ["total changes", "page fails", "repeated record", "record without an id"])
def test_reads_that_cannot_prove_the_whole_list_are_not_complete(monkeypatch, name, trouble):
    rows = _two_pages_and_a_bit(name)
    kwargs = {"total changes": {"total": lambda page: len(rows) + (page == 1)},
              "page fails": {"fail_page": 1},
              "repeated record": {"repeat_page": 1},
              "record without an id": {"nameless_page": 1}}[trouble]
    site = Provider(name, rows, **kwargs)
    site.install(monkeypatch)
    out, _ = site.read()
    assert out is not None and out["complete"] is False, (name, trouble)
    assert out["jobs"], (name, trouble)  # what was read is still kept


@pytest.mark.parametrize("name", list(PROVIDERS))
def test_a_capped_read_keeps_a_continuation_and_the_next_read_resumes_without_closing(monkeypatch, name):
    """I06: more jobs than the page budget allows: the read is not complete, keeps a cursor, and the next read starts
    from it. A resumed read never authorizes closure, even when it reaches the end."""
    size, budget = PROVIDERS[name][:2]
    rows = _rows(0, size * budget + 7)
    monkeypatch.setitem(jw.SETTINGS, "hard_max_pages", 100)
    site = Provider(name, rows)
    site.install(monkeypatch)
    first, evidence = site.read()
    assert first["complete"] is False and evidence.continuation, name
    assert site.pages == budget
    progress = dict(evidence.progress)
    second, _ = site.read(progress)
    assert second["complete"] is False, name
    keys = {j["key"] for j in first["jobs"]} | {j["key"] for j in second["jobs"]}
    assert len(keys) == len(rows), (name, len(keys))  # between them, every job was read


def test_only_a_complete_read_closes_missing_postings(tmp_path):
    store = PostingStore(tmp_path / "p.db")
    now = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
    try:
        old = [{"key": "fx:gone", "title": "Developer", "url": "https://example.test/gone", "locations": ["Toronto"]}]
        store.save_board("fx:board", "Fixture", "adp", old, now - dt.timedelta(days=1), True, False)
        here = [{"key": "fx:here", "title": "Developer", "url": "https://example.test/here", "locations": ["Toronto"]}]
        store.save_board("fx:board", "Fixture", "adp", here, now, False, False)  # partial: proves nothing
        assert store.status_of(["fx:gone"]) == {"fx:gone": True}
        assert store.db.execute("SELECT availability FROM postings WHERE key='fx:gone'").fetchone()[0] == "unverified"
        store.save_board("fx:board", "Fixture", "adp", here, now + dt.timedelta(hours=1), True, False)  # complete
        assert store.status_of(["fx:gone"]) == {"fx:gone": False}
    finally:
        store.close()


@pytest.mark.parametrize(("data", "complete"), [
    ({"jobs": [{"id": 1}, {"id": 2}], "meta": {"total": 2}}, True),
    ({"jobs": [{"id": 1}, {"id": 2}], "meta": {"total": 3}}, False),     # the provider says one is missing
    ({"jobs": [{"id": 1}, {"id": 1}], "meta": {"total": 2}}, False),     # repeated record
    ({"jobs": [{"id": 1}, {"title": "no id"}]}, False),                  # unidentifiable record
    ({"jobs": [{"id": 1}], "meta": {"next": "/page/2"}}, False),         # there is another page
    ({"jobs": [{"id": 1}], "pagination": {"has_more": True}}, False),
])
def test_single_response_boards_prove_their_list_before_closing(data, complete):
    """I07 for the full-list endpoints (Greenhouse, Lever and the rest share _validated_list)."""
    rows, ok = boards._validated_list(data, "jobs", lambda j: j.get("id"))
    assert ok is complete
    assert len(rows) == len({r["id"] for r in rows if "id" in r})
