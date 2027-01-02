"""Search evidence is local to one response, including aliases and reposts."""
from contextlib import closing
import sqlite3

from jobwatcher import found


def test_no_posting_reads_without_a_job_link():
    with closing(sqlite3.connect(":memory:")) as db:
        # No postings table. Even a board URL has no posting to look up.
        hits = [{"url": "https://jobs.lever.co/acme"}, {"url": "https://example.com"}]
        history = [{"searches": [{"results": hits}]}]
        result = found.found_on_google(history, db, {}, [], {}, None, None)
        assert [r["kind"] for r in result] == ["unread", "unread"]


def test_board_index_is_lazy_and_response_scoped(monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        db.executemany("INSERT INTO postings(board,key,open) VALUES (?,?,?)", [
            ("workday:Acme", "/job/Engineer_R1", 0),
            ("workday:acme", "/job/Engineer_R1-2", 1),
            ("workday:acme", "/job/Other_R2", 1),
            ("workday:elsewhere", "/job/Other_R2", 1)])
        queries, keys = [], []
        db.set_trace_callback(queries.append)
        normalize = found._workday_id
        monkeypatch.setattr(found, "_workday_id", lambda key: keys.append(key) or normalize(key))
        board = found.board_key("workday", "Acme")
        saved = found.Saved(db)
        assert saved.find(board, "engineer_r1")["open"]
        assert saved.find(board, "other_r2")["open"]
        assert saved.find(board, "missing") is None
        assert len(queries) == 2
        assert len(keys) == 3
        db.execute("DELETE FROM postings WHERE open=1")
        assert not found.Saved(db).find(board, "engineer_r1")["open"]


def test_sparse_links_retain_only_requested_rows():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        db.executemany("INSERT INTO postings(board,key,open) VALUES ('ashby:X',?,1)",
                       ((f"ashby:X:{n}",) for n in range(1000)))
        board = found.board_key("ashby", "x")
        saved = found.Saved(db, {board: {"123", "999", "gone"}})
        assert saved.find(board, "gone") is None
        assert saved.find(board, "123")["open"]
        assert set(saved.rows[board]) == {"123", "999"}


def test_many_aliases_keep_open_reposts_and_skip_unlinked_boards():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        # Workday tenant and site matter, the numbered data centre does not.
        db.executemany("INSERT INTO postings(board,key,open) VALUES (?,?,?)",
                       ((f"workday:X/wd{n}/Jobs", f"/{n}/Engineer_R1", int(n == 1000))
                        for n in range(1001)))
        db.execute("INSERT INTO postings(board,key,open) VALUES ('workday:X/wd1/Other','/job/Engineer_R1',1)")
        board = found.board_key("workday", "x/wd1/jobs")
        queries = []
        db.set_trace_callback(queries.append)
        saved = found.Saved(db, {board: {"engineer_r1"}})
        assert saved.find(board, "engineer_r1")["key"] == "/1000/Engineer_R1"
        assert list(saved.boards) == [board]
        assert len(queries) == 4  # one directory read and three batches of up to 500 names


def test_two_dates_share_one_description_read_per_result(monkeypatch):
    import zlib
    from types import SimpleNamespace

    dates = []

    def check(row, text_of, rules, date, max_age):
        assert text_of(row["key"]) == "Description"
        dates.append(date)
        return None, None, None

    monkeypatch.setattr(found, "check_posting", check)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        db.execute("INSERT INTO postings(board,key,open,text) VALUES ('ashby:X','ashby:X:abc',1,?)",
                   (zlib.compress(b"Description"),))
        queries = []
        db.set_trace_callback(queries.append)
        history = [{"at": "2026-01-01T00:00:00Z", "searches": [
            {"results": [{"url": "https://jobs.ashbyhq.com/x/abc"}]}]}]
        now = found.parse_date("2026-01-02T00:00:00Z")
        result = found.found_on_google(history, db, {}, [], {}, SimpleNamespace(max_age=None), now)
        assert result[0]["kind"] == "match"
        assert dates == [found.parse_date(history[0]["at"]), now]
        assert len(queries) == 3  # directory, board, description
        dates.clear()
        history[0].pop("at")
        found.found_on_google(history, db, {}, [], {}, SimpleNamespace(max_age=None), now)
        assert dates == [now]  # missing search time falls back to the current time


def test_bad_description_cannot_turn_into_a_match_or_hide_other_results():
    import zlib
    from jobwatcher import DEFAULTS
    from jobwatcher.filters import Rules

    now = found.parse_date("2026-01-02T00:00:00Z")
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        blobs = [b"bad", zlib.compress(b"\xff"), "not a blob", zlib.compress(b"Requirements: React and TypeScript")]
        hits = []
        for i, blob in enumerate(blobs):
            url = f"https://jobs.ashbyhq.com/x/{i}"
            db.execute("INSERT INTO postings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       ("ashby:X", f"ashby:X:{i}", "X", "ashby", "Frontend Developer", '["Toronto, ON"]',
                        url, now.isoformat(), now.isoformat(), 0, 1, blob))
            hits.append({"url": url})
        results = found.found_on_google([{"searches": [{"results": hits}]}], db, {}, [], {}, Rules(DEFAULTS), now)
        assert [r["kind"] for r in results] == ["unread", "unread", "unread", "match"]


def test_dense_results_with_overlapping_ids_are_scoped_by_board():
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE postings(board, key, company, provider, title, locations, url, posted,"
                   " first_seen, baseline, open, text)")
        keys = [f"ashby:{slug}:{n}" for n in range(200) for slug in ("A", "B")]
        db.executemany("INSERT INTO postings(board,key,open) VALUES (?,?,1)",
                       ((key.rsplit(":", 1)[0], key) for key in keys))
        hits = [{"url": f"https://jobs.ashbyhq.com/{slug}/{n}"} for n in range(200) for slug in ("A", "B")]
        queries = []
        db.set_trace_callback(queries.append)
        history = [{"searches": [{"results": hits + hits}]}]
        results = found.found_on_google(history, db, set(keys), [], {}, None, None)
        assert [r["key"] for r in results] == keys
        assert len(queries) == 3  # one directory read and one batch per board
