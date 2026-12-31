"""Read-only matching diagnostic and offline evaluation.

Nothing here writes postings.db, settings, or the tracker. Run:

    python -m jobwatcher.eval
    python -m jobwatcher.eval --anonymize
"""
from __future__ import annotations

import argparse
import math
import sqlite3
import sys
from collections import Counter

from .base import *  # noqa: F401,F403
from .config import config_from_text, DEFAULTS, CONFIG_PATH
from .filters import Rules, inspect_posting
from .ranking import Ranker, same_job_groups
from .signals import years_required
from .store import PostingStore
from .tracked import is_application


CODES = ("title", "undated", "old", "region", "no_text", "stack", "resume", "years",
         "clearance", "citizenship", "no_sponsorship", "on_site", "generic")


def _open_readonly(path):
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True, timeout=30)
    db.row_factory = sqlite3.Row
    return db


class _Snapshot(PostingStore):
    """Bypass PostingStore initialization: no migrations or changes, even on a legacy copy."""
    def __init__(self, path):
        self.db = _open_readonly(path)
        self.db.execute("BEGIN")

    def open_postings(self, boards=None):
        columns = {r[1] for r in self.db.execute("PRAGMA table_info(postings)")}
        extra = ", facts" if "facts" in columns else ""
        return self.db.execute("SELECT key, board, company, provider, title, locations, url, posted, first_seen,"
                               " baseline, text IS NOT NULL AS has_text" + extra + " FROM postings WHERE open=1")

    def jobs(self):
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone():
            return {}
        return {r["key"]: json.loads(r["data"]) for r in self.db.execute("SELECT key,data FROM jobs")}

    def close(self):
        self.db.close()


def _tier(score):
    if score is None:
        return "Unscored"
    if score >= 7:
        return "Strong"
    if score >= 4.5:
        return "Good"
    if score >= 1.5:
        return "Fair"
    return "Weak"


def _appeared(row):
    posted = parse_date(row["posted"])
    if posted:
        return posted
    if row["baseline"]:
        return None
    return parse_date(row["first_seen"])


def diagnose(cfg, db_path, now=None, days=7, anonymize=False):
    """Drop-off, sole failures, missing descriptions, tiers, and false-Strong rate."""
    now = now or dt.datetime.now(dt.timezone.utc)
    path = Path(db_path)
    if not path.exists():
        return {
            "ok": False,
            "reason": "no_database",
            "message": f"No postings database at {path.name}. Funnel counts were not invented.",
        }
    rules = Rules(cfg)
    store = _Snapshot(path)
    try:
        jobs = {}
        try:
            jobs = store.jobs()
        except sqlite3.Error:
            jobs = {}
        window = dt.timedelta(days=days)
        fail = Counter()
        sole = Counter()
        pending = 0
        likely_no_text = 0
        examples = []
        open_recent = 0
        for row in store.open_postings():
            appeared = _appeared(row)
            if appeared is None or now - appeared > window:
                continue
            open_recent += 1
            seen = inspect_posting(row, store.text_of, rules, now, rules.max_age)
            if seen["pending"]:
                pending += 1
                if rules.title_ok(row["title"]) and rules.region_for(json.loads(row["locations"] or "[]")):
                    likely_no_text += 1
            codes = [m[0] for m in seen["misses"]]
            if seen["code"]:
                fail[seen["code"]] += 1
            if len(codes) == 1:
                sole[codes[0]] += 1
            if len(examples) < 10 and (seen["code"] or seen["pending"]):
                company = "" if anonymize else (row["company"] or "")
                examples.append({
                    "title": "" if anonymize else row["title"],
                    "company": company,
                    "code": seen["code"] or ("pending" if seen["pending"] else ""),
                    "reason": seen["code"] or "description still being read",
                })
        ranker = Ranker(cfg)
        ranks = {}
        texts = {}
        for key, job in jobs.items():
            text = store.text_of(key) or ""
            texts[key] = text
            sig = {"years": years_required(text), "rank": ranker.read_text(text, job.get("title") or "")}
            ranks[key] = ranker.score(job, sig)
        repeats = {k for k, (first, _) in same_job_groups(jobs.values(), ranks, texts).items() if first != k}
        open_jobs = {k: j for k, j in jobs.items()
                     if j.get("open") and k not in repeats and not is_application(j)
                     and (j.get("status") or "New") in ("New", "Old")}
        tiers = Counter(_tier((ranks.get(k) or {}).get("score")) for k in open_jobs)
        strong = [k for k in open_jobs if _tier((ranks.get(k) or {}).get("score")) == "Strong"]
        skipped_strong = sum(1 for k, j in jobs.items()
                             if (j.get("status") or "") == "Skipped"
                             and _tier((ranks.get(k) or {}).get("score")) == "Strong")
        false_strong = (skipped_strong / len(strong)) if strong else 0.0
        return {
            "ok": True,
            "days": days,
            "open_recent": open_recent,
            "fail": {code: fail[code] for code in CODES if fail[code]},
            "sole": {code: sole[code] for code in CODES if sole[code]},
            "pending_descriptions": pending,
            "likely_matches_without_text": likely_no_text,
            "tiers": dict(tiers),
            "false_strong_rate": round(false_strong, 3),
            "examples": examples,
        }
    finally:
        store.close()


def _dcg(rels):
    return sum((2 ** rel - 1) / math.log2(i + 2) for i, rel in enumerate(rels))


def evaluate(cfg, db_path, labels=None, now=None, anonymize=False, days=7):
    """Precision@k, nDCG@20, false-Strong, Close-match recall. Labels are {key: 0..3}."""
    report = diagnose(cfg, db_path, now=now, anonymize=anonymize, days=days)
    if not report.get("ok"):
        return report
    labels = labels or {}
    store = _Snapshot(db_path)
    try:
        jobs = store.jobs()
        ranker = Ranker(cfg)
        scored = []
        texts = {}
        ranks = {}
        for key, job in jobs.items():
            if not job.get("open") or is_application(job) or job.get("status") not in (None, "New", "Old"):
                continue
            text = store.text_of(key) or ""
            texts[key] = text
            sig = {"years": years_required(text), "rank": ranker.read_text(text, job.get("title") or "")}
            rank = ranker.score(job, sig) or {"score": 0}
            ranks[key] = rank
            scored.append((rank.get("score") or 0, key))
        repeats = same_job_groups(jobs.values(), ranks)
        scored = [(score, k) for score, k in scored if k in labels and repeats.get(k, (k,))[0] == k]
        scored.sort(reverse=True)
        def precision(k):
            top = [labels.get(key, 0) >= 2 for _, key in scored[:k]]
            return round(sum(top) / len(top), 3) if top else None
        rels = [labels.get(key, 0) for _, key in scored[:20]]
        ideal = sorted((labels[k] for _, k in scored), reverse=True)[:20]
        ndcg = round(_dcg(rels) / _dcg(ideal), 3) if ideal and _dcg(ideal) else 0.0
        from .filters import find_close_matches
        close = find_close_matches(store, jobs, Rules(cfg), now or dt.datetime.now(dt.timezone.utc),
                                   skip=(), ranker=ranker)
        labelled_close = [row for row in close if labels.get(row["key"], 0) >= 2]
        strong_labels = [key for key, rel in labels.items() if rel >= 2]
        close_keys = {row["key"] for row in close}
        match_keys = {k for k, j in jobs.items() if j.get("open")}
        recovered = sum(1 for key in strong_labels if key in close_keys or key in match_keys)
        rules = Rules(cfg)
        decisions = Counter()
        review_time = now or dt.datetime.now(dt.timezone.utc)
        for row in store.open_postings():
            key = row["key"]
            if key not in labels or labels[key] < 2:
                continue
            if key in jobs and (is_application(jobs[key]) or jobs[key].get("status") in ("Skipped", "Interested")):
                decisions["acted"] += 1
            elif key in jobs and jobs[key].get("open"):
                decisions["tracked"] += 1
            else:
                report_row = inspect_posting(row, store.text_of, rules, review_time, rules.max_age, review=True)
                decisions[report_row["outcome"]] += 1
        denominator = sum(decisions.values()) - decisions["acted"]
        reached = denominator - decisions["excluded"]
        report.update({
            "labelled_top20": min(20, len(scored)),
            "relevant_saved_open_undecided": denominator, "recovered": reached,
            "review_outcomes": dict(decisions), "inventory_recall": round(reached / denominator, 4) if denominator else None,
            "precision_at_10": precision(10),
            "precision_at_20": precision(20),
            "ndcg_at_20": ndcg,
            "close_matches": len(close),
            "close_match_recall": round(recovered / len(strong_labels), 3) if strong_labels else 0.0,
            "labelled_close_good": len(labelled_close),
        })
        return report
    finally:
        store.close()


def _print(report):
    if not report.get("ok"):
        print(report.get("message") or "Diagnostic could not run.")
        return 2
    print(f"Open postings in the last {report['days']} days: {report['open_recent']}")
    print("Failed each check:")
    for code, n in (report.get("fail") or {}).items():
        print(f"  {code}: {n}")
    print("Failed exactly one check:")
    for code, n in (report.get("sole") or {}).items():
        print(f"  {code}: {n}")
    print(f"Descriptions still being read: {report['pending_descriptions']}")
    print(f"Likely matches with no description yet: {report['likely_matches_without_text']}")
    print("Your matches by tier:")
    for name, n in (report.get("tiers") or {}).items():
        print(f"  {name}: {n}")
    print(f"False-Strong rate (Strong jobs marked Skipped / Strong): {report['false_strong_rate']}")
    if report.get("inventory_recall") is not None:
        print(f"Reachable before display filters: {report['recovered']}/{report['relevant_saved_open_undecided']}"
              f" labelled relevant open undecided postings. Outcomes: {report['review_outcomes']}")
    if report.get("precision_at_10") is not None:
        print(f"Labelled, ranked undecided tracker rows in top 20: {report['labelled_top20']}")
        print(f"Precision@10: {report['precision_at_10']}  Precision@20: {report['precision_at_20']}")
        print(f"nDCG@20: {report['ndcg_at_20']}")
        print(f"Close matches: {report['close_matches']}  recall: {report['close_match_recall']}")
    print("Examples:")
    for row in report.get("examples") or []:
        company = f" @ {row['company']}" if row.get("company") else ""
        print(f"  {row['title']}{company}: {row['code']} ({row['reason']})")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only matching diagnostic. Makes no writes.")
    parser.add_argument("--anonymize", action="store_true", help="omit company names")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--db", help="postings.db path; default is the Pathfinder data folder")
    parser.add_argument("--labels", type=Path, help="local JSON object mapping job keys to relevance 0..3 (2+ relevant)")
    args = parser.parse_args(argv)
    labels = json.loads(args.labels.read_text(encoding="utf-8-sig")) if args.labels else {}
    if not isinstance(labels, dict) or any(type(v) is not int or not 0 <= v <= 3 for v in labels.values()):
        parser.error("Expected a JSON object of integer relevance grades from 0 through 3.")
    settings = CONFIG_PATH if CONFIG_PATH.exists() else BASE / "config.toml"
    cfg = config_from_text(settings.read_text(encoding="utf-8-sig"))[0] if settings.exists() else DEFAULTS
    path = Path(args.db) if args.db else BASE / cfg.get("postings_db", "postings.db")
    report = evaluate(cfg, path, labels=labels, days=args.days, now=dt.datetime.now(dt.timezone.utc), anonymize=args.anonymize)
    return _print(report)


if __name__ == "__main__":
    sys.exit(main())
