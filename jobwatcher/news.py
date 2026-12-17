"""What's new, read from CHANGELOG.md: the words the Update window, the note after an update and the
releases on GitHub all use. Standard library only, so packaging/release.py can use it by itself.

Each version is a heading, then what changed as a list under Added, Changed or Fixed:

    ## 1.8.0 (2026-12-17): Updates you can read

    **Added**

    - **The short version in bold.** Then the detail.
"""
import re

_HEADING = re.compile(r"^## v?(\d+\.\d+\.\d+)(?: \((\d{4}-\d{2}-\d{2})\))?(?:: (.+))?\s*$")
_KIND = re.compile(r"^\*\*(Added|Changed|Fixed|Removed)\*\*\s*$")
_LEAD = re.compile(r"^\*\*(.+?)\*\*(.*)$", re.S)


def number(version):
    """"v1.10.0" as (1, 10, 0), so versions compare as numbers."""
    return tuple(int(x) for x in re.findall(r"\d+", str(version))[:3])


def plain(text):
    """Markdown as plain words: links, bold and code marks come out."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return " ".join(text.replace("**", "").replace("`", "").split())


def _item(kind, raw):
    """lead: the words it opens with in bold, so the app can show them that way too."""
    bold = _LEAD.match(raw)
    return {"kind": kind, "lead": plain(bold[1]) if bold else "", "text": plain(raw)}


def releases(text):
    """Every version in a changelog, newest first: {version, date, title, items, notes}."""
    out, current, kind, raw = [], None, "", []

    def close():
        if raw and current is not None and kind:
            current["items"].append(_item(kind, " ".join(raw)))
        raw.clear()

    for line in (text or "").splitlines():
        if line.startswith("## "):
            close()
            found, kind = _HEADING.match(line), ""
            current = {"version": found[1], "date": found[2], "title": (found[3] or "").strip(), "items": [], "notes": ""} if found else None
            if current:
                out.append(current)
            continue
        if current is None:
            continue
        current["notes"] += line + "\n"
        if re.match(r"^\*\*\w[\w' ]*\*\*\s*$", line):
            close()
            found = _KIND.match(line)
            kind = found[1] if found else ""
        elif line.startswith("- "):
            close()
            raw.append(line[2:])
        elif line.startswith("  ") and raw:
            raw.append(line.strip())
        elif not line.strip():
            close()
    close()
    for r in out:
        r["notes"] = r["notes"].strip()
    return out


def since(text, version):
    """The versions after this one, without their full notes: what the app shows."""
    return [{k: v for k, v in r.items() if k != "notes"} for r in releases(text) if number(r["version"]) > number(version)]
