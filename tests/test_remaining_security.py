"""Regression checks for the remaining security and functional remediations."""
import asyncio
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from jobwatcher.api_settings import _read_resume_bytes
from jobwatcher.destinations import ntfy_topic, service_base, settings_path
from jobwatcher.launch_escape import desktop_exec_arg, desktop_path, shell_quote
from jobwatcher.spreadsheet import csv_text


def test_private_writer_sets_owner_only_mode_and_replaces_symlinks(tmp_path):
    from jobwatcher.keys import write_private

    target = tmp_path / "secret.env"
    write_private(target, "KEY=one\n")
    assert target.read_text(encoding="utf-8") == "KEY=one\n"
    if os.name == "posix":
        assert target.stat().st_mode & 0o077 == 0
    other = tmp_path / "outside.env"
    other.write_text("keep\n", encoding="utf-8")
    link = tmp_path / "linked.env"
    try:
        link.symlink_to(other)
    except OSError:
        pytest.skip("can't make symbolic links here")
    write_private(link, "KEY=two\n")
    assert not link.is_symlink()
    assert link.read_text(encoding="utf-8") == "KEY=two\n"
    assert other.read_text(encoding="utf-8") == "keep\n"
    assert not list(tmp_path.glob(".linked.env.*.tmp"))


def test_redact_covers_exception_text():
    from jobwatcher.base import Redact, remember_secret

    remember_secret("runtime-secret-token")
    record = logging.LogRecord("pathfinder", logging.ERROR, __file__, 1, "failed", (), None)
    try:
        raise RuntimeError("token runtime-secret-token leaked")
    except RuntimeError:
        import sys
        record.exc_info = sys.exc_info()
    Redact().filter(record)
    assert record.exc_info is None
    assert "runtime-secret-token" not in (record.exc_text or "")
    assert "****" in (record.exc_text or "")


def test_settings_reject_unsafe_destinations_and_escaped_folders():
    from jobwatcher.config import ConfigError

    assert service_base("http://127.0.0.1:11434/v1", what="Ollama", default="http://127.0.0.1:11434/v1")
    assert service_base("https://ollama.example/v1", what="Ollama", default="http://127.0.0.1:11434/v1")
    with pytest.raises(ConfigError):
        service_base("http://ollama.example/v1", what="Ollama", default="http://127.0.0.1:11434/v1")
    with pytest.raises(ConfigError):
        service_base("https://user:pass@ntfy.example", what="ntfy", default="https://ntfy.sh")
    assert ntfy_topic("jobwatcher-abc") == "jobwatcher-abc"
    with pytest.raises(ConfigError):
        ntfy_topic("jobs/secret")
    with pytest.raises(ConfigError):
        settings_path("../outside", what="folder", confine=True)


def test_launcher_escaping_covers_shell_and_desktop_entries():
    assert shell_quote('/tmp/Path Finder/$HOME') == "'/tmp/Path Finder/$HOME'"
    escaped = desktop_exec_arg('/tmp/Path Finder/$HOME/`x`%"')
    assert escaped.startswith('"') and escaped.endswith('"')
    assert "%%" in escaped


def _read_desktop_value(value):
    """What a desktop reads from the file: \\\\ is one backslash, anything unknown is an error."""
    out, i = [], 0
    while i < len(value):
        if value[i] == "\\":
            out.append({"\\": "\\", "n": "\n", "r": "\r", "t": "\t", "s": " "}[value[i + 1]])
            i += 2
        else:
            out.append(value[i])
            i += 1
    return "".join(out)


@pytest.mark.parametrize("folder", ["/t/a b", "/t/a$b", "/t/a%b", '/t/a"b', "/t/a`b", "/t/a\\b", "/t/a'b"])
def test_desktop_entry_values_survive_the_round_trip(folder):
    import shlex

    argv = shlex.split(_read_desktop_value(desktop_exec_arg(folder)).replace("\\$", "$").replace("\\`", "`"))
    assert [a.replace("%%", "%") for a in argv] == [folder]
    assert _read_desktop_value(desktop_path(folder)) == folder


def test_a_saved_unsafe_ollama_address_is_explained_not_a_crash():
    from jobwatcher import ai

    cfg = {"ai": {"ollama_base": "http://192.168.1.20:11434/v1"}}
    with pytest.raises(ai.AIProblem, match="https"):
        ai.ollama_base(cfg)
    assert ai.list_ollama_models(cfg) == []
    ok, message, _model, ids = ai.test_ollama(cfg)
    assert not ok and "https" in message and ids == []


def test_only_the_apps_own_origin_is_accepted():
    from jobwatcher.server import _allowed_origin

    assert _allowed_origin("http://127.0.0.1:8765", 8765)
    assert _allowed_origin("http://localhost:5173", 8765, dev=True)
    for origin in ("http://localhost:5173", "http://127.0.0.1:9999", "https://evil.example:8765",
                   "null", "http://localhost:bad"):
        assert not _allowed_origin(origin, 8765)


def test_a_failed_private_write_leaves_nothing_behind(tmp_path, monkeypatch):
    from jobwatcher import keys

    target = tmp_path / ".env"
    target.write_text("KEEP=1\n", encoding="utf-8")

    def locked(*_args):
        raise PermissionError("locked")

    monkeypatch.setattr(keys.os, "replace", locked)
    with pytest.raises(PermissionError):
        keys.write_private(target, "KEY=secret\n")
    assert target.read_text(encoding="utf-8") == "KEEP=1\n"
    assert [p.name for p in tmp_path.iterdir()] == [".env"]


def test_company_storage_keeps_formula_text_exact(tmp_path):
    from jobwatcher.companies import load_company_rows, save_company_rows

    cfg = {"tracker": {"companies_file": str(tmp_path / "companies.csv")}}
    rows = [{"priority": "1", "region": "Canada", "company": "=Evil Co", "board": "greenhouse",
             "slug": "evil", "enabled": "yes", "notes": "@note"}]
    assert save_company_rows(cfg, rows)
    loaded = load_company_rows(cfg)
    assert loaded[0]["company"] == "=Evil Co" and loaded[0]["notes"] == "@note"
    assert csv_text("=Evil Co") == "'=Evil Co"


def test_hop_counter_stops_cycles(monkeypatch):
    from jobwatcher import website

    pages = {
        "https://jobs.example/a": '<html><a href="https://jobs.example/b">Search jobs</a></html>',
        "https://jobs.example/b": '<html><a href="https://jobs.example/a">Search jobs</a></html>',
    }
    calls = []

    def fake_page(url, *args, **kwargs):
        calls.append(url)
        return url, pages[url]

    monkeypatch.setattr(website, "get_page", fake_page)
    monkeypatch.setattr(website, "robots_allow", lambda url: True)
    monkeypatch.setattr(website, "robots_for", lambda url: None)
    monkeypatch.setattr(website, "address_problem", lambda url: None)
    monkeypatch.setattr(website, "board_from_url", lambda url: None)
    monkeypatch.setattr(website, "find_boards_in_html", lambda text: [])
    monkeypatch.setattr(website, "jobs_on_page", lambda parsed, final: [])
    monkeypatch.setattr(website, "looks_like_job_link", lambda link, final: False)
    monkeypatch.setattr(website, "job_search_link", lambda parsed, final: (
        "https://jobs.example/b" if str(final).endswith("/a") else "https://jobs.example/a"))
    monkeypatch.setattr(website, "sitemap_job_links", lambda *a, **k: {})
    monkeypatch.setitem(website.SETTINGS, "window_days", 7)
    monkeypatch.setitem(website.SETTINGS, "site_pages_per_run", 2)
    monkeypatch.setitem(website.SETTINGS, "rules", None)
    website.fetch_website("https://jobs.example/a")
    assert calls == ["https://jobs.example/a", "https://jobs.example/b"]


def test_contact_ranking_is_case_insensitive():
    from jobwatcher import outreach_app

    mine = []
    posted = []
    hit = {"emails": [
        {"value": "Ann@Example.com", "first_name": "Ann", "last_name": "Lee", "position": "Recruiter",
         "department": "hr", "verification": {"status": "valid"}, "confidence": 90},
        {"value": "bob@example.com", "first_name": "Bob", "last_name": "Ray", "position": "Recruiter",
         "department": "hr", "verification": {"status": "valid"}, "confidence": 80},
    ]}
    ranked = outreach_app.merge_people(mine, posted, hit)
    emails = [p["email"].lower() for p in ranked]
    assert emails[0] in {"ann@example.com", "bob@example.com"}


def test_drafts_use_the_active_provider(monkeypatch):
    from jobwatcher import outreach_app

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cfg = {"ai": {"active_ai": "openai", "monthly_limit": 10}, "outreach": {"about_me": "about_me.md"},
           "postings_db": "unused"}
    monkeypatch.setattr(outreach_app.ai.keystore, "active_ai_provider", lambda cfg=None: "openai")
    with pytest.raises(outreach_app.OutreachProblem, match="OpenAI"):
        outreach_app.write_drafts(cfg, "Maple", ["a@example.com"])
    monkeypatch.setenv("OPENAI_API_KEY", "openai-fixture")
    monkeypatch.setattr(outreach_app.ai, "consented", lambda cfg: False)
    with pytest.raises(outreach_app.OutreachProblem, match="OK"):
        outreach_app.write_drafts(cfg, "Maple", ["a@example.com"])


def test_resume_reader_rejects_invalid_content_length():
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
             "scheme": "http", "path": "/api/resume", "raw_path": b"/api/resume", "query_string": b"",
             "headers": [(b"content-length", b"nope")], "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 80)}

    async def receive():
        return {"type": "http.request", "body": b"%PDF-", "more_body": False}

    with pytest.raises(HTTPException) as err:
        asyncio.run(_read_resume_bytes(Request(scope, receive)))
    assert err.value.status_code == 400


def test_unsafe_tex_is_quarantined_before_compile(tmp_path, monkeypatch):
    from jobwatcher.base import BASE
    from jobwatcher import ai

    base = BASE / "quarantine_base.tex"
    base.write_text("\\documentclass{article}\\begin{document}Built\\end{document}", encoding="utf-8")
    cfg = {"postings_db": str(tmp_path / "postings.db"),
           "ai": {"resume_tex": str(base), "resume_rules": "no_rules.md", "model": "m", "monthly_limit": 0},
           "outreach": {"about_me": "missing_about.md", "tailored_resumes_folder": "quarantine_test"}}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    ai.give_consent(cfg)
    monkeypatch.setattr(ai, "_posting", lambda cfg, key: ({"title": "Engineer", "company": "Evil Co"}, "text"))
    monkeypatch.setattr(ai, "update_job", lambda *a, **k: None)
    monkeypatch.setattr(ai, "compiler", lambda tex=None: ("pdflatex", "/usr/bin/pdflatex"))
    built = []
    monkeypatch.setattr(ai, "run_bounded", lambda *a, **k: built.append(a))
    monkeypatch.setattr(ai, "tool_call", lambda payload, timeout=0: {
        "tex": "\\documentclass{article}\\begin{document}\\input{../.env} Built\\end{document}",
        "verdict": "APPLY", "numbers_to_find": []})
    out = ai.tailor(cfg, "key")
    folder = BASE / "quarantine_test"
    assert out["pdf"] is None
    assert (folder / "Resume_Evil_Co_Engineer.unsafe.tex").exists() or any(folder.glob("*.unsafe.tex"))
    assert not any(folder.glob("*.pdf"))
    base.unlink(missing_ok=True)


def test_installer_loads_before_any_package_is_installed():
    """The installer runs on a plain Python, so it can't import anything that needs requests.
    -S leaves out site-packages, which is what a fresh computer looks like."""
    installer = Path(__file__).resolve().parent.parent / "install" / "install.py"
    code = ("import runpy, sys; m = runpy.run_path(sys.argv[1]); "
            "assert m['launch_escape']().shell_quote('a b') == \"'a b'\"; "
            "assert 'jobwatcher' not in sys.modules")
    done = subprocess.run([sys.executable, "-S", "-c", code, str(installer)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
