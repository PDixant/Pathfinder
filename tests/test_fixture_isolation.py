"""Regression coverage: provider requests cannot leave the test process."""
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest
import requests

from fixture_isolation import CREDENTIALS, ExternalNetworkBlocked, sanitized_environment


def test_provider_credential_inventory_matches_application():
    from jobwatcher import keys
    assert set(keys.KEYS) <= CREDENTIALS
    assert keys._keyring() is None, "Tests must not access the OS password store"


def test_sanitized_environment_keeps_local_git_and_drops_keys_and_proxies():
    fake = {name: "fixture-only" for name in CREDENTIALS}
    fake.update(https_proxy="http://127.0.0.1:9999", HTTP_PROXY="http://127.0.0.1:9999",
                PATH="fixture-path", PYTHON_KEYRING_BACKEND="untrusted.backend")
    clean = sanitized_environment(fake)
    assert not CREDENTIALS.intersection(clean)
    assert "https_proxy" not in clean and "HTTP_PROXY" not in clean
    assert clean["PATH"] == "fixture-path"
    assert clean["PYTHON_KEYRING_BACKEND"] == "keyring.backends.null.Keyring"
    assert clean["GIT_ALLOW_PROTOCOL"] == "file"


def test_unmocked_provider_http_and_direct_sockets_are_blocked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fixture-only")
    with pytest.raises(ExternalNetworkBlocked):
        requests.get("https://provider.invalid", timeout=1)
    with pytest.raises(ExternalNetworkBlocked):
        socket.getaddrinfo("provider.invalid", 443)
    with pytest.raises(ExternalNetworkBlocked):
        socket.create_connection(("192.0.2.1", 443), timeout=1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        with pytest.raises(ExternalNetworkBlocked):
            sock.sendto(b"fixture", ("192.0.2.1", 53))


def test_loopback_fixture_connections_are_allowed():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname(), timeout=2):
            accepted, _ = listener.accept()
            accepted.close()


def test_isolated_child_drops_inherited_credentials_before_loading_keys(tmp_path):
    # Do not call a live provider, or read any real .env or password store.
    tests = Path(__file__).resolve().parent
    code = """
import os
from fixture_isolation import CREDENTIALS, isolate_test_process
isolate_test_process()
from jobwatcher import keys
assert keys._keyring() is None
keys.load_keys({})
assert not any(name in os.environ for name in CREDENTIALS)
"""
    env = sanitized_environment(os.environ)
    env.update({name: "fixture-only" for name in CREDENTIALS})
    env["JOBWATCHER_HOME"] = str(tmp_path)
    env["PYTHONPATH"] = os.pathsep.join((str(tests), str(tests.parent)))
    result = subprocess.run([sys.executable, "-c", code], env=env, cwd=tmp_path,
                            capture_output=True, timeout=30)
    assert result.returncode == 0, "Isolated child failed; no credentials or output included"
