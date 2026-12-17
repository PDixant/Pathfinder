"""Finding who to write to without Hunter: posting addresses, company websites and addresses from names."""
import pytest

from jobwatcher import contacts as c


@pytest.mark.parametrize("text, found", [
    ("Send your resume to jane.doe@acme.com today.", ["jane.doe@acme.com"]),
    ("Email jane [at] acme [dot] com or bob (at) acme.io", ["jane@acme.com", "bob@acme.io"]),
    ("Write to sam at acme dot co dot uk with a link.", ["sam@acme.co.uk"]),
    ("Work at Acme. Look at acme.com and meet the team at dinner.", []),
    ("If you need an accommodation, email careers@acme.com.", []),
    ("Beware of scams: we only write from recruiting@acme.com.", []),
    ("Contact privacy@acme.com or accommodations@acme.com", []),
    ("Apply: acme.hiring@gmail.com", []),
    ("jobs@acme.com, JOBS@acme.com.", ["jobs@acme.com"]),
    ("", []), (None, [])])
def test_addresses_meant_for_applicants(text, found):
    assert c.posting_emails(text) == found


def test_who_a_posting_address_is():
    assert (c.from_posting("jane.doe@acme.com")["name"], c.from_posting("jane.doe@acme.com")["kind"]) == ("Jane Doe", "in the posting")
    assert c.from_posting("careers@acme.com")["kind"] == "team inbox"
    assert c.from_posting("jdoe@acme.com")["name"] == "jdoe@acme.com"  # never a made-up name


def test_a_companys_own_website():
    assert c.domain_in("Real emails come from @acme.com. Agency: x@otherfirm.com", "Acme Inc") == "acme.com"
    assert c.domain_in("Write to x@otherfirm.com", "Acme") is None
    assert c.domain_in("jobs@mail.acme.co.uk", "Acme") == "acme.co.uk"
    assert not c.belongs("gemini.com", "Gem") and c.belongs("gem.com", "Gem") and c.belongs("frontapp.com", "Front")
    assert c.careers_only("acmecareers.com", "Acme") and not c.careers_only("jobber.com", "Jobber") and not c.careers_only("acme.com", "Acme")
    assert c.clean_domain("https://www.Acme.com/careers?x=1") == "acme.com" and c.clean_domain("not a site") is None


def test_addresses_from_a_name():
    assert c.name_parts("Zoë O'Brien-Smith") == ("zoe", "obriensmith") and c.name_parts("Łukasz  van der Berg") == ("lukasz", "berg")
    g = c.guesses("Jane Doe", "acme.com", "{f}{last}")
    assert g[0] == {"email": "jdoe@acme.com", "known": True} and g[1] == {"email": "jane.doe@acme.com", "known": False}
    assert [x["email"] for x in c.guesses("Jane", "acme.com")] == ["jane@acme.com"]
    assert c.guesses("Jane Doe", None) == [] == c.guesses("", "acme.com")
    assert c.format_of([{"name": "Ada Lo", "email": "alo@a.com"}, {"name": "Bo Li", "email": "bli@a.com"},
                        {"name": "Cy Um", "email": "cy@a.com"}]) == "{f}{last}"
    assert c.format_of([{"name": "careers@a.com", "email": "careers@a.com"}]) is None
