"""Pure search planning and provider limits. No settings, file or network access."""
import re


# Google (and Serper and SerpApi, which use it) drops every word past the 32nd without saying so. Its search box
# takes about 2,000 characters, but the words past 32 do nothing. Checked against Google on 17 December 2026:
# with made-up titles first and a real one last, the real one was found 28 words in and not 44 words in.
MAX_QUERY_WORDS = 32
BRAVE_MAX_WORDS, BRAVE_MAX_CHARACTERS = 50, 400  # past either, Brave refuses the search


def query_words(query, count_or=False):
    """Words as Google counts them: OR is free, an operator joined to its first word (intitle:"Front End",
    site:jobs.lever.co) counts with that word, and a hyphen splits a word in two."""
    words = re.sub(r'["()]', " ", query.replace(':"', ":")).split()
    count = 0
    for word in words:
        if not count_or and word in ("OR", "|"):
            continue
        count += 1
        if "-" in word and not word.lstrip("-").startswith("site:"):
            count += len(re.findall(r"(?<=\w)-(?=\w)", word))
    return count


def query_fits(query, provider="serper"):
    """Whether the search service reads all of it."""
    if provider == "brave":
        return len(query) <= BRAVE_MAX_CHARACTERS and query_words(query, count_or=True) <= BRAVE_MAX_WORDS
    return query_words(query) <= MAX_QUERY_WORDS


def _words(text):
    """A title or place as the words a search matches: case, hyphens and extra spaces don't matter
    ("Front-End" and "front end" are the same search)."""
    return tuple(re.sub(r"[-_/]+", " ", str(text)).lower().split())


def distinct_terms(terms):
    """Terms with the ones a search would already cover taken out, keeping your order: exact repeats
    ("Front-End" after "Front End"), and longer ones containing a shorter one ("Senior Frontend
    Engineer" when "Frontend" is there, since a title with "Frontend" in it matches either way)."""
    # First spelling wins. A later shorter term can still cover an earlier title.
    unique = {}
    for term in terms:
        words = _words(term)
        if words:
            unique.setdefault(words, str(term).strip())
    lengths = sorted({len(words) for words in unique})

    def covered(words):
        for size in lengths:
            if size >= len(words):
                break
            if any(words[i:i + size] in unique for i in range(len(words) - size + 1)):
                return True
        return False

    return [term for words, term in unique.items() if not covered(words)]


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
