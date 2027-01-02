"""Finding companies has to go on for months: searches that ran dry, boards that don't answer, a limit that is too
small for every search, and settings that change."""
import datetime as dt
from collections import Counter

import pytest

import jobwatcher as jw
from jobwatcher import boards, discovery, openlists, paid
from jobwatcher.filters import Rules

NOW = dt.datetime(2026, 11, 2, 12, tzinfo=dt.timezone.utc)
DAY = dt.timedelta(days=1)


def link(slug):
    return f"https://job-boards.greenhouse.io/{slug}/jobs/1", ""


class Searches:
    """run_search on made-up results, which a test changes between runs."""

    def __init__(self, monkeypatch, *queries, **settings):
        self.results, self.sent, self.fail = {q: [] for q in queries}, [], lambda query: None
        self.cfg, self.state = jw.load_config(), {"companies": {}, "jobs": {}}
        self.rows = [{"company": "Known", "board": "greenhouse", "slug": "known", "enabled": "yes"}]
        self.cfg["search"].update({"enabled": True, "provider": "serper", "built_queries": False, "pages_per_query": 1,
                                   "my_queries": list(queries), "judge_after_runs": 2, **settings})
        monkeypatch.setenv("SERPER_API_KEY", "made-up")
        monkeypatch.setattr(discovery, "search_page", self.page)
        monkeypatch.setattr(discovery.LIMITER, "wait", lambda *args: None)
        monkeypatch.setattr(paid, "this_month", lambda: self.day.strftime("%Y-%m"))

    def page(self, provider, key, query, page, look_back, country=""):
        self.sent.append(query)
        if problem := self.fail(query):
            raise discovery.SearchError(problem)
        return self.results[query]

    def run(self, day):
        self.sent, self.day = [], NOW + dt.timedelta(days=day)
        discovery.run_search(self.cfg, self.state, self.rows, self.day)
        return self.sent

    @property
    def retired(self):
        return self.state["search"].get("retired") or {}

    def companies(self):
        return {r["company"] for r in self.rows}


def test_when_every_search_ran_dry_new_companies_are_still_found(monkeypatch):
    """On main the last search went out, and then no run searched again, whatever was hiring."""
    s = Searches(monkeypatch, "one", "two")
    s.results = {"one": [link("known")], "two": [link("known")]}
    assert [s.run(d) for d in (0, 1)] == [["one", "two"], ["one", "two"]] and set(s.retired) == {"one", "two"}
    assert s.run(2) == [] and s.state["search"]["last_skip"]["reason"] == "all_retired"
    s.results["two"].append(link("acme"))
    s.state["jobs"] = {"1": {"company": "Acme"}}  # it has a job for you, so the search is worth keeping
    sent = {d: s.run(d) for d in range(3, 40)}
    assert "Acme" in s.companies() and set(s.retired) == {"one"}
    assert sent[15] == ["one"] and sent[16] == ["two"]  # two weeks later, one at a time
    assert sent[17] == ["two"]  # back in every run


def test_a_search_that_stays_dry_costs_less_and_less(monkeypatch):
    s = Searches(monkeypatch, "dry")
    s.results["dry"] = [link("known")]
    days = [d for d in range(400) if s.run(d)]
    assert days == [0, 1, 15, 43, 99, 211, 323]  # two runs to judge it, then after 14, 28, 56, 112 and 112 days
    assert s.retired["dry"]["reason"].startswith("No new companies in 2 runs")


def test_a_second_chance_never_takes_from_the_others_or_the_limit(monkeypatch):
    s = Searches(monkeypatch, "good", "dry", monthly_query_limit=3)
    s.state["search"] = {"retired": {"dry": {"at": (NOW - 30 * DAY).isoformat(), "reason": "No new companies"}}}
    s.results["good"] = [link("acme")]
    s.state["jobs"] = {"1": {"company": "Acme"}}
    assert s.run(0) == ["good", "dry"]
    s.state["search"]["retired"]["dry"].pop("tried")
    assert s.run(1) == ["good"]  # one left this month, and the good search needs it
    assert s.run(2) == [] and s.state["search"]["last_skip"]["reason"] == "limit"
    assert paid.used("search") == 3


def test_only_searches_that_pathfinder_took_out_come_back(monkeypatch):
    old = {"at": (NOW - 90 * DAY).isoformat(), "reason": "No new companies"}
    s = Searches(monkeypatch, "kept")
    assert discovery.search_to_try_again(s.cfg, {"kept": old, "deleted by you": old}, NOW) == "kept"
    s.cfg["search"].update(my_queries=[], built_queries=True)
    built = jw.search_queries(s.cfg)[0]["query"]
    assert discovery.search_to_try_again(s.cfg, {built: old}, NOW) == built
    s.cfg["search"]["skipped_queries"] = [built]  # Remove, in Settings
    assert discovery.search_to_try_again(s.cfg, {built: old}, NOW) is None


@pytest.mark.parametrize("entry", [{}, {"at": "nonsense"}, {"at": None, "misses": None}])
def test_a_record_without_a_date_is_left_alone(entry):
    assert discovery.try_again_at(entry) is None


def test_an_interrupted_second_chance_is_not_held_against_it(monkeypatch):
    s = Searches(monkeypatch, "dry")
    s.state["search"] = {"retired": {"dry": {"at": (NOW - 30 * DAY).isoformat(), "reason": "No new companies"}}}
    s.fail = lambda query: "the plan's rate limit was reached"
    assert s.run(0) == ["dry"] and "misses" not in s.retired["dry"]
    s.fail = lambda query: None
    assert s.run(1) == ["dry"] and s.retired["dry"]["misses"] == 1


def test_a_small_limit_is_shared_by_every_search(monkeypatch):
    s = Searches(monkeypatch, "a", "b", "c", remove_weak_searches=False)
    ran = Counter()
    for day in range(9):
        s.cfg["search"]["monthly_query_limit"] = 2 * (day + 1)
        ran.update(s.run(day))
    assert ran == {"a": 6, "b": 6, "c": 6}  # a and b took all eighteen before


def test_a_search_that_is_refused_does_not_hold_up_the_rest(monkeypatch):
    s = Searches(monkeypatch, "bad", "good", remove_weak_searches=False)
    s.fail = lambda query: "HTTP 400" if query == "bad" else None
    assert [s.run(d) for d in range(4)] == [["bad"], ["good", "bad"]] + [["good", "bad"]] * 2


def test_without_trouble_your_order_stays(monkeypatch):
    s = Searches(monkeypatch, "a", "b", "c", remove_weak_searches=False)
    assert [s.run(d) for d in range(3)] == [["a", "b", "c"]] * 3
    s.cfg["search"]["my_queries"] = ["c", "a"]
    s.run(3)
    assert [p["query"] for p in s.state["search"]["history"][-1]["searches"]] == ["c", "a"]
    assert set(s.state["search"]["asked"]) == {"a", "c"}


def test_another_board_of_a_company_counts_for_the_search_that_found_it(monkeypatch):
    s = Searches(monkeypatch, "q")
    s.results["q"] = [("https://jobs.ashbyhq.com/known/1", "")]
    s.run(0)
    assert s.companies() == {"Known"} and s.state["search"]["scores"]["q"]["new"] == 1
    s.run(1)
    assert s.state["search"]["scores"]["q"]["new"] == 1  # once


def test_companies_past_the_results_that_are_kept_count_too(monkeypatch):
    s = Searches(monkeypatch, "q")
    s.results["q"] = [link("known")] * discovery.RESULTS_PER_SEARCH + [link("acme")]
    s.run(0)
    assert s.state["search"]["scores"]["q"]["companies"] == ["Acme"]


# ----------------------------------------------------------------- the open company list
class OpenList:
    def __init__(self, monkeypatch, tmp_path, **listing):
        self.listing, self.answers, self.read = listing, {}, []
        monkeypatch.setattr(openlists, "BASE", tmp_path)
        monkeypatch.setattr(openlists, "download_list", lambda: {"boards": self.listing})
        for provider in openlists.READABLE:
            monkeypatch.setitem(boards.FETCHERS, provider, lambda slug, host=None, auto=False, p=provider: self.fetch(p, slug))
        self.cfg = jw.load_config()
        self.cfg.update(parallel_requests=1, explore={"enabled": True, "boards_per_run": 4, "recheck_days": 60},
                        regions=[{"name": "Here", "match": ["Toronto"]}])
        self.state, self.rows = {}, []

    def fetch(self, provider, slug):
        self.read.append(slug)
        answer = self.answers.get(provider, self.answers.get(slug, "Berlin"))
        if isinstance(answer, type):
            raise answer("made up")
        return answer and {"slug": slug, "jobs": [{"title": "Frontend Engineer", "locations": [answer]}]}

    def run(self, days):
        self.read = []
        openlists.explore(self.cfg, self.state, self.rows, Rules(self.cfg), NOW + dt.timedelta(days=days))
        return self.read


def test_boards_that_were_not_read_come_first_next_time(monkeypatch, tmp_path):
    """The place in the list moved on by the whole batch, so a refusal cost a full round of the list."""
    o = OpenList(monkeypatch, tmp_path, greenhouse=[f"g{i}" for i in range(6)], lever=[f"l{i}" for i in range(6)])
    o.answers["greenhouse"] = jw.RateLimited
    assert o.run(0) == ["g0", "l0", "l1"]  # greenhouse is left alone after its first refusal
    o.answers.clear()
    assert o.run(1) == ["g0", "l2", "g1", "l3"]
    assert sorted(o.run(2) + o.run(3)) == ["g2", "g3", "g4", "g5", "l4", "l5"]
    assert o.run(4) == []


def test_a_site_that_always_refuses_leaves_room_for_the_others(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=[f"g{i}" for i in range(20)], lever=[f"l{i}" for i in range(6)])
    o.answers["greenhouse"] = jw.RateLimited
    read = [s for day in range(3) for s in o.run(day) if s.startswith("l")]
    assert read == [f"l{i}" for i in range(6)]


def test_boards_that_are_gone_are_asked_less_and_less(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=["gone", "fine"])
    o.answers["gone"] = None
    days = [d for d in range(200) if "gone" in o.run(d)]
    assert days == [0, 1, 2, 3, 5, 9, 17, 33, 65, 125, 185]  # every day before; at most recheck_days apart
    o.answers["gone"] = "Toronto"
    found = next(d for d in range(200, 300) if "gone" in o.run(d))
    assert found == 245 and [r["slug"] for r in o.rows] == ["gone"]
    assert o.state["explore"]["retry"] == {} == o.state["explore"]["failures"]


def test_boards_that_failed_never_fill_the_batch(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=[f"g{i}" for i in range(40)])
    o.answers.update({f"g{i}": ValueError for i in range(8)})
    for day in range(4):
        o.run(day)
    for day in range(4, 9):
        read = o.run(day)
        assert len(read) == 4 and sum(int(s[1:]) < 8 for s in read) == 1


def test_new_places_are_looked_for_in_boards_read_before(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=["berlin"])
    assert o.run(0) == ["berlin"] and o.run(1) == [] and o.rows == []
    o.cfg["regions"] = [{"name": "There", "match": ["Berlin"]}]
    assert o.run(2) == ["berlin"] and [r["slug"] for r in o.rows] == ["berlin"]


def test_an_update_reads_nothing_again(monkeypatch, tmp_path):
    """State from before this: a place in the list, no mark of the settings, dates as they were."""
    o = OpenList(monkeypatch, tmp_path, greenhouse=["a", "b", "c"])
    o.state = {"explore": {"checked": {"greenhouse:a": "2026-11-01"}, "next_board": 1,
                           "retry": {"greenhouse:b": (NOW + DAY).isoformat()}}}
    assert o.run(0) == ["c"] and "next_board" not in o.state["explore"]
    assert o.run(1) == ["b"]


def test_boards_that_are_read_already_are_not_read_twice(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=["main", "second", "off"])
    o.rows = [{"company": "Main", "board": "greenhouse", "slug": "main"}]
    o.state = {"additional_sources": {"Main": {"1": {"provider": "greenhouse", "slug": "Second", "active": True},
                                               "2": {"provider": "greenhouse", "slug": "off", "active": False}}}}
    assert o.run(0) == []


def test_boards_read_longest_ago_come_last_and_oldest_first(monkeypatch, tmp_path):
    o = OpenList(monkeypatch, tmp_path, greenhouse=["new", "old", "older", "recent"])
    o.state = {"explore": {"checked": {"greenhouse:old": "2026-08-02", "greenhouse:older": "2026-08-01",
                                       "greenhouse:recent": "2026-10-30"}}}
    assert o.run(0) == ["new", "older", "old"]
