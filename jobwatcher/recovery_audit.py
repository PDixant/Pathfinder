"""Compare explicit local snapshots. No enrollment, HTTP, settings load or state writes."""
import argparse
import csv
import json
from pathlib import Path
import sys

from .boards import FETCHERS, board_key
from .companies import entry_for


def missing_boards(rows, state):
    """Resolved boards without a matching CSV entry. Intent cannot be inferred."""
    if not isinstance(state, dict) or not isinstance(state.get("resolved", {}), dict):
        raise ValueError("Invalid run state")
    known, entries = set(), set()
    for row in rows:
        entries.add(entry_for(row).casefold())
        if row.get("board") and row.get("slug"):
            known.add(board_key(row["board"], row["slug"]))
    other = state.get("additional_sources") or {}
    if not isinstance(other, dict):
        raise ValueError("Invalid additional sources")
    for sources in other.values():
        if isinstance(sources, dict):
            for source in sources.values():
                if isinstance(source, dict) and isinstance(source.get("slug"), str) and isinstance(source.get("provider"), str):
                    known.add(board_key(source["provider"], source["slug"]))

    candidates = {}
    for entry, record in state.get("resolved", {}).items():
        if not isinstance(record, dict):
            continue
        provider, slug = record.get("provider"), record.get("slug")
        if not isinstance(provider, str) or provider not in FETCHERS or provider == "website":
            continue
        if not isinstance(slug, str) or not slug.strip() or "://" in slug:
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
    args = parser.parse_args(argv)
    try:
        with args.companies.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream, strict=True)
            reader.fieldnames = [field.strip().lower() for field in reader.fieldnames or []]
            if not {"company", "board", "slug"}.issubset(reader.fieldnames):
                raise ValueError("Missing columns")
            rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
        if not rows or any(not row.get("company") for row in rows):
            raise ValueError("Incomplete company list")
        state = json.loads(args.state.read_text(encoding="utf-8-sig"))
        if isinstance(state, dict) and state.get("company_changes_waiting"):
            print("Pending company saves. Resolve those before comparing snapshots.", file=sys.stderr)
            return 1
        boards = missing_boards(rows, state)
    except (OSError, ValueError, csv.Error):
        print("Cannot compare snapshots. Check the CSV and state file.", file=sys.stderr)
        return 1
    print("Review only. These boards may be intentionally removed or configured separately. Nothing was added.")
    for provider, slug in boards:
        print(json.dumps([provider, slug]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
