"""Settings: defaults, config.toml and config.json loading, checks, and the plain-English summary."""
from __future__ import annotations

import subprocess

from .base import *  # noqa: F401,F403


# ----------------------------------------------------------------- settings
# The defaults below are the settings the project ships with. Anything config.toml leaves
# out falls back to these, so a config file only needs the lines someone wants to change.
DEFAULTS = {
    # 1. Which jobs
    "titles_include": ["Software Engineer", "Software Developer", "Web Developer", "Frontend",
                       "Front End", "Front-End", "Full Stack", "Full-Stack", "Fullstack",
                       "UI Engineer", "Product Engineer", "React", "JavaScript"],
    "titles_exclude": ["Staff", "Principal", "Intern", "Internship", "Co-op", "Coop", "Junior", "Jr",
                       "New Grad", "Graduate", "Entry Level", "Manager", "Director", "Head of", "VP"],
    "stack_keywords": ["React", "React Native", "JavaScript", "TypeScript", "Node.js", "NodeJS",
                       "Next.js"],
    "require_stack_match": True,
    "max_posted_age_hours": 48,
    "title_aliases": True,
    "reject_clearance": False, "reject_no_sponsorship": False, "reject_on_site": False,
    "citizenship_jobs": "",  # "show" or "skip"; empty: never chosen, the same as "show"
    # What you say about yourself. Empty means not said, never "no" (eligibility.py).
    "eligibility": {"citizen_of": [], "resident_of": [], "authorized_in": [], "citizenship_complete": False, "authorized_complete": False},
    "years_experience": 0, "years_over_ok": 1, "too_many_years": "skip",
    # 2. Where
    "locations_exclude": ["India", "Bengaluru", "Bangalore", "Hyderabad", "Pune", "Chennai",
                          "Gurugram", "Gurgaon", "Noida", "Mumbai", "Delhi"],
    "regions": [
        {"name": "Canada - BC", "color": "C6EFCE",
         "match": ["British Columbia", "BC", "Vancouver", "Burnaby", "Victoria", "Kelowna"]},
        {"name": "Canada - Ontario", "color": "DDEBF7",
         "match": ["Ontario", "ON", "Toronto", "Ottawa", "Waterloo", "Kitchener", "Mississauga",
                   "Brampton", "Markham", "Guelph"]},
        {"name": "Canada - Other/Remote", "color": "D9F2F2",
         "match": ["Canada", "Canadian", "Montreal", "Montréal", "Calgary", "Edmonton", "Halifax",
                   "Winnipeg", "Quebec"]},
        {"name": "California", "color": "FCE4D6",
         "match": ["California", "CA", "San Francisco", "SF", "Bay Area", "Los Angeles", "San Jose",
                   "San Diego", "Palo Alto", "Mountain View", "Menlo Park", "Sunnyvale",
                   "Santa Clara", "Redwood City", "Oakland", "Santa Monica", "Irvine", "Cupertino"]},
        {"name": "Seattle", "color": "E4DFEC", "match": ["Seattle", "Bellevue", "Redmond", "Kirkland"]},
        {"name": "Remote - North America", "color": "FFF2CC", "match": ["North America", "Americas"]},
    ],
    # 3. Web search for new companies
    "search": {
        "enabled": True, "provider": "serper", "runs_per_day": 2, "look_back": "day",
        "sites": ["ashby", "greenhouse", "lever"],
        "titles": ["Software Engineer", "Software Developer", "Web Developer"],
        "places": ["Toronto", "Vancouver", "Ottawa", "Canada"],
        "skip_words": [],
        "pages_per_query": 3, "all_results": False, "monthly_query_limit": 1000, "new_companies": "watch",
        "country": "", "career_page_lookups_per_run": 50,
        "same_titles_as_jobs": True, "built_queries": True, "my_queries": [], "skipped_queries": [],
        "manual_checks": [],
        "sites_per_search": 2, "remove_weak_searches": True, "judge_after_runs": 6,
    },
    # 3b. Companies from open lists of job boards
    "explore": {"enabled": True, "boards_per_run": 1000, "recheck_days": 60},
    # 3c. What your resume says you know
    "resume": {"skills": [], "min_skills": 2, "gap_list_beta": False},
    # 3d. Putting the best matches first
    "ranking": {
        "enabled": True,
        "good_title_words": ["Frontend", "Front End", "Front-End", "Full Stack", "Full-Stack", "Fullstack", "Web",
                             "UI", "UX", "Design Systems", "Design System", "React", "Product Engineer"],
        "poor_title_words": ["Backend", "Back End", "Back-End", "Infrastructure", "Platform", "Data", "Machine Learning",
                             "ML", "Security", "DevOps", "SRE", "Site Reliability", "Embedded", "Firmware",
                             "Hardware", "Silicon", "ASIC", "Physical Design", "Mechanical", "Kernel", "Compiler",
                             "Java", "Mobile", "iOS", "Android"],
        "prefer_words": ["React", "TypeScript", "Next.js", "JavaScript", "Design System", "Accessibility", "CSS",
                         "Figma", "C#", ".NET", "ASP.NET", "Node.js"],
        "senior": "lower", "learn_from_choices": True,
    },
    # 4. Companies' own careers websites
    "career_sites": {"enabled": True, "max_new_pages_per_site": 15},
    # 5. Tracker and timing
    "excel_file": "job_tracker.xlsx",
    "companies_file": "my_companies.csv",
    "desktop_notifications": True,
    "since_last_check_by_default": False,
    "interval_minutes": 30,
    "check_all_every_run": True,
    "retry_board_search_hours": 24,
    # 7. Recruiter outreach (outreach.py)
    "outreach": {
        "resume": "resume.pdf", "tailored_resumes_folder": "resumes", "about_me": "about_me.md",
        "contacts_per_company": 2, "departments": ["hr", "it", "management", "executive"],
        "verify_emails": True, "monthly_hunter_credit_limit": 50, "find_after_runs": False, "follow_up_after_days": 5,
        "imap_server": "imap.gmail.com", "drafts_folder": "[Gmail]/Drafts", "model": "claude-sonnet-5-5",
    },
    # 8. Automatic runs while the desktop app is open (or in the tray)
    "schedule": {"enabled": True, "times": ["08:00", "12:00", "16:00", "20:00"], "keep_in_tray": False},
    # 9. AI: fit scores and tailored resumes (active provider's API key under Settings → Connections)
    "ai": {"active_ai": "anthropic", "score_new_matches": True, "monthly_limit": 300, "model": "claude-sonnet-5-5",
           "ollama_base": "http://127.0.0.1:11434/v1",
           "resume_tex": "resume.tex", "resume_rules": "resume_rules.md"},
    # 10. Phone alerts for new matches (ntfy.sh)
    "alerts": {"ntfy_server": "https://ntfy.sh", "companies_added": True},
    # 6. Advanced
    "postings_db": "postings.db",
    "all_postings_csv": "all_postings.csv",
    "all_postings_hours": 24,
    "keep_postings_days": 5,
    "open_text_budget_mib": 64,
    "onsite_cities": [], "remote_regions": [],
    "request_delay_seconds": 0,
    "host_min_interval_seconds": {},
    "website_seconds_between_requests": 1.0,
    "rate_limit_backoff_seconds": 30,
    "parallel_requests": 8,
    "recheck_not_found_days": 14,
    "max_detections_per_run": 40,
    "max_detail_requests_per_board": 25,
    "search_terms": ["software engineer", "software developer", "frontend", "full stack", "web developer"],
    "max_pages_per_search": 10,
    "unsorted_scan_pages": 25,
    "first_check_lookback_hours": 24,
    "check_overlap_minutes": 15,
    "companies": [],
}

# Where each config.toml setting lands. A tuple means a setting inside a group.
CONFIG_LAYOUT = {
    "jobs": {"titles": "titles_include", "skip_titles": "titles_exclude",
             "must_mention": "stack_keywords", "max_age_hours": "max_posted_age_hours",
             "years_experience": "years_experience", "years_over_ok": "years_over_ok",
             "too_many_years": "too_many_years", "title_aliases": "title_aliases",
             "citizenship_jobs": "citizenship_jobs", "reject_clearance": "reject_clearance", "reject_no_sponsorship": "reject_no_sponsorship",
             "reject_on_site": "reject_on_site"},
    "places": {"onsite_cities": "onsite_cities", "remote_regions": "remote_regions", "skip": "locations_exclude", "region": "regions"},
    "search": {k: ("search", k) for k in DEFAULTS["search"]},
    "explore": {k: ("explore", k) for k in DEFAULTS["explore"]},
    "resume": {k: ("resume", k) for k in DEFAULTS["resume"]},
    "eligibility": {k: ("eligibility", k) for k in DEFAULTS["eligibility"]},
    "ranking": {k: ("ranking", k) for k in DEFAULTS["ranking"]},
    "career_sites": {"enabled": ("career_sites", "enabled"),
                     "new_pages_per_site_per_run": ("career_sites", "max_new_pages_per_site")},
    "tracker": {"tracker_file": "excel_file", "companies_file": "companies_file",
                "desktop_notifications": "desktop_notifications",
                "since_last_check_by_default": "since_last_check_by_default",
                "check_every_minutes": "interval_minutes",
                "check_all_companies_every_run": "check_all_every_run",
                "retry_board_search_hours": "retry_board_search_hours"},
    "outreach": {k: ("outreach", k) for k in DEFAULTS["outreach"]},
    "schedule": {k: ("schedule", k) for k in DEFAULTS["schedule"]},
    "ai": {k: ("ai", k) for k in DEFAULTS["ai"]},
    "alerts": {k: ("alerts", k) for k in DEFAULTS["alerts"]},
    "advanced": {"open_text_budget_mib": "open_text_budget_mib", "parallel_requests": "parallel_requests",
                 "recheck_not_found_days": "recheck_not_found_days",
                 "max_detections_per_run": "max_detections_per_run",
                 "max_detail_requests_per_board": "max_detail_requests_per_board",
                 "rate_limit_backoff_seconds": "rate_limit_backoff_seconds",
                 "first_check_lookback_hours": "first_check_lookback_hours",
                 "check_overlap_minutes": "check_overlap_minutes",
                 "workday_search_terms": "search_terms",
                 "max_pages_per_search": "max_pages_per_search",
                 "unsorted_scan_pages": "unsorted_scan_pages",
                 "extra_companies": "companies",
                 "request_delay_seconds": "request_delay_seconds",
                 "site_seconds_between_requests": "host_min_interval_seconds",
                 "website_seconds_between_requests": "website_seconds_between_requests",
                 "postings_db": "postings_db", "all_postings_csv": "all_postings_csv",
                 "all_postings_hours": "all_postings_hours", "keep_postings_days": "keep_postings_days"},
}


class ConfigError(Exception):
    """A setting the script cannot use. The message says what to fix."""


def _coerce(value, default, where):
    """Accept the forgiving forms people type: a single word where a list is expected,
    "yes"/"no" for true/false, "24" for 24."""
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if str(value).strip().lower() in ("yes", "y", "true", "on", "1"):
            return True
        if str(value).strip().lower() in ("no", "n", "false", "off", "0"):
            return False
        raise ConfigError(f"{where} should be true or false, not {value!r}")
    if isinstance(default, (int, float)) and not isinstance(default, bool):
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ConfigError(f"{where} should be a number, not {value!r}") from None
        return int(number) if isinstance(default, int) and number.is_integer() else number
    if isinstance(default, list):
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            raise ConfigError(f"{where} should be a list in [square brackets]")
        return value
    if isinstance(default, str):
        return str(value)
    return value


def _check_regions(regions, where):
    out = []
    for i, r in enumerate(regions, start=1):
        if not isinstance(r, dict) or not r.get("name") or not r.get("match"):
            raise ConfigError(f"{where} entry {i} needs a name and a match list")
        match = r["match"] if isinstance(r["match"], list) else [r["match"]]
        out.append({"name": str(r["name"]), "color": str(r.get("color") or "").lstrip("#") or None,
                    "match": [str(m) for m in match]})
    return out


def _from_toml(doc):
    """Turn the friendly config.toml layout into the settings the script uses."""
    cfg = json.loads(json.dumps(DEFAULTS))  # deep copy
    unknown = []
    for section, values in doc.items():
        layout = CONFIG_LAYOUT.get(section)
        if layout is None or not isinstance(values, dict):
            unknown.append(f"[{section}]")
            continue
        for key, value in values.items():
            target = layout.get(key)
            if target is None:
                unknown.append(f"{key} in [{section}]")
                continue
            where = f"{key} in [{section}]"
            if isinstance(target, tuple):
                group, name = target
                cfg[group][name] = _coerce(value, DEFAULTS[group][name], where)
            elif target == "regions":
                cfg["regions"] = _check_regions(value if isinstance(value, list) else [value],
                                                "[[places.region]]")
            elif target == "host_min_interval_seconds":
                if not isinstance(value, dict):
                    raise ConfigError(f"{where} should look like {{ \"workable.com\" = 2.0 }}")
                cfg[target] = value
            else:
                cfg[target] = _coerce(value, DEFAULTS[target], where)
    if "must_mention" in (doc.get("jobs") or {}):
        cfg["require_stack_match"] = bool(cfg["stack_keywords"])
    return cfg, unknown


def _from_json(doc):
    """The older flat config.json still works."""
    cfg = json.loads(json.dumps(DEFAULTS))
    for key, value in doc.items():
        if key in ("search", "career_sites", "outreach", "explore", "ranking") and isinstance(value, dict):
            cfg[key].update(value)
        else:
            cfg[key] = value
    cfg["regions"] = _check_regions(cfg["regions"], "regions")
    return cfg


_config_notice_shown = False


def config_from_text(text):
    """Settings from config.toml text, checked. Returns (cfg, unknown settings)."""
    if tomllib is None:
        raise ConfigError("Reading settings needs Python 3.11 or newer, or run: pip install tomli")
    try:
        doc = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{CONFIG_PATH.name} has a typo: {exc}. Check that text is in \"quotes\" "
                          "and list items are separated by commas.") from None
    cfg, unknown = _from_toml(doc)
    return _checked(cfg), unknown


# ----------------------------------------------------------------- your own copies
_copies_checked = False
_COMPANIES_LINE = re.compile(r'^(\s*companies_file\s*=\s*)"([^"]*)"', re.M)


def find_git():
    """git, from PATH or from GitHub Desktop's own copy. None if neither is there."""
    found = shutil.which("git")
    if found or sys.platform != "win32":
        return found
    desktop = sorted(Path(os.environ.get("LOCALAPPDATA", "")).glob("GitHubDesktop/app-*/resources/app/git/cmd/git.exe"))
    return str(desktop[-1]) if desktop else None


def _git(home, *args):
    git = find_git()
    if not git:
        return None
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        return subprocess.run([git, "-C", str(home), *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=30, env=env,
                              creationflags=0x08000000 if sys.platform == "win32" else 0)  # no console window
    except (OSError, subprocess.SubprocessError):
        return None


def tracked_by_git(home, name):
    """True when name is a file git tracks here, i.e. a shared file in a clone of the repository.
    A clone whose git can't be found counts its config.toml and companies.csv as shared too."""
    if not (home / ".git").exists():
        return False
    r = _git(home, "ls-files", "--error-unmatch", "--", name)
    return True if r is None else r.returncode == 0


CONFLICT_MARKERS = re.compile(r"^(<{7}|={7}|>{7})( |$)", re.M)


def _usable(path):
    """path, unless it is missing or still has git's conflict markers in it from an unfinished pull."""
    if not path.exists():
        return None
    if CONFLICT_MARKERS.search(path.read_text(encoding="utf-8-sig", errors="replace")):
        log.warning("%s has unresolved git conflict markers, so Pathfinder starts your copy from the "
                    "shared defaults instead. To finish the pull: git checkout --theirs %s", path.name, path.name)
        return None
    return path


def make_my_copies(home=None):
    """Your settings live in my_settings.toml and your company list in my_companies.csv. Pathfinder
    only ever writes these two, and git ignores them, so your changes never reach anyone else and
    updating Pathfinder never clashes with them. The first time, they start as copies of
    config.toml and companies.csv, edits included; in a clone of the repository those two then go
    back to the shared versions, so `git pull` brings new defaults without conflicts.
    When the shared company list has a newer verified career page, those career fields are copied
    onto the matching rows in my_companies.csv. Companies you added, and whether you watch each
    one, stay as they are."""
    global _copies_checked
    home = Path(home or BASE)
    if _copies_checked and home == BASE and (home / MY_SETTINGS).exists():
        refresh_shared_companies(home)
        return []  # (checked again while yours is missing, so fixing a broken shared file is picked up)
    if home == BASE:
        _copies_checked = True
    mine, shared_cfg = home / MY_SETTINGS, home / "config.toml"
    in_clone = (home / ".git").exists()
    made = []
    point_at_mine = (lambda text: _COMPANIES_LINE.sub(lambda m: f'{m.group(1)}"{MY_COMPANIES}"', text, count=1))
    if not mine.exists():
        source = _usable(shared_cfg) or _usable(defaults_dir() / "config.toml")
        if source is None:
            return made
        text = source.read_text(encoding="utf-8-sig")
        named = _COMPANIES_LINE.search(text)
        mine.write_text(point_at_mine(text), encoding="utf-8")
        made.append("config.toml")
        list_source = home / (named.group(2) if named else "companies.csv")  # your list until now
    else:
        text = mine.read_text(encoding="utf-8-sig")
        named = _COMPANIES_LINE.search(text)
        list_name = named.group(2) if named else MY_COMPANIES
        if list_name == "companies.csv" and in_clone and tracked_by_git(home, "companies.csv"):
            mine.write_text(point_at_mine(text), encoding="utf-8")  # still pointing at the shared list
            list_source = home / "companies.csv"
        elif list_name == MY_COMPANIES:
            list_source = home / "companies.csv"  # used only if my_companies.csv is missing
        else:
            list_source = None  # a list file of your own: left as it is
    my_list = home / MY_COMPANIES
    if list_source is not None and not my_list.exists():
        source = _usable(list_source) or _usable(defaults_dir() / "companies.csv")
        if source is not None:
            shutil.copy2(source, my_list)
            made.append("companies.csv")
    if not made:
        refresh_shared_companies(home)
        return made
    log.info("Your settings are now in %s and your company list in %s. Only these two change from now on, "
             "and git ignores them, so updating Pathfinder never clashes with your edits.", MY_SETTINGS, MY_COMPANIES)
    if in_clone:
        for name in ("config.toml", "companies.csv"):
            if tracked_by_git(home, name):
                _git(home, "checkout", "--", name)  # back to the shared version; yours is copied
    elif home != SOURCE_DIR:
        for name in ("config.toml", "companies.csv"):  # an installed copy's old files, now replaced
            old = home / name
            if old.exists() and not (home / f"{name}.old").exists():
                old.rename(home / f"{name}.old")
    refresh_shared_companies(home)
    return made


LINK_SET_BY = "link_set_by"  # "you" on a row whose board, slug or careers page you changed in the app

# The companies whose row was corrected after v1.10.0, each with every other link that the shared list ever had for it. A
# copy from before the mark above may hold a link that someone fixed by hand, and its scans dated it again. That link must
# stay, and these must not. When you correct a row in companies.csv, add it here (tests/test_company_edits.py checks).
EARLIER_LINKS = {
    "angi": (),
    "aurora": ("auto:aurorainnovation", "workable:aurora-3"),
    "chard / nanotech security": (),
    "cloudhead games": ("https://www.cloudheadgames.com",),
    "d-wave": ("auto:dwave", "https://www.dwavequantum.com/company/careers"),
    "d-wave quantum": ("https://www.dwavequantum.com/company/careers",),
    "damon motors": (),
    "dropbox": (),
    "ebay": ("https://jobs.ebayinc.com",),
    "ecoation": (),
    "eli lilly": (),
    "epam canada": ("https://www.epam.com/careers",),
    "gitlab": (),
    "globant": ("https://www.globant.com/careers",),
    "heap / contentsquare": (),
    "icims": (),
    "iugo mobile entertainment": ("https://www.iugome.com/careers",),
    "lighthouse labs": (),
    "medallia": ("https://www.medallia.com/careers",),
    "oscar health": ("https://www.hioscar.com/careers",),
    "prodigy education": ("auto:prodigy", "https://apply.workable.com/prodigy", "workable:prodigy"),
    "qualcomm": ("workday:qualcomm",),
    "robinhood": (),
    "schneider electric na": ("https://www.se.com/us/en/about-us/careers",),
    "shoebox": (),
    "timbre games": ("https://timbregames.com/careers",),
    "ubisoft": (),
    "untether ai": ("auto:untether",),
}


def _links(row):
    """The job board and the web address on a row, in a form that can be compared."""
    board, slug, page = ((row.get(name) or "").strip().lower() for name in ("board", "slug", "careers_url"))
    return {f"{board}:{slug}" if slug else "", page.rstrip("/") if page.startswith("http") else ""} - {""}


def _link_is_yours(row, shared):
    """Whether this company's link comes from this computer, so the shared one must not replace it: you changed it, or a
    scan here found it. Changing a link clears its verified date, and the next scan that reads it dates it again."""
    if (row.get(LINK_SET_BY) or "").strip() == "you":
        return True
    if not (row.get("verified") or "").strip():
        mine, theirs = ([(r.get(k) or "").strip().lower() for k in ("board", "slug", "careers_url")] for r in (row, shared))
        return bool(mine[1] or mine[2]) and mine != theirs
    if (row.get("status") or "").strip() == "not_found":
        return False  # it doesn't work here either, and nothing says who set it
    earlier = EARLIER_LINKS.get((shared.get("company") or "").strip().lower())
    return earlier is not None and bool(_links(row) - _links(shared) - set(earlier))


def refresh_shared_companies(home=None):
    """Copy newer shared career-page fields into my_companies.csv.

    Companies you added yourself stay. Whether you watch a company, and your own
    priority or region, stay as they are. A row is updated only when the shared
    list has a newer verified date, and never when its link comes from you.
    """
    import csv
    home = Path(home or BASE)
    shared_path, mine_path = home / "companies.csv", home / MY_COMPANIES
    if not shared_path.exists() or not mine_path.exists():
        return 0
    with shared_path.open(encoding="utf-8-sig", newline="") as f:
        shared_rows = list(csv.DictReader(f))
    with mine_path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        mine_rows = list(reader)
    if not fields or not any((name or "").strip().lower() == "company" for name in fields):
        return 0
    shared = {(row.get("company") or "").strip().lower(): row
              for row in shared_rows if (row.get("company") or "").strip()}
    copy_fields = [name for name in ("board", "slug", "careers_url", "ats", "status", "verified")
                   if name in fields]
    changed = 0
    for row in mine_rows:
        other = shared.get((row.get("company") or "").strip().lower())
        if not other:
            continue
        shared_verified = (other.get("verified") or "").strip()
        mine_verified = (row.get("verified") or "").strip()
        if not shared_verified or shared_verified <= mine_verified:
            continue
        if _link_is_yours(row, other):
            continue
        before = tuple((row.get(name) or "") for name in copy_fields)
        if "allow_public" in fields and (row.get("careers_url") or "") != (other.get("careers_url") or ""):
            row["allow_public"] = ""  # your OK was for the old address
        for name in copy_fields:
            row[name] = other.get(name) or ""
        if "domain" in fields and not (row.get("domain") or "").strip() and (other.get("domain") or "").strip():
            row["domain"] = other.get("domain") or ""
        if tuple((row.get(name) or "") for name in copy_fields) != before:
            changed += 1
    if not changed:
        return 0
    tmp = mine_path.with_suffix(".saving.csv")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(mine_rows)
    replace_file(tmp, mine_path)
    log.info("Updated career pages for %d companies in %s from the shared list.", changed, MY_COMPANIES)
    return changed


_edits_checked = False


def _shared_at_head(home, name):
    """The shared file as git last had it (the version your edits were made on), or None."""
    r = _git(home, "show", f"HEAD:{name}")
    return r.stdout if r is not None and r.returncode == 0 else None


def _differs(home, name):
    r = _git(home, "diff", "--quiet", "HEAD", "--", name)
    return r is not None and r.returncode == 1


def _published(home, name):
    """Whether this copy of a shared file is one git already has, from another version of Pathfinder:
    nothing in it was typed by you."""
    here = _git(home, "hash-object", "--", name)
    past = _git(home, "log", "--all", "--no-abbrev", "--raw", "--format=", "--", name)
    if not here or not past or here.returncode or past.returncode:
        return False
    return here.stdout.strip() in past.stdout.split()


def keep_shared_file_edits(home=None, force=False):
    """Run by an update, just before it puts the shared files back to git's version: edits typed
    straight into config.toml or companies.csv are moved into yours, my_settings.toml and
    my_companies.csv. Before, an update put the shared files back and those edits were lost; now
    nothing you typed is thrown away. It never runs on its own at startup, so editing the shared
    defaults while working on Pathfinder is left alone.
    Only settings you changed move across, so anything you changed in the app since stays. A copy of
    the edited file is kept as config.toml.your-edits (companies.csv.your-edits) as well.
    Returns the names of the shared files whose edits were moved."""
    global _edits_checked
    home = Path(home or BASE)
    if home == BASE and not force:
        if _edits_checked:
            return []
        _edits_checked = True
    if not (home / ".git").exists():
        return []
    moved = []
    for name in ("config.toml", "companies.csv"):
        if tracked_by_git(home, name) and _differs(home, name) and _published(home, name):
            _git(home, "checkout", "--", name)
    if (home / MY_SETTINGS).exists() and tracked_by_git(home, "config.toml") and _differs(home, "config.toml"):
        if _move_settings_edits(home):
            moved.append("config.toml")
    if (home / MY_COMPANIES).exists() and tracked_by_git(home, "companies.csv") and _differs(home, "companies.csv"):
        if _move_company_edits(home):
            moved.append("companies.csv")
    return moved


def _keep_copy_and_reset(home, name):
    shutil.copy2(home / name, home / f"{name}.your-edits")
    _git(home, "checkout", "--", name)


def _move_settings_edits(home):
    import tomlkit
    from . import settings as settings_mod
    shared, edited = _shared_at_head(home, "config.toml"), (home / "config.toml").read_text(encoding="utf-8-sig")
    if shared is None:
        return False
    if CONFLICT_MARKERS.search(edited):
        # a half-finished merge can't be read, so keep it whole for you to copy from
        _keep_copy_and_reset(home, "config.toml")
        log.warning("config.toml had an unfinished git merge in it, so its settings couldn't be moved into %s. "
                    "It's kept as config.toml.your-edits; copy any values you need from it in Settings.", MY_SETTINGS)
        return True
    try:
        before, after = tomllib.loads(shared), tomllib.loads(edited)
    except tomllib.TOMLDecodeError as exc:
        _keep_copy_and_reset(home, "config.toml")
        log.warning("config.toml couldn't be read (%s), so it's kept as config.toml.your-edits and put back.", exc)
        return True
    kinds = {s: {k for k, _kind, _ in fields} for s, fields in settings_mod.FIELDS.items()}
    known, other = {}, {}
    for section, values in after.items():
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            if before.get(section, {}).get(key) == value:
                continue  # unchanged from the shared file
            if key in kinds.get(section, ()):
                if section == "places" and key == "region":
                    value = [{"name": r.get("name", ""), "color": r.get("color", ""), "match": r.get("match", [])}
                             for r in value]
                known.setdefault(section, {})[key] = value
            else:
                other.setdefault(section, {})[key] = value
    if not known and not other:
        _git(home, "checkout", "--", "config.toml")  # only spacing or notes changed
        return False
    mine = home / MY_SETTINGS
    text = mine.read_text(encoding="utf-8-sig")
    text, _cfg = settings_mod.apply_changes(text, known)
    doc = tomlkit.parse(text)
    for section, values in other.items():
        table = doc.get(section)
        if table is None:
            table = tomlkit.table()
            doc.add(section, table)
        for key, value in values.items():
            table[key] = value
    text = tomlkit.dumps(doc)
    config_from_text(text)  # still loads, or this raises and nothing changes
    tmp = mine.with_suffix(".saving.toml")
    tmp.write_text(text, encoding="utf-8")
    replace_file(tmp, mine)
    _keep_copy_and_reset(home, "config.toml")
    changed = [f"{s}.{k}" for part in (known, other) for s, vals in part.items() for k in vals]
    log.info("You had changed config.toml (the shared settings). Pathfinder moved those changes into %s, "
             "which is the file it reads, and put config.toml back: %s. A copy of your edited file is "
             "config.toml.your-edits.", MY_SETTINGS, ", ".join(changed))
    return True


def _move_company_edits(home):
    import csv
    import io
    shared = _shared_at_head(home, "companies.csv")
    edited_path, mine = home / "companies.csv", home / MY_COMPANIES
    if shared is None or CONFLICT_MARKERS.search(edited_path.read_text(encoding="utf-8-sig", errors="replace")):
        _keep_copy_and_reset(home, "companies.csv")
        return True
    before = {tuple(r) for r in csv.reader(io.StringIO(shared))}
    with edited_path.open(encoding="utf-8-sig", newline="") as f:
        edited = list(csv.reader(f))
    with mine.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not edited or not rows:
        _keep_copy_and_reset(home, "companies.csv")
        return True
    head, my_head = edited[0], rows[0]
    if "company" not in head or "company" not in my_head:
        _keep_copy_and_reset(home, "companies.csv")
        return True
    at, my_at = head.index("company"), my_head.index("company")
    where = {r[my_at].strip().lower(): i for i, r in enumerate(rows[1:], 1) if len(r) > my_at}
    added = 0
    for r in edited[1:]:
        if tuple(r) in before or len(r) <= at or not r[at].strip():
            continue  # unchanged, or empty
        row = [r[head.index(c)] if c in head and head.index(c) < len(r) else "" for c in my_head]
        i = where.get(r[at].strip().lower())
        if i is None:
            rows.append(row)
            where[r[at].strip().lower()] = len(rows) - 1
        else:
            rows[i] = row
        added += 1
    if added:
        tmp = mine.with_suffix(".saving.csv")
        with tmp.open("w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        replace_file(tmp, mine)
        log.info("You had changed companies.csv (the shared list). Pathfinder moved %d compan%s into %s and put "
                 "companies.csv back. A copy of your edited file is companies.csv.your-edits.",
                 added, "y" if added == 1 else "ies", MY_COMPANIES)
    _keep_copy_and_reset(home, "companies.csv")
    return True


MERGE_HELP = ("{name} has an unfinished git merge in it (lines starting with <<<<<<<, ======= or >>>>>>>), so "
              "Pathfinder can't tell which settings are yours and won't guess. Open {name} in the Pathfinder "
              "folder, keep your own version of each marked part, delete the marker lines and save. Pathfinder "
              "picks it up within a few seconds.")


def load_config():
    """Read your settings (or the older config.json). Raises ConfigError with a readable reason.
    A settings file left half-merged by git stops here with how to fix it: before, Pathfinder quietly
    used the defaults instead, and people lost their settings without knowing why."""
    global _config_notice_shown
    make_my_copies()
    shared = BASE / "config.toml"
    if not CONFIG_PATH.exists() and shared.exists() and \
            CONFLICT_MARKERS.search(shared.read_text(encoding="utf-8-sig", errors="replace")):
        raise ConfigError(MERGE_HELP.format(name="config.toml"))
    if CONFIG_PATH.exists():
        text = CONFIG_PATH.read_text(encoding="utf-8-sig")
        if CONFLICT_MARKERS.search(text):
            raise ConfigError(MERGE_HELP.format(name=CONFIG_PATH.name))
        cfg, unknown = config_from_text(text)
        for item in unknown:
            log.warning("%s: ignored unknown setting %s (check the spelling).", CONFIG_PATH.name, item)
        if LEGACY_CONFIG_PATH.exists() and not _config_notice_shown:
            log.info("Using %s. config.json is no longer read and can be deleted.", CONFIG_PATH.name)
        _config_notice_shown = True
    elif LEGACY_CONFIG_PATH.exists():
        try:
            cfg = _from_json(json.loads(LEGACY_CONFIG_PATH.read_text(encoding="utf-8-sig")))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"config.json is not valid JSON: {exc}") from None
    else:
        log.info("No %s found; using the built-in defaults.", CONFIG_PATH.name)
        cfg = json.loads(json.dumps(DEFAULTS))
    return _checked(cfg)


def _checked(cfg):
    budget = cfg.get("open_text_budget_mib", 64)
    if type(budget) is not int or not 0 <= budget <= 65536:
        raise ConfigError("open_text_budget_mib must be a whole number between 0 and 65536 (0 means unlimited).")
    s = cfg["search"]
    s["provider"] = s["provider"].strip().lower()
    s["look_back"] = s["look_back"].strip().lower()
    s["new_companies"] = s["new_companies"].strip().lower()
    if s["provider"] not in SEARCH_KEYS:
        raise ConfigError(f"provider in [search] should be one of {', '.join(SEARCH_KEYS)}, "
                          f"not {s['provider']!r}")
    if s["look_back"] not in LOOK_BACK:
        raise ConfigError(f"look_back in [search] should be day, week or month, not {s['look_back']!r}")
    if s["new_companies"] not in ("watch", "review"):
        raise ConfigError("new_companies in [search] should be \"watch\" or \"review\"")
    s["manual_checks"] = manual_check_list(s.get("manual_checks") or [])
    bad_times = [t for t in cfg["schedule"]["times"] if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", str(t).strip())]
    if bad_times:
        raise ConfigError(f"times in [schedule] should look like 08:00 or 17:30, not {', '.join(map(str, bad_times))}")
    cfg["schedule"]["times"] = sorted({f"{int(t.split(':')[0]):02d}:{t.split(':')[1]}" for t in cfg["schedule"]["times"]})
    bad_sites = [x for x in s["sites"] if x.lower() not in SEARCH_SITES]
    if bad_sites:
        raise ConfigError(f"sites in [search] can only use {', '.join(SEARCH_SITES)}; "
                          f"not {', '.join(bad_sites)}")
    return cfg


def load_env(path=ENV_PATH):
    """Load API keys: real environment variables win, then the password store the desktop app
    saves to (Windows Credential Manager or the macOS Keychain), then KEY=value lines in .env.
    Also accepts the .env.txt name Notepad tends to save, and UTF-16 files from PowerShell."""
    from .keys import load_keys
    if not path.exists() and path.with_name(path.name + ".txt").exists():
        path = path.with_name(path.name + ".txt")
    values = {}
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        load_keys(values)
        return
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            values[key] = value
    load_keys(values)


def describe_config(cfg):
    """Plain-English summary for --show-config."""
    s, c = cfg["search"], cfg["career_sites"]
    lines = ["A posting is added to your tracker when ALL of these are true:",
             f"  - the title contains one of: {', '.join(cfg['titles_include'])}"]
    if cfg.get("title_aliases", True):
        lines.append("    (SWE, SDE, Web Engineer, UI Developer and Front-End count as those titles)")
    if cfg["titles_exclude"]:
        lines.append(f"  - the title does not contain: {', '.join(cfg['titles_exclude'])}")
    if not any(t.lower() in ("senior", "sr", "sr.", "lead") for t in cfg["titles_exclude"]):
        lines.append("    (Senior and Lead roles are kept)")
    if cfg["require_stack_match"] and cfg["stack_keywords"]:
        lines.append(f"  - the description mentions one of: {', '.join(cfg['stack_keywords'])}")
    else:
        lines.append("  - any tech stack (no keyword check)")
    if cfg["resume"]["skills"] and cfg["resume"]["min_skills"] > 0:
        lines.append(f"  - the description mentions at least {cfg['resume']['min_skills']:g} of your resume's skills: "
                     + ", ".join(cfg["resume"]["skills"]))
    lines.append("  - the location is in one of your regions:")
    for r in cfg["regions"]:
        lines.append(f"      {r['name']}: {', '.join(r['match'])}")
    if cfg["regions"]:
        lines.append("    Remote, Anywhere, and Work from home count, because you can work from those places")
    if cfg["locations_exclude"]:
        lines.append(f"    and not only in: {', '.join(cfg['locations_exclude'])}")
    lines.append(f"  - it was posted within the last {cfg['max_posted_age_hours']:g} hours")
    if cfg.get("years_experience"):
        most = cfg["years_experience"] + (cfg.get("years_over_ok") or 0)
        lines.append(f"  - it asks for at most {most:g} years of experience (you have {cfg['years_experience']:g})"
                     + ("" if cfg.get("too_many_years", "skip") == "skip" else "; ones asking more are kept and marked"))
    lines.append("")
    key_name = SEARCH_KEYS[s["provider"]]
    has_key = bool(os.environ.get(key_name))
    if s["enabled"]:
        searches = search_queries(cfg)
        per_run = most_queries(s, len(searches))
        lines.append(f"New-company search: ON, {s['runs_per_day']:g} times a day through {s['provider']} "
                     f"({key_name} {'found' if has_key else 'MISSING'}).")
        if not has_key:
            lines.append(f"  Put this line in {ENV_PATH}:  {key_name}=your-key")
        lines.append(f"  Up to {per_run} queries per search, at most {s['monthly_query_limit']} a month. "
                     f"Looks back one {s['look_back']}.")
        for q in searches:
            lines.append("  " + q["query"] + ("   (yours)" if q["mine"] else ""))
        if not searches:
            lines.append("  No searches to run: pick at least one job site, or add searches of your own.")
        lines.append("  New companies are " + ("watched right away." if s["new_companies"] == "watch"
                                               else "added with enabled = no for you to review."))
    else:
        lines.append("New-company search: OFF (turn it on with enabled = true under [search]).")
    lines.append(f"Company careers websites: {'ON' if c['enabled'] else 'OFF'}"
                 + (f", up to {c['max_new_pages_per_site']} new job pages per site per run."
                    if c["enabled"] else "."))
    a, al = cfg.get("ai", DEFAULTS["ai"]), cfg.get("alerts", DEFAULTS["alerts"])
    lines.append(f"Claude fit scores for new matches: {'ON' if a['score_new_matches'] else 'OFF'}"
                 + (f", at most {a['monthly_limit']} Claude requests a month." if a["monthly_limit"] else ".")
                 + ("" if os.environ.get("ANTHROPIC_API_KEY") else " (No Anthropic key yet, so nothing is sent.)"))
    lines.append("Phone alerts: " + ("ON (ntfy topic saved with your keys)." if os.environ.get("NTFY_TOPIC") else
                                     "OFF. Save an ntfy topic in Settings, under Runs and alerts, to get them."))
    lines.append(f"Tracker: {cfg['excel_file']}   Companies list: {cfg['companies_file']}")
    return "\n".join(lines)


SEARCH_NAMES = {"serper": "Serper", "brave": "Brave Search", "serpapi": "SerpApi"}
LOOK_BACK_WORDS = {"day": "the last day", "week": "the last week", "month": "the last month", "any": "any time"}


def _times(count):
    count = int(count) if float(count).is_integer() else count
    return {1: "once", 2: "twice"}.get(count, f"{count:g} times")


def summarize_config(cfg):
    """The same summary as describe_config, as data the app lays out: the checks a posting must pass,
    how new companies are found, and the extras that are on or off."""
    checks = [{"id": "titles", "label": "Title has one of", "words": list(cfg["titles_include"]),
               "note": "SWE, SDE, Web Engineer, UI Developer and Front-End count as those titles."
               if cfg.get("title_aliases", True) else ""}]
    keeps_senior = not any(t.lower() in ("senior", "sr", "sr.", "lead") for t in cfg["titles_exclude"])
    if cfg["titles_exclude"]:
        checks.append({"id": "skip_titles", "label": "Title doesn't have", "words": list(cfg["titles_exclude"]),
                       "note": "Senior and Lead roles are kept." if keeps_senior else ""})
    if cfg["require_stack_match"] and cfg["stack_keywords"]:
        checks.append({"id": "stack", "label": "Description mentions one of", "words": list(cfg["stack_keywords"])})
    else:
        checks.append({"id": "stack", "label": "Tech stack", "text": "Any stack. Descriptions aren't checked for keywords."})
    if cfg["resume"]["skills"] and cfg["resume"]["min_skills"] > 0:
        checks.append({"id": "resume", "label": f"Description mentions {cfg['resume']['min_skills']:g} or more of your resume's skills",
                       "words": list(cfg["resume"]["skills"])})
    checks.append({"id": "places", "label": "Located in",
                   "groups": [{"name": r["name"], "words": list(r["match"])} for r in cfg["regions"]],
                   "except": list(cfg["locations_exclude"]),
                   "note": "Remote, Anywhere, and Work from home count, because you can work from those places."
                   if cfg["regions"] else ""})
    hours = cfg["max_posted_age_hours"]
    checks.append({"id": "age", "label": "Posted",
                   "text": f"Within the last {hours / 24:g} days" if hours >= 48 and hours % 24 == 0
                   else f"Within the last {hours:g} hours"})
    if cfg.get("years_experience"):
        mine, extra = cfg["years_experience"], cfg.get("years_over_ok") or 0
        most = mine + extra
        stretch = f" plus {extra:g} {'year' if extra == 1 else 'years'} of stretch" if extra else ""
        flag = cfg.get("too_many_years", "skip") != "skip"
        checks.append({"id": "years", "label": "Experience",
                       "text": f"Asks for {most:g} years or fewer. You have {mine:g}{stretch}."
                       + (" Jobs asking more are kept and marked." if flag else "")})

    s, c = cfg["search"], cfg["career_sites"]
    key_name = SEARCH_KEYS[s["provider"]]
    searches = search_queries(cfg) if s["enabled"] else []
    search = {"on": bool(s["enabled"]), "provider": SEARCH_NAMES.get(s["provider"], s["provider"]),
              "key": bool(os.environ.get(key_name)), "key_name": key_name,
              "per_day": _times(s["runs_per_day"]), "searches": len(searches),
              "queries": most_queries(s, len(searches)), "monthly_limit": s["monthly_query_limit"],
              "look_back": LOOK_BACK_WORDS.get(s["look_back"], s["look_back"]),
              "watch_new": s["new_companies"] == "watch"}

    a = cfg.get("ai", DEFAULTS["ai"])
    claude_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    extras = [
        {"id": "careers", "label": "Careers websites", "on": bool(c["enabled"]),
         "text": f"Up to {c['max_new_pages_per_site']} new job pages per site a run" if c["enabled"] else "Off"},
        {"id": "claude", "label": "Claude fit scores", "on": bool(a["score_new_matches"] and claude_key),
         "text": ("Off" if not a["score_new_matches"] else "On, but no Anthropic key yet" if not claude_key
                  else f"On, up to {a['monthly_limit']:,} requests a month" if a["monthly_limit"] else "On")},
        {"id": "alerts", "label": "Phone alerts", "on": bool(os.environ.get("NTFY_TOPIC")),
         "text": "On" if os.environ.get("NTFY_TOPIC") else "Off. Make a topic under Runs and alerts to turn them on"},
    ]
    return {"checks": checks, "search": search, "extras": extras,
            "files": {"tracker": cfg["excel_file"], "companies": cfg["companies_file"]}}



# ----------------------------------------------------------------- web search constants

SEARCH_SITES = {"ashby": "jobs.ashbyhq.com", "greenhouse": "greenhouse.io", "lever": "jobs.lever.co",
                "workable": "apply.workable.com", "smartrecruiters": "jobs.smartrecruiters.com",
                "workday": "myworkdayjobs.com", "gem": "jobs.gem.com", "rippling": "ats.rippling.com",
                "breezy": "breezy.hr", "bamboohr": "bamboohr.com"}
SEARCH_KEYS = {"serper": "SERPER_API_KEY", "brave": "BRAVE_API_KEY", "serpapi": "SERPAPI_API_KEY"}
SEARCH_PAGE_SIZE = {"serper": 10, "brave": 20, "serpapi": 10}
# look_back -> (Google tbs value, Brave freshness value)
LOOK_BACK = {"day": ("qdr:d", "pd"), "week": ("qdr:w", "pw"), "month": ("qdr:m", "pm"), "any": (None, None)}
GOOGLE_SEARCH_HOSTS = frozenset(("www.google.com", "google.com"))
NOT_CAREER_SITES = ("linkedin.", "indeed.", "glassdoor.", "ziprecruiter.", "wikipedia.", "crunchbase.",
                    "builtin", "wellfound.", "angel.co", "monster.", "simplyhired.", "workopolis.",
                    "jobbank.gc.ca", "facebook.", "twitter.", "x.com", "instagram.", "youtube.",
                    "bloomberg.", "levels.fyi", "teamblind.", "comparably.", "zoominfo.", "rocketreach.",
                    "theorg.com", "welcometothejungle.", "ycombinator.com", "reddit.", "talent.com",
                    "jooble.", "careerbuilder.", "dice.com", "eluta.ca", "jobillico.", "workingnomads",
                    "remoteok", "weworkremotely")


class SearchError(Exception):
    """The search service refused or failed; the message says why."""


# Google (and Serper and SerpApi, which use it) drops every word past the 32nd without saying so. Its search box
# takes about 2,000 characters, but the words past 32 do nothing. Checked against Google on 17 December 2026:
# with made-up titles first and a real one last, the real one was found 28 words in and not 44 words in.
MAX_QUERY_WORDS = 32
BRAVE_MAX_WORDS, BRAVE_MAX_CHARACTERS = 50, 400  # past either, Brave refuses the search


def query_words(query, count_or=False):
    """Words as Google counts them: OR is free, an operator joined to its first word (intitle:"Front End",
    site:jobs.lever.co) counts with that word, and a hyphen splits a word in two."""
    words = re.sub(r'["()]', " ", query.replace(':"', ":")).split()
    if not count_or:
        words = [w for w in words if w not in ("OR", "|")]
    return sum(1 if w.lstrip("-").startswith("site:") else len(re.findall(r"(?<=\w)-(?=\w)", w)) + 1 for w in words)


def query_fits(query, provider="serper"):
    """Whether the search service reads all of it."""
    if provider == "brave":
        return len(query) <= BRAVE_MAX_CHARACTERS and query_words(query, count_or=True) <= BRAVE_MAX_WORDS
    return query_words(query) <= MAX_QUERY_WORDS


ALL_RESULTS_PAGES = 10  # with all_results on, the most pages one search reads
ALL_RESULTS_PER_RUN = 40  # and the most queries a run's searches use between them


def most_queries(s, searches):
    """The most queries one run of this many searches can use."""
    pages = int(s["pages_per_query"])
    if not s.get("all_results"):
        return searches * pages
    return max(searches * pages, min(searches * ALL_RESULTS_PAGES, ALL_RESULTS_PER_RUN))


def _words(text):
    """A title or place as the words a search matches: case, hyphens and extra spaces don't matter
    ("Front-End" and "front end" are the same search)."""
    return tuple(re.sub(r"[-_/]+", " ", str(text)).lower().split())


def distinct_terms(terms):
    """Terms with the ones a search would already cover taken out, keeping your order: exact repeats
    ("Front-End" after "Front End"), and longer ones containing a shorter one ("Senior Frontend
    Engineer" when "Frontend" is there, since a title with "Frontend" in it matches either way)."""
    kept = []
    for t in terms:
        w = _words(t)
        if w and w not in [_words(k) for k in kept]:
            kept.append(str(t).strip())
    def covered(w, by):
        return len(by) < len(w) and any(w[i:i + len(by)] == by for i in range(len(w) - len(by) + 1))
    return [t for t in kept if not any(covered(_words(t), _words(o)) for o in kept if o is not t)]


def search_titles(cfg):
    """The titles web searches look for: your job filter's titles, unless you turned that off."""
    s = cfg["search"]
    return list(cfg.get("titles_include") or []) if s.get("same_titles_as_jobs", True) else list(s["titles"])


def _title_groups(hosts, titles, places, skip_words, extra="", provider="serper"):
    """Titles split into as few groups as fit the word limit alongside these sites."""
    groups, group = [], []
    for t in titles:
        if group and not query_fits(build_query(hosts, group + [t], places, skip_words, extra), provider):
            groups.append(group)
            group = []
        group.append(t)
    groups.append(group)
    return groups


def built_searches(hosts, titles, places, skip_words, sites_per_search=2, extra="", provider="serper"):
    """As few searches as cover every job site and every title. Results only tell Pathfinder which
    companies exist (each link names its own job board), so one search can ask several sites at once:
    (site:a OR site:b). Repeated and already-covered titles and places are dropped first, then sites
    and titles are grouped so no search passes the search engine's word limit, picking the grouping
    with the fewest searches (and, when two tie, the one asking fewer sites per search, which leaves
    more room on each result page for every site). sites_per_search caps how many sites share one
    search: they share its result pages too, so six sites in one search find far fewer companies than
    six searches would. 2 is the balance between finding companies and using queries; 0 = no cap."""
    hosts = [hosts] if isinstance(hosts, str) else list(dict.fromkeys(hosts))
    titles = distinct_terms(t for t in titles if str(t).strip())
    places = distinct_terms(p for p in places if str(p).strip())
    skip = list(dict.fromkeys(str(w).strip() for w in skip_words if str(w).strip()))
    if not hosts:
        return []
    best = None
    most = len(hosts) if not sites_per_search or sites_per_search < 1 else min(int(sites_per_search), len(hosts))
    for size in range(1, most + 1):
        site_groups = [hosts[i:i + size] for i in range(0, len(hosts), size)]
        plan = [(sg, tg) for sg in site_groups for tg in _title_groups(sg, titles, places, skip, extra, provider)]
        if best is None or len(plan) < len(best):
            best = plan
    return [build_query(sg, tg, places, skip, extra) for sg, tg in best]


def google_search_url(query, look_back="day"):
    """The Google address for one search, with the same look-back the web search uses."""
    from urllib.parse import urlencode
    period = LOOK_BACK.get(look_back, LOOK_BACK["day"])[0]
    params = {"q": query}
    if period:
        params["tbs"] = period
    return "https://www.google.com/search?" + urlencode(params)


def is_google_search_url(url):
    """True for an https Google search page with a query. Used before opening a browser tab."""
    if not isinstance(url, str) or not url or len(url) > 4000:
        return False
    parts = urlparse(url.strip())
    host = (parts.hostname or "").lower()
    return (parts.scheme == "https" and host in GOOGLE_SEARCH_HOSTS and parts.path.rstrip("/") == "/search"
            and "q=" in (parts.query or "") and not parts.username and not parts.password)


def manual_check_list(raw):
    """Searches you open yourself: [{title, url, group}]. group may be empty."""
    if not raw:
        return []
    if not isinstance(raw, list):
        raise ConfigError('manual_checks in [search] should be a list of { title = "...", url = "https://www.google.com/search?..." }')
    if len(raw) > 40:
        raise ConfigError("manual_checks in [search] can list at most 40 searches")
    out = []
    for i, item in enumerate(raw, 1):
        where = f"manual_checks entry {i}"
        if not isinstance(item, dict):
            raise ConfigError(f'{where} should be {{ title = "...", url = "..." }}')
        title = " ".join(str(item.get("title") or "").split())
        url = str(item.get("url") or "").strip()
        group = " ".join(str(item.get("group") or "").split())
        if not title:
            raise ConfigError(f"{where} needs a title")
        if len(title) > 200:
            raise ConfigError(f"{where} title is too long")
        if len(group) > 120:
            raise ConfigError(f"{where} group name is too long")
        if not is_google_search_url(url):
            raise ConfigError(f"{where} needs an https://www.google.com/search address")
        out.append({"title": title, "url": url, "group": group})
    return out


def _check_id(url):
    return hashlib.sha256(url.encode()).hexdigest()[:16]


SITE_LABELS = {
    "ashby": "Ashby", "greenhouse": "Greenhouse", "lever": "Lever", "workable": "Workable",
    "smartrecruiters": "SmartRecruiters", "workday": "Workday", "gem": "Gem", "rippling": "Rippling",
    "breezy": "Breezy", "bamboohr": "BambooHR",
}


def query_from_google_url(url):
    """The q= value of a Google search address, or empty."""
    from urllib.parse import parse_qs, urlparse
    if not isinstance(url, str):
        return ""
    return (parse_qs(urlparse(url).query).get("q") or [""])[0]


def readable_google_check(query):
    """A group name and a readable sentence for a built or pasted Google search."""
    query = " ".join(str(query or "").split())
    sites = [SITE_LABELS.get(name, name.title()) for name, host in SEARCH_SITES.items() if f"site:{host}" in query]
    titles = re.findall(r'intitle:"([^"]+)"', query) or re.findall(r"intitle:([^\s)]+)", query)
    quoted = re.findall(r'"([^"]+)"', query)
    extras = [item for item in quoted if item not in titles]
    site = " or ".join(sites) if sites else "Google"
    group = titles[0] if titles else ""
    title_bit = _short_or(titles, "titles")
    place_bit = _short_or(extras, "places")
    if titles and extras:
        label = f"{site} jobs for {title_bit} in {place_bit}"
    elif titles:
        label = f"{site} jobs for {title_bit}"
    elif extras:
        label = f"{site} jobs mentioning {place_bit}"
    elif sites:
        label = f"{site} jobs"
    else:
        label = query or "Google search"
    return group, label


def _short_or(items, noun):
    items = [item for item in items if item]
    if len(items) <= 2:
        return " or ".join(items)
    return f"{items[0]} or {len(items) - 1} more {noun}"


def google_checks(cfg):
    """Searches to open in Google. Your saved manual_checks when you have any; otherwise the
    career searches your settings already build. Nothing here is sent to the search service."""
    saved = cfg["search"].get("manual_checks") or []
    if saved:
        return {"source": "saved", "checks": [{**c, "id": _check_id(c["url"])} for c in saved]}
    look_back = cfg["search"].get("look_back", "day")
    checks = []
    for q in search_queries(cfg):
        if q.get("removed"):
            continue
        url = google_search_url(q["query"], look_back)
        checks.append({"id": _check_id(url), "title": q["query"], "url": url, "group": ""})
    return {"source": "searches", "checks": checks}


def search_queries(cfg, include_removed=False, retired=None):
    """Every search a web search sends, in order: the ones built from your sites, titles, places
    and skip words (unless built_queries is off), then your own, exactly as written. A built search
    you removed (skipped_queries) is left out; with include_removed it is listed with removed=True, so
    Settings can offer it back. A removed search stays off while its wording matches exactly: change
    your titles, places or sites and the new searches built from them run. Searches Pathfinder
    removed for finding nothing useful (retired, from the run state) are treated the same way,
    with the reason attached."""
    s = cfg["search"]
    retired = retired or {}
    skipped = {" ".join(str(q).split()) for q in s.get("skipped_queries") or []}
    out = []
    if s.get("built_queries", True):
        hosts = [SEARCH_SITES[str(site).lower()] for site in s["sites"] if str(site).lower() in SEARCH_SITES]
        for q in built_searches(hosts, search_titles(cfg), s["places"], s["skip_words"],
                                s.get("sites_per_search", 2), provider=s.get("provider", "serper")):
            removed = q in skipped or q in retired
            if include_removed or not removed:
                sites = [name for name, host in SEARCH_SITES.items() if f"site:{host}" in q]
                out.append({"site": ",".join(sites), "query": q, "mine": False, "removed": removed,
                            **({"retired": retired[q].get("reason", "")} if q in retired and q not in skipped else {})})
    seen = {q["query"] for q in out}
    for q in s.get("my_queries") or []:
        q = " ".join(str(q).split())
        if q and q not in seen:
            seen.add(q)
            if q in retired and not include_removed:
                continue
            out.append({"site": None, "query": q, "mine": True, "removed": q in retired,
                        **({"retired": retired[q].get("reason", "")} if q in retired else {})})
    return out


def build_query(hosts, titles, places, skip_words, extra=""):
    """One search: a site (or several, ORed), any of the titles, any of the places, none of the skip words.
    extra goes in as it is, before the skip words."""
    def quoted(t):
        return '"' + str(t).replace('"', "").strip() + '"'
    hosts = [hosts] if isinstance(hosts, str) else list(hosts)
    parts = [f"site:{hosts[0]}" if len(hosts) == 1 else "(" + " OR ".join(f"site:{h}" for h in hosts) + ")"]
    if titles:
        parts.append("(" + " OR ".join(f"intitle:{quoted(t)}" for t in titles) + ")")
    if places:
        parts.append("(" + " OR ".join(quoted(p) for p in places) + ")")
    if extra:
        parts.append(extra)
    for w in skip_words:
        w = str(w).strip()
        if w:
            parts.append("-" + (quoted(w) if " " in w else w))
    return " ".join(parts)


__all__ = [n for n in list(globals()) if not n.startswith("__")]
