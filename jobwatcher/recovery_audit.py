"""Compare explicit local snapshots. No enrollment, HTTP, settings load or state writes."""
import argparse
import csv
import json
import os
from pathlib import Path
import re
import stat
import sys

# Direct source invocation must not finish a pending app update on package import.
if __name__ == "__main__" and not __package__:
    os.environ["PATHFINDER_MAINTENANCE"] = "off"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from jobwatcher.boards import FETCHERS, board_key  # noqa: E402
from jobwatcher.companies import entry_for  # noqa: E402


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate state key")
    return result


def _identity(source):
    if not isinstance(source, dict):
        raise ValueError("Invalid board")
    provider, slug = source.get("provider"), source.get("slug")
    if not (isinstance(provider, str) and provider.strip() and isinstance(slug, str) and slug.strip()):
        raise ValueError("Incomplete board")
    return provider.strip().lower(), slug.strip()


def check_local(path):
    """Check each component before descending into an offline snapshot directory."""
    if str(path).startswith(("//", "\\\\")) or ".." in path.parts or (path.drive and not path.root):
        raise ValueError("Expected a local path")
    for part in (*reversed(path.parents), path):
        reserved = os.path.isreserved(part.name) if hasattr(os.path, "isreserved") else part.is_reserved()
        if ":" in part.name or reserved:
            raise ValueError("Expected an ordinary file name")
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Use an unlinked copy")
    return info


def _invalid_number(value):
    raise ValueError("Not a JSON number")


def missing_boards(rows, state):
    """Resolved boards without a matching CSV entry. Intent cannot be inferred."""
    if not isinstance(state, dict) or not isinstance(state.get("resolved"), dict):
        raise ValueError("Invalid run state")
    if {"version", "schema_version", "state_version", "schema"} & state.keys():
        raise ValueError("Only unversioned run snapshots are supported")
    known, entries = set(), set()
    for row in rows:
        entries.add(entry_for(row).casefold())
        if row.get("board") and row.get("slug"):
            known.add(board_key(row["board"], row["slug"]))
    other = state.get("additional_sources", {})
    if not isinstance(other, dict):
        raise ValueError("Invalid additional sources")
    for sources in other.values():
        if not isinstance(sources, dict):
            raise ValueError("Invalid alternate boards")
        for source in sources.values():
            known.add(board_key(*_identity(source)))

    candidates = {}
    for entry, record in state["resolved"].items():
        if not entry.strip():
            raise ValueError("Missing entry")
        provider, slug = _identity(record)
        if provider not in FETCHERS or provider == "website":
            continue
        # Never echo URLs, arbitrary paths, query strings, or credentials as board identifiers.
        pattern = r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}"
        if provider == "workday":
            pattern += r"(?:/wd[0-9]+/[a-zA-Z0-9_-]{1,128})?"
        if not re.fullmatch(pattern, slug):
            continue
        key = board_key(provider, slug)
        if entry.casefold() in entries:
            known.add(key)
        candidates.setdefault(key, (provider, slug))
    return sorted(value for key, value in candidates.items() if key not in known)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("companies", type=Path)
    parser.add_argument("state", type=Path)
    parser.add_argument("--configured", action="append", default=[], metavar="PROVIDER:SLUG",
                        help="exclude an extra company from settings (repeatable)")
    args = parser.parse_args(argv)
    try:
        for path in (args.companies, args.state):
            if not stat.S_ISREG(check_local(path).st_mode):
                raise ValueError("Expected local snapshot files")
        if args.companies.samefile(args.state):
            raise ValueError("Expected two snapshots")
        prefix = args.state.stem.casefold() + ".waiting-"
        if any(f.name.casefold().startswith(prefix) and f.name.casefold().endswith(".json")
               for f in args.state.parent.iterdir()):
            print("Deferred state writes found. Finish recovery in the app first.", file=sys.stderr)
            return 1
        with args.companies.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            reader.fieldnames = [field.strip().lower() for field in reader.fieldnames or []]
            if "" in reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
                raise ValueError("Duplicate columns")
            if not {"company", "board", "slug"}.issubset(reader.fieldnames):
                raise ValueError("Missing columns")
            rows = []
            for row in reader:
                if None in row or any(v is None or "\x00" in v for v in row.values()):
                    raise ValueError("Unexpected column count")
                rows.append({k: v.strip() for k, v in row.items()})
        if not rows or any(not row.get("company") for row in rows):
            raise ValueError("Incomplete company list")
        for extra in args.configured:
            provider, _, slug = extra.partition(":")
            if provider.lower() not in FETCHERS or not slug.strip():
                raise ValueError("Invalid configured board")
            rows.append({"company": extra, "board": provider, "slug": slug.strip()})
        state = json.loads(args.state.read_text(encoding="utf-8-sig"),
                           object_pairs_hook=_unique, parse_constant=_invalid_number)
        if isinstance(state, dict) and "company_changes_waiting" in state:
            print("Pending company saves. Resolve those before comparing snapshots.", file=sys.stderr)
            return 1
        boards = missing_boards(rows, state)
    except (OSError, ValueError, csv.Error, RecursionError):
        print("Cannot compare snapshots. Check the CSV and state file.", file=sys.stderr)
        return 1
    print("Review only. These boards may be intentionally removed or configured separately. Nothing was added.")
    for provider, slug in boards:
        print(json.dumps([provider, slug]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
