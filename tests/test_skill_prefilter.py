from jobwatcher import skills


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
        low = text.lower()
        previous = [name for name, spellings in compiled
                    if any(first in low and skills.positive_mention(rx, text)
                           for (first, _), rx in spellings)]
        assert skills.mentioned(compiled, text) == previous, text
