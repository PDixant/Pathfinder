"""Every test runs against a throwaway Pathfinder folder, never your real one.
JOBWATCHER_HOME has to be set before jobwatcher is imported, so it happens here."""
import json
import os
import shutil
import sys
import tempfile
import threading

import pytest
from pathlib import Path

from fixture_isolation import isolate_test_process

_CI = os.environ.get("GITHUB_ACTIONS") == "true"
_HEARTBEAT_SECONDS = 60

ROOT = Path(__file__).resolve().parent.parent
HOME = Path(tempfile.mkdtemp(prefix="jobwatcher-test-"))
os.environ["JOBWATCHER_HOME"] = str(HOME)
os.environ["PATHFINDER_TEST_AS_STABLE"] = "1"  # on prod-beta: test_beta_identity.py tests the beta itself
os.environ["PATHFINDER_ALLOW_PRIVATE_SITES"] = "1"  # the fake careers sites run on this computer
isolate_test_process()
sys.path.insert(0, str(ROOT))

# The shipped settings, made fast for tests: no pause between requests to the local test sites.
config = (ROOT / "config.toml").read_text(encoding="utf-8")
config = config.replace("# website_seconds_between_requests = 1.0", "website_seconds_between_requests = 0.0")
config = config.replace('companies_file = "my_companies.csv"', 'companies_file = "companies.csv"')
# The open company list lives on the internet; its own test uses fake responses.
config = config.replace("[explore]\n", "[explore]\nenabled = false\n", 1)
(HOME / "my_settings.toml").write_text(config, encoding="utf-8")  # your own settings file
for name in ("about_me.example.md",):
    shutil.copy(ROOT / name, HOME / name)


@pytest.fixture(autouse=True)
def _nothing_paid_for_yet():
    """Tests that share this folder would share the month's searches and credits too. Without the copy in the run state,
    because paid.db missing beside that means that a count was lost."""
    for file in (HOME / ".app_window").glob("paid.*"):
        file.unlink()
    path = HOME / "job_watcher_state.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if state.pop("paid_copied", None):
        for section, field in (("search", "queries_by_month"), ("hunter", "credits_by_month")):
            state.get(section, {}).pop(field, None)
        path.write_text(json.dumps(state), encoding="utf-8")


def pytest_collection_finish(session):
    if _CI:
        print(f"COLLECTED {len(session.items)} tests", flush=True)


def pytest_runtest_logstart(nodeid, location):
    if _CI:
        print(f"START {nodeid}", flush=True)


@pytest.fixture(autouse=True)
def _ci_test_heartbeat(request):
    """GitHub Actions only prints pytest output when the step finishes; heartbeats show the active test."""
    if not _CI:
        yield
        return
    stop = threading.Event()
    nodeid = request.node.nodeid

    def beat():
        while not stop.wait(_HEARTBEAT_SECONDS):
            print(f"STILL {nodeid}", flush=True)

    threading.Thread(target=beat, daemon=True).start()
    yield
    stop.set()
