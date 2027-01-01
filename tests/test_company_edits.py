import pytest

from jobwatcher import companies, tracked
from jobwatcher.base import RunLock


@pytest.fixture
def cfg(tmp_path):
    settings = {"companies_file": str(tmp_path / "companies.csv"),
                "postings_db": str(tmp_path / "postings.db")}
    assert companies.save_company_rows(settings, [{"company": "Maple", "notes": "Original"}])
    return settings


def test_failed_replace_can_be_retried_from_disk(cfg, monkeypatch):
    edit = tracked.queue_company_edit(cfg, "Maple", {"notes": "Pending"})
    with RunLock():
        with monkeypatch.context() as patch:
            def unavailable(*args):
                raise PermissionError("test: spreadsheet in use")

            patch.setattr(companies, "replace_file", unavailable)
            assert tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg)) == []
        assert tracked.pending_company_edits(cfg) == [(edit, "Maple", {"notes": "Pending"})]
        assert companies.load_company_rows(cfg)[0]["notes"] == "Original"
    with RunLock():
        assert tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg)) == [edit]
    assert companies.load_company_rows(cfg)[0]["notes"] == "Pending"
    assert not tracked.pending_company_edits(cfg)


def test_retry_after_replace_does_not_acknowledge_unwritten_edits(cfg, monkeypatch):
    missing = tracked.queue_company_edit(cfg, "Removed", {"notes": "Keep pending"})
    first = tracked.queue_company_edit(cfg, "Maple", {"notes": "First"})
    later = []

    def interrupt_after_replace(cfg, rows):
        assert companies.save_company_rows(cfg, rows)
        later.append(tracked.queue_company_edit(cfg, "Maple", {"notes": "Newer"}))
        raise RuntimeError("test: interrupted before acknowledgment")

    with RunLock():
        with monkeypatch.context() as patch:
            patch.setattr(tracked, "save_company_rows", interrupt_after_replace)
            with pytest.raises(RuntimeError, match="interrupted"):
                tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg))
        assert [edit_id for edit_id, *_ in tracked.pending_company_edits(cfg)] == [missing, first, later[0]]
        assert companies.load_company_rows(cfg)[0]["notes"] == "First"
        assert tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg)) == [first, later[0]]
    assert tracked.pending_company_edits(cfg) == [(missing, "Removed", {"notes": "Keep pending"})]
    assert companies.load_company_rows(cfg)[0]["notes"] == "Newer"


def test_an_edit_queued_while_replacing_the_csv_remains_pending(cfg, monkeypatch):
    first = tracked.queue_company_edit(cfg, "Maple", {"notes": "First"})
    later = []

    def enqueue_during_save(cfg, rows):
        later.append(tracked.queue_company_edit(cfg, "Maple", {"notes": "Newer"}))
        return companies.save_company_rows(cfg, rows)

    monkeypatch.setattr(tracked, "save_company_rows", enqueue_during_save)
    with RunLock():
        assert tracked.save_company_rows_with_edits(cfg, companies.load_company_rows(cfg)) == [first]
    assert tracked.pending_company_edits(cfg) == [(later[0], "Maple", {"notes": "Newer"})]
    assert companies.load_company_rows(cfg)[0]["notes"] == "First"


@pytest.mark.parametrize("operation", ["add", "import"])
def test_cli_exits_unsuccessfully_if_company_csv_cannot_be_saved(cfg, monkeypatch, capsys, operation):
    import sys

    from jobwatcher import cli
    from jobwatcher.base import SETTINGS

    sheet = companies.companies_path(cfg).with_name("import.csv")
    sheet.write_text("Company\nPine Labs\n", encoding="utf-8")
    options = ["--add", "https://jobs.lever.co/pine", "--name", "Pine Labs"] if operation == "add" else [
        "--import", str(sheet)]
    monkeypatch.setattr(sys, "argv", ["pathfinder", *options])
    monkeypatch.setattr(cli, "load_config", lambda: {**cfg, "career_sites": {"enabled": False}})
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "guard_logs", lambda: None)

    def blocked(*args):
        raise PermissionError("test: spreadsheet in use")

    monkeypatch.setattr(companies, "replace_file", blocked)
    career_sites = SETTINGS["career_sites"]
    try:
        assert cli.main() == 1
    finally:
        SETTINGS["career_sites"] = career_sites
    assert "Saved to" not in capsys.readouterr().out
    assert [r["company"] for r in companies.load_company_rows(cfg)] == ["Maple"]


def test_import_without_changes_does_not_claim_to_have_written_the_csv(cfg, monkeypatch, capsys):
    from jobwatcher.discovery import import_companies

    sheet = companies.companies_path(cfg).with_name("import.csv")
    sheet.write_text("Company\nMaple\n", encoding="utf-8")
    monkeypatch.setattr(companies, "replace_file", lambda *args: pytest.fail("No write expected"))
    assert import_companies(cfg, [sheet]) == ([], [], 1)
    assert "No changes were needed" in capsys.readouterr().out


# ------------------------------------------------------------- the shared list and your own (#44)
def _lists(home, shared, mine):
    from jobwatcher.config import refresh_shared_companies
    for name, rows in (("companies.csv", shared), ("my_companies.csv", mine)):
        assert companies.save_company_rows({"companies_file": str(home / name)}, [dict(r) for r in rows])
    changed = refresh_shared_companies(home)
    return changed, {r["company"]: r for r in companies.load_company_rows({"companies_file": str(home / "my_companies.csv")})}


def test_a_link_you_fixed_yourself_is_never_replaced_by_the_shared_list(tmp_path):
    """#44: fixing a link clears its verified date, so the shared row always looked newer and took the fix away."""
    old = {"company": "Maple", "board": "workable", "slug": "maple-3", "careers_url": "https://maple.example/careers",
           "status": "ok", "verified": "2026-11-21", "notes": "mine", "enabled": "no"}
    shared = {**old, "board": "website", "slug": "", "careers_url": "https://maple.example/jobs", "verified": "2026-12-30"}
    fixed = dict(old)
    tracked.apply_company_edit(fixed, {"board": "ashby", "slug": "maple-real"})
    assert fixed["link_set_by"] == "you" and fixed["verified"] == ""
    changed, got = _lists(tmp_path, [shared], [fixed])
    assert changed == 0 and (got["Maple"]["board"], got["Maple"]["slug"]) == ("ashby", "maple-real")
    # still yours after a run has read it and dated it, however new the shared row is
    changed, got = _lists(tmp_path, [{**shared, "verified": "2027-06-01"}], [{**fixed, "status": "ok", "verified": "2027-01-02"}])
    assert changed == 0 and got["Maple"]["slug"] == "maple-real"
    # fixed before the mark existed: no date, but a link of its own
    changed, got = _lists(tmp_path, [shared], [{k: v for k, v in fixed.items() if k != "link_set_by"}])
    assert changed == 0 and got["Maple"]["slug"] == "maple-real"
    # changing anything else does not claim the link
    noted = dict(old)
    tracked.apply_company_edit(noted, {"notes": "mine", "enabled": False})
    assert "link_set_by" not in noted
    changed, got = _lists(tmp_path, [shared], [noted])
    assert changed == 1 and got["Maple"]["careers_url"] == "https://maple.example/jobs"
    assert (got["Maple"]["enabled"], got["Maple"]["notes"]) == ("no", "mine")  # yours


def test_a_link_fixed_in_an_older_version_survives_the_upgrade(tmp_path):
    """v1.10.0 marked nothing, and its next scan dated the fixed link again. Only a link that the shared list gave, or one
    that doesn't work here, is replaced."""
    shared = {"company": "Medallia", "board": "website", "careers_url": "https://jobs.medallia.com/", "status": "ok", "verified": "2026-12-31"}
    old = {**shared, "careers_url": "https://www.medallia.com/careers", "status": "not_found", "verified": "2026-12-19", "notes": "mine", "enabled": "no"}
    for fixed in ({"board": "greenhouse", "slug": "medallia-own"}, {"careers_url": "https://own.example/jobs"}):
        row = {**old, **fixed, "status": "ok", "verified": "2026-12-24"}
        changed, got = _lists(tmp_path, [shared], [row])
        assert changed == 0 and all(got["Medallia"][k] == v for k, v in fixed.items())
        assert (got["Medallia"]["enabled"], got["Medallia"]["notes"]) == ("no", "mine")
    replaced = [old, {**old, "status": "ok", "verified": "2026-12-24"},  # what the shared list had, also after a scan read it
                {**old, "careers_url": "https://www.medallia.com/careers/"},
                {**old, "careers_url": "https://own.example/gone", "verified": "2026-12-24"}]  # fixed, but not found here either
    for row in replaced:
        changed, got = _lists(tmp_path, [shared], [row])
        assert changed == 1 and got["Medallia"]["careers_url"] == "https://jobs.medallia.com/"
        assert (got["Medallia"]["enabled"], got["Medallia"]["notes"]) == ("no", "mine")
    # a note in the link column is not a link, and a board found by a scan is fine as it is
    dropbox = {"company": "Dropbox", "board": "greenhouse", "slug": "dropbox", "status": "ok", "verified": "2026-12-30"}
    _, got = _lists(tmp_path, [dropbox], [{**dropbox, "careers_url": "Hires remote in Canada", "verified": "2026-12-24"}])
    assert not got["Dropbox"].get("careers_url")


def test_every_earlier_link_of_a_corrected_company_is_known():
    """config.EARLIER_LINKS decides whether a link came from the shared list, so it has every corrected company and link."""
    import csv
    import io
    import subprocess
    from pathlib import Path

    from jobwatcher.config import EARLIER_LINKS, _links
    root = Path(__file__).resolve().parent.parent

    def git(*args):
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
        return r.stdout if r.returncode == 0 else ""
    first = "345e2a197c3d5001482bc01664125ca456372943"  # v1.10.0
    if not git("rev-list", "-n", "1", first):
        pytest.skip("needs the full history (fetch-depth: 0)")
    versions = [list(csv.DictReader(io.StringIO(git("show", f"{c}:companies.csv").lstrip("\ufeff"))))
                for c in git("log", "--format=%H", "HEAD", "--", "companies.csv").split()]
    released = {r["company"]: r["verified"] for r in csv.DictReader(io.StringIO(git("show", f"{first}:companies.csv").lstrip("\ufeff")))}
    now = {r["company"]: r for r in _catalog()}
    needed = {}
    for rows in versions:
        for r in rows:
            row = now.get(r["company"])
            if row and row["verified"] > released.get(r["company"], ""):
                needed.setdefault(r["company"].lower(), set()).update(_links(r) - _links(row))
    assert {name: set(links) for name, links in EARLIER_LINKS.items()} == needed


def test_consent_for_extra_requests_does_not_follow_a_corrected_address(tmp_path):
    row = {"company": "Maple", "board": "website", "careers_url": "https://old.example/careers", "verified": "2026-11-21", "allow_public": "yes"}
    _, got = _lists(tmp_path, [{**row, "careers_url": "https://new.example/careers", "verified": "2026-12-30", "allow_public": ""}], [row])
    assert got["Maple"]["careers_url"] == "https://new.example/careers" and got["Maple"]["allow_public"] != "yes"
    _, got = _lists(tmp_path, [{**row, "verified": "2026-12-30", "allow_public": ""}], [row])
    assert got["Maple"]["allow_public"] == "yes"  # same address, same OK


def _catalog():
    from pathlib import Path
    return companies.load_company_rows({"companies_file": str(Path(__file__).resolve().parent.parent / "companies.csv")})


def test_the_shared_list_is_well_formed():
    from urllib.parse import urlsplit

    from jobwatcher.server import BOARD_CHOICES
    rows = _catalog()
    names = [r["company"].lower() for r in rows]
    assert len(names) == len(set(names))
    for r in rows:
        assert r["board"] in BOARD_CHOICES and r["status"] in ("ok", "not_found") and r["enabled"] in ("yes", "no"), r["company"]
        assert len(r["verified"]) == 10 and r["verified"] == str(tracked.dt.date.fromisoformat(r["verified"])), r["company"]
        assert r["careers_url"] or r["slug"] or r["status"] == "not_found", r["company"]  # a page, or a board read directly
        if r["careers_url"]:
            link = urlsplit(r["careers_url"])
            assert link.scheme == "https" and "." in link.netloc and not link.username, r["company"]


def test_the_shared_list_adds_up():
    """The numbers in docs/research/career-links-2026-12-30.md. A change to the list changes them on purpose."""
    from jobwatcher.runner import same_board
    rows = {r["company"]: r for r in _catalog()}
    off = {name for name, r in rows.items() if r["enabled"] == "no"}
    assert len(rows) == 974 and sum(bool(r["careers_url"]) for r in rows.values()) == 967
    assert sum(r["status"] == "not_found" for r in rows.values()) == 16
    assert off == {"Aurora Innovation", "Chard / Nanotech Security", "Clearwater Clinical", "D-Wave Quantum", "Damon Motors", "Ecoation",
                   "Hotjar", "Iugo Mobile Entertainment", "Lighthouse Labs", "Prodigy", "Timbre Games", "Twilio SendGrid", "Untether AI"}
    for name in ("Aurora", "Shoebox", "Prodigy Education", "Twilio", "Twilio Segment", "D-Wave", "Heap / Contentsquare", "Cloudhead Games"):
        assert rows[name]["enabled"] == "yes"  # the employer behind a turned-off row, or still operating
    assert (rows["Prodigy Education"]["board"], rows["Prodigy Education"]["slug"]) == ("ashby", "prodigy-education")
    for one, other in (("D-Wave", "D-Wave Quantum"), ("Heap / Contentsquare", "Hotjar")):  # someone watching both still reads one board
        assert same_board(rows[one]["board"], rows[one]["slug"]) == same_board(rows[other]["board"], rows[other]["slug"])


def test_corrections_reach_an_existing_copy_and_keep_everything_yours(tmp_path):
    """The real shared list over a copy from before this correction: links are corrected; notes, whether you watch a
    company, companies you added and a link you set yourself all stay, and no company is removed."""
    shared = _catalog()
    mine = [dict(r) for r in shared]
    by = {r["company"]: r for r in mine}
    by["Aurora"].update(board="workable", slug="aurora-3", verified="2026-12-19", notes="my note", enabled="yes")
    by["Globant"].update(board="auto", careers_url="https://www.globant.com/careers", status="not_found", verified="2026-12-19", enabled="no")
    by["Clearwater Clinical"].update(enabled="yes")
    by["Oscar Health"].update(verified="2026-12-19", careers_url="https://www.hioscar.com/careers", status="not_found")
    tracked.apply_company_edit(by["Oscar Health"], {"careers_url": "https://mine.example/oscar"})
    for name in ("Timbre Games", "Twilio SendGrid", "Prodigy"):
        by[name].update(enabled="yes", notes="applied in May")
    by["Prodigy Education"].update(board="workable", slug="prodigy", verified="2026-12-19")
    mine.append({"company": "Mine Co", "board": "website", "careers_url": "https://mine.example/jobs", "enabled": "yes"})
    changed, got = _lists(tmp_path, shared, mine)
    assert changed == 3 and len(got) == len(mine)
    assert (got["Aurora"]["board"], got["Aurora"]["slug"], got["Aurora"]["notes"]) == ("website", "", "my note")
    assert got["Globant"]["careers_url"] == "https://career.globant.com/" and got["Globant"]["enabled"] == "no"
    assert got["Clearwater Clinical"]["enabled"] == "yes"  # turned off for new copies only
    assert got["Oscar Health"]["careers_url"] == "https://mine.example/oscar"
    assert got["Prodigy Education"]["slug"] == "prodigy-education"
    for name in ("Timbre Games", "Twilio SendGrid", "Prodigy"):  # still there, still watched, your notes kept
        assert got[name]["enabled"] == "yes" and got[name]["notes"] == "applied in May"
    assert got["Mine Co"]["careers_url"] == "https://mine.example/jobs"
