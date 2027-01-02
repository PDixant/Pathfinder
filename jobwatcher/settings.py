"""The settings the desktop app edits, and saving them into my_settings.toml with its notes kept."""
from __future__ import annotations

import json
import re

from .base import CONFIG_PATH, ConfigError, replace_file
from .config import CONFIG_LAYOUT, config_from_text, make_my_copies
from .eligibility import known_countries
from .destinations import ntfy_topic, service_base, settings_path

# The fields the Settings screen shows, in config.toml's own section and key names.
# kind: list (of words), number, bool, choice, choices (several), text, regions
FIELDS = {
    "resume": [
        ("skills", "list", "Read from your resume when you upload it. Add or remove any: matches that mention more of them come first"),
        ("min_skills", "number", "A posting has to mention at least this many of them to be a match. 2 drops jobs outside "
                                 "your field; higher is stricter. 0 = only use them for the order"),
        ("gap_list_beta", "bool", "Beta: on each job, list skills the posting asks for that your resume list doesn't "
                                  "cover. Stays on your computer; no Claude call. Still being improved"),
    ],
    "jobs": [
        ("titles", "list", "A job title must contain at least one of these"),
        ("skip_titles", "list", "Skip any title that contains one of these"),
        ("must_mention", "list", "The description must mention at least one of these. Leave empty to accept any stack"),
        ("max_age_hours", "number", "Only add jobs posted within this many hours"),
        ("years_experience", "number", "Your years of experience in the field. Postings that ask for more are "
                                       "left out (or marked, below). 0 = don't check"),
        ("years_over_ok", "number", "How many more years than yours a posting can ask for and still count. With 5 "
                                    "years and 1 here, a 6+ year job counts and a 7+ year job doesn't"),
        ("too_many_years", "choice:skip,flag", "skip = leave those jobs out; flag = keep them, marked with the "
                                               "years they ask for"),
        ("title_aliases", "bool", "Count SWE, SDE, Web Engineer, UI Developer and Front-End as the matching job title"),
        ("reject_clearance", "bool", "Leave out jobs that require a security clearance"),
        ("citizenship_jobs", "choice:show,skip", "Jobs only for citizens or permanent residents. show = keep them all, marked with who can "
                                                 "apply; skip = leave out the ones you clearly can't apply to, going by Citizenship and work permits "
                                                 "below. Jobs that don't name a country, or that aren't clear, always stay"),
        ("reject_no_sponsorship", "bool", "Leave out jobs that say they will not sponsor a visa. Jobs in a country you listed under Citizenship "
                                          "and work permits stay"),
        ("reject_on_site", "bool", "Leave out jobs that are on-site"),
    ],
    "eligibility": [
        ("citizen_of", "list", "Countries you are a citizen of, like Canada. Optional, and empty means you haven't said. Kept in your settings "
                               "file on this computer: never sent to an AI, and left out of alerts, problem reports and copied settings"),
        ("resident_of", "list", "Countries where you are a permanent resident but not a citizen"),
        ("authorized_in", "list", "Other countries where you may already work, on a permit or visa"),
        ("citizenship_complete", "bool", "I've listed every country I'm a citizen or permanent resident of. Off: a country you didn't list "
                                         "is unknown, so no job is left out because of it"),
        ("authorized_complete", "bool", "I've also listed every other country I may work in. Being a citizen of one country doesn't say "
                                        "where else you may work, so this is its own answer"),
    ],
    "advanced": [
        ("open_text_budget_mib", "number", "Compressed descriptions for untracked open roles in MiB. Zero means unlimited. Tracked roles are exempt."),
    ],
    "places": [
        ("onsite_cities", "list", "Preferred cities for on-site and hybrid roles. Leave empty to use your regions."),
        ("remote_regions", "list", "Where remote roles may hire you. This does not establish work authorization."),
        ("region", "regions", "A job must be in one of these regions. The first region that matches wins. "
                              "Start a place with = when it has to be all the job says: =Remote"),
        ("skip", "list", "A job listed only in these places is skipped"),
    ],
    "search": [
        ("enabled", "bool", "Search the web for companies you are not watching yet"),
        ("provider", "choice:serper,brave,serpapi", "Which search service to use"),
        ("runs_per_day", "number", "Searches per day"),
        ("look_back", "choice:day,week,month", "How far back each search looks"),
        ("sites", "choices:ashby,greenhouse,lever,workable,smartrecruiters,workday,gem,rippling,breezy,bamboohr", "Job sites to search"),
        ("same_titles_as_jobs", "bool", "Search for the same job titles as your job filter (Which jobs, above). "
                                        "Long lists are split over several searches, so none gets cut off"),
        ("titles", "list", "Titles to search for when the switch above is off"),
        ("places", "list", "The posting must mention one of these places. Leave it empty to search everywhere: "
                           "your regions (Which jobs) still decide which jobs reach your tracker"),
        ("skip_words", "list", "Leave out postings that contain any of these words anywhere. Best left empty: a word like India also hides "
                               "a Toronto job at a company with an office there. Places you skip (Which jobs) already cover this"),
        ("built_queries", "bool", "Build searches from the sites, titles, places and skip words above: as few as cover them all, asking several sites at once where they fit"),
        ("sites_per_search", "number", "Job sites one search can ask at once. They share its result pages, so fewer "
                                       "per search finds more companies but uses more queries. 2 is a good balance; 1 = a search per site"),
        ("skipped_queries", "lines", "Built searches you removed, one per line. Each stays off while its wording matches; "
                                     "change your titles, places or sites and the new searches built from them run"),
        ("my_queries", "lines", "Your own searches, one per line, sent exactly as written (Google search syntax). "
                                "Keep site: in each so results link to job boards; other links are ignored"),
        ("remove_weak_searches", "bool", "Take out searches that stop paying off: no new companies in their last "
                                         "few runs and no matches from the companies they found. Removed ones can be brought back"),
        ("judge_after_runs", "number", "Runs a search gets before it can be taken out (it needs twice as many "
                                       "if it found companies that haven't had a job for you yet)"),
        ("pages_per_query", "number", "Result pages (10 results each) to read per search. 3 to 5 is plenty: "
                                      "most searches run out of fresh results before page 5"),
        ("all_results", "bool", "Keep reading past that while a page still finds a company you don't have, up to 10 pages "
                                "a search and 40 queries a run"),
        ("monthly_query_limit", "number", "Never use more searches than this in a month"),
        ("new_companies", "choice:watch,review", "watch = start watching new companies right away; review = add them turned off"),
        ("career_page_lookups_per_run", "number", "Companies with no job board to look up each run, one search each. "
                                                  "Find job boards on Companies looks up all of them at once. 0 = only then"),
    ],
    "explore": [
        ("enabled", "bool", "Check companies from an open list of about 15,000 job boards (Greenhouse, Ashby, Lever, "
                            "BambooHR, Breezy) and add the ones with a job for you: one of your titles in one of your regions"),
        ("boards_per_run", "number", "Boards from the list to check per run. Each is one request; 1,000 adds about "
                                     "three minutes to a run and gets through the list in about 15 runs"),
        ("recheck_days", "number", "Days before a board with nothing for you is checked again"),
    ],
    "ranking": [
        ("enabled", "bool", "Put the best matches first, with the reasons for each score"),
        ("good_title_words", "list", "A job with one of these in its title moves up"),
        ("poor_title_words", "list", "A job with one of these in its title moves down. It still shows, lower in the list"),
        ("prefer_words", "list", "A job moves up for each of these its description mentions"),
        ("senior", "choice:lower,same", "lower = Senior and Lead roles sit lower in the list; same = no difference"),
        ("learn_from_choices", "bool", "Learn from the jobs you mark Applied or Skipped: similar jobs move up or down"),
    ],
    "career_sites": [
        ("enabled", "bool", "Read companies' own careers websites"),
        ("new_pages_per_site_per_run", "number", "New job pages to read per site per run"),
    ],
    "tracker": [
        ("desktop_notifications", "bool", "Pop-up on your desktop when new matches arrive"),
        ("since_last_check_by_default", "bool", "Every run lists what appeared since your last check"),
        ("check_all_companies_every_run", "bool", "Read every company on every run. Ones with no job board found, or nothing readable, are tried once a day either way"),
        ("retry_board_search_hours", "number", "Hours between guesses for companies with no board found"),
        ("check_every_minutes", "number", "Minutes between checks with --loop"),
    ],
    "outreach": [
        ("resume", "text", "Your resume file, in the Pathfinder folder"),
        ("about_me", "text", "The file with your details for emails"),
        ("contacts_per_company", "number", "People to email at each company"),
        ("departments", "list", "Hunter departments to look in"),
        ("verify_emails", "bool", "Check each address with Hunter before using it"),
        ("monthly_hunter_credit_limit", "number", "Never use more Hunter credits than this in a month"),
        ("find_after_runs", "bool", "After each run, look up recruiters for your best new matches. Uses Hunter credits, "
                                    "spread evenly over what's left of the month"),
        ("follow_up_after_days", "number", "Days to wait before a follow-up"),
        ("model", "text", "The Claude model that writes drafts"),
    ],
    "schedule": [
        ("enabled", "bool", "Run automatically at these times while Pathfinder is open"),
        ("times", "list", "When to run each day, as 24-hour times such as 08:00 or 17:30"),
        ("keep_in_tray", "bool", "When you close the window, keep Pathfinder running in the Windows tray or the macOS menu bar so "
                                 "automatic runs still happen. Off: closing the window quits it. Takes effect the next "
                                 "time you open Pathfinder"),
    ],
    "ai": [
        ("active_ai", "choice:anthropic,gemini,openai,ollama",
         "Which AI is active for Convert and fit scores. Prefer Set active in Settings, under Connections, which also sets Model. "
         "Or pick Ollama here for a free local model (no key)."),
        ("score_new_matches", "bool", "Ask the active AI for a fit score on each new match (needs that provider's key; Ollama needs none)"),
        ("monthly_limit", "number", "Never use more AI requests than this in a month (fit scores and tailored resumes)"),
        ("model", "text",
         "Model for the active AI. Set active in Settings, under Connections fills this in (cloud defaults, or a tag you already "
         "pulled in Ollama). You can still type another tag. Retired Claude/Gemini ids are upgraded automatically."),
        ("ollama_base", "text",
         "Ollama OpenAI-compatible base URL (default http://127.0.0.1:11434/v1). Install free from "
         "https://ollama.com/download (docs: https://github.com/ollama/ollama/blob/main/docs/README.md). "
         "Only used when Ollama is active."),
        ("resume_tex", "text", "Your base LaTeX resume, in the Pathfinder folder"),
        ("resume_rules", "text", "Your rules for tailoring it (a text file; built-in rules if missing)"),
    ],
    "alerts": [
        ("companies_added", "bool", "Tell me when a run adds companies (on this computer, and on your phone if "
                                    "phone alerts are set up), whether search, the open list or a careers-page lookup found them"),
        ("ntfy_server", "text", "The ntfy server (leave as https://ntfy.sh unless you run your own)"),
    ],
}
SECTION_TITLES = {"advanced": "Posting storage", "resume": "Your resume", "jobs": "Which jobs", "eligibility": "Citizenship and work permits", "places": "Where", "search": "Finding new companies",
                  "explore": "Open company lists", "ranking": "Best matches first",
                  "career_sites": "Careers websites", "tracker": "Runs and alerts", "outreach": "Recruiter emails",
                  "schedule": "Automatic runs", "ai": "AI help", "alerts": "Phone alerts"}


def _value(cfg, section, key):
    target = CONFIG_LAYOUT[section][key]
    if key == "citizenship_jobs":
        return cfg.get(key) or "show"
    if isinstance(target, tuple):
        return cfg[target[0]][target[1]]
    if target == "regions":
        return [{"name": r["name"], "color": r.get("color") or "", "match": r["match"]} for r in cfg["regions"]]
    return cfg[target]


def shareable(text):
    """Settings text that is safe to paste somewhere: without what you said about your citizenship and work permits.
    Returns (text, whether anything was left out)."""
    import tomlkit
    doc = tomlkit.parse(text) if text.strip() else tomlkit.document()
    mine = doc.get("eligibility")
    if mine is None:
        return text, False
    if isinstance(mine, dict) and not any(mine.values()):
        return text, False  # as shipped: nothing said
    del doc["eligibility"]
    out = tomlkit.dumps(doc)
    if "eligibility" in tomlkit.parse(out):
        raise ConfigError("Couldn't leave your citizenship answers out, so nothing was copied.")
    return out, True


def _help(cfg, key, text):
    if key == "citizenship_jobs" and cfg.get("reject_clearance") and not cfg.get(key):
        return (text + ". Changed: Skip clearance jobs used to leave these out too, whoever you are. They are shown now, marked, until you "
                "choose skip here")
    return text


def current(cfg):
    return {"sections": [
        {"id": section, "title": SECTION_TITLES[section],
         "fields": [{"key": key, "kind": kind, "help": _help(cfg, key, help_), "value": _value(cfg, section, key)}
                    for key, kind, help_ in fields]}
        for section, fields in FIELDS.items()]}


def _clean(kind, value, where):
    if kind == "lines":
        if isinstance(value, str):
            value = value.splitlines()
        if not isinstance(value, list):
            raise ConfigError(f"{where} should be a list, one per line")
        out = [" ".join(str(v).split()) for v in value if str(v).strip()]
        long = [q for q in out if len(q) > 2000]
        if long:
            raise ConfigError(f"{where}: a search is {len(long[0])} characters long; search services stop near 2,000")
        return out
    if kind in ("list",) or kind.startswith("choices:"):
        if isinstance(value, str):
            value = [v for v in (x.strip() for x in value.split(",")) if v]
        if not isinstance(value, list):
            raise ConfigError(f"{where} should be a list")
        out = [str(v).strip() for v in value if str(v).strip()]
        if kind.startswith("choices:"):
            allowed = kind.split(":", 1)[1].split(",")
            bad = [v for v in out if v not in allowed]
            if bad:
                raise ConfigError(f"{where} can only use {', '.join(allowed)}")
        return out
    if kind == "number":
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ConfigError(f"{where} should be a number") from None
        if number < 0:
            raise ConfigError(f"{where} can't be negative")
        return int(number) if number == int(number) else number
    if kind == "bool":
        return bool(value)
    if kind.startswith("choice:"):
        if value not in kind.split(":", 1)[1].split(","):
            raise ConfigError(f"{where} should be one of {kind.split(':', 1)[1].replace(',', ', ')}")
        return value
    if kind == "regions":
        if not isinstance(value, list) or not value:
            raise ConfigError("Add at least one region")
        out = []
        for i, r in enumerate(value, start=1):
            name = str(r.get("name") or "").strip()
            match = _clean("list", r.get("match") or [], f"Region {i}")
            if not name or not match:
                raise ConfigError(f"Region {i} needs a name and at least one place to match")
            color = str(r.get("color") or "").strip().lstrip("#").upper()
            if color and not re.fullmatch(r"[0-9A-F]{6}", color):
                raise ConfigError(f"The colour for {name} should look like C6EFCE")
            out.append({"name": name, "color": color, "match": match})
        return out
    return str(value or "").strip()


_PATH_SETTINGS = {
    ("outreach", "resume"): False,
    ("outreach", "about_me"): False,
    ("ai", "resume_tex"): False,
    ("ai", "resume_rules"): False,
    ("outreach", "tailored_resumes_folder"): True,
}


def _secure_setting(section, key, value):
    if section == "eligibility" and isinstance(value, list):
        try:
            return known_countries(value, "Citizenship and work permits")
        except ValueError as exc:
            raise ConfigError(str(exc)) from None
    if (section, key) in _PATH_SETTINGS:
        return settings_path(value, what=f"{key} in [{section}]", confine=_PATH_SETTINGS[(section, key)])
    if (section, key) == ("ai", "ollama_base"):
        return service_base(value, what="The Ollama address", default="http://127.0.0.1:11434/v1")
    if (section, key) == ("alerts", "ntfy_server"):
        return service_base(value, what="The phone alert server", default="https://ntfy.sh")
    if (section, key) == ("alerts", "ntfy_topic"):
        return ntfy_topic(value)
    return value


def apply_changes(text, changes):
    """config.toml text with changes ({section: {key: value}}) applied, notes kept.
    Returns (new text, settings). Raises ConfigError if the result would not load."""
    import tomlkit
    kinds = {s: {k: kind for k, kind, _ in fields} for s, fields in FIELDS.items()}
    doc = tomlkit.parse(text) if text.strip() else tomlkit.document()
    for section, values in (changes or {}).items():
        if section not in kinds or not isinstance(values, dict):
            raise ConfigError(f"Unknown settings section {section}")
        table = doc.get(section)
        if table is None:
            table = tomlkit.table()
            doc.add(tomlkit.nl())
            doc.add(section, table)
        for key, value in values.items():
            kind = kinds[section].get(key)
            if kind is None:
                raise ConfigError(f"Unknown setting {key} in [{section}]")
            value = _clean(kind, value, f"{key} in [{section}]")
            value = _secure_setting(section, key, value)
            if kind == "regions":
                _set_regions(table, key, value)
            elif isinstance(value, list):
                table[key] = _array(value)
            else:
                table[key] = value
    new_text = tomlkit.dumps(doc)
    cfg, unknown = config_from_text(new_text)
    return new_text, cfg


def _set_regions(table, key, regions):
    """Edit the [[places.region]] blocks in place, so the notes after the last block (the next
    section's heading) stay where they are."""
    import tomlkit
    from tomlkit.items import Comment, Whitespace
    aot = table.get(key)
    if not isinstance(aot, tomlkit.items.AoT) or not len(aot):
        aot = tomlkit.aot()
        table[key] = aot
    old_last = aot[-1] if len(aot) else None
    trailing = []
    if old_last is not None:  # notes and blank lines after the last region's settings
        body = old_last.value.body
        while body and body[-1][0] is None and isinstance(body[-1][1], (Comment, Whitespace)):
            trailing.insert(0, body.pop()[1])
    while len(aot) > len(regions):
        aot.pop()  # AoT supports removing from the end
    for i, r in enumerate(regions):
        if i < len(aot):
            t = aot[i]
            same = (t.get("name") == r["name"] and str(t.get("color") or "").upper() == r["color"]
                    and list(t.get("match") or []) == r["match"])
            if same:
                continue  # leave it exactly as you wrote it
        else:
            if len(aot):
                aot[-1].value.body.append((None, Whitespace("\n")))  # a blank line between regions
            t = tomlkit.table()
            aot.append(t)
        for k in ("name", "color", "match"):
            if k in t:
                del t[k]
        t.add("name", r["name"])
        if r["color"]:
            t.add("color", r["color"])
        t.add("match", _array(r["match"]))
        if i < len(regions) - 1:
            t.value.body.append((None, Whitespace("\n")))  # keep the blank line before the next region
    for item in trailing:
        aot[-1].value.body.append((None, item))


def _array(items, indent=2):
    """A list written the way config.toml writes lists: wrapped at about 90 characters."""
    import tomlkit
    parts = [json.dumps(str(i), ensure_ascii=False) for i in items]
    one_line = "[" + ", ".join(parts) + "]"
    if len(one_line) <= 90:
        return tomlkit.parse(f"x = {one_line}")["x"]
    lines, line = [], ""
    for part in parts:
        if line and len(line) + len(part) + 2 > 86:
            lines.append(line)
            line = ""
        line += (", " if line else "") + part
    lines.append(line)
    pad = " " * indent
    return tomlkit.parse("x = [\n" + ",\n".join(pad + l for l in lines) + ",\n]")["x"]


def save(changes):
    """Apply changes to your settings (my_settings.toml) and save them. Returns the new settings."""
    make_my_copies()
    text = CONFIG_PATH.read_text(encoding="utf-8-sig") if CONFIG_PATH.exists() else ""
    new_text, cfg = apply_changes(text, changes)
    tmp = CONFIG_PATH.with_suffix(".saving.toml")
    tmp.write_text(new_text, encoding="utf-8")
    replace_file(tmp, CONFIG_PATH)
    return cfg


__all__ = ["FIELDS", "SECTION_TITLES", "current", "apply_changes", "save"]
