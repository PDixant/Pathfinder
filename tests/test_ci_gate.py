"""The one check that branch protection can require must cover every job, and must not pass by accident."""
import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

WORKFLOW = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
JOBS = re.findall(r"^  ([\w-]+):$", WORKFLOW.split("\njobs:\n", 1)[1], re.M)
GATE = WORKFLOW.split("\n  all-checks:\n", 1)[1]


def run(**results):
    code = textwrap.dedent(GATE.split("run: |\n", 1)[1])
    needs = {name: {"result": results.get(name.replace("-", "_"), "success")} for name in JOBS if name != "all-checks"}
    return subprocess.run([sys.executable, "-c", code], env={**os.environ, "NEEDS": json.dumps(needs)}, capture_output=True, text=True).returncode


def test_the_gate_waits_for_every_other_job():
    needs = re.search(r"needs: \[([^\]]+)\]", GATE).group(1).split(", ")
    assert sorted(needs) == sorted(set(JOBS) - {"all-checks"})
    assert "    if: always()\n" in GATE


@pytest.mark.parametrize("results,ok", [
    ({}, True), ({"frontend": "skipped", "browser": "skipped", "source_install": "skipped"}, True), ({"test": "failure"}, False),
    ({"test": "cancelled"}, False), ({"secrets": "skipped"}, False), ({"changes": "failure", "test": "skipped"}, False), ({"dependencies": "failure"}, False)])
def test_the_gate_passes_only_when_it_should(results, ok):
    assert (run(**results) == 0) is ok
