"""Companies, boards, sources, scans and matches, and the Analytics numbers that come from them."""
import datetime as dt
import json

import pytest

from jobwatcher import boards, company_changes, company_graph as graph, contracts

NOW = dt.datetime(2026, 11, 2, 12, tzinfo=dt.timezone.utc)
SEARCH, LIST = "Found by search", "From open company lists"


def row(company, region="Toronto / GTA", enabled="yes", board="greenhouse", slug=None):
    return dict(company=company, region=region, enabled=enabled, board=board, slug=company.lower() if slug is None else slug)


@pytest.fixture
def world():
    ok = dict(result="OK", last_ok="2026-11-02T10:00:00+00:00", checked="2026-11-02T10:00:00+00:00")
    rows = [row("Mine"), row("Acme", SEARCH), row("Off", SEARCH, "no"), row("Far", LIST), row("Twin", LIST),
            row("New", LIST), row("Hand", board="other", slug=""), row("Lost", board="auto", slug="")]
    state = {"companies": {"Mine": ok, "Acme": ok, "Far": {**ok, "snoozed_until": "2026-11-03T10:00:00+00:00"},
                           "Twin": {**ok, "result": "SAME BOARD"}, "Lost": {"result": "NOT FOUND"}},
             "additional_sources": {"Acme": {"k": {"provider": "ashby", "slug": "Acme", "active": False}}},
             company_changes.WAITING: {"added": [row("Waits", SEARCH)], "changed": [{"company": "Mine"}]}}
    jobs = {"1": {"company": "Acme", "open": True}, "2": {"company": "ACME", "open": False}, "3": {"company": "Mine"}}
    return rows, state, jobs


def test_every_company_knows_its_boards_source_and_matches(world):
    nodes = {c["company"]: c for c in graph.nodes(*world, NOW)}
    assert [b["id"] for b in nodes["Acme"]["boards"]] == [("greenhouse", "acme"), ("ashby", "acme")]
    assert (nodes["Acme"]["source"], nodes["Acme"]["matches"], nodes["Acme"]["open"]) == ("search", 2, 1)
    assert {c: nodes[c]["why"] for c in nodes} == {"Mine": "", "Acme": "", "Off": "", "Far": "snoozed", "Twin": "shared",
                                                   "New": "waiting", "Hand": "manual", "Lost": "no_board"}
    assert set(graph.NOT_READ) >= {c["why"] for c in nodes.values() if c["why"]}


def test_found_saved_watched_read_and_useful_are_told_apart(world):
    got = graph.growth(*world, [], NOW)
    assert {s["label"]: s["value"] for s in got["steps"]} == {
        "Found": 6, "Saved in your list": 5, "Watched": 4, "Read at least once": 3, "With a match": 1}
    assert got["companies"] == 8 and got["boards"] == 7 and got["unsaved"] == ["Waits", "Mine"]
    assert got["runs"] == [] and got["efficiency"]["requests_per_company"] is None


def test_older_runs_show_what_they_saved_and_nothing_made_up(world):
    figures = dict(requests=30, searches=2, boards_looked_at=10, boards_seen=8, boards_known=6, watched=5)
    runs = [dict(status="finished", started="3", summary={"companies_added": [["A", "search"], ["B", "list"]], "discovery": figures}),
            dict(status="finished", started="2b", summary={"offline": True}),
            dict(status="finished", started="2a", summary={"companies": ["Acme"]}),
            dict(status="failed", started="2", summary={}),
            dict(status="finished", started="1", summary={"companies_added": [["C", "search"]]})]
    got = graph.growth(*world, runs, NOW)
    assert [(r["at"], r["added"], r["watched"], r["requests"]) for r in got["runs"]] == [("1", 1, None, None), ("3", 2, 5, 30)]
    assert got["efficiency"] == dict(runs=1, added=2, requests=30, requests_per_company=15.0, known_share=75)


def test_an_empty_folder_has_zeros():
    got = graph.growth([], {}, {}, [], NOW)
    assert all(s["value"] == 0 for s in got["steps"]) and got["not_read"] == []
    assert got["efficiency"]["known_share"] is None
    json.dumps(got)


def test_one_run_is_measured_from_what_it_saved():
    hit = {"board": ["greenhouse", "acme"]}
    state = {"search": {"history": [{"at": NOW.isoformat(), "queries": 3,
                                     "searches": [{"results": [hit, hit, {"board": ["ashby", "x"]}, {"board": ""}]}]}]},
             "explore": {"history": [{"at": "earlier", "checked": 99}]}}
    known = {("greenhouse", "acme")}
    assert graph.run_figures(state, [row("A"), row("B", enabled="no")], NOW, 7, known) == dict(
        requests=7, searches=3, boards_looked_at=0, boards_seen=2, boards_known=1, watched=1)


def test_relations_name_real_storage():
    saved = {o.id for o in contracts.DURABLE_OBJECTS}
    assert {r[3] for r in graph.RELATIONS} <= saved
    assert {"company", "board", "source", "scan", "posting", "match"} == {x for r in graph.RELATIONS for x in (r[0], r[2])}


def test_a_workday_site_and_its_sister_are_two_boards():
    a, b = "https://acme.wd1.myworkdayjobs.com/External", "https://acme.wd1.myworkdayjobs.com/Students"
    rows = [row("Acme", board="workday", slug=a)]
    state = {"additional_sources": {"Acme": {"k": {"provider": "workday", "slug": b, "active": True}}}}
    assert len(graph.known_boards(state, rows)) == 2 and boards.board_key("workday", a) in graph.known_boards(state, rows)


def test_discovery_needs_only_board_links(world, monkeypatch):
    rows, state, jobs = world
    expected = {b["id"] for node in graph.nodes(rows, state, jobs, NOW) for b in node["boards"]}
    monkeypatch.setattr(graph, "nodes", lambda *a: pytest.fail("discovery built the full analytics graph"))
    assert graph.known_boards(state, rows) == expected
    assert ("ashby", "acme") in expected  # inactive secondary
    assert ("greenhouse", "off") in expected  # disabled primary
    rows[0]["slug"] = "new-slug"
    assert graph.known_boards(state, rows) == expected - {("greenhouse", "mine")} | {("greenhouse", "new-slug")}


def test_waiting_after_csv_replacement_cannot_inflate_found(world):
    rows, state, jobs = world
    pending = state[company_changes.WAITING]["added"]
    pending.extend([row("Acme", SEARCH), row("Alias", SEARCH, slug="acme"), row("Waits", LIST)])
    before = json.dumps(world)
    results = graph.growth(*world, [], NOW)
    assert results["steps"][0]["value"] == 6
    assert results["steps"][1]["value"] == 5
    assert json.dumps(world) == before


def test_known_share_uses_only_runs_recording_both_counts(world):
    runs = [dict(status="finished", summary=dict(discovery=dict(requests=1, **d)))
            for d in [dict(boards_seen=12), dict(boards_known=6), dict(boards_seen=4, boards_known=1)]]
    assert graph.growth(*world, runs, NOW)["efficiency"]["known_share"] == 25
    assert graph.growth(*world, runs[:2], NOW)["efficiency"]["known_share"] is None


def test_in_progress_list_replacement_is_not_a_failed_enrollment(world):
    rows, state, jobs = world
    state[company_changes.WAITING]["saving"] = "my_companies.synthetic.saving.csv"
    before = json.dumps(world)
    results = graph.growth(rows, state, jobs, [], NOW)
    assert not results["unsaved"]
    assert results["steps"][0]["value"] == results["steps"][1]["value"]
    assert json.dumps(world) == before


def test_removing_an_employer_drops_its_boards_even_with_stale_sources(world):
    rows, state, _ = world
    before = graph.known_boards(state, rows)
    remaining = [r for r in rows if r["company"] != "Acme"]
    assert before - graph.known_boards(state, remaining) == {("greenhouse", "acme"), ("ashby", "acme")}
    assert graph.known_boards(state, rows) == before
