"""Local API credentials, recipient defaults, and LinkedIn import checks."""
import json
import os

import pytest

from jobwatcher import outreach_app, referrals


def test_posting_emails_are_not_default_draft_targets():
    posted = [{"name": "jobs@acme.com", "email": "jobs@acme.com", "kind": "team inbox",
               "verification": "published by the company", "source": "posting", "position": "", "confidence": 0,
               "executive": False, "linkedin": ""}]
    assert outreach_app.best_person(posted) is None


def test_verified_recipients_can_still_be_offered():
    mine = [{"name": "Alex", "email": "alex@acme.com", "kind": "recruiter", "verification": "valid",
             "source": "you", "position": "Recruiter", "confidence": 0, "executive": False, "linkedin": ""}]
    assert outreach_app.best_person(mine)["email"] == "alex@acme.com"


def test_linkedin_import_rejects_bad_profile_links(tmp_path):
    cfg = {"postings_db": str(tmp_path / "postings.db")}
    csv = ("First Name,Last Name,URL,Company,Position,Connected On\n"
           "A,B,https://evil.example/in/x,Acme,Eng,01 Jan 2025\n")
    with pytest.raises(ValueError, match="No connections were saved"):
        referrals.import_csv(cfg, csv.encode())


def test_instance_marker_can_be_made_private(tmp_path, monkeypatch):
    from jobwatcher import desktop
    from jobwatcher.keys import private_file

    monkeypatch.setattr(desktop, "instance_file", lambda: tmp_path / "instance.json")
    path = desktop.instance_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"port": 1, "token": "t", "events": "e", "pid": 1}), encoding="utf-8")
    private_file(path)
    if os.name == "posix":
        assert path.stat().st_mode & 0o077 == 0