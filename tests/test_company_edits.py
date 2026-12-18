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
