import csv
import datetime as dt

import pytest

from jobwatcher.store import PostingStore
from jobwatcher.spreadsheet import csv_text, web_link
from jobwatcher.tracker import read_excel_edits, write_excel
from openpyxl import load_workbook


@pytest.mark.parametrize("title", ["=Developer", "Developer, platform"])
def test_tracker_keeps_text_dates_scores_and_legacy_edits(tmp_path, title):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    job = {"key": "job", "title": title, "company": "=Company", "locations": ["@City"], "region": "Region",
           "level": "Senior", "stack": [], "provider": "greenhouse", "found": now, "posted": now,
           "status": "Applied", "notes": "=Notes", "open": True, "url": "https://example.com/job"}
    other = {**job, "key": "other", "url": "file:///example"}
    state = {"jobs": {"job": job, "other": other},
             "companies": {"=Company": {"result": "OK", "error": "=Note", "careers_url": "file:///example"}},
             "last_check_report": {"from": now, "to": now, "keys": ["job"]}}
    path = tmp_path / "tracker.xlsx"
    assert write_excel(path, state, {"regions": []}, {"=Company": ("70", "A")})

    book = load_workbook(path)
    try:
        jobs, since, companies = book["Jobs"], book["Since Last Check"], book["Companies"]
        assert jobs["E2"].value == since["E5"].value == title
        assert jobs["E2"].data_type == since["E5"].data_type == companies["C2"].data_type == "s"
        assert companies["L2"].value == "=Note" and companies["L2"].data_type == "s"
        assert jobs["E2"].hyperlink.target == "https://example.com/job"
        assert jobs["E3"].hyperlink is None and companies["L2"].hyperlink is None
        assert jobs["A2"].data_type == "d" and jobs["D2"].value == 70
        assert jobs["A2"].number_format == "yyyy-mm-dd hh:mm"
        assert jobs.freeze_panes == "A2" and len(jobs.data_validations.dataValidation) == 2
        assert len(jobs.conditional_formatting) > 0
        assert not any(c.data_type == "f" for sheet in book for row in sheet for c in row)
    finally:
        book.close()
    assert read_excel_edits(path)["job"]["notes"] == "=Notes"


def test_postings_csv_guards_text_without_rewriting_postings(tmp_path):
    now = dt.datetime.now(dt.timezone.utc)
    store = PostingStore(tmp_path / "postings.db")
    try:
        store.save_board("board", "=Company", "greenhouse", [
            {"key": "k", "title": "  =Developer", "locations": ["@City"], "url": "https://example.com/job"},
        ], now, True, False)
        path = tmp_path / "all_postings.csv"
        store.export_csv(path, {"k"}, hours=0, now=now)
        with path.open(newline="", encoding="utf-8-sig") as file:
            row, = csv.DictReader(file)
        assert row["Company"] == "'=Company" and row["Title"] == "'  =Developer" and row["Location"] == "'@City"
        assert row["Link"] == "https://example.com/job" and row["In your tracker"] == "yes"
        assert store.open_postings()[0]["title"] == "  =Developer"
    finally:
        store.close()


@pytest.mark.parametrize("value", ["\ufeff \ufeff =Developer", " \tDeveloper", "\nDeveloper"])
def test_csv_keeps_leading_markers_as_literal_text(value):
    assert csv_text(value) == "'" + value
    assert csv_text("Regular title, with punctuation") == "Regular title, with punctuation"


@pytest.mark.parametrize("value", ["https://example.com:bad/jobs", "https://example.com:65536/jobs",
                                  "https://example.com:0/jobs"])
def test_workbook_links_require_valid_web_ports(value):
    assert not web_link(value)
    assert web_link("https://example.com:443/jobs")


def test_tracker_appends_without_repeated_dimension_scans(tmp_path, monkeypatch):
    from openpyxl.worksheet.worksheet import Worksheet

    calls = []
    for name in ("max_row", "max_column"):
        original = getattr(Worksheet, name)

        def measure(sheet, prop=original):
            calls.append(sheet.title)
            return prop.fget(sheet)

        monkeypatch.setattr(Worksheet, name, property(measure))

    def export(count):
        calls.clear()
        companies = {f"Company {i:03}": {"result": "OK", "error": f"={i}"} for i in range(count)}
        path = tmp_path / "companies.xlsx"
        assert write_excel(path, {"jobs": {}, "companies": companies}, {"regions": []}, {})
        return path, calls.count("Companies")

    _, small = export(2)
    path, large = export(100)
    assert large == small
    book = load_workbook(path)
    try:
        sheet = book["Companies"]
        assert sheet["C101"].value == "Company 099"
        assert sheet["L101"].value == "=99" and sheet["L101"].data_type == "s"
        assert sheet.auto_filter.ref == "A1:L101"
    finally:
        book.close()
