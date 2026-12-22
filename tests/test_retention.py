import csv
import datetime as dt

from jobwatcher.config import load_config
from jobwatcher.signals import posting_history
from jobwatcher.store import PostingStore


def test_five_day_cleanup_keeps_applications_and_fingerprints(tmp_path):
    keep = load_config()["keep_postings_days"]
    assert keep == 5
    store = PostingStore(tmp_path / "postings.db")
    now = dt.datetime(2026, 12, 17, tzinfo=dt.timezone.utc)
    old = now - dt.timedelta(days=6)

    def save(board, keys, time):
        store.save_board(board, "Fixture", "test", [
            {"key": key, "title": key, "url": "https://example.com/job", "text": "Saved description"} for key in keys
        ], time, True, False)

    try:
        save("closed", ["untracked-closed", "tracked-closed"], old - dt.timedelta(days=1))
        save("closed", [], old)
        save("open", ["old-open"], old)
        save("recent", ["recent-open"], now - dt.timedelta(days=1))
        assert store.prune(keep, {"tracked-closed"}, now) == (1, 1)
        assert store.status_of(["untracked-closed", "tracked-closed", "old-open", "recent-open"]) == {
            "tracked-closed": False, "old-open": True, "recent-open": True,
        }
        assert store.text_of("tracked-closed") == store.text_of("recent-open") == "Saved description"
        assert store.text_of("old-open") is None
        save("open", ["old-open"], now)
        assert store.text_of("old-open") is None  # re-reading does not refill an expired description
    finally:
        store.close()


def test_history_reuses_the_oldest_real_date_for_each_title(tmp_path):
    store = PostingStore(tmp_path / "postings.db")
    now = dt.datetime(2027, 1, 21, 12, tzinfo=dt.timezone.utc)
    try:
        rows = [("a", "App Developer", "2026-12-01T04:00:00-05:00"),
                ("b", "App Developer [Req 1]", "2026-12-01T08:00:00Z"),
                ("old", "App Developer", None),
                ("fresh", "App Developer", "2026-12-08T08:01:00Z"),
                ("boundary", "App Developer", "2026-12-08T08:00:00Z"),
                ("unrelated", "Team Manager", "2026-01-01T00:00:00Z")]
        store.db.executemany("INSERT INTO postings (key, company, title, first_seen) VALUES (?, 'Example', ?, ?)", rows)
        history = posting_history(store.db, [
            {"key": key, "title": "App Developer", "company": "Example", "open": key != "fresh"}
            for key in ("fresh", "boundary", "missing")
        ], now)
        assert history["fresh"] == {"reposted": True, "open_days": None, "long_open": False}
        assert history["boundary"] == {"reposted": False, "open_days": 51, "long_open": True}
        assert history["missing"] == {"reposted": False, "open_days": 51, "long_open": True}
    finally:
        store.close()


def test_csv_applies_freshness_to_offset_and_legacy_timestamps(tmp_path):
    store = PostingStore(tmp_path / "postings.db")
    now = dt.datetime(2026, 12, 17, 15, tzinfo=dt.timezone.utc)
    try:
        rows = [("old", "2026-12-17T10:00:00"),
                ("local", "2026-12-17T09:30:00-05:00"),
                ("legacy", "2026-12-17T14:40:00")]
        store.db.executemany("INSERT INTO postings (key, title, first_seen, open) VALUES (?, ?, ?, 1)",
                             [(key, key, first) for key, first in rows])
        target = tmp_path / "all.csv"
        store.export_csv(target, (), hours=1, now=now)
        with target.open(newline="", encoding="utf-8-sig") as file:
            assert {row["Title"] for row in csv.DictReader(file)} == {"local", "legacy"}
        store.export_csv(target, (), hours=0, now=now)
        with target.open(newline="", encoding="utf-8-sig") as file:
            assert {row["Title"] for row in csv.DictReader(file)} == {"old", "local", "legacy"}
    finally:
        store.close()


def test_open_description_budget_preserves_old_text_and_tracked_jobs(tmp_path):
    import zlib
    now = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    body = "A relevant open posting with React and TypeScript"
    size = len(zlib.compress(body.encode()))
    store = PostingStore(tmp_path / "budget.db", keep_days=5, open_text_budget_bytes=size)
    try:
        for key, days in (("old", 10), ("newer", 8), ("tracked", 20)):
            store.save_board(key, "Fixture", "test", [dict(key=key, title=key, url="https://example.test/job", text=body)],
                             now - dt.timedelta(days=days), True, False)
        assert store.text_of("old") == body
        assert store.prune(5, {"tracked"}, now) == (0, 1)
        assert store.text_of("old") is None
        assert store.text_of("newer") == store.text_of("tracked") == body
        assert store.counts() == (3, 3)
    finally:
        store.close()
