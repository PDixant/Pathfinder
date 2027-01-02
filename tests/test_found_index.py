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
