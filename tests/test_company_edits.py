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
