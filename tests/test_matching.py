"""Matching gates, ranking, Close matches, counts, and the offline eval."""
import datetime as dt
import json
import jobwatcher as jw
from jobwatcher.counts import match_counts
from jobwatcher.eval import diagnose
from jobwatcher.filters import Rules, check_posting, expand_title, find_close_matches, prune_unacted
from jobwatcher.ranking import Ranker, same_job_groups, simhash
from jobwatcher.store import PostingStore


NOW = dt.datetime(2026, 12, 20, 12, tzinfo=dt.timezone.utc)


def _cfg(**extra):
    cfg = json.loads(json.dumps(jw.DEFAULTS))
    cfg.update(extra)
    return cfg


def _row(**fields):
    base = {"key": "greenhouse:acme:1", "company": "Acme", "provider": "greenhouse",
            "title": "Frontend Developer", "locations": json.dumps(["Toronto, ON"]),
            "url": "https://example.com/1", "posted": NOW.isoformat(), "first_seen": NOW.isoformat(),
            "baseline": 0, "has_text": 1}
    base.update(fields)
    return base


def test_title_aliases_and_hyphen_normalisation():
    rules = Rules(_cfg())
    assert rules.title_ok("SWE")
    assert rules.title_ok("Web Engineer")
    assert rules.title_ok("UI Developer")
    assert rules.title_ok("Front-End Developer")
    assert "Software Engineer" in expand_title("SWE")
    assert not rules.title_ok("Sales Manager")


def test_ca_disambiguation_and_skip_places_keep_other_cities():
    rules = Rules(_cfg())
    assert rules.region_for(["Toronto, CA"]) == "Canada - Ontario"
    assert rules.region_for(["Remote, CA"]) == "Remote"
    assert rules.region_for(["San Francisco, CA"]) == "California"
    assert rules.region_for(["Toronto; Bengaluru"]) == "Canada - Ontario"
    assert rules.region_for(["Remote"]) == "Remote"
    assert rules.region_for(["Anywhere"]) == "Remote"
    assert rules.region_for(["Work from home"]) == "Remote"
    assert rules.region_for(["Remote - Canada"]) == "Canada - Other/Remote"
    assert rules.region_for(["Remote - Germany"]) is None
    assert rules.region_for(["Remote - US"]) is None


def test_pending_description_is_not_a_stack_fail():
    rules = Rules(_cfg())
    row = _row(has_text=0)
    code, _, match = check_posting(row, lambda key: None, rules, NOW, rules.max_age)
    assert code == "no_text" and match is None
    assert "still being read" in jw.filters.why_not(code, None, rules, rules.max_age)


def test_generic_title_needs_skills_in_the_ask():
    rules = Rules(_cfg())
    row = _row(title="Software Engineer")
    weak = ("Compiler internals and LLVM passes. " * 40) + "The office kitchen has a React poster."
    strong = "Requirements:\nReact and TypeScript for the product UI.\n"
    assert check_posting(row, lambda key: weak, rules, NOW, rules.max_age)[0] in ("generic", "stack")
    assert check_posting(row, lambda key: strong, rules, NOW, rules.max_age)[2]


def test_refilter_prune_keeps_applications_and_close_matches(tmp_path):
    store = PostingStore(tmp_path / "p.db")
    rules = Rules(_cfg(stack_keywords=["React"]))
    store.save_board("greenhouse:acme", "Acme", "greenhouse", [{
        "key": "new", "title": "Frontend Developer", "url": "u", "locations": ["Toronto"],
        "posted": NOW, "text": "We use Python only.",
    }, {
        "key": "applied", "title": "Frontend Developer", "url": "u", "locations": ["Toronto"],
        "posted": NOW, "text": "We use Python only.",
    }, {
        "key": "close", "title": "Frontend Developer", "url": "u", "locations": ["Toronto"],
        "posted": NOW, "text": "We use Python only.",
    }], NOW, complete=True, first_time=False)
    jobs = {
        "new": {"key": "new", "status": "New", "open": True, "notes": "", "title": "Frontend Developer"},
        "applied": {"key": "applied", "status": "Applied", "open": True, "notes": "", "title": "Frontend Developer"},
        "close": {"key": "close", "status": "New", "open": True, "notes": "", "title": "Frontend Developer",
                  "match_origin": "close_match", "nominated": "stack: Mentions none"},
    }
    removed = prune_unacted(store, jobs, rules, NOW, rules.max_age)
    assert "new" in removed and "new" not in jobs
    assert "applied" in jobs and "close" in jobs
    store.close()


def test_canonical_counts_use_open_unacted_new_or_old():
    jobs = {
        "a": {"key": "a", "open": True, "status": "New", "company": "A", "title": "Frontend"},
        "b": {"key": "b", "open": True, "status": "Applied", "company": "D", "title": "Frontend"},
        "c": {"key": "c", "open": True, "status": "Skipped", "company": "B", "title": "Backend"},
        "d": {"key": "d", "open": True, "status": "Old", "company": "C", "title": "Web"},
    }
    counts = match_counts(jobs)
    assert counts["matches"] == counts["open"] == 2
    assert counts["applications"] == 1
    assert counts["your_matches"] == 4
    assert counts["open_including_applications"] == 4


def test_your_matches_count_is_the_default_table():
    """Badge and tab count the default Your matches rows, including Applied."""
    import datetime as dt
    now = dt.datetime(2026, 12, 19, 12, 0, tzinfo=dt.timezone.utc)
    jobs = {
        "fresh": {"key": "fresh", "open": True, "status": "New", "company": "A", "title": "Frontend",
                  "found": (now - dt.timedelta(hours=2)).isoformat()},
        "applied": {"key": "applied", "open": True, "status": "Applied", "company": "B", "title": "Backend",
                    "found": (now - dt.timedelta(days=1)).isoformat()},
        "old": {"key": "old", "open": True, "status": "New", "company": "C", "title": "Web",
                "found": (now - dt.timedelta(days=6)).isoformat()},
        "noted": {"key": "noted", "open": True, "status": "New", "company": "D", "title": "Data",
                  "found": (now - dt.timedelta(days=8)).isoformat(), "notes": "Ask about the team"},
        "closed": {"key": "closed", "open": False, "status": "Applied", "company": "E", "title": "Ops",
                   "found": (now - dt.timedelta(hours=3)).isoformat()},
    }
    counts = match_counts(jobs, now=now)
    assert counts["your_matches"] == 3
    assert counts["open_including_applications"] == 4
    assert counts["matches"] == 3


def test_ranking_prefers_skills_over_favourite_region_title():
    cfg = _cfg()
    cfg["years_experience"] = 5
    cfg["resume"] = {"skills": ["React", "TypeScript", "JavaScript"], "min_skills": 0}
    ranker = Ranker(cfg)
    ontario = cfg["regions"][1]["name"]
    favourite = cfg["regions"][0]["name"]
    strong = {"title": "Software Engineer", "level": "Unlabelled", "region": ontario, "company": "Acme"}
    thin = {"title": "Frontend Developer", "level": "Unlabelled", "region": favourite, "company": "Beta"}
    a = ranker.score(strong, {"years": 3, "rank": ranker.read_text(
        "Requirements:\nReact, TypeScript and JavaScript.\n", "Software Engineer")})
    b = ranker.score(thin, {"years": 3, "rank": ranker.read_text("A little CSS.", "Frontend Developer")})
    assert a["score"] > b["score"]
    skip = ranker.score({**thin, "fit": {"verdict": "SKIP"}}, {"rank": ranker.read_text("React", "Frontend Developer")})
    assert skip["score"] < b["score"]


def test_first_read_can_bridge_the_last_check_but_not_the_age_limit(tmp_path):
    store = PostingStore(tmp_path / "p.db")
    rules = Rules(_cfg(stack_keywords=["React"], require_stack_match=True, max_posted_age_hours=24))
    old = NOW - dt.timedelta(days=5)
    store.save_board("greenhouse:newco", "Newco", "greenhouse", [{
        "key": "recent", "title": "Frontend Developer", "url": "https://x/recent",
        "locations": ["Toronto"], "posted": NOW - rules.max_age, "text": "React",
    }, {
        "key": "old-fit", "title": "Frontend Developer", "url": "https://x/old",
        "locations": ["Toronto"], "posted": old, "text": "Requirements:\nReact and TypeScript.\n",
    }, {
        "key": "old-miss", "title": "Frontend Developer", "url": "https://x/miss",
        "locations": ["Toronto"], "posted": old, "text": "We use Python only.",
    }], NOW, complete=True, first_time=True)
    store.save_board("greenhouse:known", "Known", "greenhouse", [{
        "key": "known-old", "title": "Frontend Developer", "url": "https://x/known",
        "locations": ["Toronto"], "posted": old, "text": "Requirements:\nReact and TypeScript.\n",
    }], NOW - dt.timedelta(days=10), complete=True, first_time=True)
    state = {"jobs": {}, "last_run": (NOW - dt.timedelta(days=1)).isoformat()}
    jw.filters.prepare_catchup(state, store, NOW)
    assert "greenhouse:known" in state["catchup_shown"]
    assert "greenhouse:newco" not in state["catchup_shown"]
    since = NOW - dt.timedelta(hours=1)
    found = {m["key"]: m for m in jw.find_new_matches(store, state, rules, NOW, rules.max_age, since)}
    assert "old-fit" not in found
    assert found["recent"]["catchup"]
    assert "old-fit" in {row["key"] for row in store.open_postings()}
    assert "old-miss" not in found and "known-old" not in found
    jw.filters.mark_catchup_shown(state, ["greenhouse:newco"])
    later = {m["key"] for m in jw.find_new_matches(store, {**state, "jobs": {}}, rules, NOW, rules.max_age, since)}
    assert not later
    jobs = {"old-fit": {"key": "old-fit", "status": "New", "open": True, "notes": "", "catchup": True,
                        "title": "Frontend Developer"}}
    assert set(prune_unacted(store, jobs, rules, NOW, rules.max_age)) == {"old-fit"}
    assert not jobs
    store.close()


def test_close_miss_without_description_does_not_crash():
    rules = Rules(_cfg())
    assert jw.filters.close_miss(rules, "Frontend Developer", ["Toronto"], None) is None
    unclear = jw.filters.close_miss(rules, "Frontend Developer", ["Remote - US"], None)
    assert unclear and unclear[0] == "region"


def test_close_matches_cap_and_one_soft_miss(tmp_path, monkeypatch):
    store = PostingStore(tmp_path / "p.db")
    cfg = _cfg()
    cfg["resume"] = {"skills": ["React", "TypeScript", "JavaScript"], "min_skills": 3}
    rules = Rules(cfg)
    jobs = []
    for i in range(3):
        jobs.append({"key": f"k{i}", "title": "Frontend Developer", "url": f"https://x/{i}",
                     "locations": ["Toronto"], "posted": NOW,
                     "text": "Requirements:\nReact and TypeScript for the product UI.\n"})
    store.save_board("greenhouse:acme", "Acme", "greenhouse", jobs, NOW, complete=True, first_time=False)
    ranker = Ranker(cfg)
    from unittest.mock import Mock

    years = Mock(wraps=jw.filters.years_required)
    monkeypatch.setattr(jw.filters, "years_required", years)
    found = find_close_matches(store, {}, rules, NOW, ranker=ranker)
    assert years.call_count == len(jobs)
    assert found and all(row["kind"] == "resume" for row in found)
    assert len(found) <= 30
    store.close()


def test_close_matches_ignore_old_open_rows_without_changing_hits(tmp_path):
    store = PostingStore(tmp_path / "p.db")
    cfg = _cfg()
    cfg["resume"] = {"skills": ["React", "TypeScript", "JavaScript"], "min_skills": 3}
    rules = Rules(cfg)
    recent = {"key": "recent", "title": "Frontend Developer", "url": "https://x/recent",
              "locations": ["Toronto"], "posted": NOW,
              "text": "Requirements:\nReact and TypeScript for the product UI.\n"}
    old = [{"key": f"old-{i}", "title": "Frontend Developer", "url": f"https://x/old-{i}",
            "locations": ["Toronto"], "posted": NOW - dt.timedelta(days=40),
            "text": "Requirements:\nReact and TypeScript for the product UI.\n"}
           for i in range(80)]
    store.save_board("greenhouse:acme", "Acme", "greenhouse", [recent, *old], NOW, complete=True, first_time=False)
    ranker = Ranker(cfg)
    found = find_close_matches(store, {}, rules, NOW, ranker=ranker)
    assert [row["key"] for row in found] == ["recent"]
    recent_rows = store.open_recent_postings(NOW - dt.timedelta(days=7))
    assert {row["key"] for row in recent_rows} == {"recent"}
    store.close()


def test_cross_ats_dedup_keeps_two_requisitions_apart():
    text = "Requirements: React and TypeScript for the web app. " * 20
    jobs = [
        {"key": "greenhouse:acme:1", "company": "Acme", "title": "Frontend Developer",
         "locations": ["Toronto"], "url": "https://boards.greenhouse.io/acme/1", "open": True, "status": "New"},
        {"key": "greenhouse:acme:2", "company": "Acme", "title": "Frontend Developer",
         "locations": ["Toronto"], "url": "https://boards.greenhouse.io/acme/2", "open": True, "status": "New"},
        {"key": "lever:acme:abc", "company": "Acme", "title": "Frontend Developer",
         "locations": ["Toronto"], "url": "https://jobs.lever.co/acme/abc", "open": True, "status": "New"},
    ]
    texts = {j["key"]: text for j in jobs}
    groups = same_job_groups(jobs, {}, texts)
    # Neither the third source nor identical boilerplate proves which opening it represents.
    assert groups == {}
    assert simhash(text) == simhash(text)


def test_eval_without_database_does_not_invent_counts(tmp_path):
    report = diagnose(_cfg(), tmp_path / "missing.db")
    assert report["ok"] is False and report["reason"] == "no_database"


def test_settings_preview_counts_agree_with_refilter_and_keep_interested(tmp_path):
    """D7: the preview's leaving count is what re-filter removes on save; Interested and applications never leave;
    a saved posting the draft lets in is counted as appearing."""
    from jobwatcher.filters import preview_counts
    store = PostingStore(tmp_path / "p.db")
    rules = Rules(_cfg(stack_keywords=["React"]))
    rows = [{"key": k, "title": "Frontend Developer", "url": "u", "locations": ["Toronto"], "posted": NOW, "text": text}
            for k, text in (("python1", "We use Python only."), ("python2", "We use Python only."),
                            ("liked", "We use Python only."), ("react", "React and TypeScript for the product UI."))]
    store.save_board("greenhouse:acme", "Acme", "greenhouse", rows, NOW, complete=True, first_time=False)
    jobs = {
        "python1": {"key": "python1", "status": "New", "open": True, "notes": "", "title": "Frontend Developer"},
        "python2": {"key": "python2", "status": "Old", "open": True, "notes": "", "title": "Frontend Developer"},
        "liked": {"key": "liked", "status": "Interested", "open": True, "notes": "", "title": "Frontend Developer"},
    }
    preview = preview_counts(store, jobs, rules, NOW, rules.max_age)
    assert preview["complete"] and preview["before"] == 2
    assert preview["leaving"] == 2 and {x["key"] for x in preview["leaving_sample"]} == {"python1", "python2"}
    assert all(x["why"] for x in preview["leaving_sample"])
    assert preview["appearing"] == 1 and preview["appearing_sample"][0]["key"] == "react"
    removed = prune_unacted(store, dict(jobs), rules, NOW, rules.max_age)
    assert len(removed) == preview["leaving"] and "liked" not in removed
    assert preview_counts(store, jobs, rules, NOW, rules.max_age, budget=-1)["complete"] is False
    store.close()


def test_stack_gate_uses_shared_skill_aliases_without_substring_matches():
    rules = Rules(_cfg(stack_keywords=["React", "TypeScript", "Java", "C"]))
    assert rules.stack_for("Frontend Developer", "ReactJS, TS and JavaScript; C++") == ["React", "TypeScript"]
    rules = Rules(_cfg(stack_keywords=["React.js", "TS"]))
    assert rules.stack_for("Frontend Developer", "React and TypeScript") == ["React.js", "TS"]


def test_review_inventory_preserves_pending_multi_miss_and_older_jobs(tmp_path):
    from jobwatcher.filters import review_inventory_page
    rules = Rules(_cfg(titles_include=["Frontend Developer"], titles_exclude=["Sales"], stack_keywords=["React"],
                       resume={"skills": ["React", "TypeScript"], "min_skills": 2}))
    store = PostingStore(tmp_path / "review.db")
    try:
        base = {"locations": ["Toronto, ON"], "posted": NOW - dt.timedelta(days=30), "url": "https://example.test/jobs"}
        jobs = [dict(base, key="older", title="Frontend Developer", text="React and TypeScript"),
                dict(base, key="multi", title="UI Specialist", text="React"),
                dict(base, key="pending", title="Unverified job title", locations=[], text=None),
                dict(base, key="excluded", title="Sales Manager", text="React and TypeScript")]
        store.save_board("fixture", "Acme", "test", jobs, NOW, True, False)
        page = review_inventory_page(store, {}, rules, NOW, limit=2)
        assert page["total_open"] == 4 and page["next_offset"] == 2 and page["scanned"] == 2
        page2 = review_inventory_page(store, {}, rules, NOW, offset=page["next_offset"], limit=2)
        results = {j["key"]: j for j in page["jobs"] + page2["jobs"]}
        assert results["older"]["outcome"] == "eligible"
        assert results["multi"]["outcome"] == "review"
        assert {r["code"] for r in results["multi"]["reasons"]} >= {"title", "resume"}
        assert results["pending"]["outcome"] == "pending"
        assert results["excluded"]["outcome"] == "excluded"
        assert page2["next_offset"] is None
        assert sum(page["page_counts"].values()) + sum(page2["page_counts"].values()) == 4
    finally:
        store.close()


class _FixedRanker:
    """Scores by company, so which jobs the cap keeps is known."""
    def __init__(self, scores):
        self.scores = scores

    def read_text(self, text, title):
        return {}

    def score(self, job, sig):
        return {"score": self.scores[job["company"]], "reasons": []}


def _close_store(path, texts):
    store = PostingStore(path)
    for company, text in texts.items():
        store.save_board(company, company, "test", [
            dict(key=company, title="Frontend Developer", url="https://example.test/job", locations=["Toronto"],
                 posted=NOW, text=text)], NOW, True, False)
    return store


ONE_SKILL_SHORT = "Requirements:\nReact and TypeScript for the product UI.\n"
CLOSE_CFG = dict(resume={"skills": ["React", "TypeScript", "JavaScript"], "min_skills": 3})


def test_close_matches_leave_out_jobs_your_work_settings_refuse(tmp_path):
    """Your matches already refuses these; Close matches must not offer them as nearly right."""
    store = _close_store(tmp_path / "close.db", {
        "Open": ONE_SKILL_SHORT, "NoVisa": ONE_SKILL_SHORT + "We will not sponsor a visa."})
    ranker = _FixedRanker({"Open": 6, "NoVisa": 6})
    try:
        refused = find_close_matches(store, {}, Rules(_cfg(reject_no_sponsorship=True, **CLOSE_CFG)), NOW, ranker=ranker)
        assert [j["company"] for j in refused] == ["Open"]
        # The setting is a choice: without it the job still shows.
        shown = find_close_matches(store, {}, Rules(_cfg(reject_no_sponsorship=False, **CLOSE_CFG)), NOW, ranker=ranker)
        assert {j["company"] for j in shown} == {"Open", "NoVisa"}
    finally:
        store.close()


def test_turned_off_companies_do_not_use_up_the_close_matches_limit(tmp_path):
    store = _close_store(tmp_path / "close.db", {"Off": ONE_SKILL_SHORT, "On": ONE_SKILL_SHORT})
    try:
        found = find_close_matches(store, {}, Rules(_cfg(**CLOSE_CFG)), NOW, ranker=_FixedRanker({"Off": 9, "On": 6}),
                                   cap=1, disabled={"Off"})
        assert [j["company"] for j in found] == ["On"]
    finally:
        store.close()


def test_new_board_cannot_turn_a_baseline_or_future_date_into_a_fresh_match():
    rules = Rules(_cfg(require_stack_match=False, resume={}, titles_include=["Developer"]))
    for posted, reason in [(None, "undated"), ((NOW + dt.timedelta(days=1)).isoformat(), "future")]:
        row = _row(posted=posted, baseline=1)
        assert check_posting(row, lambda _: "React", rules, NOW, rules.max_age, catchup=True)[0] == reason


def test_what_is_published_while_a_run_goes_on_is_as_fresh_as_it_gets():
    """`now` is when the run began. And some boards give a local time without its zone, which is read as UTC."""
    rules = Rules(_cfg(require_stack_match=False, resume={}, titles_include=["Developer"]))
    for ahead in (dt.timedelta(minutes=3), dt.timedelta(hours=5)):
        row = _row(posted=(NOW + ahead).isoformat(), baseline=0)
        for catchup in (False, True):
            assert check_posting(row, lambda _: "React", rules, NOW, rules.max_age, catchup=catchup)[0] is None


def test_experience_cutoff_handles_long_requirements_and_a_preference_in_the_same_line():
    rules = Rules(_cfg(require_stack_match=False, resume={}, titles_include=["Developer"],
                       years_experience=4, years_over_ok=1, too_many_years="skip"))
    for text in ("20+ years of experience required", "6 years of experience required, 8 preferred"):
        assert check_posting(_row(), lambda _: text, rules, NOW, rules.max_age)[0] == "years"
    assert check_posting(_row(), lambda _: "5 years of experience required, 8 preferred",
                         rules, NOW, rules.max_age)[2]
    assert check_posting(_row(has_text=0), lambda _: None, rules, NOW, rules.max_age)[0] == "no_text"
    assert jw.signals.years_required("5 years of experience required, 8 preferred") == 5
    assert jw.signals.years_required("6 years of experience not required, 8 preferred") is None
    for years, mode in ((0, "skip"), (4, "flag")):
        softer = Rules(_cfg(require_stack_match=False, resume={}, titles_include=["Developer"],
                            years_experience=years, years_over_ok=1, too_many_years=mode))
        assert check_posting(_row(), lambda _: "20+ years of experience required", softer, NOW, softer.max_age)[2]


def test_structured_location_overrides_a_conflicting_display_label():
    rules = Rules(_cfg(regions=[{"name": "Toronto", "match": ["Toronto"]}]))
    facts = {"locations": [{"source": "provider", "city": "Berlin", "country": "Germany"}]}
    assert rules.region_for(["Toronto"], facts) is None
    assert rules.region_for(["Toronto"]) == "Toronto"


def test_same_link_does_not_merge_distinct_remote_jurisdictions():
    jobs = [dict(key=k, company="Acme", title="Developer", url="https://example.test/job/1",
                 open=True, locations=[place]) for k, place in (("a", "Remote Canada"), ("b", "Remote US"))]
    assert not same_job_groups(jobs, {})
    jobs[0]["locations"], jobs[1]["locations"] = ["Remote", "Canada"], ["Remote", "US"]
    assert not same_job_groups(jobs, {})
    jobs[0]["locations"] = jobs[1]["locations"] = ["Remote Canada"]
    assert set(same_job_groups(jobs, {})) == {"a", "b"}
