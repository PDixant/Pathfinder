"""The one check that branch protection can require must cover every job, and must not pass by accident."""
import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
JOBS = re.findall(r"^  ([\w-]+):$", WORKFLOW.split("\njobs:\n", 1)[1], re.M)
GATE = WORKFLOW.split("\n  all-checks:\n", 1)[1]
ALL = {"frontend": "true", "browser": "true", "tray": "true", "upgrade": "true", "install": "true", "package": "true", "update": "true"}
OPTIONAL = {"tray_native": "tray", "upgrade_from_published": "upgrade", "frontend": "frontend", "browser": "browser", "source_install": "install",
            "windows_candidate": "package", "packaged_update": "update"}


def run(said=ALL, leave_out=(), extra=None, **results):
    code = textwrap.dedent(GATE.split("run: |\n", 1)[1])
    needs = {name: {"result": results.get(name.replace("-", "_"), "success"), "outputs": said if name == "changes" else {}}
             for name in JOBS if name != "all-checks" and name not in leave_out}
    return subprocess.run([sys.executable, "-c", code], env={**os.environ, "NEEDS": json.dumps({**needs, **(extra or {})})}, capture_output=True, text=True)


def test_the_gate_waits_for_every_other_job():
    needs = re.search(r"needs: \[([^\]]+)\]", GATE).group(1).split(", ")
    assert sorted(needs) == sorted(set(JOBS) - {"all-checks"})
    assert "    if: always()\n" in GATE and "continue-on-error" not in WORKFLOW


def test_the_gate_and_the_jobs_agree_on_when_each_one_runs():
    """If a job's own condition changes, the gate has to be told, or it would call a needed job unneeded."""
    said = dict(re.findall(r"^  ([\w-]+):\n(?:    .*\n|\s*\n)*?    if: needs\.changes\.outputs\.(\w+) == 'true'", WORKFLOW, re.M))
    known = {k: v for k, v in re.findall(r'"([\w-]+)": "(\w+)"', GATE.split("runs_when = ", 1)[1].split("}", 1)[0])}
    assert said == known == {name.replace("_", "-"): key for name, key in OPTIONAL.items()}


@pytest.mark.parametrize("name", ["test", "tray_native", "upgrade_from_published", "frontend", "browser", "source_install", "windows_candidate", "packaged_update", "secrets", "dependencies",
                                  "changes", "beta_stays_out"])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_a_needed_job_that_did_not_succeed_fails_the_gate(name, result):
    r = run(**{name: result})
    assert r.returncode and name.replace("_", "-") in r.stderr


def test_a_job_may_be_skipped_only_when_it_is_not_needed():
    none, skipped = {key: "false" for key in ALL}, dict.fromkeys(OPTIONAL, "skipped")
    assert run(none, **skipped).returncode == 0, "only words changed"
    for name, key in OPTIONAL.items():
        assert run({**none, key: "true"}, **skipped).returncode, f"{name} should have run"
        assert run({**none, key: "true"}, **{**skipped, name: "success"}).returncode == 0
        assert run(none, **{**skipped, name: "failure"}).returncode, "a failure counts even if it was not needed"
        assert run(none, **{**skipped, name: "cancelled"}).returncode


def test_the_python_tests_are_never_optional():
    assert run({key: "false" for key in ALL}, **dict.fromkeys(OPTIONAL, "skipped"), test="skipped").returncode


@pytest.mark.parametrize("said", [{}, *({**dict.fromkeys(ALL, "false"), key: ""} for key in ALL), {**ALL, "tray": "False"}])
def test_an_unclear_choice_of_jobs_is_not_a_pass(said):
    assert run(said, **dict.fromkeys(OPTIONAL, "skipped")).returncode
    assert run(said).returncode, "even when everything ran and passed"


def test_a_missing_or_unknown_job_is_not_a_pass():
    assert run().returncode == 0
    assert run(leave_out=("test",)).returncode and run(leave_out=("secrets",)).returncode
    assert run(extra={"new-job": {"result": "success", "outputs": {}}}).returncode
