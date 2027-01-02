"""Unit checks for link recognition, search queries, company matching, page parsing and settings."""
import datetime as dt
import json
import os
from collections import Counter
from pathlib import Path

import pytest

import jobwatcher as jw
from jobwatcher import discovery

def test_board_from_url():
    cases = {
        "https://jobs.ashbyhq.com/ramp/1234-abcd": ("ashby", "ramp"),
        "https://jobs.ashbyhq.com/Rose%20Rocket/abc/application": ("ashby", "Rose Rocket"),
        "https://boards.greenhouse.io/stripe/jobs/123": ("greenhouse", "stripe"),
        "https://job-boards.greenhouse.io/figma/jobs/555?gh_src=x": ("greenhouse", "figma"),
        "https://boards.greenhouse.io/embed/job_app?for=acme&token=1": ("greenhouse", "acme"),
        "https://boards.greenhouse.io/embed/job_board/js?for=wealthsimple": ("greenhouse", "wealthsimple"),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs": ("greenhouse", "acme"),
        "https://jobs.lever.co/clio/uuid-1": ("lever", "clio"),
        "https://jobs.eu.lever.co/acme/uuid": ("lever", "acme"),
        "https://api.lever.co/v0/postings/acme?mode=json": ("lever", "acme"),
        "https://apply.workable.com/acme/j/ABC123/": ("workable", "acme"),
        "https://apply.workable.com/api/v1/widget/accounts/acme": ("workable", "acme"),
        "https://jobs.smartrecruiters.com/Visa/7438-software-engineer": ("smartrecruiters", "Visa"),
        "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Toronto/SWE_R1": ("workday", "https://acme.wd5.myworkdayjobs.com/External"),
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Careers/jobs": ("workday", "https://acme.wd1.myworkdayjobs.com/Careers"),
        "//boards.greenhouse.io/acme": ("greenhouse", "acme"),
        "https:\\/\\/jobs.lever.co\\/acme": ("lever", "acme"),
        "https://jobs.gem.com/nominal/37c9854b": ("gem", "nominal"),
        "https://api.gem.com/job_board/v0/nominal/job_posts/": ("gem", "nominal"),
        "https://soundstripe.bamboohr.com/careers/168": ("bamboohr", "soundstripe"),
        "https://rhynocare.breezy.hr/p/5a3b663b95ce-cook": ("breezy", "rhynocare"),
        "https://ats.rippling.com/swag/jobs/84d388b6": ("rippling", "swag"),
        "https://ats.rippling.com/de-DE/swag/jobs": ("rippling", "swag"),
        "https://api.rippling.com/platform/api/ats/v1/board/swag/jobs": ("rippling", "swag"),
        "https://ats.rippling.com/embed/skytrac/jobs": ("rippling", "skytrac"),
    }
    for url, want in cases.items():
        assert jw.board_from_url(url) == want, (url, jw.board_from_url(url))
    for url in ["https://www.greenhouse.io/careers", "https://jobs.ashbyhq.com/", "https://boards.greenhouse.io/embed/job_app",
                "https://www.workable.com/assets/embed.js", "https://linkedin.com/jobs/view/1", "",
                "https://myworkdayjobs.com/x", "https://jobs.lever.co/", "https://www.bamboohr.com/pricing",
                "https://app.breezy.hr/signin", "https://www.rippling.com/recruiting", "https://www.gem.com/ats"]:
        assert jw.board_from_url(url) is None, url

def test_board_key_and_query():
    assert jw.board_key("ashby", "Ramp") == jw.board_key("ashby", "ramp")
    assert jw.board_key("workday", "https://acme.wd5.myworkdayjobs.com/External") == jw.board_key("workday", "acme/wd5/External")
    q = jw.build_query("jobs.ashbyhq.com", ["Software Engineer", "Web Developer"], ["Toronto", "Canada"], ["India", "New Grad"])
    assert q == 'site:jobs.ashbyhq.com (intitle:"Software Engineer" OR intitle:"Web Developer") ("Toronto" OR "Canada") -India -"New Grad"', q

def test_company_signal_ignores_stock_prices():
    public = {"type": "public", "ticker": "ABCL", "stock_12m_pct": "40", "revenue_growth_pct": "18",
              "profit_margin_pct": "5", "market_cap_b": "3.2", "stage": "late"}
    assert jw.score_row(public) == ("", "")
    private = {"type": "private", "stage": "series b", "last_raise": "2026-06", "stock_12m_pct": "40"}
    score, tier = jw.score_row(private, today=dt.date(2026, 12, 19))
    assert score == 63 and tier == "B"
    assert not hasattr(jw, "refresh_metrics")
    source = Path(jw.__file__).resolve().parent
    text = "\n".join(p.read_text(encoding="utf-8") for p in source.glob("*.py"))
    assert "yfinance" not in text and "refresh_metrics" not in text


def test_company_names():
    assert jw.company_name_for("greenhouse", "wealthsimple", "Job Application for Senior Software Engineer at Wealthsimple") == "Wealthsimple"
    assert jw.company_name_for("lever", "clio", "Clio - Software Developer") == "Clio"
    assert jw.company_name_for("ashby", "rose-rocket", "Software Engineer @ Rose Rocket") == "Rose Rocket"
    # title that doesn't agree with the slug falls back to the slug
    assert jw.company_name_for("greenhouse", "acme", "Job Application for Dev at Something Else") == "Acme"
    assert jw.company_name_for("workday", "https://bigco.wd5.myworkdayjobs.com/External", "x") == "Bigco"

def test_merge():
    rows = [
        {"company": "Ramp", "board": "ashby", "slug": "ramp", "status": "ok", "region": "Toronto / GTA"},
        {"company": "Clio", "board": "auto", "slug": "", "status": "not_found", "region": "Vancouver / BC"},
        {"company": "Shopify", "board": "other", "careers_url": "https://shopify.com/careers", "region": "Toronto / GTA"},
        {"company": "Stripe", "board": "greenhouse", "slug": "stripe", "status": "ok"},
    ]
    state = {"resolved": {"Benchling": {"provider": "greenhouse", "slug": "benchling"}}, "companies": {"Clio": {"result": "NOT FOUND"}}}
    found = [("ashby", "Ramp", "x", "u"), ("lever", "clio", "Clio - SWE", "u"), ("greenhouse", "benchling", "", "u"),
             ("greenhouse", "newco", "Job Application for SWE at NewCo", "u"), ("lever", "stripe", "Stripe - SWE", "u"),
             ("ashby", "newco", "Dev @ NewCo", "u")]
    added, updated = jw.merge_found_boards(state, rows, found, "2026-11-21")
    assert [r["company"] for r in updated] == ["Clio", "Stripe", "NewCo"] and rows[1]["board"] == "lever" and rows[1]["status"] == ""
    assert "Clio" not in state["companies"]
    names = [r["company"] for r in added]
    assert names == ["NewCo"], names  # same company on a second board is not added twice
    assert all(r["region"] == "Found by search" and r["enabled"] == "yes" for r in added)
    # stripe already has a working greenhouse board: it stays the main one, and the lever board is read as well
    assert (rows[3]["board"], rows[3]["slug"], rows[3]["status"]) == ("greenhouse", "stripe", "ok")
    extra = {c: [(s["provider"], s["slug"]) for s in v.values()] for c, v in state["additional_sources"].items()}
    assert extra == {"Stripe": [("lever", "stripe")], "NewCo": [("ashby", "newco")]}
    # second time: nothing new
    a2, u2 = jw.merge_found_boards(state, rows, found, "2026-11-21")
    assert not a2 and not u2
    # review mode
    a3, _ = jw.merge_found_boards(state, rows, [("lever", "zeta", "", "u")], "d", mode="review")
    assert a3[0]["enabled"] == "no"

def test_posted_from():
    d = jw.posted_from("2026-01-05")
    assert d == dt.datetime(2026, 1, 5, 23, 59, tzinfo=dt.timezone.utc)
    assert jw.posted_from("2026-01-05T10:00:00-05:00").astimezone(dt.timezone.utc).hour == 15
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    assert jw.posted_from(today) <= dt.datetime.now(dt.timezone.utc)

JSONLD_PAGE = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@graph":[{"@type":"Organization","name":"X"},
{"@type":"JobPosting","title":"Senior Software Engineer, Frontend","datePosted":"2026-11-20T14:00:00Z",
"validThrough":"2099-01-01","description":"&lt;p&gt;We use React and TypeScript&lt;/p&gt;",
"jobLocation":[{"@type":"Place","address":{"@type":"PostalAddress","addressLocality":"Toronto","addressRegion":"ON","addressCountry":"CA"}}],
"hiringOrganization":{"name":"X"}}]}
</script></head><body><a href="/careers/jobs/123-software-engineer">Software Engineer</a></body></html>"""

MICRO_PAGE = """<html><body><div itemscope itemtype="http://schema.org/JobPosting">
<h1 itemprop="title">Full Stack Developer</h1><meta itemprop="datePosted" content="2026-11-21">
<div itemprop="jobLocation" itemscope itemtype="http://schema.org/Place"><span itemprop="addressLocality">Vancouver</span>
<span itemprop="addressRegion">BC</span><meta itemprop="addressCountry" content="CA"></div>
<div itemprop="description"><p>Node.js and <b>React</b> work</p><div>nested</div></div></div></body></html>"""

def test_jobs_on_page():
    jobs = jw.jobs_on_page(jw.parse_page(JSONLD_PAGE), "https://x.com/careers/jobs/1")
    assert len(jobs) == 1
    j = jobs[0]
    assert j["title"] == "Senior Software Engineer, Frontend" and j["locations"] == ["Toronto, ON, Canada"]
    assert "React and TypeScript" in j["text"] and j["posted"].day == 20
    m = jw.jobs_on_page(jw.parse_page(MICRO_PAGE), "https://y.com/jobs/2")
    assert m and m[0]["title"] == "Full Stack Developer" and m[0]["locations"] == ["Vancouver, BC, Canada"], m
    assert "React" in m[0]["text"] and "nested" in m[0]["text"]
    expired = JSONLD_PAGE.replace("2099-01-01", "2020-01-01")
    assert jw.jobs_on_page(jw.parse_page(expired), "u") == []
    remote = '<script type="application/ld+json">{"@type":"JobPosting","title":"Web Developer","jobLocationType":"TELECOMMUTE","applicantLocationRequirements":{"@type":"Country","name":"Canada"}}</script>'
    r = jw.jobs_on_page(jw.parse_page(remote), "u")
    assert r[0]["locations"] == ["Remote - Canada"]

def test_links_and_boards():
    c = "https://careers.acme.com/jobs"
    assert jw.looks_like_job_link("https://careers.acme.com/jobs/12345/software-engineer", c)
    assert jw.looks_like_job_link("https://www.acme.com/careers/job/senior-software-engineer-toronto", c)
    assert not jw.looks_like_job_link("https://careers.acme.com/jobs", c)
    assert not jw.looks_like_job_link("https://careers.acme.com/benefits", c)
    assert not jw.looks_like_job_link("https://other.com/jobs/123", c)
    assert jw.title_from_url("https://x.com/jobs/R12345/Senior-Software-Engineer") == "Senior Software Engineer"
    assert jw.title_from_url("https://x.com/job/software-engineer-ii/98765") == "software engineer ii"
    assert jw.title_from_url("https://x.com/jobs/98765") == ""
    html_ = '<iframe src="https://boards.greenhouse.io/embed/job_board?for=acme"></iframe><a href="https://boards.greenhouse.io/acme/jobs/1">x</a><a href="https://jobs.lever.co/other/1">y</a>'
    assert jw.find_boards_in_html(html_)[0] == ("greenhouse", "acme")
    assert jw.find_boards_in_html("<script>window.leverJobsOptions = {accountName: 'leverco', includeCss: true};</script> lever")[0] == ("lever", "leverco")
    assert jw.find_boards_in_html('<!-- Rippling Recruiting --><div data-job-board-id="skytrac"></div>')[0] == ("rippling", "skytrac")
    assert jw.clean_url("https://a.com/jobs/1?utm_source=x&id=5#top") == "https://a.com/jobs/1?id=5"

def test_sitemap_parse():
    idx = '<?xml version="1.0"?><sitemapindex><sitemap><loc>https://a.com/sitemap-jobs.xml</loc></sitemap><sitemap><loc>https://a.com/sitemap-blog.xml</loc></sitemap></sitemapindex>'
    e = jw.sitemap_entries(idx)
    assert e[0][0] == "index" and e[0][1].endswith("jobs.xml")
    urls = '<urlset><url><loc>https://a.com/jobs/1-software-engineer</loc><lastmod>2026-11-20</lastmod></url><url><loc>https://a.com/about</loc></url></urlset>'
    e = jw.sitemap_entries(urls)
    assert e[0] == ("url", "https://a.com/jobs/1-software-engineer", jw.parse_date("2026-11-20"))

class FakeResp:
    def __init__(self, status, data): self.status_code, self._d, self.text = status, data, json.dumps(data)
    def json(self): return self._d

class FakeSession:
    def __init__(self, resp): self.resp, self.calls = resp, []
    def post(self, url, **kw): self.calls.append(("POST", url, kw)); return self.resp
    def get(self, url, **kw): self.calls.append(("GET", url, kw)); return self.resp

def test_search_page(monkeypatch):
    if True:
        fs = FakeSession(FakeResp(200, {"organic": [{"link": "https://jobs.lever.co/a/1", "title": "A &amp; B - SWE"}]}))
        monkeypatch.setattr(discovery, "session", lambda: fs)
        out = jw.search_page("serper", "k", "q", 2, "day", "ca")
        assert out == [("https://jobs.lever.co/a/1", "A & B - SWE")]
        assert fs.calls[0][2]["json"] == {"q": "q", "num": 10, "page": 2, "tbs": "qdr:d", "gl": "ca"}
        assert fs.calls[0][2]["headers"]["X-API-KEY"] == "k"
        fs = FakeSession(FakeResp(200, {"web": {"results": [{"url": "https://jobs.ashbyhq.com/x/1", "title": "t"}]}}))
        monkeypatch.setattr(discovery, "session", lambda: fs)
        assert jw.search_page("brave", "k", "q", 1, "week")[0][0].startswith("https://jobs.ashbyhq.com")
        assert fs.calls[0][2]["params"]["freshness"] == "pw"
        fs = FakeSession(FakeResp(200, {"organic_results": [{"link": "https://boards.greenhouse.io/z/jobs/1", "title": "t"}]}))
        monkeypatch.setattr(discovery, "session", lambda: fs)
        assert jw.search_page("serpapi", "k", "q", 3, "any")[0][0].endswith("/1")
        assert fs.calls[0][2]["params"]["start"] == 20 and "tbs" not in fs.calls[0][2]["params"]
        fs = FakeSession(FakeResp(200, {"error": "Google hasn't returned any results for this query."}))
        monkeypatch.setattr(discovery, "session", lambda: fs)
        assert jw.search_page("serpapi", "k", "q", 1, "day") == []
        for code in (401, 429, 500):
            monkeypatch.setattr(discovery, "session", lambda c=code: FakeSession(FakeResp(c, {"message": "x"})))
            with pytest.raises(jw.SearchError):
                jw.search_page("serper", "k", "q", 1, "day")

def test_config_coercion():
    tomllib = jw.tomllib
    doc = tomllib.loads('''
[jobs]
titles = "React Developer"
must_mention = []
max_age_hours = "48"
tittles = ["typo"]
[search]
enabled = "no"
[places]
[[places.region]]
name = "Anywhere"
match = "Canada"
[advanced]
parallel_requests = 4
''')
    cfg, unknown = jw._from_toml(doc)
    assert cfg["titles_include"] == ["React Developer"] and cfg["require_stack_match"] is False
    assert cfg["max_posted_age_hours"] == 48 and cfg["search"]["enabled"] is False
    assert cfg["regions"] == [{"name": "Anywhere", "color": None, "match": ["Canada"]}]
    assert cfg["parallel_requests"] == 4 and unknown == ["tittles in [jobs]"]
    try:
        jw._from_toml(tomllib.loads('[jobs]\nmax_age_hours = "soon"'))
        assert False
    except jw.ConfigError as e:
        assert "max_age_hours in [jobs]" in str(e)



def test_slug_variants_and_names():
    assert jw.slug_variants("Jane (Jane App)") == ["jane", "janeapp", "jane-app"]
    assert jw.slug_variants("Rose Rocket") == ["roserocket", "rose-rocket", "Rose Rocket"]
    assert {"salesforce", "slack"} <= jw.name_keys("Slack (Salesforce)")
    assert jw.guess_region("Burnaby, BC") == "Vancouver / BC"
    assert jw.guess_region("San Francisco, CA") == "California"


def test_run_lock_is_exclusive(tmp_path):
    first, second = jw.RunLock(tmp_path / "x.lock"), jw.RunLock(tmp_path / "x.lock")
    assert first.acquire()
    assert not second.acquire()
    with pytest.raises(jw.Busy):
        with jw.RunLock(tmp_path / "x.lock"):
            pass
    first.release()
    assert second.acquire()
    second.release()


def test_events_reach_listeners():
    seen = []
    listener = jw.on_event(lambda kind, data: seen.append((kind, data)))
    try:
        jw.emit("progress", done=1, total=2)
    finally:
        jw.off_event(listener)
    jw.emit("progress", done=2, total=2)
    assert seen == [("progress", {"done": 1, "total": 2})]


def test_guesses_back_off_when_a_site_asks_to_slow_down(monkeypatch):
    calls = []

    def workable(slug, host=None, auto=False):
        calls.append(("workable", slug))
        jw.LIMITER.refused("workable.com")
        raise jw.RateLimited("workable.com asked to slow down")

    def lever(slug, host=None, auto=False):
        calls.append(("lever", slug))
        return None

    for p in jw.AUTO_ORDER:
        monkeypatch.setitem(jw.FETCHERS, p, lambda slug, host=None, auto=False: None)
    monkeypatch.setitem(jw.FETCHERS, "workable", workable)
    monkeypatch.setitem(jw.FETCHERS, "lever", lever)
    jw.LIMITER.reset()
    try:
        # Guessing: the refusal skips Workable instead of pausing the company, and later guesses
        # leave Workable alone for the rest of the run.
        assert jw.load_company("Acme Robotics", {}) is None
        assert jw.load_company("Other Co", {}) is None
        assert [c for c in calls if c[0] == "workable"] == [("workable", "acmerobotics")]
        # A company known to use Workable is still paused and retried next run.
        with pytest.raises(jw.RateLimited):
            jw.load_company("workable:realco", {})
    finally:
        jw.LIMITER.reset()


def test_where_data_lives(tmp_path):
    source = tmp_path / "src"
    source.mkdir()
    (source / "job_watcher.py").write_text("")
    assert jw.find_home(env="", source=source, frozen=False) == source  # running from the folder
    assert jw.find_home(env="", source=source, frozen=True) == jw.user_data_dir()  # the installed app
    assert jw.find_home(env="", source=tmp_path / "site-packages", frozen=False) == jw.user_data_dir()
    assert jw.find_home(env=str(tmp_path / "x"), source=source, frozen=False) == tmp_path / "x"


def test_installed_app_starts_with_the_defaults(tmp_path, monkeypatch):
    from jobwatcher.config import make_my_copies
    defaults = tmp_path / "defaults"
    defaults.mkdir()
    (defaults / "config.toml").write_text('[jobs]\nmax_age_hours = 12\n[tracker]\ncompanies_file = "companies.csv"\n')
    (defaults / "companies.csv").write_text("company\nAcme\n")
    (defaults / "about_me.example.md").write_text("me")
    monkeypatch.setattr(jw.base, "defaults_dir", lambda: defaults)
    monkeypatch.setattr(jw.config, "defaults_dir", lambda: defaults)
    home = tmp_path / "home" / "JobWatcher"
    jw.set_up_home(home)
    assert (home / "about_me.example.md").exists()
    assert make_my_copies(home) == ["config.toml", "companies.csv"]
    mine = (home / "my_settings.toml").read_text()
    assert mine.startswith("[jobs]") and 'companies_file = "my_companies.csv"' in mine
    assert (home / "my_companies.csv").read_text() == "company\nAcme\n"
    (home / "my_settings.toml").write_text('# mine\n[tracker]\ncompanies_file = "my_companies.csv"\n')
    assert make_my_copies(home) == []  # never overwrites yours
    assert (home / "my_settings.toml").read_text().startswith("# mine")


def test_shared_company_updates_reach_an_existing_list(tmp_path):
    from jobwatcher.config import refresh_shared_companies
    home = tmp_path / "home"
    home.mkdir()
    (home / "companies.csv").write_text(
        "company,board,slug,careers_url,enabled,verified\n"
        "Acme,ashby,acme,https://jobs.ashbyhq.com/acme,yes,2026-12-19\n",
        encoding="utf-8")
    (home / "my_companies.csv").write_text(
        "company,board,slug,careers_url,enabled,verified\n"
        "Acme,greenhouse,old,,no,2026-11-21\n"
        "Mine Co,website,,https://mine.example/jobs,yes,2026-11-21\n",
        encoding="utf-8")
    assert refresh_shared_companies(home) == 1
    text = (home / "my_companies.csv").read_text(encoding="utf-8")
    assert "Acme,ashby,acme,https://jobs.ashbyhq.com/acme,no,2026-12-19" in text
    assert "Mine Co,website,,https://mine.example/jobs,yes,2026-11-21" in text
    assert refresh_shared_companies(home) == 0


def test_an_older_folder_moves_to_your_own_files(tmp_path, monkeypatch):
    """A folder from before my_settings.toml: your edited config.toml and companies.csv become
    yours, and the old ones are set aside so nothing reads them by mistake."""
    from jobwatcher.config import make_my_copies
    monkeypatch.setattr(jw.config, "defaults_dir", lambda: tmp_path / "none")
    home = tmp_path / "AppData" / "JobWatcher"
    home.mkdir(parents=True)
    (home / "config.toml").write_text('[jobs]\nmax_age_hours = 48\n[tracker]\ncompanies_file = "companies.csv"\n')
    (home / "companies.csv").write_text("company\nMine Co\n")
    assert make_my_copies(home) == ["config.toml", "companies.csv"]
    assert "max_age_hours = 48" in (home / "my_settings.toml").read_text()
    assert (home / "my_companies.csv").read_text() == "company\nMine Co\n"
    assert (home / "config.toml.old").exists() and not (home / "config.toml").exists()


def test_a_clone_keeps_the_shared_files_untouched(tmp_path, monkeypatch):
    """In a clone of the repository, your edits move to your own files and config.toml and
    companies.csv go back to the shared versions, so git pull never clashes."""
    import subprocess as sp
    from jobwatcher.config import find_git, make_my_copies
    if not find_git():
        pytest.skip("git is not installed")
    home = tmp_path / "clone"
    home.mkdir()
    git = lambda *a: sp.run(["git", "-C", str(home), *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (home / "config.toml").write_text('[tracker]\ncompanies_file = "companies.csv"\n')
    (home / "companies.csv").write_text("company\nShared Co\n")
    git("add", ".")
    git("commit", "-qm", "shared")
    (home / "config.toml").write_text('[jobs]\nmax_age_hours = 6\n[tracker]\ncompanies_file = "companies.csv"\n')
    (home / "companies.csv").write_text("company\nShared Co\nFound Co\n")
    assert make_my_copies(home) == ["config.toml", "companies.csv"]
    assert "max_age_hours = 6" in (home / "my_settings.toml").read_text()
    assert "Found Co" in (home / "my_companies.csv").read_text()
    assert git("status", "--porcelain").stdout.decode().split() == ["??", "my_companies.csv", "??", "my_settings.toml"]

    # a settings file made by hand that still points at the shared list is moved to your own
    (home / "my_companies.csv").unlink()
    (home / "my_settings.toml").write_text('[tracker]\ncompanies_file = "companies.csv"\n')
    assert make_my_copies(home) == ["companies.csv"]
    assert 'companies_file = "my_companies.csv"' in (home / "my_settings.toml").read_text()


def test_jobwatcher_folder_command(capsys, monkeypatch):
    from jobwatcher import desktop
    monkeypatch.setattr(desktop, "open_folder", lambda path: None)
    desktop.main(["folder"])
    assert capsys.readouterr().out.strip() == str(jw.BASE)


def test_schedule_runs_owed_after_sleep_but_not_stale_ones():
    from jobwatcher.scheduler import due_slot, next_slot
    tz = dt.datetime.now().astimezone().tzinfo
    at = lambda h, m=0, day=21: dt.datetime(2026, 11, day, h, m, tzinfo=tz)  # noqa: E731
    times = ["08:00", "12:00", "16:00", "20:00"]
    assert due_slot(times, at(8, 5), at(12, 1)) == at(12)  # the 12:00 run is owed
    assert due_slot(times, at(12, 2), at(12, 30)) is None  # already done
    assert due_slot(times, at(8, 5), at(13, 40)) == at(12)  # asleep at noon: catch up once
    assert due_slot(times, None, at(12, 1)) is None  # never before your first run
    assert due_slot(times, at(20, 1, day=19), at(9, 0)) == at(8)  # away for days: one catch-up only
    assert next_slot(times, at(12, 1)) == at(16)
    assert next_slot(times, at(21, 0)) == at(8, day=22)


def test_window_icon_is_an_ico_on_windows():
    """pywebview on Windows loads the window icon with .NET's Icon class, which rejects a .png
    (and PNG-compressed small frames) and closes the app at start."""
    import struct

    from jobwatcher.desktop import window_icon

    ico = window_icon("win32")
    assert ico.suffix == ".ico" and ico.exists()
    assert window_icon("darwin").suffix == ".png" and window_icon("linux").suffix == ".png"
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1) and count > 0
    for i in range(count):
        width, _h, _c, _r, _p, _bits, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        if width != 0:  # every size under 256px must be a plain bitmap, not PNG
            assert data[offset:offset + 8] != b"\x89PNG\r\n\x1a\n", f"{width}px frame is PNG"


def test_app_starts_without_a_terminal(monkeypatch):
    """The .exe behind the Desktop and Start menu shortcuts has no stdout or stderr. Without
    stand-ins, uvicorn's console logging setup crashed on that before anything was logged."""
    import sys

    from jobwatcher import desktop

    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    monkeypatch.setattr(sys, "platform", "linux")  # on Windows it would also redirect pytest's own stderr
    desktop.no_console_streams()
    assert sys.stdout is not None and sys.stderr is not None
    # What a terminal would have shown is kept in job_watcher_errors.log instead of lost.
    print("a problem worth reading", file=sys.stderr)
    sys.stderr.flush()
    from jobwatcher.base import BASE
    text = (BASE / "job_watcher_errors.log").read_text(encoding="utf-8")
    assert "Opened without a terminal" in text and "a problem worth reading" in text


def test_server_skips_uvicorns_console_logging():
    uvicorn = pytest.importorskip("uvicorn")  # the app's packages; CI's first pass runs without them
    from jobwatcher import desktop

    config = desktop.server_config(uvicorn, lambda scope, receive, send: None, 1)
    assert config.log_config is None


def test_a_failed_start_is_shown_not_silent(monkeypatch):
    from jobwatcher import desktop

    shown = []
    monkeypatch.setattr(desktop, "open_app", lambda argv: (_ for _ in ()).throw(RuntimeError("boom")))
    monkeypatch.setattr(desktop, "fail", lambda text: shown.append(text))
    desktop.main([])
    assert shown and "boom" in shown[0] and "job_watcher.log" in shown[0]


def _load(path, name):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent.parent / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


STORE = (r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0"
         r"\python.exe")


def test_installer_skips_microsoft_store_python():
    """The Store build keeps files written under AppData in a private copy, so the jobwatcher
    command and the Start menu shortcut it made were invisible to the rest of Windows."""
    find = _load("install/find_python.py", "find_python")
    assert not find.usable(STORE, r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.13_x64", (3, 13))
    assert find.usable(r"C:\Users\me\AppData\Local\Programs\Python\Python312\python.exe",
                       r"C:\Users\me\AppData\Local\Programs\Python\Python312", (3, 12))
    assert not find.usable("/usr/bin/python3.9", "/usr", (3, 9))


def test_installer_remakes_a_venv_from_another_python():
    inst = _load("install/install.py", "jw_install")
    store_cfg = f"home = {STORE.rsplit(chr(92), 1)[0]}\ninclude-system-site-packages = false\nversion = 3.13.14\n"
    org = r"C:\Users\me\AppData\Local\Programs\Python\Python312"
    assert inst.store_python(STORE, "")
    assert inst.venv_needs_remaking(store_cfg, org)
    assert not inst.venv_needs_remaking(f"home = {org}\nversion = 3.12.10\n", org)
    assert inst.venv_needs_remaking(f"home = {org}\n", r"C:\Python313")
    assert inst.venv_needs_remaking("version = 3.12.10\n", org)  # no home line: can't tell, so remake


def test_a_click_hands_over_to_a_hidden_console(monkeypatch, tmp_path):
    """pythonw + app.py (no terminal) starts python.exe + app.py with its console hidden, so Smart
    App Control is not asked to trust the unsigned jobwatcher.exe shim."""
    import subprocess
    import sys

    from jobwatcher import desktop

    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    (scripts / "python.exe").write_bytes(b"")
    (scripts / "jobwatcher.exe").write_bytes(b"")
    started = {}
    app = Path(desktop.__file__).resolve().parent.parent / "app.py"

    class FakePopen:
        pid = 4321

        def __init__(self, cmd, **kw):
            started.update(cmd=cmd, **kw)

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(scripts / "pythonw.exe"))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(desktop, "RELAUNCHED", False)
    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)
    assert desktop.hand_over_to_hidden_console(["--tray"]) is True
    assert started["cmd"] == [str(scripts / "python.exe"), str(app), "--tray"]
    assert started["creationflags"] & desktop.CREATE_NO_WINDOW
    assert started["env"]["JOBWATCHER_RELAUNCHED"] == "1"
    assert started["stdout"] == subprocess.DEVNULL and started["stderr"] not in (None, subprocess.DEVNULL)

    monkeypatch.setattr(desktop, "RELAUNCHED", True)  # the copy it started doesn't hand over again
    assert desktop.hand_over_to_hidden_console([]) is False
    monkeypatch.setattr(desktop, "RELAUNCHED", False)
    monkeypatch.setattr(sys, "stdout", object())  # typed in a terminal: runs right there
    assert desktop.hand_over_to_hidden_console([]) is False


def test_relaunch_after_update_prefers_python_not_the_shim(monkeypatch, tmp_path):
    """After an update, restart with python.exe + app.py so Smart App Control is not asked to trust
    the unsigned jobwatcher.exe shim."""
    import sys
    from jobwatcher import desktop

    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    (scripts / "python.exe").write_bytes(b"")
    (scripts / "jobwatcher.exe").write_bytes(b"")
    started = {}

    class FakePopen:
        pid = 99

        def __init__(self, cmd, **kw):
            started["cmd"] = cmd

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(scripts / "python.exe"))
    monkeypatch.setattr(desktop.subprocess, "Popen", FakePopen)
    monkeypatch.setattr(desktop, "errors_file", lambda redirect=True: object())
    desktop.relaunch()
    app = Path(desktop.__file__).resolve().parent.parent / "app.py"
    assert started["cmd"] == [str(scripts / "python.exe"), str(app)]


def test_windows_shortcuts_launch_pythonw_not_the_pip_shim():
    """Smart App Control blocks .venv\\Scripts\\jobwatcher-app.exe; shortcuts must use pythonw."""
    from pathlib import Path

    inst = _load("install/install.py", "jw_install_launch")
    assert inst.win_shortcut_arg(r"E:\Projects\app.py") == r"E:\Projects\app.py"
    assert inst.win_shortcut_arg(r"E:\My Projects\app.py") == r'"E:\My Projects\app.py"'
    text = (Path(__file__).resolve().parent.parent / "install" / "install.py").read_text(encoding="utf-8")
    assert "pythonw.exe" in text and "$s.Arguments" in text
    assert "write_windows_shortcut" in text
    assert "Smart App Control" in text
    assert "remove_shortcut(link)" in text  # force-delete before recreate so stale TargetPath cannot linger


def test_blocked_windows_shortcut_detects_the_pip_shim():
    from jobwatcher import desktop
    assert desktop.blocked_windows_shortcut(r"C:\proj\.venv\Scripts\jobwatcher-app.exe")
    assert desktop.blocked_windows_shortcut(r"C:\proj\.venv\Scripts\pythonw.exe",
                                            r'"C:\proj\app.py"') is False
    assert desktop.blocked_windows_shortcut(r"C:\Python\pythonw.exe",
                                            r"C:\proj\.venv\Scripts\jobwatcher-app.exe")


def test_write_windows_shortcut_deletes_then_verifies(monkeypatch, tmp_path):
    """Install must replace an existing .lnk and refuse to leave TargetPath on the blocked shim."""
    inst = _load("install/install.py", "jw_install_write_lnk")
    link = tmp_path / "Pathfinder.lnk"
    link.write_bytes(b"old")
    calls = []

    def fake_powershell(script):
        calls.append(script)

    monkeypatch.setattr(inst, "powershell", fake_powershell)
    monkeypatch.setattr(inst, "windows_shortcut_target",
                        lambda path: (str(tmp_path / "pythonw.exe"), str(tmp_path / "app.py")))
    target = tmp_path / "pythonw.exe"
    removed = []
    monkeypatch.setattr(inst, "remove_shortcut", lambda path: removed.append(Path(path)) or link.unlink())
    inst.write_windows_shortcut(link, target, str(tmp_path / "app.py"), tmp_path, tmp_path / "icon.ico")
    assert removed == [link]
    assert any("CreateShortcut" in s and "pythonw.exe" in s for s in calls)

    monkeypatch.setattr(inst, "windows_shortcut_target",
                        lambda path: (str(tmp_path / "jobwatcher-app.exe"), ""))
    link.write_bytes(b"old")
    with pytest.raises(SystemExit):
        inst.write_windows_shortcut(link, target, str(tmp_path / "app.py"), tmp_path, tmp_path / "icon.ico")


def test_installer_puts_a_shortcut_at_the_top_of_the_folder(monkeypatch, tmp_path):
    """Nobody should have to dig into .venv\\Scripts for the app: on Windows the installer adds a
    Pathfinder shortcut to the Pathfinder folder itself, as well as the Start menu and Desktop."""
    inst = _load("install/install.py", "jw_install_shortcuts")
    inst.configure(tmp_path)
    monkeypatch.setattr(inst, "windows_folder", lambda name: tmp_path / name)
    folders = inst.windows_shortcut_folders()
    assert tmp_path.resolve() in folders and tmp_path / "Programs" in folders and tmp_path / "Desktop" in folders


def test_uninstall_removes_a_link_to_the_app_but_not_the_app(tmp_path):
    inst = _load("install/install.py", "jw_install_remove")
    bundle = tmp_path / "Applications" / "Pathfinder.app"
    (bundle / "Contents").mkdir(parents=True)
    link = tmp_path / "Pathfinder.app"
    try:
        link.symlink_to(bundle, target_is_directory=True)
    except OSError:  # Windows without symlink rights; the Mac installer is the one that makes these
        pytest.skip("can't make symbolic links here")
    shortcut = tmp_path / "Pathfinder.lnk"
    shortcut.write_bytes(b"lnk")
    inst.remove_shortcut(link)
    inst.remove_shortcut(shortcut)
    assert not link.exists() and not link.is_symlink() and not shortcut.exists()
    assert (bundle / "Contents").is_dir()  # removing the link left the app itself alone
    inst.remove_shortcut(bundle)
    assert not bundle.exists()


def test_installer_retries_pip_without_the_cache(monkeypatch, tmp_path):
    """A locked file in pip's cache (antivirus, an earlier admin install) shouldn't stop setup."""
    import subprocess as sp
    inst = _load("install/install.py", "jw_install_pip")
    inst.configure(tmp_path)
    calls = []

    class Done:
        def __init__(self, code, err=""):
            self.returncode, self.stdout, self.stderr = code, "", err

    def fake_run(cmd, env=None, capture_output=None, text=None):
        calls.append((cmd, env))
        if len(calls) == 1:
            return Done(1, "ERROR: Could not install packages due to an OSError: [Errno 13] Permission denied: "
                           "'C:\\Users\\x\\AppData\\Local\\pip\\cache\\wheels\\proxy_tools.whl'")
        return Done(0)
    monkeypatch.setattr(inst.subprocess, "run", fake_run)
    inst.pip_install(["-e", "x[app]"])
    assert len(calls) == 2 and "--no-cache-dir" in calls[1][0] and "--no-cache-dir" not in calls[0][0]
    assert calls[0][1]["PIP_CACHE_DIR"].endswith("pip-cache")  # its own cache, not the shared one

    calls.clear()
    monkeypatch.setattr(inst.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or Done(1, "No matching distribution"))
    try:
        inst.pip_install(["-e", "x[app]"])
    except sp.CalledProcessError:
        pass
    else:
        raise AssertionError("an ordinary pip failure should still fail")
    assert len(calls) == 1  # no retry for problems the cache can't cause


def test_your_own_searches():
    from jobwatcher.config import MAX_QUERY_WORDS, query_words, search_queries
    from jobwatcher import settings
    base = jw.load_config()
    s = {**base["search"], "sites": ["ashby", "lever"], "same_titles_as_jobs": False, "titles": ["Frontend"],
         "places": ["Vancouver"], "skip_words": [],
         "my_queries": ['site:jobs.ashbyhq.com   "React"  Canada', "", 'site:jobs.ashbyhq.com "React" Canada']}
    cfg = {**base, "search": s}
    got = search_queries(cfg)
    assert [q["mine"] for q in got] == [False, True]  # built first (both sites in one), yours once, spaces tidied
    assert got[0]["query"] == '(site:jobs.ashbyhq.com OR site:jobs.lever.co) (intitle:"Frontend") ("Vancouver")'
    assert got[0]["site"] == "ashby,lever"
    assert got[1]["query"] == 'site:jobs.ashbyhq.com "React" Canada'
    assert [q["mine"] for q in search_queries({**cfg, "search": {**s, "built_queries": False}})] == [True]
    assert search_queries({**cfg, "search": {**s, "built_queries": False, "my_queries": []}}) == []
    # a built search you removed doesn't run, but Settings still lists it so you can bring it back
    built = got[0]["query"]
    skipping = {**cfg, "search": {**s, "skipped_queries": [built.replace(" ", "  ")]}}
    assert built not in [q["query"] for q in search_queries(skipping)]
    listed = search_queries(skipping, include_removed=True)
    assert [q["removed"] for q in listed] == [True, False] and listed[0]["query"] == built
    assert settings._clean("lines", "site:a.com one\n\n  site:b.com  two ", "x") == ["site:a.com one", "site:b.com two"]
    with pytest.raises(jw.ConfigError):
        settings._clean("lines", ["site:a.com " + "x" * 2100], "Your own searches")
    assert "(yours)" in jw.describe_config(cfg)

    # Same titles as the job filter: every distinct title and every site is searched, in as few
    # searches as fit 32 words each; titles a search already covers are left out
    titles = ["Software Engineer", "Software Developer", "Web Developer", "Frontend", "Front End", "Front-End",
              "Full Stack", "Full-Stack", "Fullstack", "UI Engineer", "Product Engineer", "React", "JavaScript",
              "Senior Frontend Engineer", "react"]
    s2 = {**base["search"], "sites": ["ashby", "greenhouse", "lever"], "same_titles_as_jobs": True,
          "places": ["Toronto", "Vancouver", "Ottawa", "Canada", "canada"], "skip_words": ["India", "India"], "my_queries": []}
    built = search_queries({**base, "titles_include": titles, "search": s2})
    assert all(query_words(q["query"]) <= MAX_QUERY_WORDS for q in built)
    searched = " ".join(q["query"] for q in built)
    distinct = ["Software Engineer", "Software Developer", "Web Developer", "Frontend", "Front End", "Full Stack",
                "Fullstack", "UI Engineer", "Product Engineer", "React", "JavaScript"]
    assert all(f'intitle:"{t}"' in searched for t in distinct)
    for gone in ("Front-End", "Full-Stack", "Senior Frontend Engineer", "react"):
        assert f'intitle:"{gone}"' not in searched
    for host in ("jobs.ashbyhq.com", "greenhouse.io", "jobs.lever.co"):  # each site with every title
        assert all(f'intitle:"{t}"' in " ".join(q["query"] for q in built if f"site:{host}" in q["query"]) for t in distinct)
    one_each = len(jw.config.built_searches("jobs.ashbyhq.com", distinct, s2["places"], ["India"]))
    assert len(built) < 3 * one_each  # fewer than one set of searches per site
    assert all(q["query"].count("-India") == 1 and q["query"].count('"Canada"') == 1 for q in built)


def test_a_half_merged_file_is_not_copied(tmp_path, monkeypatch):
    """A pull that stopped on a conflict leaves <<<<<<< markers; your copy starts from the shared
    defaults instead of from a broken file."""
    from jobwatcher.config import make_my_copies
    defaults = tmp_path / "defaults"
    defaults.mkdir()
    (defaults / "config.toml").write_text('[jobs]\nmax_age_hours = 24\n[tracker]\ncompanies_file = "companies.csv"\n')
    (defaults / "companies.csv").write_text("company\nShared Co\n")
    monkeypatch.setattr(jw.config, "defaults_dir", lambda: defaults)
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text("[jobs]\n<<<<<<< HEAD\nmax_age_hours = 6\n=======\nmax_age_hours = 24\n>>>>>>> origin/main\n")
    (home / "companies.csv").write_text("company\n<<<<<<< Updated upstream\nA\n=======\nB\n>>>>>>> Stashed changes\n")
    make_my_copies(home)
    jw.config_from_text((home / "my_settings.toml").read_text())  # parses
    assert (home / "my_companies.csv").read_text() == "company\nShared Co\n"


def test_job_watcher_shortcuts_become_pathfinder(tmp_path):
    """Job Watcher is called Pathfinder now: shortcuts the installer recorded take the new name and
    open the same program, a `pathfinder` command joins `jobwatcher`, and nothing else is touched."""
    from jobwatcher import desktop
    venv = tmp_path / ".venv"
    venv.mkdir()
    lnk = tmp_path / "Job Watcher.lnk"
    lnk.write_bytes(b"shortcut")
    apps = tmp_path / "apps"
    apps.mkdir()
    entry = apps / "jobwatcher.desktop"
    entry.write_text("[Desktop Entry]\nType=Application\nName=Job Watcher\nExec=x\n", encoding="utf-8")
    here = tmp_path / "Job Watcher.desktop"
    here.write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
    bundle = tmp_path / "Applications" / "Job Watcher.app"
    (bundle / "Contents").mkdir(parents=True)
    (bundle / "Contents" / "Info.plist").write_text(
        "<dict><key>CFBundleName</key><string>Job Watcher</string></dict>", encoding="utf-8")
    link = tmp_path / "top" / "Job Watcher.app"
    link.parent.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    command = bin_dir / "jobwatcher"
    try:
        link.symlink_to(bundle, target_is_directory=True)
        command.symlink_to(tmp_path / "jobwatcher.exe")
    except OSError:
        pytest.skip("can't make symbolic links here")
    untouched = tmp_path / "Mine.lnk"
    untouched.write_bytes(b"yours")
    made = {"shortcuts": [str(lnk), str(entry), str(here), str(bundle), str(link), str(untouched)],
            "command": str(command), "path_entry": None}
    (venv / "jobwatcher-install.json").write_text(json.dumps(made), encoding="utf-8")

    done = desktop.migrate_install(tmp_path)
    assert done and not lnk.exists() and (tmp_path / "Pathfinder.lnk").read_bytes() == b"shortcut"
    assert "Name=Pathfinder" in entry.read_text(encoding="utf-8")
    assert (tmp_path / "Pathfinder.desktop").exists() and "Name=Pathfinder" in (tmp_path / "Pathfinder.desktop").read_text()
    renamed = tmp_path / "Applications" / "Pathfinder.app"
    assert renamed.is_dir() and "<string>Pathfinder</string>" in (renamed / "Contents" / "Info.plist").read_text()
    new_link = tmp_path / "top" / "Pathfinder.app"
    assert new_link.is_symlink() and new_link.resolve() == renamed.resolve() and not link.is_symlink()
    assert (bin_dir / "pathfinder").is_symlink() and os.readlink(bin_dir / "pathfinder") == os.readlink(command)
    assert untouched.read_bytes() == b"yours"
    saved = json.loads((venv / "jobwatcher-install.json").read_text(encoding="utf-8"))
    assert str(tmp_path / "Pathfinder.lnk") in saved["shortcuts"] and str(untouched) in saved["shortcuts"]
    assert saved["commands"] == [str(command), str(bin_dir / "pathfinder")]
    assert desktop.migrate_install(tmp_path) == []  # once is enough

    win = tmp_path / "win"
    (win / ".venv").mkdir(parents=True)
    shim = win / "jobwatcher.cmd"
    shim.write_text('@"C:\\x\\jobwatcher.exe" %*\r\n', encoding="utf-8")
    (win / ".venv" / "jobwatcher-install.json").write_text(json.dumps({"shortcuts": [], "command": str(shim)}))
    desktop.migrate_install(win)
    assert (win / "pathfinder.cmd").read_bytes() == shim.read_bytes()  # Windows: a copy of the command file
    assert desktop.migrate_install(tmp_path / "nothing installed here") == []


def test_pathfinder_logo_files():
    """One logo everywhere: the .ico has every size Windows asks for, small ones as plain bitmaps
    (.NET's Icon class needs them), and the SVG the window, the app and the README use."""
    import struct
    from jobwatcher import desktop
    assets = Path(desktop.__file__).resolve().parent / "assets"
    data = (assets / "icon.ico").read_bytes()
    frames = {}
    for i in range(struct.unpack("<HHH", data[:6])[2]):
        w, _h, _c, _r, _p, _b, size, off = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        frames[w or 256] = "png" if data[off:off + 4] == b"\x89PNG" else "bmp"
    assert frames == {16: "bmp", 24: "bmp", 32: "bmp", 48: "bmp", 64: "bmp", 128: "bmp", 256: "png"}
    assert "Pathfinder" in (assets / "logo.svg").read_text(encoding="utf-8")
    assert desktop.use_own_taskbar_icon("linux") is False  # only Windows needs its own taskbar ID


@pytest.mark.skipif(__import__("shutil").which("git") is None, reason="needs git")
def test_edits_to_the_shared_files_move_into_yours(tmp_path):
    """Someone types their settings straight into config.toml (the shared file) instead of Settings.
    Pathfinder reads my_settings.toml, and an update puts config.toml back, so those edits used to
    vanish. Now they move into my_settings.toml (and my_companies.csv) first, and a copy is kept."""
    pytest.importorskip("tomlkit")  # the app's packages; the first CI step runs without them
    import subprocess
    from jobwatcher.config import config_from_text, keep_shared_file_edits, make_my_copies
    home = tmp_path / "clone"
    home.mkdir()
    shared_cfg = (Path(jw.__file__).resolve().parent.parent / "config.toml").read_text(encoding="utf-8")
    (home / "config.toml").write_text(shared_cfg, encoding="utf-8")
    (home / "companies.csv").write_text("priority,region,company,board,slug\n1,Canada,Shared Co,greenhouse,shared\n",
                                        encoding="utf-8")
    git = lambda *a: subprocess.run(["git", "-C", str(home), *a], check=True, capture_output=True)
    git("init", "-q")
    git("-c", "user.email=t@t", "-c", "user.name=t", "add", "config.toml", "companies.csv")
    git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "shared")
    make_my_copies(home)
    # a setting changed in the app first, which the hand edits must not undo
    mine = home / "my_settings.toml"
    mine.write_text(mine.read_text(encoding="utf-8").replace("max_age_hours = 48", "max_age_hours = 72"), encoding="utf-8")
    edited = (shared_cfg.replace('provider = "serper"', 'provider = "serpapi"')
              .replace('sites = ["ashby", "greenhouse", "lever"]', 'sites = ["ashby", "workday"]')
              .replace('places = ["Toronto", "Vancouver", "Ottawa", "Canada"]', 'places = ["Surrey", "BC"]')
              .replace('"Victoria", "Kelowna"]', '"Victoria", "Kelowna", "Abbotsford"]')
              .replace("# parallel_requests = 8", "parallel_requests = 4"))
    assert edited != shared_cfg
    (home / "config.toml").write_text(edited, encoding="utf-8")
    with (home / "companies.csv").open("a", encoding="utf-8") as f:
        f.write("2,Canada,Hand Added,lever,handadded\n")

    assert keep_shared_file_edits(home, force=True) == ["config.toml", "companies.csv"]
    cfg, _ = config_from_text(mine.read_text(encoding="utf-8"))
    s = cfg["search"]
    assert s["provider"] == "serpapi" and s["sites"] == ["ashby", "workday"] and s["places"] == ["Surrey", "BC"]
    assert "Abbotsford" in cfg["regions"][0]["match"] and cfg["max_posted_age_hours"] == 72
    assert "parallel_requests = 4" in mine.read_text(encoding="utf-8")
    assert (home / "config.toml").read_text(encoding="utf-8") == shared_cfg  # the shared file is back
    assert (home / "config.toml.your-edits").read_text(encoding="utf-8") == edited
    assert "Hand Added" in (home / "my_companies.csv").read_text(encoding="utf-8")
    assert "Hand Added" not in (home / "companies.csv").read_text(encoding="utf-8")
    assert keep_shared_file_edits(home, force=True) == []  # nothing left to move


def test_an_update_leaves_your_places_alone_on_windows(tmp_path, monkeypatch):
    """git's answer was read in Windows' own encoding, so "Montr\u00e9al" in config.toml looked edited and the
    shared places replaced yours. And a config.toml from another version of Pathfinder isn't your edit."""
    pytest.importorskip("tomlkit")
    import subprocess
    from jobwatcher.config import config_from_text, keep_shared_file_edits, make_my_copies
    home = tmp_path / "clone"
    home.mkdir()
    shared = (Path(jw.__file__).resolve().parent.parent / "config.toml").read_text(encoding="utf-8")
    assert "Montr\u00e9al" in shared
    write = lambda name, text: (home / name).write_text(text, encoding="utf-8", newline="\n")  # noqa: E731
    git = lambda *a: subprocess.run(["git", "-C", str(home), "-c", "user.email=t@t", "-c", "user.name=t", "-c",  # noqa: E731
                                     "core.autocrlf=false", *a], check=True, capture_output=True)
    git("init", "-q")
    for text in (shared.replace("contacts_per_company = 2", "contacts_per_company = 3"), shared):
        write("config.toml", text)
        git("add", "config.toml")
        git("commit", "-qm", "shared")
    make_my_copies(home)
    mine = home / "my_settings.toml"
    write("my_settings.toml", mine.read_text(encoding="utf-8").replace('"Victoria", "Kelowna"]', '"Victoria", "Kelowna", "Whistler"]'))
    before = mine.read_text(encoding="utf-8")
    run = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: run(*a, **({"encoding": "cp1252", **k} if k.get("text") else k)))

    write("config.toml", shared.replace("contacts_per_company = 2", "contacts_per_company = 3"))  # the earlier version
    assert keep_shared_file_edits(home, force=True) == [] and mine.read_text(encoding="utf-8") == before
    assert (home / "config.toml").read_text(encoding="utf-8") == shared

    write("config.toml", shared.replace("contacts_per_company = 2", "contacts_per_company = 4"))  # a real edit
    assert keep_shared_file_edits(home, force=True) == ["config.toml"]
    cfg, _ = config_from_text(mine.read_text(encoding="utf-8"))
    assert cfg["outreach"]["contacts_per_company"] == 4 and "Whistler" in cfg["regions"][0]["match"]


def test_sites_per_search_caps_how_many_sites_share_a_search():
    """Sites in one search share its result pages, so too many per search finds fewer companies.
    sites_per_search caps it (2 by default); every site and title is still searched, and places can
    be left empty to search everywhere."""
    from jobwatcher.config import built_searches, query_words
    hosts = ["jobs.ashbyhq.com", "greenhouse.io", "jobs.lever.co", "apply.workable.com", "jobs.smartrecruiters.com"]
    titles = ["Frontend", "Full Stack", "Software Engineer"]
    for cap, most in ((1, 1), (2, 2), (3, 3), (0, 5)):
        got = built_searches(hosts, titles, [], ["India"], cap)
        assert max(q.count("site:") for q in got) == most
        for host in hosts:  # every site, with every title
            mine = " ".join(q for q in got if f"site:{host}" in q)
            assert all(f'intitle:"{t}"' in mine for t in titles)
        assert all(query_words(q) <= 32 and '"Canada"' not in q and q.endswith("-India") for q in got)
    assert len(built_searches(hosts, titles, [], [], 2)) == 3  # 5 sites, two at a time


def test_title_word_says_why_a_job_counted():
    from jobwatcher.filters import Rules
    cfg = jw.load_config()
    rules = Rules({**cfg, "titles_include": ["Frontend", "Full Stack", "React"]})
    assert rules.title_word("Senior Full Stack Engineer (React)") == "Full Stack"
    assert rules.title_word("frontend developer") == "Frontend"
    assert rules.title_word("Data Scientist") == ""


def test_greenhouse_reads_the_list_without_descriptions(monkeypatch):
    """A big Greenhouse board's descriptions ran past 30 MB in one request. The list comes without
    them now; a description is fetched only for a posting that could match, through load_detail."""
    from jobwatcher import boards
    asked = []

    def fake_get_json(url, params=None):
        asked.append((url, params))
        if url.endswith("/jobs"):
            return {"jobs": [{"id": 7, "title": "Frontend Engineer", "location": {"name": "Toronto"},
                              "absolute_url": "https://x/7", "first_published": "2026-11-28T10:00:00Z"}]}
        return {"content": "&lt;p&gt;React and TypeScript&lt;/p&gt;"}
    monkeypatch.setattr(boards, "get_json", fake_get_json)
    res = boards.fetch_greenhouse("acme")
    assert asked == [("https://boards-api.greenhouse.io/v1/boards/acme/jobs", None)]  # no content=true
    job = res["jobs"][0]
    assert job["text"] is None and job["locations"] == ["Toronto"]
    assert "React and TypeScript" in job["load_detail"]()["text"]
    assert asked[-1][0] == "https://boards-api.greenhouse.io/v1/boards/acme/jobs/7"


def test_an_email_never_waits_on_a_network_name_lookup(monkeypatch):
    """make_msgid() without a domain asks the network for this computer's name, which hung every
    macOS test machine; the Message-ID now uses the sender's domain."""
    import socket
    import outreach

    def no_lookups(*a, **k):
        raise AssertionError("looked up a host name")
    monkeypatch.setattr(socket, "getfqdn", no_lookups)
    e = {"to": "rita@maple.example", "subject": "Hello", "body": "Hi Rita"}
    assert outreach.build_message(e, "Sam <sam@example.com>")["Message-ID"].endswith("@example.com>")
    assert outreach.build_message(e, "", unsent=True)["Message-ID"].endswith("@pathfinder.local>")


def test_all_postings_csv_keeps_only_the_last_day(tmp_path):
    from jobwatcher.store import PostingStore
    now = dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc)
    store = PostingStore(tmp_path / "p.db")
    for key, hours_ago in (("old", 30), ("new", 3)):
        store.save_board("greenhouse:a", "A", "greenhouse",
                         [{"key": key, "title": key, "url": "u", "locations": []}],
                         now - dt.timedelta(hours=hours_ago), complete=False, first_time=False)
    store.export_csv(tmp_path / "day.csv", set(), now=now)
    store.export_csv(tmp_path / "all.csv", set(), hours=0, now=now)
    store.close()
    day = (tmp_path / "day.csv").read_text(encoding="utf-8-sig")
    assert ",new," in day and ",old," not in day
    assert ",old," in (tmp_path / "all.csv").read_text(encoding="utf-8-sig")


def test_gem_bamboohr_breezy_and_rippling_boards(monkeypatch):
    """The four newer boards, from the response shapes their public feeds return."""
    from jobwatcher import boards
    feeds = {
        "https://api.gem.com/job_board/v0/nominal/job_posts/": [{
            "id": "g1", "title": "Frontend Engineer", "absolute_url": "https://jobs.gem.com/nominal/g1",
            "content_plain": "React and TypeScript", "first_published_at": "2026-11-28T10:00:00Z",
            "location": {"name": "Toronto, Canada"}, "location_type": "remote",
            "offices": [{"name": "Toronto", "location": {"name": "Toronto, Canada"}}]}],
        "https://acme.bamboohr.com/careers/list": {"meta": {"totalCount": 1}, "result": [{
            "id": "168", "jobOpeningName": "Full Stack Developer", "isRemote": None, "locationType": "1",
            "atsLocation": {"country": "Canada", "state": None, "province": "Ontario", "city": "Toronto"}}]},
        "https://acme.bamboohr.com/careers/168/detail": {"result": {"jobOpening": {
            "description": "<p>Node and React</p>", "datePosted": "2026-11-27"}}},
        "https://acme.breezy.hr/json": [{
            "id": "b1", "name": "Web Developer", "url": "https://acme.breezy.hr/p/b1-web-developer",
            "published_date": "2026-11-28T00:00:00.673Z",
            "location": {"name": "Vancouver, BC", "country": {"name": "Canada"}, "is_remote": False},
            "locations": [{"name": "Vancouver, BC", "country": {"name": "Canada"}, "is_remote": False}]}],
        "https://api.rippling.com/platform/api/ats/v1/board/swag/jobs": [
            {"uuid": "r1", "name": "Software Engineer", "url": "https://ats.rippling.com/swag/jobs/r1",
             "workLocation": {"label": "Toronto, ON"}},
            {"uuid": "r1", "name": "Software Engineer", "url": "https://ats.rippling.com/swag/jobs/r1",
             "workLocation": {"label": "Vancouver, BC"}}],
    }
    monkeypatch.setattr(boards, "get_json", lambda url, params=None: feeds.get(url))
    pages = []
    monkeypatch.setattr(boards, "_page_detail", lambda url: pages.append(url) or {"text": "React"})

    gem = boards.fetch_gem("nominal")["jobs"][0]
    assert gem["key"] == "gem:nominal:g1" and gem["text"] == "React and TypeScript"
    assert gem["locations"] == ["Toronto, Canada", "Remote Toronto, Canada"]
    assert gem["posted"].day == 28

    bamboo = boards.fetch_bamboohr("Acme")["jobs"][0]
    assert bamboo["url"] == "https://acme.bamboohr.com/careers/168"
    assert bamboo["locations"] == ["Toronto, Ontario, Canada", "Remote Canada"] and bamboo["text"] is None
    detail = bamboo["load_detail"]()
    assert detail["text"] == "Node and React" and detail["posted"].day == 27

    breezy = boards.fetch_breezy("acme")["jobs"][0]
    assert breezy["locations"] == ["Vancouver, BC, Canada"] and breezy["posted"].day == 28

    rip = boards.fetch_rippling("swag")["jobs"]
    assert len(rip) == 1 and rip[0]["locations"] == ["Toronto, ON", "Vancouver, BC"]  # one job, two places
    assert rip[0]["load_detail"] is not None

    for missing in (boards.fetch_gem("nope"), boards.fetch_bamboohr("nope"), boards.fetch_breezy("nope"),
                    boards.fetch_rippling("nope"), boards.fetch_bamboohr("bad/slug")):
        assert missing is None


def test_new_boards_are_guessed_only_when_the_company_names_them(monkeypatch):
    from jobwatcher import boards
    tried = []
    for name in ("gem", "bamboohr", "breezy", "rippling", "greenhouse", "ashby", "lever",
                 "smartrecruiters", "workable"):
        monkeypatch.setitem(boards.FETCHERS, name, lambda slug, host=None, auto=False, n=name: tried.append(n))
    boards.load_company("Acme", {})
    assert not set(tried) & set(boards.HINT_ONLY)
    tried.clear()
    boards.load_company("Acme", {}, only=boards.ATS_HINTS["breezy"])
    assert set(tried) == {"breezy"}


def test_open_company_list_keeps_only_boards_with_jobs_for_you(tmp_path, monkeypatch):
    from jobwatcher import boards
    from jobwatcher import openlists as explore
    from jobwatcher.filters import Rules
    monkeypatch.setattr(explore, "BASE", tmp_path)
    listing = {"boards": {"greenhouse": ["near", "far", "watched"], "lever": ["closeby"], "personio": ["eu"]}}
    monkeypatch.setattr(explore, "download_list", lambda: listing)
    jobs = {"near": [{"title": "Frontend Engineer", "locations": ["Vancouver, BC"]}],
            "far": [{"title": "Frontend Engineer", "locations": ["Berlin"]}],
            "closeby": [{"title": "Sales Lead", "locations": ["Vancouver, BC"]}]}
    read = []

    def fetcher(slug, host=None, auto=False):
        read.append(slug)
        return {"slug": slug, "jobs": jobs[slug]}
    for name in ("greenhouse", "lever"):
        monkeypatch.setitem(boards.FETCHERS, name, fetcher)
    cfg = jw.load_config()
    cfg["explore"] = {"enabled": True, "boards_per_run": 10, "recheck_days": 60}
    cfg["parallel_requests"] = 2
    rules = Rules({**cfg, "titles_include": ["Frontend"], "titles_exclude": [],
                   "regions": [{"name": "BC", "match": ["Vancouver", "BC"]}]})
    rows = [{"company": "Watched", "board": "greenhouse", "slug": "watched"}]
    state = {}
    now = dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc)
    assert explore.explore(cfg, state, rows, rules, now) is True
    assert sorted(read) == ["closeby", "far", "near"]  # the watched board and Personio are not read
    assert [(r["board"], r["slug"], r["region"]) for r in rows[1:]] == [("greenhouse", "near", "From open company lists")]
    assert (tmp_path / explore.LIST_FILE).exists()
    read.clear()
    assert explore.explore(cfg, state, rows, rules, now + dt.timedelta(days=1)) is False
    assert read == []  # checked boards wait 60 days
    assert explore.progress(state, cfg)["checked"] == 3


def _search_setup(monkeypatch, results):
    from jobwatcher import discovery
    monkeypatch.setenv("SERPER_API_KEY", "k")
    monkeypatch.setattr(discovery, "search_page", lambda provider, key, query, page, look_back, country="": results[query])
    cfg = jw.load_config()
    cfg["search"] = {**cfg["search"], "enabled": True, "provider": "serper", "built_queries": False,
                     "my_queries": list(results), "pages_per_query": 1, "monthly_query_limit": 1000,
                     "judge_after_runs": 2, "remove_weak_searches": True}
    return discovery, cfg


def test_each_search_keeps_its_results_and_a_score(monkeypatch):
    results = {
        "site:greenhouse.io frontend": [("https://job-boards.greenhouse.io/newco/jobs/1", "Frontend at Newco"),
                                        ("https://job-boards.greenhouse.io/known/jobs/2", "Known job"),
                                        ("https://example.com/blog", "A blog post")],
        "site:greenhouse.io react": [("https://job-boards.greenhouse.io/known/jobs/3", "Known again")],
    }
    discovery, cfg = _search_setup(monkeypatch, results)
    rows = [{"company": "Known", "board": "greenhouse", "slug": "known", "enabled": "yes"}]
    state = {"companies": {}, "jobs": {}}
    added = []
    listener = jw.on_event(lambda kind, data: added.append(data["company"]) if kind == "company_added" else None)
    try:
        discovery.run_search(cfg, state, rows, dt.datetime(2026, 11, 29, tzinfo=dt.timezone.utc))
    finally:
        jw.off_event(listener)
    assert added == ["Newco"]
    run = state["search"]["history"][-1]
    assert [h["outcome"] for h in run["searches"][0]["results"]] == ["added", "watched", "not_board"]
    assert run["searches"][0]["results"][0]["company"] == "Newco"
    s1, s2 = (state["search"]["scores"][q] for q in results)
    assert (s1["runs"], s1["new"], s1["overlap"], s1["results"], s1["companies"]) == (1, 1, 1, 3, ["Newco"])
    assert (s2["new"], s2["overlap"]) == (0, 1)


def test_searches_that_stop_paying_off_are_taken_out_and_can_come_back(monkeypatch):
    results = {
        "finds-nothing": [("https://job-boards.greenhouse.io/known/jobs/3", "Known again")],
        "finds-wrong-companies": [("https://job-boards.greenhouse.io/wrongco/jobs/1", "Sales at Wrongco")],
        "finds-good-companies": [("https://job-boards.greenhouse.io/goodco/jobs/1", "Frontend at Goodco")],
    }
    discovery, cfg = _search_setup(monkeypatch, results)
    rows = [{"company": "Known", "board": "greenhouse", "slug": "known", "enabled": "yes"}]
    state = {"companies": {}, "jobs": {"k1": {"company": "Goodco", "title": "Frontend Engineer"}}}
    when = dt.datetime(2026, 11, 29, tzinfo=dt.timezone.utc)
    for run in range(4):
        discovery.run_search(cfg, state, rows, when + dt.timedelta(days=run))
        retired = state["search"].get("retired", {})
        if run == 1:  # two runs (judge_after_runs) with no new companies
            assert set(retired) == {"finds-nothing"} and "No new companies in 2 runs" in retired["finds-nothing"]["reason"]
            assert "100% of its results were companies you already watch" in retired["finds-nothing"]["reason"]
    # its company never had a job for you: out after twice as many runs; the one with a match stays
    assert set(retired) == {"finds-nothing", "finds-wrong-companies"}
    assert "haven't had a job for you" in retired["finds-wrong-companies"]["reason"]
    sent = [q["query"] for q in jw.search_queries(cfg, retired=retired)]
    assert sent == ["finds-good-companies"]
    listed = {q["query"]: q for q in jw.search_queries(cfg, include_removed=True, retired=retired)}
    assert listed["finds-nothing"]["removed"] and listed["finds-nothing"]["retired"]
    discovery.bring_back_search(state, "finds-nothing")
    assert "finds-nothing" not in state["search"]["retired"] and "finds-nothing" not in state["search"]["scores"]
    cfg["search"]["remove_weak_searches"] = False
    assert discovery.retire_weak_searches(cfg, state, when) == []


def test_companies_with_no_board_get_one_found(monkeypatch):
    """The open company list first (no search), then one search each: a board must belong to the
    company, a careers page is taken for a company with none, and a page on a system Pathfinder
    can't read is named."""
    from jobwatcher import boards, discovery, openlists
    monkeypatch.setenv("SERPER_API_KEY", "k")
    monkeypatch.setattr(openlists, "load_list", lambda state, now: [("breezy", "acmeco"), ("greenhouse", "bolt")])
    monkeypatch.setitem(boards.FETCHERS, "breezy", lambda slug, host=None, auto=False: {"slug": slug, "jobs": []})
    searches = {
        '"Bolt Labs"': [("https://job-boards.greenhouse.io/othercorp", "Other Corp jobs"),
                        ("https://jobs.lever.co/bolt", "Bolt Labs - Jobs")],
        '"Quiet Co"': [],
        '"New Co" careers jobs': [("https://www.linkedin.com/company/newco", "New Co | LinkedIn"),
                                  ("https://newco.com/careers", "Careers at New Co")],
    }
    asked = []

    def fake_search(provider, key, query, page, look_back, country=""):
        asked.append(query)
        return next(v for k, v in searches.items() if query.startswith(k))
    monkeypatch.setattr(discovery, "search_page", fake_search)
    monkeypatch.setattr(discovery, "robots_allow", lambda url: True)
    monkeypatch.setattr(discovery, "get_page",
                        lambda url, **k: (url, '<script src="https://jobs.jobvite.com/quiet/widget.js"></script>'))
    cfg = jw.load_config()
    cfg["explore"] = {**cfg["explore"], "enabled": True}
    cfg["search"] = {**cfg["search"], "provider": "serper", "career_page_lookups_per_run": 10}
    rows = [{"company": "Acme Co", "board": "auto", "enabled": "yes"},
            {"company": "Bolt Labs", "board": "website", "careers_url": "https://bolt.dev/careers", "enabled": "yes"},
            {"company": "Quiet Co", "board": "website", "careers_url": "https://quiet.co/careers", "enabled": "yes"},
            {"company": "New Co", "board": "auto", "enabled": "yes"},
            {"company": "Fine Co", "board": "greenhouse", "slug": "fineco", "enabled": "yes"}]
    state = {"companies": {"Acme Co": {"result": "NOT FOUND"}, "Bolt Labs": {"result": "NO JOBS READ"},
                           "Quiet Co": {"result": "NO JOBS READ"}, "New Co": {"result": "NOT FOUND"},
                           "Fine Co": {"result": "OK"}}, "jobs": {}}
    now = dt.datetime(2026, 11, 29, 17, tzinfo=dt.timezone.utc)
    assert discovery.find_career_pages(cfg, state, rows, now) is True
    by = {r["company"]: r for r in rows}
    assert (by["Acme Co"]["board"], by["Acme Co"]["slug"]) == ("breezy", "acmeco")  # from the open list, no search
    assert not any("Acme" in q for q in asked)
    # "bolt" in the list is not Bolt Labs: only a full-name match counts, so it was searched for instead
    assert (by["Bolt Labs"]["board"], by["Bolt Labs"]["slug"]) == ("lever", "bolt")  # not Other Corp's board
    assert by["New Co"]["board"] == "website" and by["New Co"]["careers_url"] == "https://newco.com/careers"
    assert by["Fine Co"]["board"] == "greenhouse" and len(asked) == 3
    assert state["missing_boards"] == {"Quiet Co": {"reason": "no_jobs", "looked_up": "2026-11-29", "system": "Jobvite"}}
    asked.clear()
    discovery.find_career_pages(cfg, state, rows, now + dt.timedelta(days=1))
    assert asked == []  # found ones leave the queue; Quiet Co waits 60 days before another search


def test_a_run_tells_you_which_companies_it_added(monkeypatch):
    from jobwatcher import alerts
    sent = []
    monkeypatch.setattr(alerts, "send", lambda cfg, title, message, url=None: sent.append((title, message)) or True)
    assert alerts.companies_added({}, [("Newco", "search"), ("Acme", "open company list")])
    assert sent == [("2 companies added to Pathfinder", "Newco, Acme")]
    many = [(f"Co {i}", "search") for i in range(15)]
    assert alerts.companies_message(many)[1].endswith("and 3 more")


def test_the_open_list_downloads_though_github_serves_it_as_text(monkeypatch):
    """raw.githubusercontent.com labels the file text/plain; the JSON-only reader refused it."""
    from jobwatcher import openlists, website
    monkeypatch.setattr(website, "get_page", lambda url, **k: (url, '{"boards": {"greenhouse": ["acme"]}}'))
    assert openlists.download_list() == {"boards": {"greenhouse": ["acme"]}}

    def refused(url, **k):
        raise jw.RateLimited("raw.githubusercontent.com asked to slow down")
    monkeypatch.setattr(website, "get_page", refused)
    assert openlists.download_list() is None


def test_a_slow_site_or_another_orgs_board_never_spoils_a_lookup(monkeypatch):
    """A careers site that refuses (429) is skipped instead of failing the run, and a board whose
    result merely mentions the company (Hillel at SFU) isn't taken as the company's own."""
    from jobwatcher import discovery
    monkeypatch.setenv("SERPER_API_KEY", "k")
    results = {
        "Simon Fraser University": [("https://job-boards.greenhouse.io/hillel", "Hillel at Simon Fraser University")],
        "Vancity": [],
        "Copperleaf": [("https://jobs.smartrecruiters.com/IFS1", "Copperleaf - Software Developer"),
                       ("https://jobs.lever.co/copperleaf", "Jobs at Copperleaf")],
    }
    monkeypatch.setattr(discovery, "search_page",
                        lambda provider, key, query, page, look_back, country="":
                        next(v for k, v in results.items() if f'"{k}"' in query))

    def refuses(url):
        raise jw.RateLimited("www.vancity.com asked to slow down")
    monkeypatch.setattr(discovery, "robots_allow", refuses)
    cfg = jw.load_config()
    cfg["explore"] = {**cfg["explore"], "enabled": False}
    cfg["search"] = {**cfg["search"], "provider": "serper"}
    rows = [{"company": c, "board": "website", "careers_url": f"https://{c.split()[0].lower()}.example/careers",
             "enabled": "yes"} for c in results]
    state = {"companies": {c: {"result": "NO JOBS READ"} for c in results}, "jobs": {}}
    discovery.find_career_pages(cfg, state, rows, dt.datetime(2026, 11, 29, 17, tzinfo=dt.timezone.utc), all_now=True)
    by = {r["company"]: r for r in rows}
    assert by["Simon Fraser University"]["board"] == "website"
    assert by["Vancity"]["board"] == "website" and state["missing_boards"]["Vancity"]["looked_up"]
    # a title naming the company isn't enough (IFS's board); the board's own name has to be the company's
    assert (by["Copperleaf"]["board"], by["Copperleaf"]["slug"]) == ("lever", "copperleaf")


def test_postings_from_removed_feeds_are_cleared(tmp_path):
    from jobwatcher.store import PostingStore
    now = dt.datetime(2026, 11, 29, 12, tzinfo=dt.timezone.utc)
    store = PostingStore(tmp_path / "p.db")
    store.save_board("weworkremotely:glean", "Glean", "weworkremotely",
                     [{"key": "weworkremotely:1", "title": "Dev", "url": "u", "locations": []}], now,
                     complete=False, first_time=False)
    store.save_board("greenhouse:a", "A", "greenhouse",
                     [{"key": "greenhouse:a:1", "title": "Dev", "url": "u", "locations": []}], now,
                     complete=False, first_time=False)
    assert store.forget_providers(jw.DROPPED_SOURCES) == 1
    assert [r["key"] for r in store.db.execute("SELECT key FROM postings")] == ["greenhouse:a:1"]
    store.close()


def test_each_company_gets_a_home_page_to_look_from():
    from jobwatcher.discovery import companies_without_boards, home_page
    assert home_page({"domain": "acme.com"}) == "https://acme.com/"
    assert home_page({"careers_url": "https://careers.fraserhealth.ca/jobs"}) == "https://fraserhealth.ca/"
    assert home_page({"careers_url": "aritzia.com/en/careers"}) == "https://aritzia.com/"
    assert home_page({"careers_url": "https://acme.wd3.myworkdayjobs.com/External"}) == ""  # a job system, not theirs
    assert home_page({}) == ""
    rows = [{"company": "Quiet Co", "board": "website", "careers_url": "https://quiet.co/careers", "enabled": "yes"},
            {"company": "Read Co", "board": "greenhouse", "slug": "read", "enabled": "yes"},
            {"company": "Off Co", "board": "auto", "enabled": "no"}]
    state = {"companies": {"Quiet Co": {"result": "NO JOBS READ"}, "Read Co": {"result": "OK"}},
             "missing_boards": {"Quiet Co": {"system": "Jobvite", "looked_up": "2026-11-29"}}}
    got = companies_without_boards(rows, state)
    assert [(m["company"], m["system"], m["home_page"]) for m in got] == [("Quiet Co", "Jobvite", "https://quiet.co/")]


def test_the_no_board_list_works_before_any_run():
    from jobwatcher.discovery import companies_without_boards
    rows = [{"company": "New Co", "board": "auto"},
            {"company": "Has Page", "board": "auto", "careers_url": "https://haspage.co/careers"}]
    # New Co has nothing to read; Has Page's careers page gets read on the first run before it's judged
    assert [m["company"] for m in companies_without_boards(rows, {})] == ["New Co"]


def test_a_paused_board_keeps_its_last_result_for_the_no_board_list():
    from jobwatcher.discovery import companies_without_boards
    rows = [{"company": "Quiet Co", "board": "website", "careers_url": "https://quiet.co/careers", "enabled": "yes"}]
    state = {"companies": {"Quiet Co": {"result": "RETRY", "before": "NO JOBS READ"}}}
    assert [m["reason"] for m in companies_without_boards(rows, state)] == ["no_jobs"]


class _Robots:
    def can_fetch(self, *a):
        return True

    def site_maps(self):
        return None


def _site(monkeypatch, pages):
    """Serve fake web pages to the careers-site reader."""
    from jobwatcher import website
    asked = []

    def get_page(url, **k):
        asked.append(url)
        return (url, pages[url]) if url in pages else None
    monkeypatch.setattr(website, "get_page", get_page)
    monkeypatch.setattr(website, "robots_allow", lambda url: True)
    monkeypatch.setattr(website, "robots_for", lambda url: _Robots())
    monkeypatch.setitem(jw.SETTINGS, "rules",
                        type("Rules", (), {"title_ok": staticmethod(lambda t: "developer" in t.lower())})())
    jw.SETTINGS.setdefault("website_pages", {})
    jw.SETTINGS.setdefault("window_days", 2)
    jw.SETTINGS.setdefault("site_pages_per_run", 5)
    return website, asked


def test_adp_workforce_now_careers_pages_are_read(monkeypatch):
    from jobwatcher import systems
    cid = "b9e0fa4e-f2f2-46b4-b31f-3d2628413887"
    careers = (f"https://workforcenow.adp.com/mascsr/default/mdf/recruitment/recruitment.html?cid={cid}"
               "&ccId=19000101_000001&lang=en_CA&selectedMenuKey=CareerCenter")
    calls = []

    def fake_json(url, params=None):
        calls.append((url, dict(params or {})))
        if url == systems.ADP_API:
            return {"jobRequisitions": [{
                "itemID": "9201923198112_199", "requisitionTitle": "Full Stack Developer",
                "postDate": "2026-11-27T07:50:00",
                "requisitionLocations": [{"nameCode": {"shortName": "Vancouver HQ, Vancouver, BC, CA"},
                                          "address": {"cityName": "Vancouver",
                                                      "countrySubdivisionLevel1": {"codeValue": "BC"},
                                                      "country": {"codeValue": "CA"}}}]}],
                "meta": {"startSequence": 1, "totalNumber": 1}}
        if url.endswith("/9201923198112_199"):
            return {"itemID": "9201923198112_199", "requisitionDescription": "<p>React and Node</p>"}
        return None
    monkeypatch.setattr(systems, "get_json", fake_json)
    found = systems.detect(careers, careers, "")
    assert found == ("adp", {"cid": cid, "cc": "19000101_000001", "lang": "en_CA"})
    res = systems.read(*found, careers)
    job = res["jobs"][0]
    assert job["title"] == "Full Stack Developer" and job["locations"][0] == "Vancouver, BC, CA"
    assert job["posted"].day == 27 and job["url"].endswith("&jobId=9201923198112_199")
    assert calls[0][1]["$top"] == 100 and calls[0][1]["cid"] == cid
    assert job["load_detail"]() == {"text": "React and Node"}
    # an ADP link inside a company's own careers page is found too
    page = f'<a href="{careers.replace("&", "&amp;")}">See openings</a>'
    assert systems.detect("https://freshprep.ca/careers", "https://freshprep.ca/careers", page)[0] == "adp"


def test_a_careers_page_is_followed_to_its_job_search(monkeypatch):
    """A landing page with a 'Search jobs' button: the reader goes one step to where the jobs are."""
    website, asked = _site(monkeypatch, {
        "https://acme.example/careers": '<a href="/about">About</a> <a href="https://jobs.acme.example/search-jobs">Search jobs</a>',
        "https://jobs.acme.example/search-jobs": '<script type="application/ld+json">{"@type": "JobPosting", '
            '"title": "Frontend Developer", "url": "https://jobs.acme.example/job/123", "datePosted": "2026-11-28",'
            ' "jobLocation": {"address": {"addressLocality": "Vancouver"}}}</script>',
    })
    res = website.fetch_website("https://acme.example/careers")
    assert [j["title"] for j in res["jobs"]] == ["Frontend Developer"]
    assert "linked from the careers page" in res["note"]
    assert asked[:2] == ["https://acme.example/careers", "https://jobs.acme.example/search-jobs"]


def test_a_javascript_careers_page_uses_its_sitemap_and_names_its_system(monkeypatch):
    nav = " ".join(f'<a href="/careers/team-{i}-area-{i}">Team</a>' for i in range(4))  # job-like nav links
    website, asked = _site(monkeypatch, {
        "https://careers.bigco.example/us/en": f'<img src="https://cdn.phenompeople.com/x.png"> {nav}',
    })
    res = website.fetch_website("https://careers.bigco.example/us/en")
    assert "https://careers.bigco.example/sitemap.xml" in asked  # tried even with a few job-like links
    assert res["system"] == "Phenom" and "runs on Phenom" in res["note"]


def test_boards_and_pages_found_by_search_must_be_the_companys_own():
    """From a real lookup: each of these was attached to the wrong company before."""
    from jobwatcher.discovery import board_fits_company as fits, looks_like_company_site as site
    wrong = [("greenhouse", "doordashindia", "DoorDash"), ("rippling", "citadel-aviation", "Citadel"),
             ("workday", "https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite", "Applied Systems"),
             ("workable", "onset", "Procore"), ("greenhouse", "hillel", "Simon Fraser University"),
             ("workday", "https://progleasing.wd5.myworkdayjobs.com/ProgLeasingCareers", "Progressive")]
    right = [("workday", "https://osv-chegg.wd5.myworkdayjobs.com/Chegg", "Chegg"), ("greenhouse", "datavant2", "Datavant"),
             ("workday", "https://levistraussandco.wd5.myworkdayjobs.com/External", "Levi Strauss"),
             ("ashby", "hims-and-hers", "Hims & Hers"), ("greenhouse", "animallogic", "Animal Logic Vancouver"),
             ("workday", "https://medtronic.wd1.myworkdayjobs.com/medtroniccareers", "Medtronic")]
    assert not any(fits(p, s, "", c) for p, s, c in wrong)
    assert all(fits(p, s, "", c) for p, s, c in right)
    assert not site("https://www.howies.com/employment.html", "Howie")
    assert not site("https://coinsquare.com/en-ca/learn/careers-how-to-break-into", "Coinsquare")
    assert not site("https://jobgether.com/", "Jobgether")
    assert site("https://careers.celestica.com/", "Celestica") and site("https://www.helcim.com/careers/", "Helcim")


def test_open_list_skips_demo_and_test_boards():
    from jobwatcher.openlists import TEST_BOARD
    assert TEST_BOARD.search("blankexampleinstance") and TEST_BOARD.search("acme-sandbox") and TEST_BOARD.search("test")
    assert not any(TEST_BOARD.search(s) for s in ("contest", "latest", "attestiv", "demofy"))


# ----------------------------------------------------------------- best matches first
def _ranker(**ranking):
    from jobwatcher.config import DEFAULTS
    from jobwatcher.ranking import Ranker
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["ranking"].update(ranking)
    cfg["years_experience"], cfg["years_over_ok"] = 5, 1
    return Ranker(cfg)


def test_front_end_jobs_rank_above_senior_back_end_ones_with_reasons():
    r = _ranker()
    first_region = jw.DEFAULTS["regions"][0]["name"]
    front = {"title": "Frontend Developer", "level": "Unlabelled", "region": first_region, "company": "Acme"}
    back = {"title": "Senior Backend Engineer, Platform", "level": "Senior/Lead", "region": "Somewhere", "company": "Beta"}
    sig_front = {"years": 3, "rank": r.read_text("We use React and TypeScript. 3+ years of experience.")}
    sig_back = {"years": 8, "rank": r.read_text("Go and Kubernetes. 8+ years of experience.")}
    a, b = r.score(front, sig_front), r.score(back, sig_back)
    assert a["score"] > 0 > b["score"]
    texts = [t for t, _ in a["reasons"]]
    assert "Frontend in the title" in texts and any(t.startswith("mentions React") for t in texts)
    assert ["asks 8+ years", -2.0] in b["reasons"]
    assert not any(t == "Senior or Lead role" for t, _ in b["reasons"])  # 5 years: Senior is not marked down
    assert abs(a["reasons"][0][1]) >= abs(a["reasons"][-1][1])  # biggest reasons first


def test_recruiting_agencies_are_marked_down():
    r = _ranker()
    job = {"title": "Web Developer", "company": "True Talent Solutions Partners"}
    assert ["posted by a recruiting agency", -2.0] in r.score(job, {})["reasons"]
    plain = {"title": "Web Developer", "company": "Acme"}
    sig = {"rank": r.read_text("We are hiring on behalf of our client, a fintech.")}
    assert ["posted by a recruiting agency", -2.0] in r.score(plain, sig)["reasons"]


def test_your_applied_and_skipped_choices_move_similar_jobs():
    r = _ranker()
    jobs = [{"key": "1", "company": "Nimbus", "title": "Growth Engineer", "status": "Applied"},
            {"key": "2", "company": "Nimbus", "title": "Growth Engineer, Web", "status": "Applied"},
            {"key": "3", "company": "Stormco", "title": "Billing Engineer", "status": "Skipped"},
            {"key": "4", "company": "Stormco", "title": "Billing Engineer II", "status": "Skipped"}]
    w = r.learned(jobs, lambda j: [])
    assert w["company:nimbus"] > 0 > w["company:stormco"] and w["title:growth"] > 0
    assert not any(t.startswith(("region:", "level:")) for t in w)  # place and level have their own rules
    up = r.score({"title": "Growth Engineer", "company": "Nimbus"}, {}, None, w)
    down = r.score({"title": "Billing Engineer", "company": "Stormco"}, {}, None, w)
    assert up["score"] > 0 > down["score"]
    assert any("like jobs you applied to" in t for t, _ in up["reasons"])
    assert _ranker(learn_from_choices=False).learned(jobs, lambda j: []) == {}


def test_the_same_job_posted_several_times_shows_once():
    from jobwatcher.ranking import same_job_groups
    jobs = [{"key": "a", "company": "Cog", "title": "Java Full Stack Engineer", "open": True, "found": "2026-12-01"},
            {"key": "b", "company": "Cog", "title": "Java Full Stack Engineer (Toronto)", "open": True, "found": "2026-12-02"},
            {"key": "c", "company": "Cog", "title": "Java Full Stack Engineer", "open": True, "found": "2026-12-03",
             "status": "Applied"},
            {"key": "d", "company": "Cog", "title": "Data Engineer", "open": True}]
    for job in jobs[:3]:
        job["url"] = "https://cog.example/jobs/123"
    groups = same_job_groups(jobs, {})
    assert groups["a"] == groups["b"] == groups["c"] == ("c", 2)  # the one you applied to leads
    assert "d" not in groups


def test_years_under_a_preferred_heading_dont_count():
    from jobwatcher.signals import years_required as y
    assert y("Minimum qualifications:\n- 3+ years of experience with React\n"
             "Preferred qualifications\n- 8+ years of experience leading teams") == 3
    assert y("NICE TO HAVES:\n - 10+ years of experience\nRESPONSIBILITIES:\n - 4 years of experience") == 4
    # a bullet that starts with "Experience" isn't a heading, so the wish list goes on
    assert y("Preferred qualifications\n- 8+ years of experience\nExperience with GraphQL\n- 9 years of experience") is None
    assert y("We'd love to hear from you if you have:\n- 2+ years of experience") == 2


def test_two_companies_on_one_board_keep_it_under_one_name():
    from jobwatcher.runner import board_owners, same_board
    nvidia, applied = {"company": "NVIDIA", "region": "California"}, {"company": "Applied Systems", "region": "Remote"}
    ubc, ubc_found = ({"company": "University of British Columbia", "region": "Vancouver / BC"},
                      {"company": "Ubc", "region": "Found by search"})
    readers = {same_board("workday", "nvidia/wd5/NVIDIAExternalCareerSite"): [applied, nvidia],
               same_board("workday", "ubc/wd10/ubcstaffjobs"): [ubc_found, ubc],
               same_board("greenhouse", "spacex"): [{"company": "xAI", "region": "California"},
                                                    {"company": "SpaceX", "region": "California"}],
               same_board("lever", "solo"): [{"company": "Solo", "region": "X"}]}
    owners = board_owners(readers)
    assert owners[same_board("workday", "nvidia/wd5/NVIDIAExternalCareerSite")] == "NVIDIA"  # its name is the board's
    assert owners[same_board("workday", "ubc/wd10/ubcstaffjobs")] == "University of British Columbia"  # yours, not a run's
    assert owners[same_board("greenhouse", "spacex")] == "SpaceX"
    assert same_board("lever", "solo") not in owners
    # Workday sites of one tenant are one board
    assert same_board("workday", "snapchat/wd1/snap") != same_board("workday", "snapchat/wd1/sourced")


def test_search_skips_recruiting_agencies_and_other_sites_of_a_watched_workday_tenant():
    state, rows = {"resolved": {}, "companies": {}}, [
        {"company": "Snap", "board": "workday", "slug": "snapchat/wd1/snap", "region": "Seattle"}]
    found = [("ashby", "true-talent-solutions-partners", "", "u"), ("workday", "snapchat/wd1/sourced", "", "u"),
             ("lever", "zeta", "", "u")]
    added, _ = jw.merge_found_boards(state, rows, found, "2026-12-09")
    assert [r["slug"] for r in added] == ["zeta"]
    assert next(iter(state["additional_sources"]["Snap"].values()))["slug"] == "snapchat/wd1/sourced"


def test_a_run_reads_a_shared_board_once_and_snoozes_far_away_companies(tmp_path, monkeypatch):
    from jobwatcher import runner
    from jobwatcher.filters import Rules
    from jobwatcher.store import PostingStore
    now = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)
    cfg = jw.load_config()
    store, rules = PostingStore(tmp_path / "p.db"), Rules(cfg)
    reads = Counter()
    boards = {"SpaceX": ("greenhouse", "spacex", ["Vancouver, BC"]), "xAI": ("greenhouse", "spacex", ["Vancouver, BC"]),
              "Faraway": ("lever", "faraway", ["Lisbon, Portugal"])}

    def fake_board(row, *args):
        reads[row["company"]] += 1
        provider, slug, where = boards[row["company"]]
        posts = [{"key": f"{provider}:{slug}:1", "title": "Frontend Developer", "url": "u", "locations": where}]
        return {"row": row, "provider": provider, "res": {"slug": slug}, "postings": posts, "details": 0}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    rows = [{"company": "SpaceX", "region": "California", "board": "greenhouse", "slug": "spacex", "enabled": "yes"},
            {"company": "xAI", "region": "California", "board": "greenhouse", "slug": "spacex", "enabled": "yes"},
            {"company": "Faraway", "region": "Found by search", "board": "lever", "slug": "faraway", "enabled": "yes"}]
    state = {"companies": {}, "resolved": {}, "jobs": {"greenhouse:spacex:1": {"company": "xAI", "title": "Frontend Developer"}}}
    for run in range(3):
        runner.fetch_all(cfg, state, store, rows, rules, now + dt.timedelta(hours=run), dt.timedelta(days=1), None, False)
    got = state["companies"]
    assert got["SpaceX"]["result"] == "OK" and got["xAI"]["result"] == "SAME BOARD" and got["xAI"]["owner"] == "SpaceX"
    assert reads["xAI"] == 1 and reads["SpaceX"] == 3  # after the first run it isn't read again
    assert state["jobs"]["greenhouse:spacex:1"]["company"] == "SpaceX"
    far = {r["company"]: r for r in rows}["Faraway"]
    assert far["enabled"] == "yes" and got["Faraway"]["snoozed_until"]
    runner.fetch_all(cfg, state, store, rows, rules, now + dt.timedelta(hours=3), dt.timedelta(days=1), None, False)
    assert reads["Faraway"] == 3
    # Manual check bypasses the snooze, and the next eligible role clears it.
    boards["Faraway"] = ("lever", "faraway", ["Vancouver, BC"])
    runner.fetch_all(cfg, state, store, rows, rules, now + dt.timedelta(hours=4), dt.timedelta(days=1), None, True)
    assert reads["Faraway"] == 4 and not state["companies"]["Faraway"].get("snoozed_until")
    # Repeated complete away reads snooze again, but a scheduled recheck still runs.
    boards["Faraway"] = ("lever", "faraway", ["Lisbon, Portugal"])
    for hour in (5, 6, 7, 32):
        runner.fetch_all(cfg, state, store, rows, rules, now + dt.timedelta(hours=hour), dt.timedelta(days=1), None, False)
    assert reads["Faraway"] == 8 and far["enabled"] == "yes"
    store.close()


def test_opening_a_posting_is_logged_and_counts_a_little_as_interest(tmp_path):
    from jobwatcher.tracked import log_open, open_counts, opens_report
    cfg = {"postings_db": str(tmp_path / "p.db")}
    now = dt.datetime(2026, 12, 9, 20, tzinfo=dt.timezone.utc)
    log_open(cfg, "gh:a:1", "matches", "Acme", "Frontend Developer", now)
    log_open(cfg, "gh:a:1", "job details", "Acme", "Frontend Developer", now + dt.timedelta(minutes=5))
    log_open(cfg, "gh:b:2", "all postings", "Beta", "Web Developer", now - dt.timedelta(days=40))
    counts = open_counts(cfg)
    assert counts["gh:a:1"][0] == 2 and counts["gh:b:2"][0] == 1
    report = opens_report(cfg, days=30, now=now + dt.timedelta(hours=1))
    assert report["opens"] == 2 and report["postings"] == 1 and report["by_place"] == {"matches": 1, "job details": 1}
    # Opening a posting you have not marked stays neutral.
    r = _ranker()
    jobs = [{"key": str(i), "company": "Nimbus", "title": f"Role {i}"} for i in range(4)]
    assert r.learned(jobs, lambda j: [], opened=set()) == {}
    assert r.learned(jobs, lambda j: [], opened={"0", "1", "2", "3"}) == {}


def test_saved_postings_keep_a_week_of_detail_and_never_come_back_as_new(tmp_path):
    from jobwatcher.store import PostingStore
    now = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)
    old, recent = now - dt.timedelta(days=20), now - dt.timedelta(days=2)
    store = PostingStore(tmp_path / "p.db")
    post = lambda k: {"key": k, "title": "Dev", "url": "u", "locations": [], "text": "React " * 50}  # noqa: E731
    store.save_board("greenhouse:a", "A", "greenhouse", [post("a:1"), post("a:2"), post("a:3"), post("a:9")], old,
                     complete=True, first_time=False)
    store.save_board("greenhouse:a", "A", "greenhouse", [post("a:1"), post("a:3"), post("a:9")], old + dt.timedelta(days=1),
                     complete=True, first_time=False)  # a:2 taken down 19 days ago
    store.save_board("greenhouse:a", "A", "greenhouse", [post("a:1"), post("a:9"), post("a:4")], recent,
                     complete=True, first_time=False)  # a:3 taken down 2 days ago; a:4 is new
    gone, dropped = store.prune(7, keep_keys={"a:9"}, now=now)
    keys = {r["key"]: r for r in store.db.execute("SELECT key, open, text IS NOT NULL AS has_text FROM postings")}
    assert "a:2" not in keys and "a:3" in keys and gone == 1  # taken down lately: kept for now
    assert not keys["a:1"]["has_text"] and keys["a:4"]["has_text"] and keys["a:9"]["has_text"]  # a:9 is in your tracker
    # the old posting is still known, so reading the board again doesn't count it as new
    assert store.save_board("greenhouse:a", "A", "greenhouse", [post("a:1"), post("a:4")], now,
                            complete=True, first_time=False) == 0
    # and its description, sent again with the list, isn't saved again
    assert store.text_of("a:1") is None and store.text_of("a:4")
    assert store.prune(0, now=now) == (0, 0)  # 0 keeps everything
    store.close()


def test_each_search_is_measured_from_companies_added_to_jobs_applied_for():
    from jobwatcher.discovery import score_searches, search_funnel
    now = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)
    state = {"search": {}}
    hits = [{"outcome": "added", "company": "Nimbus"}, {"outcome": "added", "company": "Gone Co"},
            {"outcome": "added", "company": "Unread Co"}, {"outcome": "watched"}]
    score_searches(state, [{"query": "q", "queries": 3, "results": hits, "boards": 3, "first": ["n", "g", "u", "w"]}],
                   {"n": "Nimbus", "g": "Gone Co", "u": "Unread Co"}, now)
    score = state["search"]["scores"]["q"]
    assert score["queries"] == 3 and score["new"] == 3
    rows = [{"company": "Nimbus", "enabled": "yes"}, {"company": "Unread Co", "enabled": "yes"},
            {"company": "Gone Co", "enabled": "no"}]
    companies = {"Nimbus": {"result": "OK"}, "Unread Co": {"result": "NO JOBS READ"}, "Gone Co": {"result": "OK"}}
    jobs = {"1": {"key": "1", "company": "Nimbus", "open": True, "found": "2026-12-08", "status": "Applied"},
            "2": {"key": "2", "company": "Nimbus", "open": True, "found": "2026-12-09"},
            "3": {"key": "3", "company": "Nimbus", "open": False, "found": "2026-12-01"},
            "4": {"key": "4", "company": "Elsewhere", "open": True}}
    ranks = {"1": {"score": 8}, "2": {"score": 2}, "3": {"score": 5}}
    got = search_funnel(score, jobs, ranks, {"2": (1, "x")}, companies, rows)
    assert got == {"readable": 1, "matches": 3, "open_matches": 2, "good": 2, "opened": 1, "applied": 1,
                   "last_match": "2026-12-09"}
    assert search_funnel({"companies": []}, jobs, ranks, {}, companies, rows)["matches"] == 0


def test_analytics_counts_matches_choices_runs_and_boards():
    from jobwatcher import analytics
    now = dt.datetime(2026, 12, 9, 18, tzinfo=dt.timezone.utc)
    jobs = {"a": {"key": "a", "company": "Acme", "title": "Frontend Dev", "region": "Canada - BC", "level": "Mid",
                  "open": True, "found": "2026-12-09T15:00:00+00:00", "status": "Applied"},
            "a2": {"key": "a2", "company": "Acme", "title": "Frontend Dev", "region": "Canada - BC", "level": "Mid",
                   "open": True, "found": "2026-12-09T15:00:00+00:00"},  # a repeat of a: counted once
            "b": {"key": "b", "company": "Beta", "title": "Platform Eng", "region": "California", "level": "Senior/Lead",
                  "open": True, "found": "2026-12-08T15:00:00+00:00"},
            "c": {"key": "c", "company": "Gamma", "title": "Web Dev", "region": "Seattle", "open": False,
                  "found": "2026-10-01T15:00:00+00:00", "status": "Interviewing"}}
    jobs["a"]["url"] = jobs["a2"]["url"] = "https://acme.example/jobs/123"
    ranks = {"a": {"score": 9}, "a2": {"score": 1}, "b": {"score": -2}, "c": {"score": 5}}
    rows = [{"company": "Acme"}, {"company": "Beta", "region": "Found by search"}, {"company": "Gamma", "enabled": "no"}]
    runs = [{"started": "2026-12-09T10:00:00+00:00", "status": "finished", "label": "Checked every company",
             "summary": {"minutes": 21.5, "new_postings": 900, "new_matches": ["x", "y"], "boards_read": 100,
                         "boards_paused": 7, "requests": 400}},
            {"started": "2026-12-09T09:00:00+00:00", "status": "finished", "summary": {"offline": True}}]
    got = analytics.build(jobs, ranks, [("b", "2026-12-09T16:00:00+00:00")], {"2026-12-09": 900}, runs,
                          {"Acme": {"result": "OK"}, "Beta": {"result": "RETRY"}}, rows, now=now, days=14)
    assert got["totals"] == {"open_matches": 1, "good": 0, "opened": 1, "applied": 2, "watched": 2}
    assert got["matches_by_day"][-1]["value"] == 1 and got["matches_by_day"][-1]["good"] == 1
    assert {b["label"]: b["value"] for b in got["quality"]} == {"Strong": 0, "Good": 0, "Fair": 0, "Weak": 1}
    assert {b["label"]: (b["value"], b["good"]) for b in got["sources"]} == {
        "Your list": (0, 0), "Web search": (1, 0), "Open company list": (0, 0)}
    assert [(b["label"], b["value"]) for b in got["funnel"]] == [
        ("Matches", 3), ("Opened", 1), ("Applied", 2), ("Interviewing", 1), ("Offer", 0)]
    assert len(got["runs"]) == 1 and got["runs"][0]["new_matches"] == 2 and got["runs"][0]["paused"] == 7
    assert {b["label"]: b["value"] for b in got["results"]} == {"Read": 1, "Paused, read next run": 1}
    assert got["postings_by_day"][-1]["value"] == 900 and len(got["days"]) == 14
    assert [b["label"] for b in got["levels"]] == ["Senior/Lead", "Mid", "Unlabelled"]


def test_analytics_leaves_unlabelled_last_and_ranks_companies_by_good():
    """A bigger Unlabelled bucket stays last, and a larger weak company does not outrank Good or Strong."""
    from jobwatcher import analytics
    now = dt.datetime(2026, 12, 9, 18, tzinfo=dt.timezone.utc)
    found = "2026-12-09T15:00:00+00:00"
    jobs, ranks = {}, {}
    for i in range(6):
        key = f"mid-{i}"
        jobs[key] = {"key": key, "company": "Huge", "title": f"Role {key}", "level": "Mid", "open": True, "found": found}
        ranks[key] = {"score": 0}
    for i in range(4):
        key = f"open-{i}"
        jobs[key] = {"key": key, "company": "SpaceX", "title": f"Role {key}", "open": True, "found": found}
        ranks[key] = {"score": 9 if i < 3 else 0}
    jobs["senior"] = {"key": "senior", "company": "Other", "title": "Staff role", "level": "Senior/Lead", "open": True, "found": found}
    ranks["senior"] = {"score": 0}
    got = analytics.build(jobs, ranks, [], {}, [], {}, [], now=now, days=14)
    labels = [b["label"] for b in got["levels"]]
    assert labels[-1] == "Unlabelled" and labels.index("Unlabelled") > labels.index("Senior/Lead")
    assert got["levels"][-1]["value"] == 4
    assert got["levels"][-1]["value"] > next(b["value"] for b in got["levels"] if b["label"] == "Senior/Lead")
    assert got["companies"][0]["label"] == "SpaceX"
    assert got["companies"][0]["good"] == 3 and got["companies"][0]["value"] == 4
    huge = next(b for b in got["companies"] if b["label"] == "Huge")
    assert huge["good"] == 0 and huge["value"] > got["companies"][0]["value"]


GOTO = "https://www.google.com/goto?url=CAES"


class SerperSession:
    """Serper's two endpoints: a search with hidden links, and /resolve."""
    def __init__(self, links, resolved): self.links, self.resolved, self.asked = links, resolved, []
    def post(self, url, **kw):
        if url.endswith("/search"):
            return FakeResp(200, {"organic": [{"link": u, "title": f"Job {i}"} for i, u in enumerate(self.links)]})
        assert url == "https://google.serper.dev/resolve" and kw["headers"]["X-API-KEY"] == "k"
        self.asked.append([o["link"] for o in kw["json"]["organic"]])
        answer = self.resolved.pop(0)
        return answer if isinstance(answer, FakeResp) else FakeResp(200, {"organic": [{"link": u} for u in answer], "credits": 0})


def test_google_redirects_are_turned_back_into_job_links(monkeypatch):
    direct, real = "https://jobs.lever.co/a/1", "https://jobs.ashbyhq.com/nango/9f"
    fs = SerperSession([direct, GOTO + "1", GOTO + "2"], [[real, GOTO + "2"], [GOTO + "2"]])
    monkeypatch.setattr(discovery, "session", lambda: fs)
    out = jw.search_page("serper", "k", "q", 1, "day")
    assert [u for u, _ in out] == [direct, real, GOTO + "2"]  # one it couldn't turn back stays as it was
    assert fs.asked == [[GOTO + "1", GOTO + "2"], [GOTO + "2"]]  # links that are fine aren't sent; a miss is asked once more


def test_a_search_still_works_when_links_cant_be_resolved(monkeypatch):
    for answers, tries in (([FakeResp(500, {}), FakeResp(500, {})], 2), ([FakeResp(403, {})], 1),
                           ([["https://x.com/only-one"], FakeResp(500, {})], 2),  # wrong count: can't tell which is which
                           ([FakeResp(500, {}), ["https://jobs.lever.co/b/1", "https://jobs.lever.co/b/2"]], 2)):
        good = len(answers) == 2 and isinstance(answers[1], list)
        fs = SerperSession([GOTO + "1", GOTO + "2"], list(answers))
        monkeypatch.setattr(discovery, "session", lambda fs=fs: fs)
        out = [u for u, _ in jw.search_page("serper", "k", "q", 1, "day")]
        assert len(fs.asked) == tries
        assert out == (["https://jobs.lever.co/b/1", "https://jobs.lever.co/b/2"] if good else [GOTO + "1", GOTO + "2"])


def test_redirects_are_only_googles_own():
    assert discovery.is_google_redirect(GOTO)
    for url in ("https://google.com.evil.io/goto?url=x", "https://www.google.com/search?q=goto", "https://x.io/goto", "", None):
        assert not discovery.is_google_redirect(url)


def test_places_ignore_punctuation_and_remote_can_be_a_country():
    cfg = jw.load_config()
    rules = jw.filters.Rules({**cfg, "locations_exclude": ["India"], "regions": [
        {"name": "Canada", "match": ["Canada", "BC", "Alberta"]},
        {"name": "Remote US", "match": ["Remote US", "Remote USA", "Remote United States", "US Remote", "USA Remote",
                                        "United States Remote", "=Remote"]}]})
    for place in ("Remote - US", "Remote (US)", "USA - Remote", "Remote-USA", "US-Remote", "United States (Remote)", "remote"):
        assert rules.region_for([place]) == "Remote US", place
    assert rules.region_for(["Remote", "United States"]) == "Remote US"
    assert rules.region_for(["Remote", "Vancouver, BC"]) == "Canada"
    assert rules.region_for(["Lethbridge, Alberta"]) == "Canada"
    for places in (["United States"], ["Remote - Germany"], ["Remote", "Munich, Germany"], ["Remote, India"], ["Austin, United States"], []):
        assert rules.region_for(places) is None, places


def test_the_link_names_the_job():
    from jobwatcher.found import job_in_link
    for url, job in {
        "https://jobs.ashbyhq.com/nango/AB-12": "ab-12",
        "https://job-boards.greenhouse.io/acme/jobs/123?gh_src=x": "123",
        "https://jobs.lever.co/acme/ff-1/apply": "ff-1",
        "https://apply.workable.com/raydar/j/4D36F1E9AA": "4d36f1e9aa",
        "https://jobs.smartrecruiters.com/Acme/7440-senior-dev": "7440",
        "https://acme.wd1.myworkdayjobs.com/en-US/Ext/job/Toronto/Dev_R1": "dev_r1",
        "https://acme.wd1.myworkdayjobs.com/Ext/job/Toronto/Dev_R1-2/apply/applyManually": "dev_r1",
        "https://job-boards.greenhouse.io/acme/jobs/5272-29": "5272",
        "https://ats.rippling.com/en-CA/acme/jobs/u-1": "u-1",
        "https://jobs.ashbyhq.com/nango": "", "https://example.com/jobs/1": "",
    }.items():
        assert job_in_link(url) == job, url


def test_found_on_google_says_why(tmp_path):
    from jobwatcher.found import found_on_google
    cfg = jw.load_config()
    now = dt.datetime(2026, 12, 16, 12, tzinfo=dt.timezone.utc)
    rules = jw.filters.Rules({**cfg, "titles_include": ["Engineer"], "titles_exclude": ["Staff"], "stack_keywords": ["React"],
                   "require_stack_match": True, "max_posted_age_hours": 24, "years_experience": 5, "years_over_ok": 1,
                   "regions": [{"name": "ON", "match": ["Toronto"]}]})
    store = jw.PostingStore(tmp_path / "p.db")
    fresh, old = now - dt.timedelta(hours=3), now - dt.timedelta(days=9)

    def job(i, title="Engineer", loc="Toronto", posted=fresh, text="React"):
        return {"key": f"ashby:Acme:{i}", "title": title, "locations": [loc], "url": f"https://jobs.ashbyhq.com/Acme/{i}",
                "posted": posted, "text": text}
    store.save_board("ashby:Acme", "Acme", "ashby", [
        job("ok"), job("tracked"), job("staff", "Staff Engineer"), job("sales", "Sales"), job("far", loc="Berlin"), job("old", posted=old),
        job("stack", text="Cobol"), job("years", text="React. 9+ years of experience"), job("notext", text=None)], now, True, False)
    hit = lambda url, title="A job": {"url": url, "title": title, "board": "", "outcome": ""}  # noqa: E731
    ids = ["ok", "tracked", "staff", "sales", "far", "old", "stack", "years", "notext", "gone"]
    run = {"at": now.isoformat(), "searches": [{"query": "q", "results": [
        *[hit(f"https://jobs.ashbyhq.com/acme/{i}?utm=1") for i in ids], hit("https://jobs.ashbyhq.com/acme/ok"),
        hit("https://jobs.ashbyhq.com/acme"), hit("https://jobs.lever.co/new/1"), hit("https://jobs.lever.co/off/1"), hit("https://jobs.lever.co/acme/1"),
        hit("https://example.com/x"), hit(GOTO, "Hidden"), hit(GOTO + "2", "Hidden")]}]}
    rows = [{"company": "Acme", "board": "ashby", "slug": "Acme", "enabled": "yes"},
            {"company": "Off", "board": "lever", "slug": "off", "enabled": "no"}]
    got = found_on_google([run], store.db, {"ashby:Acme:tracked"}, rows, {"Acme": {"result": "OK"}}, rules, now)
    assert len(got) == len(ids) + 6  # a job two links name, and a hidden result seen twice, are each listed once
    assert [(g["kind"], g["why"]) for g in got[:10]] == [
        ("match", "Fits your settings, so your next run adds it"), ("match", "In your matches"),
        ("filtered", 'Its title has "Staff", which you skip'), ("filtered", "Its title has none of your job titles"),
        ("filtered", "Not in your regions: Berlin"), ("filtered", "Posted Dec 7, past your 24 hour limit"),
        ("filtered", "Its description mentions none of the skills you need it to"),
        ("filtered", "Asks for 9 years and you set 5"), ("unread", "Its description is still being read"),
        ("filtered", "No longer on the company's job board")]
    assert [g["kind"] for g in got[10:]] == ["unread"] * 6
    assert got[13]["why"] == "Pathfinder reads this company's Ashby board, not its Lever one"
    matched = {m["key"] for m in jw.find_new_matches(store, {"jobs": {"ashby:Acme:tracked": {}}}, rules, now, rules.max_age, None)}
    assert matched == {"ashby:Acme:ok"}  # the same rules decide both
    assert found_on_google([run], None, set(), [], {}, rules, now)  # before the first run
    store.close()


def test_saved_google_checks_are_not_run_and_bad_urls_are_refused():
    cfg = jw.load_config()
    url = "https://www.google.com/search?q=site%3Ajobs.lever.co+intitle%3AFrontend&tbs=qdr%3Ad"
    saved = {**cfg, "search": {**cfg["search"], "built_queries": False, "my_queries": [], "manual_checks": [
        {"title": "Frontend", "url": url, "group": "Lever"}]}}
    assert jw.search_queries(saved) == []
    got = jw.google_checks(saved)
    assert got["source"] == "saved" and got["checks"] == [{
        "id": jw.hashlib.sha256(url.encode()).hexdigest()[:16], "title": "Frontend", "url": url, "group": "Lever"}]
    fallback = jw.google_checks({**cfg, "search": {**cfg["search"], "built_queries": False, "manual_checks": [],
                                                   "my_queries": ['site:jobs.lever.co "React"']}})
    assert fallback["source"] == "searches" and len(fallback["checks"]) == 1
    assert fallback["checks"][0]["title"] == 'site:jobs.lever.co "React"'
    assert fallback["checks"][0]["url"] == jw.google_search_url('site:jobs.lever.co "React"', cfg["search"]["look_back"])
    assert jw.google_checks({**cfg, "search": {**cfg["search"], "manual_checks": []}})["source"] == "searches"
    group, label = jw.readable_google_check(
        'site:greenhouse.io (intitle:"Frontend Engineer") ("British Columbia")')
    assert group == "Frontend Engineer" and label == "Greenhouse jobs for Frontend Engineer in British Columbia"
    group, label = jw.readable_google_check(
        'site:greenhouse.io (intitle:"Frontend Engineer" OR intitle:"UI Engineer" OR intitle:"React") ("Toronto" OR "Canada")')
    assert group == "Frontend Engineer" and label == "Greenhouse jobs for Frontend Engineer or 2 more titles in Toronto or Canada"
    group, label = jw.readable_google_check('site:jobs.lever.co "React"')
    assert group == "" and label == "Lever jobs mentioning React"
    for bad in ("http://www.google.com/search?q=a", "https://evil.google.com/search?q=a",
                "https://www.google.com/search", "https://www.google.com@evil.com/search?q=a",
                "https://google.com.evil.io/search?q=a", "javascript:alert(1)", ""):
        with pytest.raises(jw.ConfigError):
            jw.manual_check_list([{"title": "X", "url": bad}])
    with pytest.raises(jw.ConfigError):
        jw.manual_check_list([{"title": "", "url": url}])
    assert jw.is_google_search_url(url)
    checked = jw._checked({**cfg, "search": {**cfg["search"], "manual_checks": [{"title": "  Frontend  ", "url": "  " + url}]}})
    assert checked["search"]["manual_checks"] == [{"title": "Frontend", "url": url, "group": ""}]


def test_search_builder_writes_efficient_searches():
    from jobwatcher.searchbuilder import build
    cfg = jw.load_config()
    many = build({"sites": ["ashby", "greenhouse", "lever", "workday", "nope"], "places": ["Toronto", "Remote"],
                  "titles": ["Software Engineer", "Senior Software Engineer", "Full Stack", "Frontend", "UX Engineer", "Product Engineer",
                             "Web Developer", "UI Engineer", "Design Engineer"], "skip_titles": ["Staff", "New Grad"]}, cfg)
    assert many["searches"] and all(s["words"] <= 32 for s in many["searches"])
    assert all('-intitle:Staff -intitle:"New Grad"' in s["query"] for s in many["searches"])
    assert many["searches"][0]["url"].startswith("https://www.google.com/search?q=") and "tbs=qdr%3Ad" in many["searches"][0]["url"]
    assert any("Senior Software Engineer" in t["text"] for t in many["tips"])
    assert build({"sites": []}, cfg)["searches"] == []
    tips = " ".join(t["text"] for t in build({"sites": ["ashby"], "titles": ["Integration"], "places": ["Berlin"],
                                              "skip_words": ["India"]}, cfg)["tips"])
    assert "too broad" in tips and "Berlin: not in your regions" in tips and "hides any page" in tips
    fine = build({"sites": ["ashby"], "titles": ["Software Engineer"], "places": ["Toronto"]}, cfg)
    assert [t["tone"] for t in fine["tips"]] == ["good"]
    long = build({"sites": ["ashby"], "titles": ["Software Engineer"], "places": [f"Town {i}" for i in range(20)]}, cfg)
    assert any(t["tone"] == "bad" for t in long["tips"])


def test_skills_are_read_without_mistaking_everyday_words():
    from jobwatcher.skills import mentioned, patterns, skills_in
    assert skills_in("Skills: TypeScript, React.js, C#, Node, WCAG, Postgres, role-based access") == [
        "TypeScript", "React", "C#", "Node.js", "Accessibility", "PostgreSQL", "RBAC"]
    everyday = ("We express interest, go to market swiftly, show at an expo, let rust never sleep, and offer an accessible "
                "workplace. Visit example.net. Scalable, reactive, a sanity check, JavaScript.")
    assert skills_in(everyday) == ["JavaScript"]
    mine = patterns(["React", "Java", "C++", "Kanso", "Go", "react"])
    assert mentioned(mine, "ReactJS and C++ with Go, plus kanso") == ["React", "C++", "Kanso", "Go", "react"]
    assert mentioned(mine, "JavaScript, C#") == []


def test_an_uploaded_resume_is_checked_and_the_old_one_kept(tmp_path, monkeypatch):
    from jobwatcher import skills
    monkeypatch.setattr(skills, "BASE", tmp_path)
    tex = b"\\documentclass{article}\n\\begin{document}\n% Ruby\n\\textbf{Languages}{: TypeScript, C\\#, React}\n\\end{document}"
    kind, text = skills.read_resume("My CV.TEX", tex)
    assert kind == "tex" and skills.skills_in(text) == ["TypeScript", "C#", "React"]
    for name, data, says in (("cv.docx", b"x", "PDF first"), ("cv.exe", b"x", "as a PDF"), ("cv.pdf", b"", "empty"),
                             ("cv.pdf", b"MZ not a pdf", "isn't really a PDF"),
                             ("cv.pdf", b"%PDF-" + b"0" * 5_000_000, "4.5 MB"), ("cv.tex", b"hello", "documentclass")):
        with pytest.raises(skills.ResumeProblem, match=jw.re.escape(says)):
            skills.read_resume(name, data)
    assert skills.store("tex", b"one") == "resume/resume.tex"
    skills.store("tex", b"one")
    skills.store("tex", b"two")
    assert (tmp_path / "resume/resume.tex").read_bytes() == b"two"
    assert [f.read_bytes() for f in (tmp_path / "resume/previous").iterdir()] == [b"one"]
    assert skills.merged(["React"], ["Ruby", "react", "Kanso"]) == ["React", "Kanso"]  # only skills of your own are carried over


def test_a_resume_pdf_that_cant_be_read_says_so(monkeypatch):
    import sys
    from jobwatcher import skills
    with monkeypatch.context() as m:
        m.setitem(sys.modules, "pypdf", None)  # the command line alone doesn't install it
        with pytest.raises(skills.ResumeProblem, match="pip install pypdf"):
            skills.read_resume("cv.pdf", b"%PDF-1.4 anything")
    pytest.importorskip("pypdf")
    with pytest.raises(skills.ResumeProblem, match="couldn't be read"):
        skills.read_resume("cv.pdf", b"%PDF-1.4 broken")


def test_resume_skills_filter_and_order_matches(tmp_path):
    cfg = jw.load_config()
    cfg = {**cfg, "titles_include": ["Engineer"], "titles_exclude": [], "require_stack_match": False, "years_experience": 0,
           "regions": [{"name": "ON", "match": ["Toronto"]}], "resume": {"skills": ["React", "TypeScript", "Figma"], "min_skills": 2}}
    now = dt.datetime(2026, 12, 16, 12, tzinfo=dt.timezone.utc)
    store = jw.PostingStore(tmp_path / "p.db")
    store.save_board("ashby:a", "A", "ashby", [
        {"key": f"ashby:a:{i}", "title": "Engineer", "locations": ["Toronto"], "url": "u", "posted": now, "text": text}
        for i, text in enumerate(["React and TypeScript", "React only", "Python", None])], now, True, False)
    rules = jw.filters.Rules(cfg)
    keys = lambda r: {m["key"] for m in jw.find_new_matches(store, {"jobs": {}}, r, now, r.max_age, None)}  # noqa: E731
    assert keys(rules) == {"ashby:a:0"}
    why = {r["key"][-1]: jw.filters.check_posting(r, store.text_of, rules, now, rules.max_age) for r in store.open_postings()}
    assert "only 1 of your resume's skills (React), and you ask for 2" in jw.filters.why_not(*why["1"][:2], rules, rules.max_age)
    assert "none of your resume's skills" in jw.filters.why_not(*why["2"][:2], rules, rules.max_age)
    assert why["3"][0] == "no_text"  # not judged on a description it hasn't read
    for resume in ({"skills": [], "min_skills": 2}, {"skills": ["React"], "min_skills": 0}):
        assert len(keys(jw.filters.Rules({**cfg, "resume": resume}))) == 4  # no resume, or only used for the order
    assert jw.filters.Rules({**cfg, "resume": {"skills": ["React"], "min_skills": 5}}).min_skills == 1
    store.close()
    from jobwatcher.ranking import Ranker
    ranker = Ranker({**cfg, "ranking": {**cfg["ranking"], "prefer_words": ["React", "CSS"]}})
    job = {"title": "Engineer", "company": "A", "level": "", "region": ""}
    got = ranker.score(job, {"rank": ranker.read_text("React, TypeScript and CSS")})["reasons"]
    assert got == [["2 of your skills: React, TypeScript", 2.0], ["mentions CSS", 0.8]]


@pytest.mark.parametrize("provider, field, day, week", [("serper", "tbs", "qdr:d", "qdr:w"), ("serpapi", "tbs", "qdr:d", "qdr:w"),
                                                        ("brave", "freshness", "pd", "pw")])
def test_every_search_request_carries_the_look_back_limit(monkeypatch, provider, field, day, week):
    """The limit is sent beside the query text, on every page of built searches and your own."""
    from jobwatcher import discovery
    sent = []

    class Reply:
        status_code = 200

        def json(self):  # always a full page, so the run asks for the next one
            links = [{"link": f"https://example.com/{i}", "url": f"https://example.com/{i}", "title": "x"} for i in range(20)]
            return {"organic": links, "organic_results": links, "web": {"results": links}}

    class Session:
        def post(self, url, json=None, **_):
            sent.append(json)
            return Reply()

        def get(self, url, params=None, **_):
            sent.append(params)
            return Reply()

    monkeypatch.setattr(discovery, "session", Session)
    monkeypatch.setattr(discovery.LIMITER, "wait", lambda host: None)
    monkeypatch.setenv(discovery.SEARCH_KEYS[provider], "k")
    cfg = jw.load_config()
    assert cfg["search"]["look_back"] == "day"  # what Pathfinder comes with
    cfg["search"] = {**cfg["search"], "enabled": True, "provider": provider, "built_queries": True,
                     "my_queries": ["site:greenhouse.io react"], "pages_per_query": 2, "monthly_query_limit": 1000}
    now = dt.datetime(2026, 12, 16, 12, tzinfo=dt.timezone.utc)
    discovery.run_search(cfg, {"companies": {}, "jobs": {}}, [], now)
    assert len(sent) == 2 * len(discovery.search_queries(cfg)) > 2
    assert "site:greenhouse.io react" in {s["q"] for s in sent}
    assert {s.get(field) for s in sent} == {day}
    sent.clear()
    cfg["search"]["look_back"] = "week"
    discovery.run_search(cfg, {"companies": {}, "jobs": {}}, [], now)
    assert {s.get(field) for s in sent} == {week}


class _Stopping:
    """Inside the with, this thread is a run's, and Stop is pressed after a moment."""
    def __init__(self, after=0.3): self.after = after

    def __enter__(self):
        import threading
        import time
        jw.CANCEL.clear()
        jw.base.part_of_run()
        self.timer, self.began = threading.Timer(self.after, jw.CANCEL.set), time.monotonic()
        self.timer.start()
        return self

    def __exit__(self, *exc):
        import time
        self.took = time.monotonic() - self.began
        self.timer.cancel()
        jw.base.part_of_run(False)
        jw.CANCEL.clear()


def test_stop_ends_a_web_search_that_is_waiting(monkeypatch):
    import threading
    sent, never = [], threading.Event()

    class Slow:
        def post(self, url, **kw):
            sent.append(kw["json"]["q"])
            never.wait(10)
    monkeypatch.setattr(discovery, "session", Slow)
    monkeypatch.setenv("SERPER_API_KEY", "k")
    cfg = jw.load_config()
    cfg["search"] = {**cfg["search"], "enabled": True, "provider": "serper", "my_queries": ["one", "two", "three"]}
    state, now = {"companies": {}, "jobs": {}}, dt.datetime.now(dt.timezone.utc)
    with _Stopping() as stop:
        discovery.run_search(cfg, state, [], now)
    never.set()
    assert stop.took < 3 and len(sent) == 1  # the searches after it are never sent, or paid for
    assert jw.paid.used("search") == 1
    assert "last_run" not in state["search"] and not state["search"].get("scores")  # still due, and nothing judged on it


def test_stop_ends_a_sites_long_pause_but_only_for_the_run():
    import threading
    import time
    limiter = jw.base.HostLimiter()
    limiter.cool_down("busy.example", 300)
    with _Stopping() as stop, pytest.raises(jw.base.Stopped):
        limiter.wait("busy.example")
    assert stop.took < 3
    jw.CANCEL.set()  # a run was stopped; you add a company meanwhile
    try:
        t = threading.Thread(target=lambda: (limiter.wait("calm.example"), out.append(jw.base.unless_stopped(lambda: "page"))))
        out, began = [], time.monotonic()
        t.start()
        t.join(5)
        assert out == ["page"] and time.monotonic() - began < 3
    finally:
        jw.CANCEL.clear()


def test_a_request_passes_on_its_answer_or_its_error_during_a_run():
    def refuse():
        raise ValueError("no")
    with _Stopping(after=60):
        assert jw.base.unless_stopped(lambda: 7) == 7
        with pytest.raises(ValueError):
            jw.base.unless_stopped(refuse)


def test_hidden_links_cant_hold_up_a_run(monkeypatch):
    fs = SerperSession([GOTO + "1"], [])
    monkeypatch.setattr(discovery, "session", lambda: fs)
    monkeypatch.setitem(discovery._resolving, "spent", discovery.RESOLVE_SECONDS)
    assert [u for u, _ in jw.search_page("serper", "k", "q", 1, "day")] == [GOTO + "1"] and not fs.asked


def test_a_careers_site_stopped_part_way_is_read_in_full_next_time(monkeypatch):
    from jobwatcher import website
    home = "https://acme.example/careers"
    links = [f"{home}/jobs/{i}-frontend-developer" for i in range(1, 5)]
    page = "".join(f'<a href="{u}">Frontend Developer {i}</a>' for i, u in enumerate(links))
    posting = ('<script type="application/ld+json">{"@type":"JobPosting","title":"Frontend Developer",'
               '"datePosted":"2026-12-16","description":"React"}</script>')
    reads = []

    def get_page(url, *a, **k):
        if url == home:
            return home, page
        reads.append(url)
        if len(reads) == 3 and stop_at_third:
            raise jw.base.Stopped
        return url, posting
    monkeypatch.setattr(website, "get_page", get_page)
    monkeypatch.setattr(website, "robots_allow", lambda url: True)
    monkeypatch.setattr(website, "sitemap_job_links", lambda *a: {})
    monkeypatch.setattr(website, "robots_for", lambda url: None)
    monkeypatch.setitem(jw.SETTINGS, "website_pages", {})
    monkeypatch.setitem(jw.SETTINGS, "rules", None)
    stop_at_third = True
    with pytest.raises(jw.base.Stopped):
        website.fetch_website(home)
    assert jw.SETTINGS["website_pages"] == {}
    stop_at_third = False
    got = website.fetch_website(home)
    assert len(got["jobs"]) == 4 and all(j.get("text") for j in got["jobs"])


class FakeWorkday:
    """One Workday site: 20 jobs a page, newest first, with its own filters."""
    def __init__(self, jobs, facets, refuses=False):
        self.jobs, self.facets, self.refuses, self.asked = jobs, facets, refuses, []

    def __call__(self, url, body, retries=3):
        only = {i for ids in body["appliedFacets"].values() for i in ids}
        self.asked.append((sorted(only), body["offset"], body["searchText"]))
        if only and self.refuses:
            return None
        jobs = [j for j in self.jobs if not only or j["c"] in only]
        at = body["offset"]
        return {"total": len(jobs) if not at else 0, "facets": self.facets, "jobPostings": [
            {"title": j["t"], "externalPath": f"/job/{j['n']}", "locationsText": j["c"], "postedOn": j["p"]} for j in jobs[at:at + 20]]}


def _workday(monkeypatch, counts, facets, countries=frozenset({"united states", "canada"}), posted="Posted Today", **kw):
    from jobwatcher import boards
    jobs, left = [], dict(counts)
    while any(left.values()):  # mixed together, as a real list is
        for c in left:
            if left[c]:
                left[c] -= 1
                jobs.append({"n": len(jobs), "t": "Software Engineer", "c": c, "p": posted})
    site = FakeWorkday(jobs, facets, **kw)
    monkeypatch.setattr(boards, "post_json", site)
    monkeypatch.setitem(jw.SETTINGS, "countries", set(countries) if countries else None)
    monkeypatch.setitem(jw.SETTINGS, "window_days", 1.0)
    return site, boards.fetch_workday("acme/wd5/Ext")


def _choices(**counts):
    return [{"descriptor": name.replace("_", " "), "id": name.replace("_", " "), "count": n} for name, n in counts.items()]


def test_workday_is_asked_only_for_jobs_in_your_countries(monkeypatch):
    counts = {"United States": 50, "India": 300, "Canada": 10, "Remote": 5}
    facet = {"facetParameter": "locationCountry", "values": _choices(**{k.replace(" ", "_"): n for k, n in counts.items()})}
    for facets in ([{"facetParameter": "jobFamily", "values": _choices(Sales=365)}, facet],
                   [{"facetParameter": "locationMainGroup", "values": [facet]}]):  # on its own, or grouped under another
        site, got = _workday(monkeypatch, counts, facets)
        assert len(site.asked) == 1 + 4  # 19 pages without the filter
        assert all(a[0] == ["Canada", "Remote", "United States"] for a in site.asked[1:])
        where = Counter(j["locations"][0] for j in got["jobs"])
        assert where["United States"] == 50 and where["Canada"] == 10 and where["Remote"] == 5 and where["India"] < 20
        assert got["complete"] and got["places_only"] and "your countries" in got["note"]


def test_workday_is_read_in_full_when_the_filter_isnt_certain(monkeypatch):
    counts = {"United States": 30, "India": 70}
    good = _choices(United_States=30, India=70)
    for facets, countries in (
            ([], {"united states"}),                                                             # no filters at all
            ([{"facetParameter": "locationCountry", "values": good}], None),                     # a place it doesn't know
            ([{"facetParameter": "locationCountry", "values": _choices(United_States=20, India=70)}], {"united states"}),  # 10 jobs uncounted
            ([{"facetParameter": "state", "values": _choices(Georgia=40, Texas=30, Ohio=20, India=10)}], {"united states"}),
            ([{"facetParameter": "locationCountry", "values": _choices(United_States=100)}], {"united states"})):
        site, got = _workday(monkeypatch, counts, facets, countries)
        assert len(got["jobs"]) == 100 and len(site.asked) == 5 and not got["places_only"], facets
        assert not any(a[0] for a in site.asked)
    site, got = _workday(monkeypatch, counts, [{"facetParameter": "locationCountry", "values": good}], refuses=True)
    assert len(got["jobs"]) == 100 and not got["places_only"]  # it wouldn't take the filter


def test_workday_cxs_path_uses_underscores_for_hyphenated_tenants():
    from jobwatcher import boards
    assert boards._wd_cxs_tenant("vhr-epri") == "vhr_epri"
    assert boards._wd_cxs_tenant("osv-cci") == "osv_cci"
    assert boards._wd_cxs_tenant("accenture") == "accenture"


def test_workday_stops_after_one_page_when_it_can(monkeypatch):
    facet = [{"facetParameter": "c", "values": _choices(India=200, Poland=100)}]
    site, got = _workday(monkeypatch, {"India": 200, "Poland": 100}, facet)
    assert len(site.asked) == 1 and len(got["jobs"]) == 20 and not got["complete"]  # nothing in your countries
    facet = [{"facetParameter": "c", "values": _choices(India=200, Canada=100)}]
    site, got = _workday(monkeypatch, {"India": 200, "Canada": 100}, facet, posted="Posted 9 Days Ago")
    assert len(site.asked) == 1 and not got["places_only"]  # all of it is older than you look back


def test_which_countries_your_places_are_in():
    from jobwatcher.countries import country_of, places_in_countries
    from jobwatcher.config import DEFAULTS
    R = lambda *m: [{"name": "x", "match": list(m)}]  # noqa: E731
    assert places_in_countries(R("British Columbia", "BC", "Vancouver"))[0] == {"united states", "canada"}
    assert places_in_countries(R("Alberta", "AB", "Montréal"))[0] == {"canada"}
    assert places_in_countries(R("Remote US", "=Remote", "Palo Alto"))[0] == {"united states"}
    assert places_in_countries(R("Germany", "Zurich")) == (None, "Zurich")  # unknown: read everything, miss nothing
    assert places_in_countries(R("=Remote"))[0] is None
    assert places_in_countries(DEFAULTS["regions"])[0] == {"united states", "canada", "mexico"}  # what Pathfinder comes with
    assert country_of("United States of America") == "united states" and country_of("Georgia") is None


def test_a_filtered_list_only_closes_jobs_it_would_have_shown(tmp_path):
    from jobwatcher.store import PostingStore
    store, now = PostingStore(tmp_path / "p.db"), dt.datetime(2026, 12, 17, 12, tzinfo=dt.timezone.utc)
    post = lambda k, where: {"key": k, "title": "Dev", "locations": [where], "url": "u"}  # noqa: E731
    store.save_board("workday:a", "A", "workday", [post("1", "Toronto, ON"), post("2", "Toronto, ON"), post("3", "Pune")], now, True, True)
    rules = jw.filters.Rules(jw.load_config())
    store.save_board("workday:a", "A", "workday", [post("1", "Toronto, ON")], now + dt.timedelta(hours=1), True, False,
                     closes=rules.region_for)
    assert store.status_of(["1", "2", "3"]) == {"1": True, "2": False, "3": True}
    store.close()


def test_a_slow_site_doesnt_hold_up_the_others(tmp_path, monkeypatch):
    import threading
    from jobwatcher import runner
    from jobwatcher.store import PostingStore
    cfg, others, saved = jw.load_config(), threading.Event(), []
    monkeypatch.setattr(runner, "SAVE_EVERY", 0)
    quick = Counter()
    count_lock = threading.Lock()

    def fake_board(row, *args):
        if row["board"] == "workday":
            assert others.wait(10), "the other sites waited for Workday"
        else:
            with count_lock:
                quick[row["board"]] += 1
                if quick["lever"] == 20:
                    others.set()
        return {"row": row, "provider": row["board"], "res": {"slug": row["slug"]}, "details": 0, "postings": [
            {"key": f"{row['board']}:{row['slug']}:1", "title": "Dev", "url": "u", "locations": ["Toronto"]}]}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    rows = [{"company": f"W{i}", "board": "workday", "slug": f"w{i}/wd1/x", "enabled": "yes"} for i in range(12)]
    rows += [{"company": f"L{i}", "board": "lever", "slug": f"l{i}", "enabled": "yes"} for i in range(20)]
    store, now = PostingStore(tmp_path / "p.db"), dt.datetime.now(dt.timezone.utc)
    state = {"companies": {}, "resolved": {}, "jobs": {}}
    _, stats = runner.fetch_all(cfg, state, store, rows, jw.filters.Rules(cfg), now, dt.timedelta(days=1), None, False, saved.append)
    assert stats["fetched"] == 32 and len(store.open_postings()) == 32 and len(saved) > 1
    assert sorted(b for batch in saved for b in batch) == sorted(f"{r['board']}:{r['slug']}" for r in rows)
    assert len(store.open_postings(["lever:l1", "lever:l2"])) == 2
    store.close()


def test_a_shared_board_found_late_still_goes_to_the_right_company(tmp_path, monkeypatch):
    from jobwatcher import runner
    from jobwatcher.store import PostingStore
    cfg = jw.load_config()
    monkeypatch.setattr(runner, "SAVE_EVERY", 0)
    order = iter(("xAI", "SpaceX"))

    def fake_board(row, *args):
        import time
        if row["company"] == "SpaceX":
            time.sleep(1.5)  # xAI is saved, and its match shown, before SpaceX turns out to share the board
        return {"row": row, "provider": "greenhouse", "res": {"slug": "spacex"}, "details": 0, "postings": [
            {"key": "greenhouse:spacex:1", "title": "Dev", "url": "u", "locations": ["Toronto"]}]}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    rows = [{"company": n, "region": "California", "board": "greenhouse", "slug": "spacex", "enabled": "yes"} for n in order]
    rows.append({"company": "Z", "board": "lever", "slug": "z", "enabled": "yes"})
    store, now = PostingStore(tmp_path / "p.db"), dt.datetime.now(dt.timezone.utc)
    state = {"companies": {}, "resolved": {}, "jobs": {}}

    def found(boards):
        for r in store.open_postings(boards):
            state["jobs"].setdefault(r["key"], {"company": r["company"], "title": r["title"]})
    rows.pop()
    runner.fetch_all(cfg, state, store, rows, jw.filters.Rules(cfg), now, dt.timedelta(days=1), None, False, found)
    assert state["companies"]["SpaceX"]["result"] == "OK" and state["companies"]["xAI"]["result"] == "SAME BOARD"
    assert state["jobs"]["greenhouse:spacex:1"]["company"] == "SpaceX"
    assert [r["company"] for r in store.open_postings()] == ["SpaceX"]
    store.close()


def test_words_are_counted_as_google_counts_them():
    from jobwatcher.config import build_query, built_searches, query_fits, query_words
    assert query_words('(site:jobs.ashbyhq.com OR site:my-site.io) (intitle:"Web Developer" OR React) -intitle:staff') == 6
    assert query_words('"Front-End" "Toronto"') == 3
    titles = ["Software Engineer", "Software Developer", "Product Engineer", "Full Stack", "Fullstack", "Frontend", "Front End",
              "UI Engineer", "UX Engineer", "Design Engineer", "Web Developer"]
    places = ["Canada", "Vancouver", "Toronto", "Ottawa", "Calgary", "Seattle", "Remote"]
    hosts = ["jobs.ashbyhq.com", "greenhouse.io", "jobs.lever.co", "apply.workable.com"]
    assert query_words(build_query(hosts[:2], titles, places, [])) == 29
    assert len(built_searches(hosts, titles, places, [])) == 2  # it took 4 when OR was counted
    brave = built_searches(hosts, titles, places, [], provider="brave")
    assert len(brave) > 2 and all(len(q) <= 400 and query_fits(q, "brave") for q in brave)
    assert all(f'intitle:"{t}"' in " ".join(brave) for t in titles)
    assert not query_fits(" ".join(["word"] * 33)) and query_fits(" OR ".join(["word"] * 32))


def _paged(monkeypatch, pages, **search):
    """Runs a web search over pretend result pages; returns the pages asked for, per search."""
    asked = []

    def search_page(provider, key, query, page, look_back, country=""):
        asked.append((query, page))
        got = pages(query, page)
        return [(f"https://jobs.lever.co/{slug}/1", "Dev") for slug in got]
    monkeypatch.setattr(discovery, "search_page", search_page)
    monkeypatch.setattr(discovery.LIMITER, "wait", lambda *args: None)
    monkeypatch.setenv("SERPER_API_KEY", "k")
    cfg = jw.load_config()
    cfg["search"] = {**cfg["search"], "provider": "serper", "built_queries": False, "pages_per_query": 3, "my_queries": ["site:jobs.lever.co a"], **search}
    discovery.run_search(cfg, {"companies": {}, "jobs": {}}, [{"company": "Old", "board": "lever", "slug": "old", "enabled": "yes"}],
                         dt.datetime.now(dt.timezone.utc))
    return asked


def test_result_pages_are_read_until_they_run_out(monkeypatch):
    new = lambda n: (lambda q, p: [f"{q[-1]}{p}x{i}" for i in range(10)] if p <= n else ["old"] * 10)  # noqa: E731
    assert len(_paged(monkeypatch, new(9))) == 3  # your limit
    assert len(_paged(monkeypatch, new(5), all_results=True)) == 6  # one page with nothing new, then it stops
    assert len(_paged(monkeypatch, new(50), all_results=True)) == 10
    assert len(_paged(monkeypatch, lambda q, p: [f"s{p}x{i}" for i in range(8 if p == 1 else 10)])) == 3  # two short isn't the end
    assert len(_paged(monkeypatch, lambda q, p: ["a", "b", "c"], all_results=True)) == 1
    many = _paged(monkeypatch, new(50), all_results=True, my_queries=[f"site:jobs.lever.co {c}" for c in "abcdefgh"])
    assert len(many) <= 40 and {q[-1] for q, p in many if p == 3} == set("abcdefgh")  # every search still gets its own pages
    assert len(_paged(monkeypatch, new(50), all_results=True, monthly_query_limit=jw.paid.used("search") + 4)) == 4


def test_a_search_too_long_to_be_read_says_so(monkeypatch, caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="job_watcher"):
        _paged(monkeypatch, lambda q, p: [], my_queries=["site:jobs.lever.co " + " ".join(f"word{i}" for i in range(40))])
    assert "longer than Google reads" in caplog.text


def test_a_run_says_who_its_waiting_for(tmp_path, monkeypatch):
    import threading
    from jobwatcher import runner
    from jobwatcher.store import PostingStore
    told, go_on = [], threading.Event()
    monkeypatch.setattr(runner, "WAITING_AFTER", 0.1)

    def emit(kind, **data):
        if kind == "waiting":
            told.append(data["companies"])
            go_on.set()
    monkeypatch.setattr(runner, "emit", emit)

    def fake_board(row, *args):
        if row["company"] == "Slow Co":
            assert go_on.wait(15)
        return {"row": row, "provider": "lever", "res": {"slug": row["slug"]}, "details": 0, "postings": []}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    cfg, store = jw.load_config(), PostingStore(tmp_path / "p.db")
    rows = [{"company": c, "board": "lever", "slug": c[:4].lower(), "enabled": "yes"} for c in ("Quick Co", "Slow Co")]
    runner.fetch_all(cfg, {"companies": {}, "resolved": {}, "jobs": {}}, store, rows, jw.filters.Rules(cfg),
                     dt.datetime.now(dt.timezone.utc), dt.timedelta(days=1), None, False)
    assert told and told[-1] == ["Slow Co"]
    store.close()


class SlowSite:
    """A careers site: each address answers with a status and text, or raises. Keeps what was asked."""
    def __init__(self, answers): self.answers, self.asked = answers, []

    def get(self, url, **kw):
        self.asked.append((url, kw["timeout"]))
        got = self.answers(url)
        if isinstance(got, Exception):
            raise got
        status, text, headers = (*got, {})[:3]
        return type("R", (), {"status_code": status, "url": url, "headers": headers, "close": lambda s: None,
                              "iter_content": lambda s, n: [text.encode()]})()


@pytest.fixture
def slow_site(monkeypatch):
    from jobwatcher import website

    def use(answers):
        site = SlowSite(answers)
        monkeypatch.setattr(website, "session", lambda: site)
        return site
    monkeypatch.setattr(website, "pause", lambda s: None)
    monkeypatch.setitem(jw.SETTINGS, "website_interval", 0)
    monkeypatch.setattr(website, "_ROBOTS", {})
    jw.base.LIMITER.reset()
    jw.base.part_of_run()
    yield use
    jw.base.part_of_run(False)
    jw.base.LIMITER.reset()


def test_a_silent_careers_site_is_asked_twice_not_six_times(slow_site):
    import requests
    from jobwatcher import website
    site = slow_site(lambda url: requests.Timeout("slow"))
    for path in ("robots.txt", "careers", "jobs"):
        assert website.get_page(f"https://silent.example/{path}") is None
    assert [t for _, t in site.asked] == [10, 10]
    jw.base.part_of_run(False)  # you add that company yourself: it's asked, whatever a run found
    assert website.get_page("https://silent.example/careers") is None and len(site.asked) == 4


def test_a_careers_site_asking_for_a_long_pause_is_left_for_the_next_run(slow_site):
    from jobwatcher import website
    began = dt.datetime.now()
    site = slow_site(lambda url: (429, "", {"Retry-After": "300"}))
    for _ in range(2):
        with pytest.raises(jw.base.RateLimited):
            website.get_page("https://busy.example/careers")
    assert len(site.asked) == 1 and dt.datetime.now() - began < dt.timedelta(seconds=3)
    assert "busy.example" not in jw.base.LIMITER.next_slot or jw.base.LIMITER.next_slot["busy.example"] < __import__("time").monotonic() + 5


def test_pages_read_before_a_site_said_stop_are_kept(slow_site, monkeypatch):
    from jobwatcher import website
    home = "https://acme2.example/careers"
    links = [f"{home}/jobs/{i}-frontend-developer" for i in range(1, 5)]
    posting = '<script type="application/ld+json">{"@type":"JobPosting","title":"Frontend Developer","datePosted":"2026-12-16","description":"React"}</script>'
    served = []

    def answers(url):
        if url.endswith("robots.txt"):
            return 404, ""
        if url == home:
            return 200, "".join(f'<a href="{u}">Frontend Developer {i}</a>' for i, u in enumerate(links))
        served.append(url)
        return (200, posting) if len(served) <= 2 else (429, "", {"Retry-After": "120"})
    slow_site(answers)
    monkeypatch.setattr(website, "sitemap_job_links", lambda *a: {})
    monkeypatch.setitem(jw.SETTINGS, "website_pages", {})
    monkeypatch.setitem(jw.SETTINGS, "rules", None)
    got = website.fetch_website(home)
    assert len(got["jobs"]) == 4 and sum(bool(j["text"]) for j in got["jobs"]) == 2 and got["partial"]
    assert len(jw.SETTINGS["website_pages"]) == 2  # the other two are read next run


def test_companies_that_give_nothing_are_tried_once_a_day(tmp_path, monkeypatch):
    from jobwatcher import runner
    from jobwatcher.store import PostingStore
    cfg, asked = jw.load_config(), []
    assert cfg.get("check_all_every_run", True)

    def fake_board(row, *args):
        asked.append(row["company"])
        return {"row": row, "missing": True}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    row = lambda name, **kw: {"company": name, "board": "auto", "slug": "", "careers_url": "", "enabled": "yes", **kw}  # noqa: E731
    now, store = dt.datetime.now(dt.timezone.utc), PostingStore(tmp_path / "p.db")
    hours = lambda h: (now - dt.timedelta(hours=h)).isoformat()  # noqa: E731
    rows = [row("None Co"), row("Yesterday Co"), row("Moved Co", careers_url="https://moved.example/new"), row("New Co"),
            row("Blank Co", board="website", careers_url="https://blank.example")]
    state = {"resolved": {}, "jobs": {}, "companies": {
        "None Co": {"result": "NOT FOUND", "checked": hours(2)}, "Yesterday Co": {"result": "NOT FOUND", "checked": hours(23)},
        "Moved Co": {"result": "NOT FOUND", "checked": hours(2), "careers_url": "https://moved.example/old"},
        "Blank Co": {"result": "NO JOBS READ", "checked": hours(2), "careers_url": "https://blank.example"}}}

    def run(which, **kw):
        asked.clear()
        runner.fetch_all(cfg, state, store, which, jw.filters.Rules(cfg), now, dt.timedelta(days=1), None, False, **kw)
        return sorted(asked)
    assert run(rows) == ["Moved Co", "New Co", "Yesterday Co"]
    assert state["companies"]["None Co"]["checked"] == hours(2)  # still counts from when it was really tried
    assert run(rows) == []  # all tried today now
    assert run(rows[:1], everyone=True) == ["None Co"]  # you asked for it by name
    store.close()


def test_a_company_that_was_fine_and_is_now_slow_is_tried_next_run(monkeypatch):
    from jobwatcher import runner
    monkeypatch.setattr(runner, "load_company", lambda *a: None)
    jw.base.LIMITER.silent.add("slow.example")
    try:
        row = {"company": "Slow Co", "board": "website", "slug": "", "careers_url": "https://slow.example"}
        read = lambda was: runner.fetch_board(row, {"resolved": {}, "companies": {"Slow Co": {"result": was}}}, None, set(),  # noqa: E731
                                              dt.datetime.now(dt.timezone.utc), None, None, set(), 5)
        assert "too long to answer" in read("OK")["deferred"] and read("NOT FOUND")["missing"]
    finally:
        jw.base.LIMITER.reset()


def test_applied_counts_every_application_the_same_on_board_and_stats():
    """P-09: repeat postings fold for matches, but each application counts once per posting, everywhere."""
    from jobwatcher import analytics
    from jobwatcher.counts import applications_count, match_counts
    from jobwatcher.ranking import same_job_groups
    from jobwatcher.server import pipeline_stats
    now = dt.datetime(2026, 12, 9, 18, tzinfo=dt.timezone.utc)
    found = "2026-12-08T15:00:00+00:00"
    jobs = {
        "a": {"key": "a", "company": "Cog", "title": "Java Full Stack Engineer", "open": True, "found": found,
              "status": "Applied", "applied": "2026-12-08"},
        "b": {"key": "b", "company": "Cog", "title": "Java Full Stack Engineer (Toronto)", "open": True, "found": found,
              "status": "Applied", "applied": "2026-12-09"},
        "c": {"key": "c", "company": "Nimbus", "title": "UI Engineer", "open": True, "found": found, "status": "Interviewing"},
        "d": {"key": "d", "company": "Nimbus", "title": "Data Engineer", "open": True, "found": found},
        "e": {"key": "e", "company": "Nimbus", "title": "Product Engineer", "open": True, "found": found, "status": "Skipped"},
    }
    jobs["a"]["url"] = jobs["b"]["url"] = "https://cog.example/jobs/123"
    groups = same_job_groups(jobs.values(), {})
    assert groups["a"][0] == groups["b"][0]  # a and b are one repeated posting
    stats = analytics.build(jobs, {}, [], {}, [], {}, [], now=now, days=14)
    board = pipeline_stats(jobs, now=now)
    assert applications_count(jobs) == 3
    assert stats["totals"]["applied"] == board["applied_total"] == match_counts(jobs, now=now)["applications"] == 3
    assert next(b["value"] for b in stats["funnel"] if b["label"] == "Applied") == 3
    assert next(b["value"] for b in stats["funnel"] if b["label"] == "Matches") == 4  # matches still fold the repeat


def test_opaque_website_job_is_read_and_failed_detail_is_retried(monkeypatch):
    home = "https://recall.example/careers"
    link = "https://recall.example/jobs/12345"
    unrelated = "https://recall.example/jobs/12346-sales-manager"
    pages = {home: '<a href="/jobs/12345">View opportunity</a>'
                   '<a href="/jobs/12346-sales-manager">Sales Manager</a>'}
    website, asked = _site(monkeypatch, pages)
    monkeypatch.setitem(jw.SETTINGS, "website_pages", {})
    monkeypatch.setattr(website, "sitemap_job_links", lambda *a: {})
    result = website.fetch_website(home)
    assert link in asked and unrelated not in asked
    assert result["jobs"][0]["title"] == "Unverified job title"
    assert result["partial"] and not result["complete"]
    cache = jw.SETTINGS["website_pages"]
    next(iter(cache.values()))["checked"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=7)).isoformat()
    pages[link] = '<script type="application/ld+json">{"@type":"JobPosting","title":"Frontend Developer","description":"React"}</script>'
    result = website.fetch_website(home)
    assert result["jobs"][0]["title"] == "Frontend Developer"
    assert result["jobs"][0]["text"] == "React"


def test_partial_board_cannot_close_existing_postings_even_if_complete_flag_is_set(tmp_path, monkeypatch):
    from jobwatcher import runner
    from jobwatcher.filters import Rules
    from jobwatcher.store import PostingStore
    now = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    cfg = jw.load_config()
    row = {"company": "Fixture", "region": "Toronto", "board": "lever", "slug": "fixture", "enabled": "yes"}
    state = {"companies": {}, "resolved": {}, "jobs": {}}
    store = PostingStore(tmp_path / "coverage.db")
    try:
        store.save_board("lever:fixture", "Fixture", "lever", [dict(key="old", title="Engineer", url="https://example.test/job")],
                         now - dt.timedelta(days=1), True, False)
        monkeypatch.setattr(runner, "fetch_board", lambda row, *args: {
            "row": row, "provider": "lever", "res": {"slug": "fixture", "complete": True, "partial": True},
            "postings": [], "details": 0})
        _, stats = runner.fetch_all(cfg, state, store, [row], Rules(cfg), now, dt.timedelta(days=1), None, False)
        assert store.status_of(["old"]) == {"old": True}
        assert state["companies"]["Fixture"]["coverage"] == "partial"
        assert state["companies"]["Fixture"]["last_complete"] is None
        assert stats["coverage_partial"] == 1 and stats["posting_records_received"] == 0
    finally:
        store.close()


def test_d05_a_site_that_did_not_answer_is_retried_within_hours_not_daily(tmp_path, monkeypatch):
    """D05: a careers page that timed out or answered 5xx/429 is a failure to answer, not "not found". It follows the
    short retry backoff; a page or board that really is not there still waits the daily recheck."""
    from jobwatcher import runner
    from jobwatcher.store import PostingStore
    asked = []
    cfg = jw.load_config()

    def fake_board(row, *args):
        asked.append(row["company"])
        return {"row": row, "missing": True}
    monkeypatch.setattr(runner, "fetch_board", fake_board)
    row = lambda name: {"company": name, "board": "website", "slug": "", "careers_url": f"https://{name[:4].lower()}.example", "enabled": "yes"}  # noqa: E731
    now, store = dt.datetime.now(dt.timezone.utc), PostingStore(tmp_path / "p.db")
    ago = lambda **kw: (now - dt.timedelta(**kw)).isoformat()  # noqa: E731
    later = lambda **kw: (now + dt.timedelta(**kw)).isoformat()  # noqa: E731
    rows = [row("Down Co"), row("Slow Co"), row("Gone Co"), row("Wait Co")]
    state = {"resolved": {}, "jobs": {}, "companies": {
        # failed to answer 2 hours ago; its backoff has run out
        "Down Co": {"result": "NOT FOUND", "coverage": "retryable", "checked": ago(hours=2), "retry_at": ago(minutes=1),
                    "careers_url": "https://down.example"},
        "Slow Co": {"result": "NOT FOUND", "coverage": "rate_limited", "checked": ago(hours=2), "retry_at": ago(minutes=1),
                    "careers_url": "https://slow.example"},
        # really not there (404): the daily wait still applies
        "Gone Co": {"result": "NOT FOUND", "coverage": "not_found", "checked": ago(hours=2), "careers_url": "https://gone.example"},
        # failed to answer, backoff still running: not asked yet
        "Wait Co": {"result": "NOT FOUND", "coverage": "retryable", "checked": ago(hours=2), "retry_at": later(hours=1),
                    "careers_url": "https://wait.example"}}}
    runner.fetch_all(cfg, state, store, rows, jw.filters.Rules(cfg), now, dt.timedelta(days=1), None, False)
    assert sorted(asked) == ["Down Co", "Slow Co"]
    store.close()


def test_d05_open_list_lookup_retries_unanswered_boards_and_rechecks_a_new_list(monkeypatch):
    """D05: the 60-day open-list wait only follows a settled lookup. A candidate board that failed to answer is retried
    in 6 hours, a rate limit or stop records nothing, and a newly downloaded list is looked through again."""
    from jobwatcher import discovery, openlists
    now = dt.datetime(2026, 12, 21, 12, tzinfo=dt.timezone.utc)
    monkeypatch.setattr(openlists, "load_list", lambda state, when: [("greenhouse", "fixtureworks"), ("lever", "quietfixture")])
    answers = {}

    def fetcher(slug, *a):
        outcome = answers.get(slug)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome
    monkeypatch.setattr(discovery, "FETCHERS", {"greenhouse": fetcher, "lever": fetcher})
    rows = [{"company": "Fixtureworks", "board": "auto", "slug": ""}, {"company": "Quietfixture", "board": "auto", "slug": ""},
            {"company": "Nolisting Fixture", "board": "auto", "slug": ""}]
    state = {"companies": {}, "explore": {"list_downloaded": (now - dt.timedelta(days=3)).isoformat()}}

    answers.update(fixtureworks=OSError("timed out"), quietfixture=None)
    assert discovery.boards_from_open_list(state, rows, now, list(rows)) == []
    assert "Fixtureworks" not in state["open_list_checked"]  # unanswered: not settled
    assert state["open_list_retry"]["Fixtureworks"] == (now + discovery.OPEN_LIST_RETRY).isoformat()
    assert {"Quietfixture", "Nolisting Fixture"} <= set(state["open_list_checked"])  # settled: no board

    answers["fixtureworks"] = {"slug": "fixtureworks", "jobs": []}
    assert discovery.boards_from_open_list(state, rows, now + dt.timedelta(hours=1), list(rows)) == []  # still waiting
    found = discovery.boards_from_open_list(state, rows, now + dt.timedelta(hours=7), list(rows))
    assert [r["company"] for r in found] == ["Fixtureworks"] and "Fixtureworks" not in state["open_list_retry"]

    answers["quietfixture"] = jw.RateLimited("slow down")
    state["explore"]["list_downloaded"] = (now + dt.timedelta(days=2)).isoformat()  # a newer list arrived
    before = dict(state["open_list_checked"])
    assert discovery.boards_from_open_list(state, rows[1:], now + dt.timedelta(days=3), list(rows[1:])) == []
    assert state["open_list_checked"]["Quietfixture"] == before["Quietfixture"]  # rate limited: nothing recorded
    answers["quietfixture"] = {"slug": "quietfixture", "jobs": []}
    found = discovery.boards_from_open_list(state, rows[1:], now + dt.timedelta(days=3), list(rows[1:]))
    assert [r["company"] for r in found] == ["Quietfixture"]  # the newer list re-opened a 3-day-old settled lookup


def test_i05_country_narrowing_only_when_every_kept_job_is_inside_it():
    """I05: a bare "Remote" place, a remote preference with no country, or an unknown place means remote jobs filed
    under any country can be kept, so Workday is read in full; named places and remote regions widen the countries."""
    from jobwatcher.countries import scoping_countries
    R = lambda *places: [{"name": "x", "match": list(places)}]  # noqa: E731
    assert scoping_countries({"regions": R("Toronto", "Vancouver")})[0] == {"canada", "united states"}
    for regions in (R("Toronto", "Remote"), R("Toronto", "=Remote"), R("Toronto", "Remote, Anywhere")):
        countries, why = scoping_countries({"regions": regions})
        assert countries is None and "any country" in why, regions
    countries, why = scoping_countries({"regions": R("Toronto"), "remote_regions": ["Worldwide"]})
    assert countries is None and "Worldwide" in why
    assert scoping_countries({"regions": R("Ontario"), "remote_regions": ["United States"]})[0] == {"canada", "united states"}
    assert scoping_countries({"regions": R("Ontario"), "onsite_cities": ["Mexico"]})[0] == {"canada", "mexico"}
    assert scoping_countries({"regions": R("Ontario"), "remote_regions": ["Zurich"]})[0] is None  # unknown: read all
    assert scoping_countries({"regions": R("Remote US", "=Remote US")})[0] == {"united states"}  # a named remote country


def test_i05_a_remote_job_filed_under_another_country_is_still_read(monkeypatch):
    """The recall hole: with Canada and a bare "Remote" kept, a US-filed remote posting used to be cut by the country
    filter before any rule saw it. Now the site is read in full and the read is never reported as scoped."""
    from jobwatcher.countries import scoping_countries
    counts = {"United States": 40, "India": 30, "Canada": 10}
    facet = [{"facetParameter": "locationCountry", "values": _choices(United_States=40, India=30, Canada=10)}]
    countries, _ = scoping_countries({"regions": [{"name": "x", "match": ["Toronto", "Remote"]}]})
    site, got = _workday(monkeypatch, counts, facet, countries)
    assert not any(a[0] for a in site.asked) and not got["places_only"]
    assert Counter(j["locations"][0] for j in got["jobs"])["United States"] == 40
    # the same site with only Canada named is still narrowed, and that read is "scoped": it never closes jobs elsewhere
    countries, _ = scoping_countries({"regions": [{"name": "x", "match": ["Toronto"]}]})
    site, got = _workday(monkeypatch, counts, facet, countries)
    assert got["places_only"] and all(a[0] == ["Canada"] for a in site.asked[1:])


def test_i02_a_script_built_careers_page_is_read_from_its_own_inline_data(monkeypatch):
    """I02: the job list is drawn by JavaScript, but the page ships it as inline JSON (Next.js and similar). The links in
    that data go through the ordinary job-link checks: same site only, job paths only, then each job page's own
    structured data. Nothing on the page is run, and links to other sites in the data are never asked."""
    import json as _json
    home = "https://app.fixture.example/careers"
    state = {"props": {"pageProps": {"jobs": [
        {"title": "Frontend Developer", "url": "/careers/jobs/48121-frontend-developer", "id": 48121},
        {"jobTitle": "Platform Developer", "href": "https://app.fixture.example/careers/jobs/48122-platform-developer"},
        {"title": "Elsewhere", "url": "https://tracker.other.example/careers/jobs/1-elsewhere"},   # another site
        {"title": "About us", "url": "/about"},                                                     # not a job path
        {"name": "No link at all"}]}}}
    shell = ('<html><body><div id="root">Loading…</div>'
             f'<script id="__NEXT_DATA__" type="application/json">{_json.dumps(state)}</script>'
             '<script>document.getElementById("root").innerText = "jobs";</script></body></html>')
    posting = lambda title: (  # noqa: E731
        f'<script type="application/ld+json">{_json.dumps({"@type": "JobPosting", "title": title, "description": "React"})}</script>')
    pages = {home: shell,
             "https://app.fixture.example/careers/jobs/48121-frontend-developer": posting("Frontend Developer"),
             "https://app.fixture.example/careers/jobs/48122-platform-developer": posting("Platform Developer")}
    website, asked = _site(monkeypatch, pages)
    monkeypatch.setitem(jw.SETTINGS, "website_pages", {})
    monkeypatch.setattr(website, "sitemap_job_links", lambda *a: {})
    monkeypatch.setitem(jw.SETTINGS, "site_pages_per_run", 10)
    got = website.fetch_website(home)
    assert sorted(j["title"] for j in got["jobs"]) == ["Frontend Developer", "Platform Developer"]
    assert not any("other.example" in u or u.endswith("/about") for u in asked)
    assert not got["complete"]  # a careers site's list still never proves it is complete


def test_i02_inline_data_is_bounded_and_never_from_external_scripts():
    from jobwatcher import website
    big = '{"jobs": [' + ",".join('{"title": "T", "url": "/jobs/%d-x-y"}' % i for i in range(5000)) + "]}"
    parsed = website.parse_page(f'<script type="application/json">{big}</script>'
                                '<script type="application/json" src="https://cdn.other.example/data.json"></script>')
    assert len(website.data_links(parsed)) == 500  # at most 500 links a page
    huge = website.parse_page('<script type="application/json">{"x": "' + "a" * (website.MAX_DATA_BYTES + 10) + '"}</script>')
    assert huge.data == []  # past the size cap: left unread
