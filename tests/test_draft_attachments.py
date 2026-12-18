import json

import pytest

import outreach
from jobwatcher import outreach_app, tracked


@pytest.fixture
def packet_home(tmp_path, monkeypatch):
    root = tmp_path / "outreach"
    packet = root / "packet"
    packet.mkdir(parents=True)
    (packet / "INSTRUCTIONS.md").write_text("Draft packet", encoding="utf-8")
    (tmp_path / "resume.pdf").write_bytes(b"selected resume")
    (tmp_path / "unrelated.pdf").write_bytes(b"separate fixture")
    monkeypatch.setattr(outreach_app, "BASE", tmp_path)
    monkeypatch.setattr(outreach, "BASE", tmp_path)
    monkeypatch.setattr(outreach, "OUT", root)
    return {"postings_db": str(tmp_path / "postings.db"),
            "outreach": {"resume": "resume.pdf", "tailored_resumes_folder": "resumes",
                         "imap_server": "imap.example", "drafts_folder": "Drafts"}}, packet


def test_packet_accepts_the_selected_resume_not_other_files(packet_home):
    cfg, packet = packet_home
    data = {"company": "Maple", "to": "recipient@example.com", "subject": "Draft", "body": "Hello",
            "attach": ["resume.pdf"]}
    (packet / "emails.json").write_text(json.dumps([data]), encoding="utf-8")
    assert outreach_app.import_packet(cfg, "outreach/packet") == 1
    draft, = outreach_app.drafts(cfg)
    assert outreach_app.write_eml(cfg, draft["id"]).is_file()
    data["attach"] = "unrelated.pdf"
    (packet / "emails.json").write_text(json.dumps([data]), encoding="utf-8")
    with pytest.raises(outreach_app.OutreachProblem, match="approved resume PDF"):
        outreach_app.import_packet(cfg, "outreach/packet")
    assert len(outreach_app.drafts(cfg)) == 1


def test_outdated_attachment_is_checked_before_gmail_connection(packet_home, monkeypatch):
    cfg, _ = packet_home
    db = tracked.connect(cfg)
    try:
        with db:
            db.execute("INSERT INTO drafts (id, company, to_email, subject, body, attach) VALUES (1, ?, ?, ?, ?, ?)",
                       ("Maple", "recipient@example.com", "Draft", "Hello", "unrelated.pdf"))
    finally:
        db.close()
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "test")
    monkeypatch.setattr(outreach_app, "open_verified_imap", lambda *a, **k: pytest.fail("No connection expected"))
    with pytest.raises(outreach_app.OutreachProblem, match="approved resume PDF"):
        outreach_app.gmail_draft(cfg, 1)
