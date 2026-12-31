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
ALL = {"python": "true", "frontend": "true", "browser": "true", "install": "true"}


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
    assert said == known and len(known) == 6


@pytest.mark.parametrize("name", ["test", "tray_native", "upgrade_from_published", "frontend", "browser", "source_install", "secrets", "dependencies", "changes", "beta_stays_out"])
@pytest.mark.parametrize("result", ["failure", "cancelled", "skipped"])
def test_a_needed_job_that_did_not_succeed_fails_the_gate(name, result):
    r = run(**{name: result})
    assert r.returncode and name.replace("_", "-") in r.stderr


def test_a_job_may_be_skipped_only_when_it_is_not_needed():
    lean = {**ALL, "frontend": "false", "browser": "false", "install": "false"}
    assert run(lean, frontend="skipped", browser="skipped", source_install="skipped").returncode == 0
    assert run({**lean, "browser": "true"}, frontend="skipped", browser="skipped", source_install="skipped").returncode, "it should have run"
    assert run(lean, frontend="failure", browser="skipped", source_install="skipped").returncode, "a failure counts even if it was not needed"


@pytest.mark.parametrize("said", [{}, {**ALL, "python": ""}, {k: "false" for k in ALL}])
def test_an_unclear_choice_of_jobs_is_not_a_pass(said):
    skipped = {n: "skipped" for n in ("test", "tray_native", "upgrade_from_published", "frontend", "browser", "source_install")}
    assert run(said, **skipped).returncode


def test_a_missing_or_unknown_job_is_not_a_pass():
    assert run().returncode == 0
    assert run(leave_out=("test",)).returncode and run(leave_out=("secrets",)).returncode
    assert run(extra={"new-job": {"result": "success", "outputs": {}}}).returncode
