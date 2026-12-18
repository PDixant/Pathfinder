import csv
import datetime as dt

import pytest

from jobwatcher.store import PostingStore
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
