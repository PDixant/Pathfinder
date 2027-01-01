"""SQLite behavior relevant to repeated scans and reporting."""
from contextlib import closing
import datetime as dt
import json

import pytest

from jobwatcher import analytics, tracked
from jobwatcher.store import PostingStore

NOW = dt.datetime(2026, 11, 1, 12, tzinfo=dt.timezone.utc)


def test_rescan_retains_only_current_decisions_and_rolls_back(tmp_path):
    path = tmp_path / "postings.db"
    with closing(PostingStore(path)) as store:
        def post(key, **fields):
            return dict({"key": key, "title": "Developer", "url": "https://example.test/",
                         "locations": ["Toronto"], "text": "first"}, **fields)

        versions = [post("same"), post("blank", text=" ", locations=[]), post("new-text", text="second"),
                    post("new-date", posted=NOW), post("new-place", locations=["Guelph"]),
                    post("new-title", title="Designer"), post("new-facts", facts={"workplace": "remote"}),
                    post("evicted", text=None), post("restored"), post("old-date", posted=NOW)]
        first = [post(p["key"]) for p in versions]
        first[-1]["posted"] = NOW - dt.timedelta(days=1)
        store.save_board("board", "Fixture", "fixture", first, NOW, True, True)
        with store.db:
            store.db.execute("UPDATE postings SET decision_key='reviewed',decision='skip'")
            store.db.execute("UPDATE postings SET text=NULL, evicted_at='then' WHERE key IN ('evicted','restored')")
        revision = store.revision()
        stamp = NOW + dt.timedelta(hours=1)
        for commit in (False, True):
            assert store.save_board("board", "Fixture", "fixture", versions, stamp, True, False, commit=commit) == 0
            assert store.revision() != revision
            retained = {r[0] for r in store.db.execute("SELECT key FROM postings WHERE decision_key='reviewed'")}
            assert retained == {"same", "blank", "evicted", "old-date"}
            assert store.text_of("blank") == "first"
            assert store.text_of("new-text") == "second"
            assert store.text_of("restored") == "first"
            assert list(map(tuple, store.db.execute("SELECT key,evicted_at FROM postings WHERE evicted_at IS NOT NULL"))) == [
                ("evicted", "then")]
            if not commit:
                store.db.rollback()
                assert store.revision() == revision
                assert store.text_of("new-text") == "first"
        assert all(r[0] == stamp.isoformat() and r[1] == "skip"
                   for r in store.db.execute("SELECT last_seen,decision FROM postings"))


def test_opens_use_first_observation_and_current_status(tmp_path):
    cfg = {"postings_db": str(tmp_path / "p.db")}
    with closing(tracked.connect(cfg)) as db, db:
        db.executemany("INSERT INTO jobs(key,data) VALUES (?,?)",
                       [(k, json.dumps(v)) for k, v in [("a", {}), ("b", {"status": ""}), ("c", {"status": "Old"})]])
        for i, key in enumerate(("a", "b", "unknown", "c", "a")):
            db.execute("INSERT INTO opens(key,at,company,title,place) VALUES (?,?,?,?,?)",
                       (key, (NOW + dt.timedelta(seconds=i)).isoformat(), "Co", str(i), "Jobs"))
        db.execute("INSERT INTO opens(key,at) VALUES ('gone',?)", ((NOW - dt.timedelta(days=40)).isoformat(),))
    report = tracked.opens_report(cfg, now=NOW)
    assert report["opens"] == 5 and report["postings"] == 4
    assert report["by_place"] == {"Jobs": 5} and report["by_company"] == {"Co": 5}
    assert [(r["key"], r["title"]) for r in report["still_new"]] == [("b", "1"), ("a", "0")]
    with closing(tracked.connect(cfg)) as db, db:
        db.execute("UPDATE jobs SET data=? WHERE key='b'", (json.dumps({"status": "Applied"}),))
    assert [r["key"] for r in tracked.opens_report(cfg, now=NOW)["still_new"]] == ["a"]


@pytest.mark.parametrize("count", [1, 501])
def test_posting_days_use_local_time_and_each_occurrence(tmp_path, count):
    with closing(PostingStore(tmp_path / "p.db")) as store:
        stamps = ["2026-11-01T01:15:00-04:00", "2026-11-01T01:15:00-05:00", "invalid", NOW.isoformat()] * count
        store.db.executemany("INSERT INTO postings(key,first_seen,open) VALUES (?,?,?)",
                             ((str(i), s, i % 3 == 0) for i, s in enumerate(stamps)))
        expected = {}
        for stamp in stamps:
            if stamp != "invalid":
                day = dt.datetime.fromisoformat(stamp).astimezone().date().isoformat()
                expected[day] = expected.get(day, 0) + 1
        assert analytics.postings_by_day(store.db, NOW) == expected


def test_rescan_uses_batch_reads_and_one_write_per_posting(tmp_path):
    with closing(PostingStore(tmp_path / "p.db")) as store:
        rows = [dict(key=str(i), title="Role", url="https://example.test/", text="body") for i in range(501)]
        store.save_board("board", "Fixture", "fixture", rows, NOW, True, False)
        statements = []
        store.db.set_trace_callback(lambda sql: statements.append(sql.split()[0]))
        try:
            store.save_board("board", "Fixture", "fixture", rows, NOW + dt.timedelta(days=1), True, False)
        finally:
            store.db.set_trace_callback(None)
        # Allow several reads per batch but no per-posting SELECT or second write.
        assert statements.count("SELECT") < 20
        assert statements.count("UPDATE") == len(rows) + 1  # including the inventory revision
