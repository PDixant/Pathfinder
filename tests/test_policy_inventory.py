"""Synthetic product policy labels. No user or provider data required."""
import datetime as dt
import itertools
import json
from collections import Counter

import jobwatcher as jw
from jobwatcher.filters import Rules, review_inventory_page, check_posting
from jobwatcher.store import PostingStore

NOW = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)


def policy(**overrides):
    return {**jw.DEFAULTS, "stack_keywords": ["React", "TypeScript"], "titles_include": ["Software Engineer"],
            "titles_exclude": ["Sales"], "regions": [{"name": "Local", "match": ["Toronto", "Canada"]}],
            "locations_exclude": ["Calgary"], "years_experience": 4, "years_over_ok": 0,
            "require_stack_match": True, "reject_clearance": True, "max_posted_age_hours": 24,
            "resume": {"skills": [], "min_skills": 0}, **overrides}


def sample():
    # Balanced policy challenge, not an estimate of real provider prevalence.
    for i, (source, title, location, body, age) in enumerate(itertools.product(
        ["greenhouse", "workday", "lever", "adp"], ["SWE", "Platform Builder", "Sales", "Senior Software Engineer"],
        ["Toronto", "Remote - Canada", "Toronto, CA; Seattle, WA", "", "Berlin"],
        ["React.js. No security clearance required.", "Required: TypeScript.", "React, 10 years of experience."],
        [1, 720]
    )):
        yield dict(key=f"{source}:tenant:{i}", title=title, locations=[location] if location else [],
                   posted=NOW-dt.timedelta(hours=age), text=body, url=f"https://example.test/jobs/{i}"), (
                       3 if title != "Sales" and location != "Berlin" else 0)


def benchmark(path):
    cfg = policy()
    rules = Rules(cfg)
    store = PostingStore(path)
    labels = {}
    try:
        for row, label in sample():
            board = row["key"].split(":")[0]
            store.save_board(board, "Example", board, [row], NOW, False, False)
            labels[row["key"]] = label
        counts = Counter()
        recovered = 0
        for offset in range(0, len(labels), 100):
            page = review_inventory_page(store, {}, rules, NOW, offset=offset, limit=100)
            counts.update(page["page_counts"])
            recovered += sum(labels[j["key"]] >= 2 and j["outcome"] in ("eligible", "review", "pending")
                             for j in page["jobs"])
        eligible = []
        ranker = jw.ranking.Ranker(cfg)
        for r in store.open_postings():
            match = check_posting(r, store.text_of, rules, NOW, rules.max_age)[2]
            if match:
                text = store.text_of(r["key"])
                rank = ranker.score(match, {"rank": ranker.read_text(text, match["title"])})
                eligible.append((rank["score"], r["key"]))
        relevant = sum(x >= 2 for x in labels.values())
        top = sorted(eligible, reverse=True)[:20]
        return dict(counts=counts, relevant=relevant, reached=recovered,
                    top=len(top), precision_hits=sum(labels[k] >= 2 for _, k in top), main=len(eligible))
    finally:
        store.close()


def test_synthetic_policy_benchmark(tmp_path):
    report = benchmark(tmp_path / "samples.db")
    print(json.dumps(report, sort_keys=True))
    assert report["reached"] == report["relevant"] == 288
    assert report["precision_hits"] == report["top"] == 20
    assert sum(report["counts"].values()) == 480
