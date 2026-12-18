import imaplib
import ssl

import pytest

import outreach
from jobwatcher import keys, outreach_app


@pytest.mark.parametrize("valid_certificate", [True, False])
def test_gmail_paths_verify_peer_before_login(tmp_path, monkeypatch, valid_certificate):
    server = "imap.example"
    cfg = {"outreach": {"imap_server": server, "drafts_folder": "Drafts"}}
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "test password")
    monkeypatch.setattr(outreach, "load_emails", lambda folder: (tmp_path, []))
    monkeypatch.setattr(outreach, "drafts_mailbox", lambda *_: "Drafts")
    monkeypatch.setattr(outreach_app, "get_draft", lambda *_: {
        "to_email": "recipient@example.com", "to_name": "Recipient",
        "subject": "Draft", "body": "Hello", "status": "opened",
    })
    events = []

    class Mailbox:
        def __init__(self, host, *, ssl_context, timeout):
            events.append("connect")
            assert host == server and timeout > 0
            assert ssl_context.verify_mode == ssl.CERT_REQUIRED and ssl_context.check_hostname
            if not valid_certificate:
                raise ssl.SSLCertVerificationError("test: invalid certificate")

        def login(self, address, password):
            events.append("login")
            assert (address, password) == ("sender@example.com", "testpassword")

        def append(self, *_):
            events.append("draft")
            return "OK", []

        def logout(self):
            events.append("logout")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", Mailbox)
    if valid_certificate:
        assert keys.test_key("GMAIL_APP_PASSWORD", cfg)[0]
        assert outreach.make_drafts(cfg, tmp_path) == []
        assert outreach_app.gmail_draft(cfg, 1)
        assert events == ["connect", "login", "logout", "connect", "login", "logout",
                          "connect", "login", "draft", "logout"]
    else:
        assert keys.test_key("GMAIL_APP_PASSWORD", cfg) == (False, "Couldn't verify the mail server. No password was sent.")
        with pytest.raises(outreach.OutreachError, match="No password was sent"):
            outreach.make_drafts(cfg, tmp_path)
        with pytest.raises(outreach_app.OutreachProblem, match="No password was sent"):
            outreach_app.gmail_draft(cfg, 1)
        assert events == ["connect"] * 3
