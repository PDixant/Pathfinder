import json
from email import policy
from email.parser import BytesParser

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
    path = outreach_app.write_eml(cfg, draft["id"])
    msg = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
    assert msg["X-Unsent"] == "1"
    attachment, = msg.iter_attachments()
    assert attachment.get_filename() == "resume.pdf"
    assert attachment.get_payload(decode=True) == b"selected resume"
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


def test_cli_validates_the_whole_draft_batch_before_any_output(packet_home, monkeypatch):
    cfg, packet = packet_home
    valid = {"company": "Maple", "to": "recipient@example.com", "subject": "Draft", "body": "Hello",
             "attach": "resume.pdf"}
    (packet / "emails.json").write_text(json.dumps([valid, {**valid, "attach": "unrelated.pdf"}]), encoding="utf-8")
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "test")
    monkeypatch.setattr(outreach, "open_verified_imap", lambda *a, **k: pytest.fail("No connection expected"))
    with pytest.raises(outreach.OutreachError, match="approved resume PDF"):
        outreach.make_drafts(cfg, packet)
    with pytest.raises(outreach.OutreachError, match="approved resume PDF"):
        outreach.export_drafts(cfg, packet)
    assert not (packet / "drafts").exists()


def test_cli_gmail_appends_the_approved_attachment_as_a_draft(packet_home, monkeypatch):
    cfg, packet = packet_home
    data = {"company": "Maple", "to": "recipient@example.com", "subject": "Draft", "body": "Hello",
            "attach": "resume.pdf"}
    (packet / "emails.json").write_text(json.dumps([data]), encoding="utf-8")
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "test")
    events = []

    class Mailbox:
        def login(self, *_):
            events.append("login")

        def list(self):
            return "OK", []

        def append(self, folder, flag, when, message):
            events.append("append")
            assert folder == '"Drafts"' and flag == "\\Draft"
            msg = BytesParser(policy=policy.default).parsebytes(message)
            assert msg["X-Unsent"] is None
            attachment, = msg.iter_attachments()
            assert attachment.get_payload(decode=True) == b"selected resume"
            return "OK", []

        def logout(self):
            events.append("logout")

    monkeypatch.setattr(outreach, "open_verified_imap", lambda *a, **k: Mailbox())
    assert outreach.make_drafts(cfg, packet) == [data["to"]]
    assert events == ["login", "append", "logout"]
    assert not (packet / "drafts").exists()


@pytest.mark.parametrize("kind", ["oversized", "directory"])
def test_attachment_must_be_a_bounded_regular_file(packet_home, kind):
    cfg, packet = packet_home
    attachment = packet.parents[1] / "resume.pdf"
    attachment.unlink()
    if kind == "oversized":
        with attachment.open("wb") as file:
            file.truncate(outreach.MAX_ATTACHMENT_BYTES + 1)
    else:
        attachment.mkdir()
    with pytest.raises(outreach.OutreachError, match="approved resume PDF"):
        outreach.approved_resume(cfg, "Maple", "resume.pdf")
