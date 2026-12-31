"""Secret scanning stays strict: .gitleaksignore dismisses only three exact findings, and Gitleaks still
catches realistic credentials added anywhere else, including in the same file, rule and line numbers.

The credentials below are generated when the test runs and live only in a throwaway Git repository, so nothing
key-shaped is committed here. The Gitleaks tests run when a gitleaks binary is on PATH (the CI `secrets` job installs
the checksum-verified 8.24.3 release and sets PATHFINDER_REQUIRE_GITLEAKS=1, so a missing binary fails there).
"""
import base64
import json
import os
import re
import secrets
import shutil
import string
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
IGNORE = ROOT / ".github" / "gitleaks" / "false-positives.gitleaksignore"
DISMISSED = {
    "8a205d8da03732091b90c16ff4814315e0c19644:tests/test_phase5.py:generic-api-key:97",
    "8a205d8da03732091b90c16ff4814315e0c19644:tests/test_phase5.py:generic-api-key:99",
    "49a242082bb466b521ff3c7d49e84ef3ef7fedc3:ui/extension/manifest.json:generic-api-key:26",  # a public key, see the test below
}


def entries():
    return [line.strip() for line in IGNORE.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def test_only_the_reviewed_findings_are_dismissed():
    assert set(entries()) == DISMISSED and len(entries()) == 3


def test_the_key_in_the_extension_manifest_is_a_public_key():
    """It is DER for SubjectPublicKeyInfo with rsaEncryption (RFC 5280), 294 bytes for 2048 bits. A private key starts otherwise and is far longer."""
    raw = base64.b64decode(json.loads((ROOT / "ui" / "extension" / "manifest.json").read_text(encoding="utf-8"))["key"], validate=True)
    assert len(raw) == 294 and raw.startswith(bytes.fromhex("30820122300d06092a864886f70d01010105000382010f00"))


def test_every_dismissal_is_one_exact_finding():
    for entry in entries():
        commit, path, rule, line = entry.split(":")
        assert re.fullmatch(r"[0-9a-f]{40}", commit)  # one full commit, never a range or prefix
        assert path and "*" not in path and not path.endswith("/")  # one file, never a glob or folder
        assert re.fullmatch(r"[a-z0-9-]+", rule) and line.isdigit()  # one rule, one line


def test_there_is_no_allowlist_config_that_could_hide_paths_rules_or_commits():
    for name in (".gitleaks.toml", "gitleaks.toml"):
        assert not (ROOT / name).exists()
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", ".gitleaksignore"], capture_output=True, text=True)
    assert tracked.stdout.strip() == ""  # the CI job copies the reviewed list to the root; it is never tracked there
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "GITLEAKS_CONFIG" not in workflow and "--no-git" not in workflow and "log-opts" not in workflow


def gitleaks():
    found = shutil.which("gitleaks")
    if not found and os.environ.get("PATHFINDER_REQUIRE_GITLEAKS") == "1":
        pytest.fail("gitleaks is required here but not on PATH")
    if not found:
        pytest.skip("gitleaks is not installed")
    return found


def fake(alphabet, n):
    return "".join(secrets.choice(alphabet) for _ in range(n))


def scan(binary, repo, tmp_path, ignore=None, head_only=False):
    report = tmp_path / "report.json"
    # The dismissals come only from the file named here (or the scanned folder): never the working folder.
    # head_only: the history of the checked-out commit. Gitleaks' default (--all) also reads every other fetched
    # branch, so an unmerged branch elsewhere in the repository could fail this commit's check.
    history = ["--log-opts", "--full-history HEAD"] if head_only else []
    done = subprocess.run([binary, "detect", "--source", str(repo), "--gitleaks-ignore-path", str(ignore or repo),
                           *history, "--redact", "--no-banner", "--exit-code", "2", "--report-format", "json",
                           "--report-path", str(report)], capture_output=True, text=True, timeout=300, cwd=repo)
    return done.returncode, json.loads(report.read_text(encoding="utf-8") or "[]")


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


def test_new_realistic_credentials_are_still_detected(tmp_path):
    binary = gitleaks()
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "user.name", "test")
    shutil.copy2(IGNORE, repo / ".gitleaksignore")  # the repository's real dismissals apply
    alnum = string.ascii_letters + string.digits
    # Generic keys alternate a letter and a digit. Gitleaks drops a generic-api-key match whose value contains a
    # word from its stopword list, and that list has words without vowels ("xml", "ssh"), so merely leaving vowels
    # out still failed now and then. With no two letters together, no word can appear. Provider-specific keys
    # (GitHub, AWS) are not word-filtered and keep their real alphabets.
    def wordless(length):
        return "".join(fake(string.ascii_letters, 1) + fake(string.digits, 1) for _ in range(length // 2))
    # Same file, rule and line numbers as the dismissed findings, in a different commit: still reported.
    lines = [f"# line {i}" for i in range(1, 97)]
    lines += [f'api_key = "{wordless(32)}"', "# line 98", f'API_KEY = "{wordless(32)}"']
    (repo / "tests").mkdir()
    (repo / "tests" / "test_phase5.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # And elsewhere, with provider-specific shapes.
    (repo / "settings.py").write_text(
        f'GITHUB_TOKEN = "ghp_{fake(alnum, 36)}"\n'
        f'AWS_ACCESS_KEY_ID = "AKIA{fake(string.ascii_uppercase + "234567", 16)}"\n'
        f'hunter_api_key = "{wordless(40)}"\n', encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "planted test credentials")
    code, findings = scan(binary, repo, tmp_path)
    assert code == 2, "gitleaks must fail the scan"
    found = {(f["File"], f["RuleID"], f["StartLine"]) for f in findings}
    assert ("tests/test_phase5.py", "generic-api-key", 97) in found
    assert ("tests/test_phase5.py", "generic-api-key", 99) in found
    rules = {f["RuleID"] for f in findings if f["File"] == "settings.py"}
    assert "github-pat" in rules and "aws-access-token" in rules and "generic-api-key" in rules


def test_this_commits_history_is_clean_with_only_the_two_dismissals(tmp_path):
    binary = gitleaks()
    shallow = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True)
    if shallow.stdout.strip() != "false":
        pytest.skip("needs the full history (fetch-depth: 0)")
    code, findings = scan(binary, ROOT, tmp_path, ignore=IGNORE, head_only=True)
    assert code == 0 and findings == []
    # Without the dismissals (a shared clone with no .gitleaksignore) the same scan reports exactly those two
    # findings and nothing else.
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(ROOT), str(clone)], check=True,
                   capture_output=True, timeout=300)
    code, findings = scan(binary, clone, tmp_path, head_only=True)
    assert code == 2 and {f["Fingerprint"] for f in findings} >= DISMISSED
    assert {f["Fingerprint"] for f in findings} == DISMISSED
