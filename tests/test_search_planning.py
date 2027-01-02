"""The search planner must preserve display spelling, ordering and provider limits."""
import random

from jobwatcher import config


def test_only_whole_contiguous_terms_cover_another_term():
    terms = ["Senior Front-End Developer", "  Front/End  ", "front_end", "Frontend", "End of Line",
             "Front API End", "", " / ", "École", "ÉCOLE", "Senior École"]
    assert config.distinct_terms(iter(terms)) == ["Front/End", "Frontend", "End of Line", "Front API End", "École"]


def test_generated_terms_match_pairwise_reference():
    rng = random.Random(481)
    for _ in range(40):
        terms = [" ".join(rng.choices(["a", "b", "c", "d"], k=rng.randrange(1, 7))) for _ in range(35)]
        unique = list(dict.fromkeys(terms))
        expected = [term for term in unique if not any(
            f" {other} " in f" {term} " for other in unique if other != term)]
        assert config.distinct_terms(terms) == expected


def test_multiword_site_query_and_brave_character_cap():
    query = '(site:a-b.ca OR site:b.test) (intitle:"a-b-c" OR intitle:"foo bar") -remote'
    assert config.query_words(query) == 8
    assert config.query_words(query, count_or=True) == 10
    assert config.query_fits("x" * 400, "brave")
    assert not config.query_fits("x" * 401, "brave")
