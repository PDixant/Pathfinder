"""One check for each gap the final pass over the security audit closed. Fake values only."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest

from jobwatcher import ai, alerts, base, safeweb, tracked

ROOT = Path(__file__).resolve().parent.parent
RESUME = ("\\documentclass{article}\n\\usepackage{hyperref}\n% \\input{old-notes}\n\\begin{document}\n"
          "Built \\textbf{React} % \\input{draft}\n\\end{document}\n")


# ------------------------------------------------------------- tailored LaTeX
@pytest.mark.parametrize("change", [
    ("% \\input{old-notes}", "\\input{old-notes}"),            # a commented command switched on
    ("% \\input{draft}", "%\n\\input{draft}"),                  # moved out of an end-of-line comment
    ("Built", "\\def\\x{1} Built"),                            # builds new commands
    ("Built", "\\input@path{x} Built"),
    ("Built", "\\primitive Built"),
    ("Built", "\\begin{filecontents*}{x.sty}y\\end{filecontents*} Built"),
    ("Built", "\\url{a%b}\\input{secrets} Built"),
    ("% \\input{old-notes}", "\\url{a%b}\\input{secrets}"),  # the same number, but no longer a comment
])
def test_commands_the_base_does_not_run_stop_the_build(change):
    tex = RESUME.replace(*change)
    assert tex != RESUME
    assert ai.unsafe_tex(tex, RESUME)


def test_ordinary_tailoring_is_still_built():
    assert ai.unsafe_tex(RESUME, RESUME) == []
    assert ai.unsafe_tex(RESUME.replace("React", "React, C\\# \\& \\emph{Vue}"), RESUME) == []
    assert ai.unsafe_tex(RESUME.replace("React", ai.tex_literal("a\\b^c~{d}")), RESUME) == []


def test_a_slow_compiler_is_ended_with_everything_it_started(tmp_path):
    marker = tmp_path / "child-was-alive"
    child = f"import time, pathlib; time.sleep(4); pathlib.Path({str(marker)!r}).write_text('x')"
    parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        ai.run_bounded([sys.executable, "-c", parent], cwd=tmp_path, env=dict(os.environ), timeout=2)
    assert time.monotonic() - started < 30
    time.sleep(4)
    assert not marker.exists()


def test_compiler_messages_are_bounded(tmp_path):
    done = ai.run_bounded([sys.executable, "-c", "print('x' * 3_000_000); print('the end')"],
                          cwd=tmp_path, env=dict(os.environ), timeout=60)
    assert done.returncode == 0 and len(done.stdout) <= ai.TEX_OUTPUT_BYTES and b"the end" in done.stdout


def test_a_hand_edited_folder_outside_the_data_folder_is_refused():
    with pytest.raises(ai.AIProblem, match="inside"):
        ai.tailored_folder({"outreach": {"tailored_resumes_folder": "../elsewhere"}})
    assert ai.tailored_folder({"outreach": {"tailored_resumes_folder": ""}}) == base.BASE / "resumes"


# ------------------------------------------------------------- uploads
def _read_upload(chunks, length=None):
    import asyncio

    from starlette.requests import Request

    from jobwatcher.api_settings import _read_resume_bytes

    left = list(chunks)

    async def receive():
        body = left.pop(0)
        return {"type": "http.request", "body": body, "more_body": bool(left)}

    headers = [] if length is None else [(b"content-length", str(length).encode())]
    return asyncio.run(_read_resume_bytes(Request({"type": "http", "method": "POST", "headers": headers}, receive)))


def test_upload_size_is_counted_not_believed():
    from fastapi import HTTPException

    from jobwatcher.api_settings import RESUME_LIMIT

    assert len(_read_upload([b"x" * RESUME_LIMIT])) == RESUME_LIMIT
    for chunks, length, code in (([b"x" * RESUME_LIMIT, b"x"], None, 413), ([b"x" * RESUME_LIMIT, b"x"], 10, 413),
                                 ([b"x"], RESUME_LIMIT + 1, 413), ([b"x"], -1, 400), ([b"x"], "many", 400)):
        with pytest.raises(HTTPException) as refused:
            _read_upload(chunks, length)
        assert refused.value.status_code == code


# ------------------------------------------------------------- where data goes
class Answer:
    status_code = 302
    headers = {"Location": "https://elsewhere.example/"}
    text = ""

    def json(self):
        return {}


def test_requests_with_a_key_or_a_resume_never_follow_a_redirect(monkeypatch):
    from jobwatcher import keys

    asked = []

    def ask(url, **kw):
        asked.append((url, kw.get("allow_redirects")))
        return Answer()

    monkeypatch.setattr(ai.requests, "post", ask)
    monkeypatch.setattr(ai.requests, "get", ask)
    payload = {"system": "", "messages": [], "tools": [{"name": "t"}]}
    cfg = {"ai": {"model": ""}}
    for call in (lambda: ai._anthropic_tool_call(payload, 5, "fake-key"),
                 lambda: ai._gemini_tool_call(cfg, payload, 5, "fake-key"),
                 lambda: ai._openai_tool_call(cfg, payload, 5, "fake-key"),
                 lambda: ai._ollama_tool_call(cfg, payload, 5)):
        with pytest.raises(ai.AIProblem, match="302"):
            call()
    for name in ("HUNTER_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "SERPAPI_API_KEY",
                 "SERPER_API_KEY", "BRAVE_API_KEY"):
        monkeypatch.setenv(name, "fake-key-value")
        assert not keys.test_key(name)[0]
    assert len(asked) >= 11 and all(follow is False for _url, follow in asked), asked


def test_an_ok_for_ollama_elsewhere_covers_that_computer_only(tmp_path, monkeypatch):
    monkeypatch.setattr(ai.keystore, "active_ai_provider", lambda cfg=None: "ollama")
    monkeypatch.setattr(ai, "tool_call", lambda payload, timeout: {"sent": True})

    def cfg(address):
        return {"postings_db": str(tmp_path / "postings.db"),
                "ai": {"monthly_limit": 0, "ollama_base": address, "model": ""}}

    here, there = cfg("http://127.0.0.1:11434/v1"), cfg("https://gpu.example/v1")
    ai.give_consent(here)
    ai.set_automatic_consent(here, True)
    assert ai.consented(here) and ai.consented(here, automatic=True)
    assert ai.remote_ollama_host(there) == "gpu.example" and ai.remote_ollama_host(here) == ""
    assert not ai.consented(there) and not ai.consented(there, automatic=True)
    with pytest.raises(ai.AIProblem, match="your OK"):
        ai.request_tool(there, {"kind": "fit"})
    ai.give_consent(there)
    assert ai.request_tool(there, {"kind": "fit"}) == {"sent": True}
    assert not ai.consented(cfg("https://other.example/v1"))
    with closing(tracked.connect(there)) as db:
        assert tracked.get_meta(db, ai.MANUAL_CONSENT + "_host", "") == "gpu.example"


def test_phone_alerts_carry_only_web_links():
    cfg = {"alerts": {"ntfy_topic": "fake-topic"}}
    for url, kept in (("https://jobs.example/1", True), ("javascript:alert(1)", False), ("file:///etc/hosts", False)):
        assert ("Click" in alerts.NtfyAlerts().delivery(cfg, "t", "m", url).headers) is kept


def test_an_unknown_connection_address_is_refused(monkeypatch):
    closed = []

    class Sock:
        def getpeername(self):
            raise OSError("gone")

        def close(self):
            closed.append(True)

    monkeypatch.setattr(safeweb, "ALLOW_PRIVATE", False)
    monkeypatch.setattr(safeweb.HTTPConnection, "_new_conn", lambda self: Sock())
    with pytest.raises(safeweb.BlockedAddress, match="couldn't check"):
        safeweb._HTTPConnection("jobs.example")._new_conn()
    assert closed


# ------------------------------------------------------------- secrets
@pytest.mark.parametrize("line", [
    "{'x-api-key': 'FAKEVALUE123'}", '"Authorization": "Bearer FAKEVALUE123"', "X-Token: FAKEVALUE123",
    "http://127.0.0.1:1/#token=FAKEVALUE123&events=FAKEVALUE123", "https://x.example/?api_key=FAKEVALUE123&q=a",
    "x-goog-api-key=FAKEVALUE123",
])
def test_headers_and_addresses_are_redacted(line):
    assert "FAKEVALUE123" not in base.redact(line) and "****" in base.redact(line)


def test_unregistered_key_shapes_and_chained_errors_are_redacted():
    fake = "sk-" + "a1B2" * 8
    try:
        try:
            raise ValueError(f"inner {fake}")
        except ValueError as exc:
            raise RuntimeError("outer") from exc
    except RuntimeError:
        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "failed", (), sys.exc_info())
    base.Redact().filter(record)
    text = logging.Formatter().format(record)
    assert fake not in text and "outer" in text and "inner ****" in text
    assert base.redact("Task key tokens: 3 events=12 risk-assessment") == "Task key tokens: 3 events=12 risk-assessment"


# ------------------------------------------------------------- installer and install command
def test_powershell_quoting_covers_curly_quotes():
    import importlib.util

    from jobwatcher.system import ps_quote

    spec = importlib.util.spec_from_file_location("jw_install_quotes", ROOT / "install" / "install.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    folder = "C:\\Dox\u2019s 'files'"
    for quote in (ps_quote, installer.ps_quote):
        assert quote(folder) == "'C:\\Dox\u2019\u2019s ''files'''"
        if sys.platform == "win32":
            code = f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json {quote(folder)}"
            out = subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, check=True)
            assert json.loads(out.stdout.decode("utf-8")) == folder


@pytest.mark.skipif(not (shutil.which("powershell") or shutil.which("pwsh")), reason="needs PowerShell")
def test_the_readme_install_command_is_valid_powershell(tmp_path):
    command = next(line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("$root") and "Install Pathfinder.bat" in line)
    script = tmp_path / "install-command.ps1"
    script.write_text(command, encoding="utf-8-sig")
    check = (f"$e = $null; [void][Management.Automation.Language.Parser]::ParseFile('{script}', [ref]$null, [ref]$e); "
             "$e | ForEach-Object { $_.Message }; exit $e.Count")
    done = subprocess.run([shutil.which("powershell") or shutil.which("pwsh"), "-NoProfile", "-Command", check],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr  # parsed only; nothing is downloaded or run


def test_workflows_pin_actions_to_a_commit():
    for path in (ROOT / ".github" / "workflows").glob("*.yml"):
        for used in re.findall(r"\buses:\s*(?!\./)(\S+)", path.read_text(encoding="utf-8")):
            assert re.search(r"@[0-9a-f]{40}$", used), f"{path.name}: {used}"
