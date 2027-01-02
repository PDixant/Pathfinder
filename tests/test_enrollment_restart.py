"""Exercise deferred discovery against a custom watchlist across real restarts."""
import csv
from contextlib import closing
import sqlite3

from jobwatcher.base import RunLock
from jobwatcher.company_changes import WAITING
from test_discovery_lifecycle import COLUMNS, Home, LIST_OFF


def test_deferred_enrollment_respects_manual_choices_after_restart(tmp_path, monkeypatch):
    monkeypatch.delenv("PATHFINDER_CODE", raising=False)
    home = Home(tmp_path)
    personal = tmp_path / "custom.csv"
    original = (tmp_path / "my_companies.csv").read_bytes()
    personal.write_bytes(original)
    settings = {**LIST_OFF, "companies_file": personal.name}

    def rows():
        with personal.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    # The web search succeeds, but neither the CSV nor the shared state can
    # be replaced. Both search hits appear only once in this scenario.
    lock = tmp_path / ".app_window" / "run-state.lock"
    lock.parent.mkdir()
    with RunLock(lock):
        out = home.run(search=["acme", "beta"], csv="locked", patience=0.1, settings=settings)
        assert not out["error"]
        assert out["read"] == {"greenhouse:known", "greenhouse:acme", "greenhouse:beta"}
        assert sorted(out["summary"]["companies_unsaved"]) == ["Acme", "Beta"]
        assert not out["summary"]["companies_added"]
        assert personal.read_bytes() == original and home.state() == {}

    # While the two companies wait, the owner independently adds one as disabled.
    with personal.open("a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, COLUMNS).writerow(dict(priority=2, company="Beta", board="greenhouse", slug="beta",
                                                careers_url="https://beta.invalid", enabled="no", notes="manual"))

    def restart():
        out = home.run(run={"search": False}, settings=settings)
        assert not out["error"] and not out["sent"].get("search")
        assert home.state()["search"]["queries_by_month"] == {"2026-11": 2}
        assert WAITING not in home.state()
        assert not list(tmp_path.glob("*.waiting-*"))
        assert (tmp_path / "my_companies.csv").read_bytes() == original
        return out

    recovered = restart()
    assert recovered["read"] == {"greenhouse:known", "greenhouse:acme"}
    assert recovered["summary"]["companies_recovered"] == ["Acme"]
    saved = rows()
    assert sorted(r["company"] for r in saved) == ["Acme", "Beta", "Known"]
    beta = next(r for r in saved if r["company"] == "Beta")
    assert (beta["enabled"], beta["notes"], beta["careers_url"]) == ("no", "manual", "https://beta.invalid")
    with closing(sqlite3.connect(tmp_path / "postings.db")) as db:
        assert db.execute("SELECT count(*) FROM postings WHERE board='greenhouse:acme'").fetchone() == (1,)

    # A later ordinary run must dispatch the recovered board from disk.
    again = restart()
    assert again["read"] == recovered["read"]
    assert not again["summary"].get("companies_recovered")

    # Removing it after the acknowledgment must stick without rediscovery.
    with personal.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, list(saved[0]))
        writer.writeheader()
        writer.writerows(r for r in saved if r["company"] != "Acme")
    assert restart()["read"] == {"greenhouse:known"}
    assert sorted(r["company"] for r in rows()) == ["Beta", "Known"]
    # An additional cold start must not reconstruct a removal from old postings.
    later = restart()
    assert later["read"] == {"greenhouse:known"}
    assert not later["summary"].get("companies_recovered")
    assert rows() == [r for r in saved if r["company"] != "Acme"]
    assert (tmp_path / "my_companies.csv").read_bytes() == original
