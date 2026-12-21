"""Escaping for desktop launchers. Shell quoting and Desktop Entry quoting are different."""
from __future__ import annotations

import shlex


def shell_quote(value):
    """A POSIX shell word."""
    return shlex.quote(str(value))


def desktop_exec_arg(value):
    """One Exec= argument in a freedesktop Desktop Entry."""
    text = (str(value)
            .replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("`", "\\`")
            .replace("$", "\\$")
            .replace("%", "%%"))
    return f'"{text}"'


def desktop_exec(command):
    return " ".join(desktop_exec_arg(part) for part in command)


def desktop_path(value):
    """Path= and Icon= values: escape field codes, keep the rest readable."""
    return str(value).replace("%", "%%")
