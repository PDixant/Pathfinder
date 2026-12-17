"""The search builder: job boards, titles and places in, efficient Google searches out, with plain
advice on what would waste them. Nothing here sends a search."""
from __future__ import annotations

from urllib.parse import urlencode

from .base import *  # noqa: F401,F403
from .config import (LOOK_BACK, MAX_QUERY_WORDS, SEARCH_SITES, built_searches, distinct_terms, most_queries,
                     query_fits, query_words)
from .filters import Rules

# Words that, alone in a title, mostly find jobs outside software.
BROAD_TITLES = {"engineer", "developer", "design", "designer", "integration", "manager", "analyst", "lead",
                "senior", "architect", "consultant", "specialist", "technician", "test", "product", "web"}


def _list(value):
    if isinstance(value, str):
        value = value.split(",")
    words = [" ".join(str(v).replace('"', "").split()) for v in value or []]
    return list(dict.fromkeys(w for w in words if w))[:60]


def _term(word):
    return f'"{word}"' if not re.fullmatch(r"\w+", word) else word


def build(want, cfg):
    """{searches: [{query, words, url}], tips: [{tone, text}], queries_per_run, ...}"""
    s = cfg["search"]
    sites = [x.lower() for x in _list(want.get("sites")) if x.lower() in SEARCH_SITES]
    titles, places = _list(want.get("titles")), _list(want.get("places"))
    mention, skip_titles = _list(want.get("mention")), _list(want.get("skip_titles"))
    skip_words = _list(want.get("skip_words"))
    tips = []

    def tip(text, tone="info"):
        tips.append({"tone": tone, "text": text})

    if not sites:
        return {"searches": [], "tips": [{"tone": "bad", "text": "Pick at least one job board."}],
                "queries_per_run": 0, "queries_per_month": 0, "limit": s["monthly_query_limit"]}
    extra = []
    if mention:
        extra.append(_term(mention[0]) if len(mention) == 1 else "(" + " OR ".join(_term(m) for m in mention) + ")")
    extra += [f"-intitle:{_term(t)}" for t in skip_titles]
    queries = built_searches([SEARCH_SITES[x] for x in sites], titles, places, [_term(w).strip('"') for w in skip_words],
                             int(s.get("sites_per_search", 2) or 0), " ".join(extra), s.get("provider", "serper"))
    period = LOOK_BACK[s["look_back"]][0]
    searches = [{"query": q, "words": query_words(q), "fits": query_fits(q, s.get("provider", "serper")),
                 "url": "https://www.google.com/search?" + urlencode({"q": q, **({"tbs": period} if period else {})})}
                for q in queries]

    too_long = sum(1 for x in searches if not x["fits"])
    if too_long:
        what = ("are longer than Brave accepts" if s.get("provider") == "brave"
                else f"pass {MAX_QUERY_WORDS} words, and Google ignores the rest")
        tip(f"{too_long} of these {what}. "
            "Use fewer places, words to mention or words to leave out.", "bad")
    if not titles:
        tip("With no titles, most results will be jobs you don't want. Add two or three.", "bad")
    broad = [t for t in titles if t.lower() in BROAD_TITLES]
    if broad:
        tip(f"{', '.join(broad)}: too broad alone, and finds jobs outside software. Use the whole title, like Software Engineer.")
    dropped = [t for t in titles if t not in distinct_terms(titles)]
    if dropped:
        tip(f"Left out {', '.join(dropped)}: another title here already finds {'it' if len(dropped) == 1 else 'them'}.")
    if not places:
        tip("With no places, results come from all over the world and use up your result pages.")
    rules = Rules(cfg)
    outside = [p for p in places if p.lower() not in ("remote", "anywhere", "worldwide") and not rules.region_for([p])]
    if outside:
        tip(f"{', '.join(outside)}: not in your regions, so jobs there would be found and then left out. "
            "Add them under Which jobs to see those jobs.")
    if skip_words:
        tip(f"Leaving out {', '.join(skip_words)} hides any page that mentions {'it' if len(skip_words) == 1 else 'them'} at all, "
            "good jobs included. Words to leave out of titles are safer.")
    if mention:
        tip("Words to mention hide every job that doesn't name one of them. Leave this empty unless you get too many results.")
    per_run = most_queries(s, len(searches))
    per_month = round(per_run * float(s["runs_per_day"]) * 30)
    limit = int(s["monthly_query_limit"])
    if per_month > limit:
        tip(f"At {s['runs_per_day']:g} searches a day these alone could use up to {per_month:,} queries a month, and your limit is {limit:,}. "
            "Use fewer titles or job boards, or search less often.")
    if not tips:
        tip("These look efficient: specific titles, places in your regions, and nothing cut off.", "good")
    return {"searches": searches, "tips": tips, "queries_per_run": per_run, "queries_per_month": per_month, "limit": limit}


__all__ = ["build"]
