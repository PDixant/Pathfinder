"""How well companies are found over two months, on made-up data that is the same every time.

    python tests/discovery_profile.py                     this checkout
    python tests/discovery_profile.py --code ../other     the code of another checkout, with this same script

Companies start hiring on fixed days. Google shows each one's posting for two days only (searches look back a day), as
it does with real ones. Some boards of the open list are gone, the list file is locked now and then, and one run is
killed. Counts are exact. They describe this made-up world, not the number of companies that you will find."""
import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent)]
import test_discovery_lifecycle as lifecycle  # noqa: E402

QUERIES = ["greenhouse.io react", "greenhouse.io frontend", "greenhouse.io design systems"]


def world(days, listed):
    """{company: day it starts hiring, which search shows it}, and the open list with its boards."""
    pick = random.Random(7)
    hiring = {f"late{i}": (pick.randrange(days), pick.choice(QUERIES)) for i in range(30)}
    boards = {"greenhouse:known": lifecycle.openings(1)}
    names = [f"list{i}" for i in range(listed)]
    fits = set()
    for i, name in enumerate(names):
        kind = pick.random()
        if kind < 0.10:
            boards[f"greenhouse:{name}"] = 404
        elif kind < 0.14:
            fits.add(name)
            boards[f"greenhouse:{name}"] = lifecycle.openings(1000 + i)
        else:
            boards[f"greenhouse:{name}"] = lifecycle.openings(1000 + i, place="Berlin")
    return hiring, names, boards, fits


def measure(code, days, listed, per_run):
    hiring, names, boards, fits = world(days, listed)
    locked, killed = {5, 6, 21, 40}, {12}
    settings = {"explore": {"enabled": True, "boards_per_run": per_run},
                "search": {"built_queries": False, "my_queries": QUERIES, "pages_per_query": 1, "judge_after_runs": 6}}
    sent, listed_reads, repeats, asked = Counter(), 0, 0, Counter()
    with tempfile.TemporaryDirectory() as folder:
        home = lifecycle.Home(Path(folder))
        for day in range(days):
            now = {k: v for k, v in boards.items()}
            shown = {}
            for name, (start, query) in hiring.items():
                if start <= day:
                    now[f"greenhouse:{name}"] = lifecycle.openings(5000 + int(name[4:]))
                if start <= day < start + 2:
                    shown.setdefault(query, []).append([f"https://job-boards.greenhouse.io/{name}/jobs/1", ""])
            before = {r["slug"] for r in home.rows()}
            made = dict(now=(lifecycle.START + lifecycle.dt.timedelta(days=day)).isoformat(), boards=now, search=shown,
                        listing={"greenhouse": names}, settings=settings, run={"search": True},
                        csv="locked" if day in locked else "", die="postings" if day in killed else "")
            (home.folder / "world.json").write_text(json.dumps(made), encoding="utf-8")
            done = subprocess.run([sys.executable, str(lifecycle.HERE / "discovery_world.py"), str(home.folder / "world.json")],
                                  env={**os.environ, "JOBWATCHER_HOME": folder, "PATHFINDER_CODE": str(code)},
                                  cwd=folder, capture_output=True, text=True, timeout=300)
            if done.returncode == 9:
                continue
            assert done.returncode == 0, done.stderr
            out = json.loads(done.stdout.strip().splitlines()[-1])
            sent["search"] += out["sent"].get("search", 0)
            for board, count in out["sent"].items():
                slug = board.partition(":")[2]
                if slug.startswith("list") and slug not in before:
                    listed_reads += count
                    repeats += count * (asked[slug] > 0)
                    asked[slug] += 1
        rows = home.rows()
    mine = {r["slug"] for r in rows}
    eligible = set(hiring) | fits
    found = mine & eligible
    requests = sent["search"] + listed_reads
    return {"days": days, "eligible": len(eligible), "in the list": len(found), "from search": len(found & set(hiring)),
            "from open list": len(found & fits), "lost": sorted(eligible - found)[:8], "duplicates": len(rows) - len(mine),
            "irrelevant": len(mine - eligible - {"known"}), "searches sent": sent["search"], "open list requests": listed_reads,
            "asked again": repeats, "requests per company": round(requests / max(1, len(found)), 1)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--code", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--listed", type=int, default=400)
    parser.add_argument("--per-run", type=int, default=50)
    args = parser.parse_args()
    print(json.dumps(measure(args.code.resolve(), args.days, args.listed, args.per_run), indent=2))
