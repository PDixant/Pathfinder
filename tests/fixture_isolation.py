"""Test-only credential and network isolation. Never imported by production."""
import ipaddress
import os
import socket
import sys

CREDENTIALS = frozenset({
    "SERPER_API_KEY", "BRAVE_API_KEY", "SERPAPI_API_KEY", "HUNTER_API_KEY",
    "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY",
    "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "NTFY_TOPIC",
})
_PROXIES = frozenset({"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"})
_KEYRING_BACKEND = "keyring.backends.null.Keyring"
_installed = False


class ExternalNetworkBlocked(RuntimeError):
    """An unmocked external connection was attempted by a test."""


def sanitized_environment(env):
    """Copy an environment, dropping provider keys and inherited HTTP proxies."""
    clean = {k: v for k, v in env.items() if k.upper() not in CREDENTIALS | _PROXIES}
    clean.update(PYTHON_KEYRING_BACKEND=_KEYRING_BACKEND, NO_PROXY="*", GIT_ALLOW_PROTOCOL="file")
    return clean


def _loopback(host, *, numeric_ok=False):
    if isinstance(host, bytes):
        host = host.decode("ascii", errors="replace")
    if host is None or host == "localhost":
        return
    try:
        address = ipaddress.ip_address(host)
    except (ValueError, TypeError):
        address = None
    if address is not None and (numeric_ok or address.is_loopback):
        return
    # Do not include a URL, headers, credential or payload in this error.
    raise ExternalNetworkBlocked("External networking is disabled in Pathfinder tests; mock the transport.")


def _network_audit(event, args):
    # CPython audit hooks cover direct sockets and standard HTTP/SMTP/IMAP clients,
    # including calls in server threads. A numeric lookup cannot perform forward DNS.
    if event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex"):
        _loopback(args[0], numeric_ok=True)
    elif event == "socket.gethostbyaddr":
        _loopback(args[0])
    elif event == "socket.getnameinfo":
        _loopback(args[0][0])
    elif event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        sock, address = args[:2]
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address is not None:
            _loopback(address[0])


def isolate_test_process():
    """Call before app imports; keep the guard for the life of this Python process."""
    global _installed
    clean = sanitized_environment(os.environ)
    for name in tuple(os.environ):
        if name not in clean:
            os.environ.pop(name, None)
    os.environ.update(clean)
    if not _installed:
        sys.addaudithook(_network_audit)
        _installed = True
    # Also reset a backend cached before this fixture was imported. Unit tests may
    # still explicitly substitute a memory keyring; no real OS store is queried.
    try:
        import keyring
        from keyring.backends.null import Keyring
    except ImportError:
        return  # keyring is optional in the core dependency test pass
    keyring.set_keyring(Keyring())
