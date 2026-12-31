"""Writes the account service's addresses into a beta that is about to be built. Run: python packaging/beta_account.py [--check]

Reads the same PATHFINDER_ACCOUNT_* names as jobwatcher/account.py, from the environment. They are addresses and public names, which
anyone with the app can read. A secret never belongs here, so anything that looks like one stops the build. Without the variables
nothing is written, and that beta has no accounts.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

TARGET = Path(__file__).resolve().parent.parent / "jobwatcher" / "account_service.json"
NEEDED = ("PATHFINDER_ACCOUNT_API", "PATHFINDER_ACCOUNT_ISSUER", "PATHFINDER_ACCOUNT_CLIENT")
OPTIONAL = ("PATHFINDER_ACCOUNT_RESOURCE", "PATHFINDER_ACCOUNT_PORT")
SECRET = re.compile(r"(sk|rk|pk)_(test|live)_|whsec_|\bre_\w{8}|-----BEGIN|eyJ[\w-]{10}|secret|password", re.I)


def problems(values: dict[str, str]) -> list[str]:
    out = [f"{k} is missing" for k in NEEDED if not values.get(k)]
    out += [f"{k} looks like a secret" for k, v in values.items() if SECRET.search(v)]
    for k in NEEDED[:2]:
        u = urlsplit(values.get(k, ""))
        if values.get(k) and (u.scheme != "https" or not u.hostname or u.username or u.query or u.fragment or u.hostname in ("localhost", "127.0.0.1")):
            out.append(f"{k} must be a plain https address")
    if not re.fullmatch(r"[\w.-]{1,100}", values.get(NEEDED[2]) or "x"):
        out.append(f"{NEEDED[2]} isn't a client name")
    if not re.fullmatch(r"\d{0,5}", values.get(OPTIONAL[1], "")):
        out.append(f"{OPTIONAL[1]} isn't a port")
    return out


def main(argv: list[str]) -> int:
    values = {k: os.environ[k].strip() for k in (*NEEDED, *OPTIONAL) if os.environ.get(k, "").strip()}
    if not values:
        TARGET.unlink(missing_ok=True)
        print("No account service: this beta has no accounts.")
        return 0
    bad = problems(values)
    if bad:
        print("Not written. " + "; ".join(bad) + ".", file=sys.stderr)  # the names only, never a value
        return 1
    if "--check" not in argv:
        TARGET.write_text(json.dumps(values, indent=1) + "\n", encoding="utf-8")
    print(f"Accounts: {values[NEEDED[0]]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
