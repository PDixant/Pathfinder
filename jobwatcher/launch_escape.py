"""Escaping for desktop launchers. Shell quoting and Desktop Entry quoting are different."""
from __future__ import annotations

import shlex


def shell_quote(value):
    """A POSIX shell word."""
    return shlex.quote(str(value))


def _desktop_string(text):
    """Any Desktop Entry value: a backslash starts an escape, so a real one is written twice."""
    return text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def desktop_exec_arg(value):
    """One Exec= argument in a freedesktop Desktop Entry. The file format is undone first and the
    quoting second, so the quoting's own backslashes are escaped again."""
    text = (str(value)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("`", "\\`")
            .replace("$", "\\$")
            .replace("%", "%%"))
    return _desktop_string(f'"{text}"')


def desktop_exec(command):
    return " ".join(desktop_exec_arg(part) for part in command)


def desktop_path(value):
    """Path= and Icon= values. Only Exec= has % codes, so a % here stays as it is."""
    return _desktop_string(str(value))
