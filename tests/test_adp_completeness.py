import datetime as dt

import pytest

from jobwatcher import systems
from jobwatcher.store import PostingStore


def page(count, total=None, offset=0):
    return {"jobRequisitions": [{"itemID": str(offset + i), "requisitionTitle": "Developer"} for i in range(count)],
            "meta": {"totalNumber": total}}


@pytest.mark.parametrize(("pages", "complete"), [
    ([page(0, 0)], True),
    ([page(100, "101"), page(1, "101", 100)], True),
    ([page(100), page(0)], False),
    ([page(100, "unknown"), page(1, 101, 100)], False),
    ([page(100, 101), None], False),
    ([page(100, 102), page(0, 102)], False),
    ([page(100, 101), page(1, 99, 100)], False),
    ([page(100, 101), page(1, 101)], False),
    ([page(100, 1_001, offset=i * 100) for i in range(10)], False),
])
def test_adp_closes_missing_jobs_only_after_complete_pagination(tmp_path, monkeypatch, pages, complete):
    responses = iter(pages)
    monkeypatch.setattr(systems, "get_json", lambda *args: next(responses))
    fetched = systems.adp("https://workforcenow.adp.com/example", "fixture", "cc", "en")
    assert fetched["complete"] is complete

    store = PostingStore(tmp_path / "postings.db")
    try:
        now = dt.datetime.now(dt.timezone.utc)
        store.save_board("board", "Company", "adp", [{"key": "older", "title": "Developer",
                         "url": "https://example.com/job"}], now - dt.timedelta(days=1), True, False)
        store.save_board("board", "Company", "adp", fetched["jobs"], now, fetched["complete"], False)
        assert store.status_of(["older"]) == {"older": not complete}
    finally:
        store.close()
