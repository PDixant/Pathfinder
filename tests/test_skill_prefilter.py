from jobwatcher import ranking, skills


def _previous_mentions(compiled, text):
    low = (text or "").lower()
    return [name for name, spellings in compiled
            if any(first in low and skills.positive_mention(rx, text)
                   for (first, _), rx in spellings)]


def test_incomplete_phrases_skip_regex(monkeypatch):
    compiled = skills.patterns(["java script", "design system", "web accessibility"])
    calls = []
    monkeypatch.setattr(skills, "positive_mention", lambda *args: calls.append(args))
    skills.mentioned(compiled, "TypeScript, design, accessibility")
    assert not calls


def test_phrase_gate_preserves_separators_unicode_and_negation():
    compiled = skills.patterns(["platform site"])
    for text in ["platform-site", "platform\t SITE", "platform \u017fite", "platform s\u0130te",
                 "platform s\u0131te", "no platform site but platform-site"]:
        assert skills.mentioned(compiled, text) == ["platform site"]
    assert not skills.mentioned(compiled, "no platform-site")


def test_same_as_single_word_gate_across_the_lexicon():
    compiled = skills.patterns([*skills.SKILLS, "custom multi word"])
    samples = ["no " + phrase + " experience" for phrase in skills.SKILLS]
    for aliases in skills.SKILLS.values():
        for alias in aliases:
            phrase = alias.removeprefix("=")
            samples.extend([phrase, phrase.replace(" ", "-"), phrase.swapcase()])
    for text in samples:
        assert skills.mentioned(compiled, text) == _previous_mentions(compiled, text), text


def test_ranking_and_explanations_match_the_original_gate(monkeypatch):
    names = ["JavaScript", "C++", "platform site", "C# tooling", "data | ML", "caf\u00e9 tools", "Go"]
    config = {"ranking": {"prefer_words": [*names, "TypeScript", "custom pipeline"]},
              "resume": {"skills": names}, "skill_idf": {"JavaScript": 1.4}}
    phrases = ["java script", "ES6", "Go engineer", "C++", "platform site", "platform s\u0131te",
               "platform \u017fite", "platform s\u0130te", "C# tooling", "data | ML", "caf\u00e9 tools",
               "custom pipeline", "type script", "TypeScript", "Go to market", "site"]
    descriptions = [None, "", "unknown \ufffd data"]
    for phrase in phrases:
        descriptions.extend([phrase, phrase.replace(" ", "-"), phrase.replace(" ", "\t"),
                             f"no {phrase}", f"{phrase} experience is not required",
                             f"without {phrase} but later {phrase}",
                             f"Requirements:\n{phrase}\nPreferred qualifications:\nTypeScript"])

    def evaluate():
        ranker = ranking.Ranker(config)
        weights = {"word:typescript": 1, "word:javascript": 1, "word:platform site": -1}
        for title in ("Engineer", "JavaScript and custom pipeline"):
            for text in descriptions:
                reading = ranker.read_text(text, title)
                score = ranker.score({"title": title}, {"rank": reading}, weights=weights)
                yield reading, score

    actual = list(evaluate())
    assert any(reading["words"] and reading["skills"] and score["score"] for reading, score in actual)
    monkeypatch.setattr(skills, "_needle", lambda s: (max(s.removeprefix("=").lower().split(), key=len), ""))
    monkeypatch.setattr(ranking, "mentioned", _previous_mentions)
    assert actual == list(evaluate())
