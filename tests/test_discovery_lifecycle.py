"""Companies found over many runs. Every run is a process of its own (discovery_world.py), so what one run knows about
the last one is only what reached the disk."""
import csv
import datetime as dt
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from jobwatcher import company_changes as cc
from jobwatcher.base import RunLock

HERE = Path(__file__).resolve().parent
START = dt.datetime(2026, 11, 2, 12, tzinfo=dt.timezone.utc)
COLUMNS = ["priority", "region", "company", "board", "slug", "careers_url", "enabled", "status", "notes"]
LIST_OFF = {"explore": {"enabled": False}}
LIST_ON = {"explore": {"enabled": True, "boards_per_run": 10}}


def openings(number, title="Frontend Engineer", place="Toronto, ON"):
    return [[number, title, place]]


def hits(*slugs, site="greenhouse"):
    """What Google shows: one posting of each company."""
    link = {"greenhouse": "https://job-boards.greenhouse.io/{}/jobs/1", "ashby": "https://jobs.ashbyhq.com/{}/1"}[site]
    return {"greenhouse.io": [[link.format(s), ""] for s in slugs]}


BOARDS = {"greenhouse:known": openings(1), "greenhouse:acme": openings(2), "ashby:acme": openings(3),
          "greenhouse:beta": openings(4), "greenhouse:near": openings(5), "greenhouse:far": openings(6, place="Berlin"),
          "greenhouse:chefs": openings(7, title="Chef"), "greenhouse:gamma": openings(8), "greenhouse:delta": openings(9)}


class Home:
    """A Pathfinder folder, and the runs in it."""

    def __init__(self, folder):
        self.folder, self.runs = folder, 0
        text = (HERE.parent / "config.toml").read_text(encoding="utf-8")
        (folder / "my_settings.toml").write_text(text, encoding="utf-8")
        self.write([dict(priority=1, region="Toronto / GTA", company="Known", board="greenhouse", slug="known",
                         enabled="yes", status="ok", notes="mine")])

    def write(self, rows):
        with open(self.folder / "my_companies.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, list(dict.fromkeys([*COLUMNS, *(k for r in rows for k in r)])))
            w.writeheader()
            w.writerows(rows)

    def rows(self):
        with open(self.folder / "my_companies.csv", newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    def companies(self):
        return {r["company"]: r for r in self.rows()}

    def state(self):
        path = self.folder / "job_watcher_state.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def searches(self, month="2026-11"):
        """Paid searches of this month, as they are on the disk."""
        path = self.folder / ".app_window" / "paid.db"
        if not path.exists():
            return 0
        with closing(sqlite3.connect(path)) as db:
            return db.execute("SELECT coalesce(sum(amount), 0) FROM paid WHERE service='search' AND month=? AND free=0", (month,)).fetchone()[0]

    def run(self, *, search=(), dies=False, **world):
        """One run, a day after the last one. dies=None: it can end before it gets to where it would be killed."""
        world = {"now": (START + dt.timedelta(days=self.runs)).isoformat(), "boards": BOARDS, "settings": LIST_OFF,
                 "run": {"search": True}, "search": search if isinstance(search, (dict, str)) else hits(*search), **world}
        self.runs += 1
        path = self.folder / "world.json"
        path.write_text(json.dumps(world), encoding="utf-8")
        done = subprocess.run([sys.executable, str(HERE / "discovery_world.py"), str(path)], cwd=self.folder, text=True,
                              env={**os.environ, "JOBWATCHER_HOME": str(self.folder)}, capture_output=True, timeout=120)
        if dies or (dies is None and done.returncode == 9):
            assert done.returncode == 9, done.stderr
            return {}
        assert done.returncode == 0, done.stderr
        out = json.loads(done.stdout.strip().splitlines()[-1])
        out["read"] = {k for k in out["sent"] if ":" in k}
        return out


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path)


def test_the_list_grows_over_many_runs_and_forgets_nobody(home):
    """New companies at different times, between runs with nothing new, other boards of the same company, agencies,
    boards with nothing for you, a list that is locked, refusals, review, no key, and a killed run."""
    watched = {"greenhouse:known"}

    def check(out, companies, read):
        rows = home.rows()
        assert [r["company"] for r in rows if rows.count(r) > 1] == []
        assert {r["company"] for r in rows} == companies
        assert out["read"] == read
        assert out["error"] == ""

    # 1. One new company, one that is watched already, and an agency
    out = home.run(search=["acme", "known", "summit-staffing"])
    watched |= {"greenhouse:acme"}
    check(out, {"Known", "Acme"}, watched)
    assert home.companies()["Acme"]["enabled"] == "yes" and out["summary"]["companies_added"] == [["Acme", "search"]]
    # 2. Nothing new is not a failure
    check(home.run(search=["acme", "known"]), {"Known", "Acme"}, watched)
    # 3. The open list: kept only with a job that fits. The others were looked at once
    listing = {"greenhouse": ["near", "far", "chefs", "acme"]}
    out = home.run(settings=LIST_ON, listing=listing)
    watched |= {"greenhouse:near"}
    check(out, {"Known", "Acme", "Near"}, watched | {"greenhouse:far", "greenhouse:chefs"})
    # 4. Another board of a company in the list: read as well, and not a second company
    out = home.run(search={"greenhouse.io": hits("acme", site="ashby")["greenhouse.io"]})
    watched |= {"ashby:acme"}
    check(out, {"Known", "Acme", "Near"}, watched)
    # 5. The list is open in another program. The company is read now, and nobody is told that it was added
    out = home.run(search=["beta"], csv="locked")
    watched |= {"greenhouse:beta"}
    check(out, {"Known", "Acme", "Near"}, watched)
    assert out["summary"]["companies_unsaved"] == ["Beta"] and out["summary"]["companies_added"] == []
    # 6. No search at all: it goes in anyway
    out = home.run(run={"search": False})
    check(out, {"Known", "Acme", "Near", "Beta"}, watched)
    assert out["summary"]["companies_recovered"] == ["Beta"]
    assert cc.WAITING not in home.state()
    # 7. Its site refuses: it stays, and is read again later
    out = home.run(boards={**BOARDS, "ashby:acme": 429})
    check(out, {"Known", "Acme", "Near", "Beta"}, watched)
    # 8. You turn one off and write a note. Finding it again changes neither
    rows = home.rows()
    next(r for r in rows if r["company"] == "Near").update(enabled="no", notes="too far")
    home.write(rows)
    watched -= {"greenhouse:near"}
    check(home.run(search=["near"], settings=LIST_ON, listing=listing), {"Known", "Acme", "Near", "Beta"}, watched)
    assert (home.companies()["Near"]["enabled"], home.companies()["Near"]["notes"]) == ("no", "too far")
    # 9. Review: in the list, off, and not read
    out = home.run(search=["gamma"], settings={**LIST_OFF, "search": {"new_companies": "review"}})
    everyone = {"Known", "Acme", "Near", "Beta", "Gamma"}
    check(out, everyone, watched)
    assert home.companies()["Gamma"]["enabled"] == "no"
    # 10. No key for the search service
    check(home.run(search=["delta"], no_key=True), everyone, watched)
    assert home.state()["search"]["last_skip"]["reason"] == "no_key"
    # 11. Killed while the boards are read
    home.run(search=["delta"], die="postings", dies=True)
    everyone |= {"Delta"}
    assert set(home.companies()) == everyone
    # 12. Read from then on
    watched |= {"greenhouse:delta"}
    check(home.run(run={"search": False}), everyone, watched)
    # 13. Everything once more: nothing is added twice
    out = home.run(search=["acme", "beta", "near", "gamma", "delta", "known"], settings=LIST_ON, listing=listing)
    check(out, everyone, watched)
    assert out["summary"]["companies_added"] == []
    assert home.companies()["Known"]["notes"] == "mine"


@pytest.mark.parametrize("trouble", ["locked", "full"])
@pytest.mark.parametrize("way", ["search", "listing"])
def test_a_company_is_not_lost_when_the_list_cannot_be_saved(home, trouble, way):
    """It was read, so its board counted as known. Neither the search nor the open list ever added it again."""
    found = {"search": ["acme"]} if way == "search" else {"settings": LIST_ON, "listing": {"greenhouse": ["acme"]}}
    for _ in range(3):  # and it keeps waiting, however often that happens
        out = home.run(**found, csv=trouble)
        assert set(home.companies()) == {"Known"} and "greenhouse:acme" in out["read"]
        assert ["companies_unsaved", 1] in out["events"]
    out = home.run(run={"search": False})
    assert set(home.companies()) == {"Known", "Acme"} and "greenhouse:acme" in out["read"]
    assert ["companies_recovered", 1] in out["events"]
    assert home.run(run={"search": False})["summary"].get("companies_recovered") is None


BOUNDARIES = ["csv:before", "csv:after", "state3:after", "state4:before", "state4:after", "career_pages", "explore",
              "postings", "csv2:before", "csv2:after", "export", "save"]


@pytest.mark.parametrize("die", ["state:before", "state:after", "state2:before", "state2:after", *BOUNDARIES])
def test_killed_at_any_point_nobody_is_lost_or_added_twice(home, die):
    """Acme comes from the search and Near from the open list. Wherever the process ends, one more ordinary run has both."""
    found = {"search": ["acme"], "settings": LIST_ON, "listing": {"greenhouse": ["near"]}}
    home.run(**found, die=die, dies=True)
    # Each of the two searches is counted, then the state is saved with that, and then it is sent.
    spent = {"state:before": 1, "state:after": 1}.get(die, 2)
    assert home.searches() == spent
    out = home.run(**found)
    assert home.searches() == spent + out["sent"]["search"]
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Known", "Near"]
    assert {"greenhouse:acme", "greenhouse:near"} <= out["read"]


def test_a_run_that_cannot_own_the_state_keeps_everything(home):
    """Another process hangs while it owns the run state. The run finishes, writes nothing over it, and the next run knows
    its companies, its place in the open list and what it paid."""
    found = {"search": ["acme"], "settings": LIST_ON, "listing": {"greenhouse": ["near", "chefs"]}}
    home.run()
    before, searches = (home.folder / "job_watcher_state.json").read_bytes(), home.searches()
    with RunLock(home.folder / ".app_window" / "run-state.lock"):
        out = home.run(**found, patience=0.2)
        assert out["error"] == "" and (home.folder / "job_watcher_state.json").read_bytes() == before
        assert set(home.companies()) == {"Known", "Acme", "Near"}  # the list is another file
        assert home.searches() == searches + out["sent"]["search"]
        again = home.run(**found, patience=0.2)  # a second one in the same trouble starts from the first one's results
        assert "greenhouse:chefs" not in again["read"] and again["summary"]["companies_added"] == []
    out = home.run(**found)
    assert "greenhouse:chefs" not in out["read"]
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Known", "Near"]
    saved = home.state()
    assert saved["search"]["queries_by_month"]["2026-11"] == searches + 3 * out["sent"]["search"] == home.searches()
    assert list(home.folder.glob("job_watcher_state.waiting-*")) == []


def test_killed_while_companies_wait_keeps_them_waiting(home):
    home.run(search=["acme"], csv="locked")
    home.run(csv="locked", die="postings", dies=True)
    assert cc.names(home.state()[cc.WAITING]) == ["Acme"]
    home.run()
    assert set(home.companies()) == {"Known", "Acme"}


@pytest.mark.parametrize("phase", ["search", "postings"])
def test_what_you_change_in_the_list_during_a_run_stays(home, phase):
    home.write(home.rows() + [dict(priority=2, company="Old", board="greenhouse", slug="old", enabled="yes")])
    edit = {"phase": phase, "remove": ["Old"], "set": {"Known": {"enabled": "no", "notes": "changed"}},
            "rows": [dict(company="Yours", board="greenhouse", slug="yours", enabled="yes", notes="by hand")]}
    home.run(search=["acme"], edit=edit)
    now = home.companies()
    assert set(now) == {"Known", "Acme", "Yours"}
    assert (now["Known"]["enabled"], now["Known"]["notes"], now["Yours"]["notes"]) == ("no", "changed", "by hand")
    assert "greenhouse:yours" in home.run()["read"]


def test_refused_searches_lose_nothing_and_cost_nothing_twice(home):
    out = home.run(search="429")
    assert out["sent"]["search"] == 1 and home.state()["search"]["history"][-1]["failed"]
    assert set(home.companies()) == {"Known"}
    home.run(search=["acme"])
    assert set(home.companies()) == {"Known", "Acme"}


@pytest.mark.parametrize("run", [{"offline": True}, {"only": ["Known"]}])
def test_other_kinds_of_run_save_what_waits_and_find_nothing(home, run):
    home.run(search=["acme"], csv="locked")
    out = home.run(search=["beta"], run=run)
    assert out["sent"].get("search", 0) == 0 and set(home.companies()) == {"Known", "Acme"}


# ----------------------------------------------------------------- the rules, without a run
def company(name, **fields):
    return {"company": name, "board": "greenhouse", "slug": name.lower(), "enabled": "yes", **fields}


def test_putting_back_twice_changes_nothing_and_yours_counts_more():
    rows = [company("Known"), company("Bare", board="auto", slug="")]
    before = cc.snapshot(rows)
    rows.append(company("Acme", notes="Found"))
    rows[1].update(board="lever", slug="bare", status="ok", score="50")
    waiting = json.loads(json.dumps(cc.made_by_run(before, rows)))
    assert cc.names(waiting) == ["Acme", "Bare"] and "score" not in waiting["changed"][0]["now"]

    later = [company("Known"), company("Bare", board="auto", slug="")]
    assert cc.put_back(later, waiting) == ["Acme", "Bare"]
    assert (later[1]["board"], later[1]["slug"]) == ("lever", "bare")
    assert cc.put_back(later, waiting) == [] and len(later) == 3
    # Added by you under another name, or given another link, since then
    yours = [company("Acme Inc", slug="ACME"), company("Bare", board="ashby", slug="mine")]
    assert cc.put_back(yours, waiting) == [] and yours[1]["slug"] == "mine"
    # Removed since then: a changed company doesn't come back
    assert cc.put_back([], {"changed": waiting["changed"]}) == []
    # You asked to review new companies since then
    asked = []
    cc.put_back(asked, waiting, review=True)
    assert asked[0]["enabled"] == "no"


@pytest.mark.parametrize("broken", [None, [], "x", {}, {"added": [None, {}, {"slug": "x"}]}, {"changed": [{}]}])
def test_a_damaged_record_is_ignored(broken):
    rows = [company("Known")]
    assert cc.put_back(rows, broken) == [] and len(rows) == 1


def test_companies_in_the_settings_never_reach_the_list():
    rows = [company("Known")]
    before = cc.snapshot(rows)
    rows.append(company("Extra", region=cc.FROM_CONFIG))
    assert cc.made_by_run(before, rows) == {}


def test_both_change_the_same_company():
    before_rows = [company("Same", board="auto", slug="", notes=""), company("Gone")]
    before = cc.snapshot(before_rows)
    run = [dict(r) for r in before_rows] + [company("Both", notes="Found by search")]
    run[0].update(board="lever", slug="same", status="ok", notes="by the run")
    now = [company("Same", board="ashby", slug="right", notes=""), company("Both", slug="other", notes="")]
    assert cc.take_in(run, before, now)
    assert [r["company"] for r in run] == ["Same", "Both"]
    assert (run[0]["board"], run[0]["slug"], run[0]["status"], run[0]["notes"]) == ("ashby", "right", "", "by the run")
    assert (run[1]["slug"], run[1]["notes"]) == ("other", "Found by search")
    assert not cc.take_in(run, cc.snapshot(run), [dict(r) for r in run])


def test_a_run_whose_state_is_kept_busy_loses_nothing(home):
    """Another process owns the saved state for the whole run. The run ends normally, and the next one has it all."""
    from jobwatcher.base import RunLock
    (home.folder / ".app_window").mkdir()
    with RunLock(home.folder / ".app_window" / "run-state.lock"):
        out = home.run(search=["acme"], csv="locked", patience=0.1)
        assert out["error"] == "" and home.state() == {}
    out = home.run(run={"search": False})
    assert set(home.companies()) == {"Known", "Acme"} and "greenhouse:acme" in out["read"]
    assert home.state()["search"]["queries_by_month"] == {"2026-11": 2}
    assert list(home.folder.glob("*.waiting-*")) == []


@pytest.mark.parametrize("die", BOUNDARIES)
def test_killed_after_the_search_nothing_has_to_be_found_again(home, die):
    """The next run doesn't search, and the posting isn't there to be found again. state3 is the first save with the
    company in it. Before that, only the count of the searches is kept."""
    home.run(search=["acme"], settings=LIST_ON, listing={"greenhouse": ["near"]}, die=die, dies=True)
    out = home.run(run={"search": False})
    assert [r["company"] for r in home.rows()].count("Acme") == 1 and "greenhouse:acme" in out["read"]
    assert home.state()["search"]["queries_by_month"] == {"2026-11": 2}
    assert cc.WAITING not in home.state() and list(home.folder.glob("*.saving.csv")) == []


@pytest.mark.parametrize("first", ["search", "recovery"])
def test_a_company_that_you_remove_after_a_crash_stays_removed(home, first):
    """Killed after the list was replaced and before that was noted. The next run added it again, without a word."""
    if first == "search":
        home.run(search=["acme"], die="csv:after", dies=True)
    else:
        home.run(search=["acme"], csv="locked")
        home.run(run={"search": False}, die="csv:after", dies=True)
    assert set(home.companies()) == {"Known", "Acme"}
    home.write([r for r in home.rows() if r["company"] != "Acme"])
    for _ in range(2):
        out = home.run(run={"search": False})
        assert set(home.companies()) == {"Known"} and "greenhouse:acme" not in out["read"]
        assert "companies_recovered" not in out["summary"]


@pytest.mark.parametrize("first", ["search", "recovery"])
def test_what_you_change_after_a_crash_before_the_list_was_replaced_stays(home, first):
    """You edited the old list meanwhile. The found company still goes in, beside your edit."""
    if first == "search":
        home.run(search=["acme"], die="csv:before", dies=True)
    else:
        home.run(search=["acme"], csv="locked")
        home.run(run={"search": False}, die="csv:before", dies=True)
    assert set(home.companies()) == {"Known"}
    home.write([{**r, "notes": "edited"} for r in home.rows()])
    home.run(run={"search": False})
    assert set(home.companies()) == {"Known", "Acme"} and home.companies()["Known"]["notes"] == "edited"


def test_a_company_that_you_add_while_the_list_is_locked_is_yours(home):
    """It was in the list when the run tried to save, so it must not wait as something that the run found."""
    edit = {"phase": "postings", "rows": [dict(company="Yours", board="greenhouse", slug="yours", enabled="yes")]}
    home.run(search=["acme"], csv="locked", edit=edit)
    assert cc.names(home.state()[cc.WAITING]) == ["Acme"]
    home.write([r for r in home.rows() if r["company"] != "Yours"])
    home.run(run={"search": False})
    assert set(home.companies()) == {"Known", "Acme"}


@pytest.mark.parametrize("provider, counted", [("brave", 0), ("serper", 1)])
def test_a_refused_search_is_free_only_where_the_provider_says_so(home, provider, counted):
    home.run(search="429", settings={**LIST_OFF, "search": {"provider": provider}})
    assert home.searches() == counted
    assert home.state()["search"].get("queries_by_month", {}).get("2026-11", 0) == counted


@pytest.mark.parametrize("trouble", [{}, {"csv": "locked"}, {"die": "csv:before", "dies": True}])
def test_no_other_file_is_ever_deleted(home, trouble):
    """Only the file that a run made and noted. Anything else beside the list is yours, whatever it's called."""
    yours = {home.folder / name: f"mine: {name}" for name in (
        "my_companies.notes.saving.csv", "my_companies.0a1b2c3d.saving.csv", "my_companies.saving.backup.csv",
        "my_companies.deadbeef.saving.csv.txt", "other.0a1b2c3d.saving.csv")}
    for file, text in yours.items():
        file.write_text(text, encoding="utf-8")
    home.run(search=["acme"], **trouble)
    home.run(run={"search": False})
    home.run(run={"offline": True})
    assert {f: f.read_text(encoding="utf-8") for f in yours} == yours
    assert set(home.companies()) == {"Known", "Acme"}
    assert len(list(home.folder.glob("*.saving.csv"))) == 3  # the three of yours that end like that


@pytest.mark.parametrize("name", ["my_companies.csv", "my_companies.notes.saving.csv", "../x.0a1b2c3d.saving.csv", "", 3, None])
def test_only_names_that_a_run_makes_are_looked_at(tmp_path, name):
    path = tmp_path / "my_companies.csv"
    waiting = {"saving": name, "list": str(path)}
    assert cc.replacement(waiting, path) is None and not cc.went_in(waiting, path)


def test_a_list_in_another_place_says_nothing_about_this_one(tmp_path):
    """You chose another company list after the crash. Its folder has no such file, which must not count as saved."""
    path = tmp_path / "my_companies.csv"
    waiting = {"saving": "my_companies.0a1b2c3d.saving.csv", "list": str(path)}
    assert cc.went_in(waiting, path) and not cc.went_in(waiting, tmp_path / "other" / "my_companies.csv")


def test_on_windows_the_case_of_the_name_makes_no_difference(tmp_path, monkeypatch):
    path = tmp_path / "Custom Employer [GTA] (Feb).v2.csv"
    waiting = {"saving": "Custom Employer [GTA] (Feb).v2.0a1b2c3d.saving.csv", "list": str(path)}
    other = tmp_path / "custom employer [gta] (feb).v2.csv"
    assert cc.went_in(waiting, path) and (os.name == "nt") == cc.went_in(waiting, other)
    monkeypatch.setattr(cc.os.path, "normcase", str.lower)
    assert cc.went_in(waiting, other)
    path.with_name(waiting["saving"]).write_text("")
    assert not cc.went_in(waiting, path)


def test_saving_the_list_directly_keeps_every_other_file(tmp_path, monkeypatch):
    """Adding a company in the app. It used to write over, and then delete, my_companies.saving.csv."""
    from jobwatcher import companies
    monkeypatch.setattr(companies, "companies_path", lambda cfg: tmp_path / "my_companies.csv")
    notes = tmp_path / "my_companies.saving.csv"
    notes.write_text("my notes", encoding="utf-8")
    companies.require_company_rows_saved({}, [company("Acme")])
    assert notes.read_text(encoding="utf-8") == "my notes" and "Acme" in (tmp_path / "my_companies.csv").read_text("utf-8-sig")
    taken = tmp_path / "my_companies.0a1b2c3d.saving.csv"
    taken.write_text("also mine", encoding="utf-8")
    monkeypatch.setattr(companies.secrets, "token_hex", lambda n: "0a1b2c3d")
    with pytest.raises(companies.CompanySaveError):
        companies.require_company_rows_saved({}, [company("Beta")])
    assert taken.read_text(encoding="utf-8") == "also mine"
    assert {f.name for f in tmp_path.iterdir()} == {"my_companies.csv", notes.name, taken.name}


@pytest.mark.parametrize("next_run", [{"search": False}, {"search": True}, {"offline": True}])
def test_killed_between_two_searches_keeps_what_the_first_one_found(home, next_run):
    """Both were counted, and only a later search could have found Acme again."""
    home.run(search=["acme"], die="search2", dies=True)
    assert home.searches() == 2 and set(home.companies()) == {"Known"}
    out = home.run(run=next_run)
    assert set(home.companies()) == {"Known", "Acme"} and out["summary"]["companies_added"]
    assert ("greenhouse:acme" in out["read"]) == ("offline" not in next_run)
    assert home.state()["search"]["queries_by_month"] == {"2026-11": 2 + out["sent"].get("search", 0)}
    assert "found" not in home.state()["search"]
    home.write([r for r in home.rows() if r["company"] != "Acme"])
    home.run(run={"search": False})
    assert set(home.companies()) == {"Known"}  # added once, so your removal stays


@pytest.mark.parametrize("trouble", [{}, {"csv": "locked"}])
@pytest.mark.parametrize("again", [
    ["search2"], ["search2"] * 5, ["state:before", "state:after", "state2:before", "state2:after", "state3:before"],
    ["csv:before", "csv:after"], ["career_pages", "explore", "postings", "save"], ["search1", "csv:before", "search2"]])
def test_killed_again_and_again_while_later_runs_find_nothing(home, again, trouble):
    """The second run began with an empty list of what it found, and saved that in the place of what the first had found.
    One interruption went well, and two lost a company that only a search of the first run had seen."""
    home.run(search=["acme"], die="search2", dies=True)
    for die in again:
        out = home.run(search=[], die=die, dies=None, settings=LIST_ON, listing={"greenhouse": []}, **trouble)
    assert home.searches() >= 2
    out = home.run(run={"search": False}, **trouble)
    if trouble:  # still waiting, and read all the same
        assert set(home.companies()) == {"Known"} and "greenhouse:acme" in out["read"]
        out = home.run(run={"search": False})
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Known"] and "greenhouse:acme" in out["read"]
    home.write([r for r in home.rows() if r["company"] != "Acme"])
    home.run(run={"search": False})
    assert set(home.companies()) == {"Known"}


def test_a_run_over_midnight_counts_in_the_month_it_sends(home):
    """It took the month from when the run began, so the first run of the new month had the whole limit again."""
    limit = {"search": {"monthly_query_limit": 2}}
    home.run(search=["acme"], now="2026-11-30T23:59:00+00:00", clock="2026-12-01T12:00:00+00:00", settings=limit)
    assert (home.searches("2026-11"), home.searches("2026-12")) == (0, 2)
    out = home.run(search=["acme"], now="2026-12-02T12:00:00+00:00", settings=limit)
    assert not out["sent"].get("search") and home.searches("2026-12") == 2


@pytest.mark.parametrize("die", ["csv:before", "csv:after", "state:before", "state:after", "state2:before"])
def test_killed_again_while_that_goes_in(home, die):
    home.run(search=["acme"], die="search2", dies=True)
    home.run(run={"search": False}, die=die, dies=True)
    home.run(run={"search": False})
    assert [r["company"] for r in home.rows()].count("Acme") == 1 and "found" not in home.state()["search"]


def test_what_the_first_search_found_waits_for_your_yes_in_review_mode(home):
    settings = {**LIST_OFF, "search": {"new_companies": "review"}}
    home.run(search=["acme"], die="search2", dies=True, settings=settings)
    out = home.run(run={"search": False}, settings=settings)
    assert home.companies()["Acme"]["enabled"] == "no" and "greenhouse:acme" not in out["read"]


@pytest.mark.parametrize("found", [{"a": 1}, 3, [None], [["nowhere", "x", "", ""]], [["greenhouse", 3, "", ""]],
                                   [["greenhouse", "", "", ""]], [["greenhouse"]]])
def test_what_cannot_be_a_board_is_not_added(found):
    from jobwatcher import discovery
    state, rows = {"search": {"found": found}, "companies": {}, "resolved": {}}, [company("Known")]
    assert not discovery.add_found_earlier({"search": {"new_companies": "watch"}}, state, rows, START)
    assert [r["company"] for r in rows] == ["Known"]


def test_another_file_with_the_name_that_a_run_noted_is_not_deleted(home):
    home.run(search=["acme"], die="csv:before", dies=True)
    file, = home.folder.glob("*.saving.csv")
    file.write_text("mine", encoding="utf-8")
    home.run(run={"search": False})
    assert file.read_text(encoding="utf-8") == "mine" and set(home.companies()) == {"Known", "Acme"}


@pytest.mark.parametrize("last", [{"search": False}, {"offline": True}])
def test_two_crashes_in_a_row(home, last):
    home.run(search=["acme"], die="search2", dies=True)
    home.run(search=[], die="search2", dies=True)
    out = home.run(run=last)
    assert set(home.companies()) == {"Known", "Acme"}
    assert home.searches() == 4 and home.state()["search"]["queries_by_month"] == {"2026-11": 4}
    assert ("greenhouse:acme" in out["read"]) == ("offline" not in last)
    home.write([r for r in home.rows() if r["company"] != "Acme"])
    home.run(run={"search": False})
    assert set(home.companies()) == {"Known"}


@pytest.mark.parametrize("third", ["search2", "csv:before", "csv:after", "state:after", "state2:before"])
def test_a_third_crash(home, third):
    home.run(search=["acme"], die="search2", dies=True)
    home.run(search=["globex"], die="search2", dies=True)
    home.run(search=[], die=third, dies=True)
    home.run(run={"search": False})
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Globex", "Known"]
    assert not list(home.folder.glob("*.saving.csv"))


def test_two_crashes_in_review_mode(home):
    settings = {**LIST_OFF, "search": {"new_companies": "review"}}
    home.run(search=["acme"], die="search2", dies=True, settings=settings)
    home.run(search=[], die="search2", dies=True, settings=settings)
    home.run(run={"search": False}, settings=settings)
    assert home.companies()["Acme"]["enabled"] == "no"


def test_two_crashes_after_a_list_that_was_noted_but_not_replaced(home):
    home.run(search=["acme"], die="csv:before", dies=True)
    home.run(search=["globex"], die="search2", dies=True)
    home.run(search=[], die="search2", dies=True)
    home.run(run={"search": False})
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Globex", "Known"]
    assert not list(home.folder.glob("*.saving.csv"))


def test_a_locked_list_with_crashes_in_between(home):
    home.run(search=["acme"], die="search2", dies=True)
    home.run(search=[], csv="locked")
    home.run(search=[], die="search2", dies=True, csv="locked")
    home.run(run={"search": False}, csv="locked")
    home.run(run={"search": False})
    assert sorted(r["company"] for r in home.rows()) == ["Acme", "Known"]
