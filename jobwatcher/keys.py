"""API keys and the Gmail app password.

Looked up in this order: real environment variables, then the operating system's password
store (Windows Credential Manager, the macOS Keychain, or on Linux the desktop keyring through
Secret Service, all through the keyring package), then the .env file. The desktop app saves keys to
the password store and takes them out of .env.

A computer with no password store (or only one that keeps secrets in a plain file) gets keys in
.env only after you agree to that, and the file is made readable by your account alone.
"""
from __future__ import annotations

import contextlib
import imaplib
import os
import ssl
import tempfile
from pathlib import Path

from .base import *  # noqa: F401,F403

SERVICE = "Job Watcher"  # the app's first name: kept, so keys saved before the rename are still found
KEYS = {
    "SERPER_API_KEY": "Serper (web search)",
    "BRAVE_API_KEY": "Brave Search",
    "SERPAPI_API_KEY": "SerpApi",
    "HUNTER_API_KEY": "Hunter (finds recruiters)",
    "ANTHROPIC_API_KEY": "Anthropic (Claude: fit scores, resumes, email drafts)",
    "GEMINI_API_KEY": "Google Gemini",
    "OPENAI_API_KEY": "OpenAI (or OpenAI-compatible APIs)",
    "GMAIL_ADDRESS": "Gmail address",
    "GMAIL_APP_PASSWORD": "Gmail app password",
    "NTFY_TOPIC": "ntfy topic (phone alerts)",
}
# Convert / fit / drafts: which AI is active. Ollama needs no API key (local server).
AI_PROVIDERS = {
    "anthropic": ("ANTHROPIC_API_KEY", "Anthropic (Claude)"),
    "gemini": ("GEMINI_API_KEY", "Google Gemini"),
    "openai": ("OPENAI_API_KEY", "OpenAI"),
    "ollama": (None, "Ollama (local)"),
}
SOURCES = {}  # name -> "environment", "password store" or ".env", filled by load_keys


def active_ai_provider(cfg=None):
    a = (cfg or {}).get("ai") or {}
    raw = a.get("active_ai") or a.get("provider") or "anthropic"  # provider: older name, if any
    return raw if raw in AI_PROVIDERS else "anthropic"


def ai_key_name(provider=None, cfg=None):
    return AI_PROVIDERS[provider or active_ai_provider(cfg)][0]


def ai_key_set(cfg=None):
    """True when Convert/fit can run for the active provider. Ollama is always ready (no key)."""
    provider = active_ai_provider(cfg)
    if provider == "ollama":
        return True
    name = ai_key_name(provider=provider, cfg=cfg)
    return bool(name and os.environ.get(name, "").strip())


class NoPasswordStore(ValueError):
    """There's no password store, and you haven't agreed to a plain file yet."""


def open_verified_imap(host, *, timeout):
    """Authenticate the mail server before the caller supplies an app password."""
    return imaplib.IMAP4_SSL(host, ssl_context=ssl.create_default_context(), timeout=timeout)


def _secure(backend):
    """A real password store, not a stand-in that refuses everything or keeps secrets in plain text."""
    kind = f"{type(backend).__module__}.{type(backend).__name__}".lower()
    return not any(bad in kind for bad in ("fail", "null", "plaintext", "keyrings.alt", "uncrypted", "chainer"))


def _keyring():
    try:
        import keyring
        backend = keyring.get_keyring()
        if not _secure(backend):
            from keyring.backends import chainer  # several stores at once: fine if any is a real one
            if not (isinstance(backend, chainer.ChainerBackend) and any(_secure(b) for b in backend.backends)):
                return None
        return keyring
    except Exception:  # not installed, or no password store on this computer
        return None


def store_available():
    return _keyring() is not None


def store_name():
    """What the password store is called on this computer, for the Keys screen."""
    if not store_available():
        return None
    return {"win32": "Windows Credential Manager", "darwin": "the macOS Keychain"}.get(
        sys.platform, "your desktop keyring (Secret Service: GNOME Keyring or KDE Wallet)")


def load_keys(env_values):
    """Put each key into os.environ. env_values = what .env holds."""
    store = _keyring()
    for name in KEYS:
        if name in os.environ and SOURCES.get(name) is None:
            SOURCES[name] = "environment"
            continue
        if name in os.environ:
            continue
        value = None
        if store:
            try:
                value = store.get_password(SERVICE, name)
            except Exception:
                value = None
            if value:
                SOURCES[name] = "password store"
        if not value and env_values.get(name):
            value = env_values[name]
            SOURCES[name] = ".env"
        if value:
            os.environ[name] = value
    for name, value in env_values.items():  # anything else in .env
        if name not in KEYS and name not in os.environ:
            os.environ[name] = value


def status():
    return [{"name": n, "label": label, "set": bool(os.environ.get(n)), "source": SOURCES.get(n) if os.environ.get(n) else None,
             "preview": _mask(os.environ.get(n, ""), secret=n != "GMAIL_ADDRESS")} for n, label in KEYS.items()]


def _mask(value, secret=True):
    if not value:
        return ""
    if not secret:
        return value
    return ("•" * 6) + value[-4:] if len(value) > 8 else "•" * len(value)


def save_key(name, value, env_path=None, plain_file_ok=False):
    """Save to the password store (and take it out of .env). With no password store, save to .env
    only if plain_file_ok (you agreed), else raise NoPasswordStore. Returns where it went."""
    if name not in KEYS:
        raise ValueError(f"Unknown key {name}")
    value = value.strip()
    if not value:
        raise ValueError("The key is empty")
    if any(c in value for c in "\r\n\0"):
        raise ValueError("A key is one line of text")
    env_path = env_path or ENV_PATH
    store = _keyring()
    if store:
        store.set_password(SERVICE, name, value)
        _remove_from_env(env_path, name)
        where = "password store"
    elif not plain_file_ok:
        raise NoPasswordStore("This computer has no password store, so the key would be saved in .env, a plain "
                              "text file only your account can read. Save it under Settings, Connections, and agree to that.")
    else:
        _write_env(env_path, name, value)
        where = ".env"
    os.environ[name] = value
    SOURCES[name] = where
    return where


def delete_key(name, env_path=None):
    """Remove a key from the password store and .env, and clear it for this session.

    Keys that came from the process environment are cleared for this run too; they can
    reappear on the next start if the OS still exports them.
    """
    if name not in KEYS:
        raise ValueError(f"Unknown key {name}")
    was_environment = SOURCES.get(name) == "environment"
    store = _keyring()
    if store:
        try:
            store.delete_password(SERVICE, name)
        except Exception:
            pass
    _remove_from_env(env_path or ENV_PATH, name)
    os.environ.pop(name, None)
    SOURCES.pop(name, None)
    return {"was_environment": was_environment}


def _env_candidates(path=None):
    """The .env file Pathfinder writes and the .env.txt name Notepad may leave behind."""
    path = path or ENV_PATH
    out = []
    for candidate in (path, path.with_name(path.name + ".txt")):
        if candidate not in out:
            out.append(candidate)
    return out


def _env_lines(path):
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return []
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
    return text.splitlines()


def _is_line_for(line, name):
    key = line.split("=", 1)[0].strip().removeprefix("export ").strip() if "=" in line else ""
    return key == name


def _remove_from_env(path, name):
    for candidate in _env_candidates(path):
        lines = _env_lines(candidate)
        kept = [l for l in lines if not _is_line_for(l, name)]
        if len(kept) != len(lines):
            if kept:
                write_private(candidate, "\n".join(kept) + "\n")
            else:
                if candidate.is_symlink() or candidate.exists():
                    candidate.unlink()


def _write_env(path, name, value):
    lines = [l for l in _env_lines(path) if not _is_line_for(l, name)]
    lines.append(f"{name}={value}")
    write_private(path, "\n".join(lines) + "\n")


def private_file(path):
    """Readable and writable by your account only (Mac and Linux; on Windows your user folder is already yours)."""
    if os.name == "posix":
        os.chmod(path, 0o600)


def write_private(path, text, encoding="utf-8"):
    """Atomically replace a secret-bearing file with mode 0600 from the first write."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        path.unlink()
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        # mkstemp makes the file 0600 from the start; fdopen owns fd from here and closes it once
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        replace_file(tmp, path)
        private_file(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


class _NotTested(Exception):
    """The key wasn't tried. The message says why."""


def _paid_check(cfg, send):
    """Serper and Brave have no free way to check a key. So it costs one search, which counts and has to fit in your
    monthly limit like every other one."""
    from .config import DEFAULTS
    from .tracked import CountUnknown, Meter
    month = dt.datetime.now().astimezone().strftime("%Y-%m")
    limit = ((cfg or {}).get("search") or {}).get("monthly_query_limit", DEFAULTS["search"]["monthly_query_limit"])
    meter = Meter("search")
    try:
        if not meter.reserve(month, 1, limit):
            raise _NotTested("Not tested: a test uses one search, and this month's limit is used up. Raise it in Settings, "
                             "Finding companies, or test the key next month.")
        try:
            r = send()
        except requests.RequestException as exc:
            if never_sent(exc):
                meter.take_back(month, 1)
            raise
        if 300 <= r.status_code < 500:
            meter.take_back(month, 1)
        return r
    except CountUnknown as exc:
        raise _NotTested(f"Not tested: a test uses one search, and this month's count isn't known. {exc}.") from exc
    except OSError as exc:
        if isinstance(exc, requests.RequestException):
            raise
        raise _NotTested(f"Not tested: a test uses one search, and that couldn't be noted ({exc.__class__.__name__}).") from exc
    finally:
        with contextlib.suppress(OSError):  # it was noted before it was sent
            meter.close()


def test_key(name, cfg=None):
    """Check a key with the service. Returns (ok, message). Uses no search credits where the
    service allows it."""
    value = os.environ.get(name, "")
    if not value:
        return False, "Not set."
    try:
        if name == "HUNTER_API_KEY":
            r = requests.get("https://api.hunter.io/v2/account", allow_redirects=False, params={"api_key": value}, timeout=15)
            if r.status_code != 200:
                return False, f"Hunter refused the key ({r.status_code})."
            data = r.json().get("data") or {}
            searches = (data.get("requests") or {}).get("searches") or {}
            return True, (f"Works. {searches.get('used', 0)} of {searches.get('available', '?')} searches used this "
                          f"month{', resets ' + data['reset_date'] if data.get('reset_date') else ''}.")
        if name == "NTFY_TOPIC":
            from .alerts import send
            ok = send({"alerts": {**((cfg or {}).get("alerts") or {}), "ntfy_topic": value}},
                      "Pathfinder test", "Phone alerts work. New matches will show up here.")
            return (True, "Sent a test alert. Check your phone.") if ok else (False, "ntfy didn't accept the alert.")
        if name == "ANTHROPIC_API_KEY":
            r = requests.get("https://api.anthropic.com/v1/models", allow_redirects=False, timeout=15,
                             headers={"x-api-key": value, "anthropic-version": "2026-10-21"})
            if r.status_code != 200:
                return False, f"Anthropic refused the key ({r.status_code})."
            return True, "Works. The check is free."
        if name == "GEMINI_API_KEY":
            r = requests.get("https://generativelanguage.googleapis.com/v1beta/models", allow_redirects=False, timeout=15,
                             headers={"x-goog-api-key": value})
            if r.status_code != 200:
                return False, f"Google refused the Gemini key ({r.status_code})."
            return True, "Works. The check is free."
        if name == "OPENAI_API_KEY":
            r = requests.get("https://api.openai.com/v1/models", allow_redirects=False, timeout=15,
                             headers={"Authorization": f"Bearer {value}"})
            if r.status_code != 200:
                return False, f"OpenAI refused the key ({r.status_code})."
            return True, "Works. The check is free."
        if name == "SERPAPI_API_KEY":
            r = requests.get("https://serpapi.com/account", allow_redirects=False, params={"api_key": value}, timeout=15)
            if r.status_code != 200:
                return False, f"SerpApi refused the key ({r.status_code})."
            return True, f"Works. {r.json().get('total_searches_left', '?')} searches left."
        if name == "SERPER_API_KEY":
            r = _paid_check(cfg, lambda: requests.post(
                "https://google.serper.dev/search", allow_redirects=False, json={"q": "software engineer jobs", "num": 1},
                headers={"X-API-KEY": value}, timeout=15))
            if r.status_code != 200:
                return False, f"Serper refused the key ({r.status_code})."
            return True, "Works. The check used one search."
        if name == "BRAVE_API_KEY":
            r = _paid_check(cfg, lambda: requests.get(
                "https://api.search.brave.com/res/v1/web/search", allow_redirects=False, params={"q": "jobs", "count": 1},
                headers={"X-Subscription-Token": value, "Accept": "application/json"}, timeout=15))
            if r.status_code != 200:
                return False, f"Brave refused the key ({r.status_code})."
            return True, "Works. The check used one search."
        if name in ("GMAIL_APP_PASSWORD", "GMAIL_ADDRESS"):
            address, password = os.environ.get("GMAIL_ADDRESS", ""), os.environ.get("GMAIL_APP_PASSWORD", "")
            if not (address and password):
                return False, "Set both the Gmail address and the app password."
            server = ((cfg or {}).get("outreach") or {}).get("imap_server", "imap.gmail.com")
            box = open_verified_imap(server, timeout=15)
            try:
                box.login(address, password.replace(" ", ""))
            finally:
                try:
                    box.logout()
                except Exception:
                    pass
            return True, f"Signed in to {server}."
    except _NotTested as exc:
        return False, str(exc)
    except imaplib.IMAP4.error:
        return False, "Gmail refused the address and app password."
    except ssl.SSLCertVerificationError:
        return False, "Couldn't verify the mail server. No password was sent."
    except requests.RequestException as exc:
        return False, f"Could not reach the service ({exc.__class__.__name__})."
    except OSError as exc:
        return False, f"Could not connect ({exc})."
    return False, "No check for this key."


__all__ = [n for n in list(globals()) if not n.startswith("__")]
