from jobwatcher import signals


def test_no_year_units_avoids_section_parsing(monkeypatch):
    def unexpected(line):
        raise AssertionError(line)

    monkeypatch.setattr(signals, "_is_heading", unexpected)
    assert signals.years_required("Required:\nExperience with Python and SQL.") is None


def test_experience_boundaries_and_repeated_requirements():
    years = signals.years_required
    for sep in (". ", "!  ", "?\t", "; ", "\u2022"):
        assert years(sep.join(["8 years preferred", "3+ YRS experience"] * 3)) == 3
    assert years("4 years experience;9 years preferred") is None
    assert years("Preferred qualifications:\n7 years experience\nRequired:\n7 years experience") == 7
    assert years("2.5 years experience. 10 years preferred. one yr experience.") == 1
