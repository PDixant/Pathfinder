"""Which countries your places are in, so Workday can be asked for just those.

Only certain answers count. If one of your places isn't known here, places_in_countries says None
and everything is read, so a job is never missed because a city wasn't on the list."""
from __future__ import annotations

import re

US, CANADA, MEXICO = "united states", "canada", "mexico"

_NAMES = """afghanistan albania algeria andorra angola argentina armenia australia austria azerbaijan bahamas bahrain
bangladesh barbados belarus belgium belize benin bermuda bhutan bolivia botswana brazil brunei bulgaria cambodia
cameroon canada chile china colombia croatia cuba cyprus czechia denmark ecuador egypt estonia ethiopia fiji finland
france gabon gambia germany ghana greece guatemala guyana haiti honduras hungary iceland india indonesia iran iraq
ireland israel italy jamaica japan kazakhstan kenya kosovo kuwait kyrgyzstan laos latvia liberia libya liechtenstein
lithuania luxembourg madagascar malawi malaysia maldives mali malta mauritius mexico moldova monaco mongolia
montenegro morocco mozambique myanmar namibia nepal netherlands nicaragua niger nigeria norway oman pakistan panama
paraguay peru philippines poland portugal qatar romania russia rwanda senegal serbia singapore slovakia slovenia
somalia spain sudan suriname sweden switzerland syria taiwan tajikistan tanzania thailand togo tunisia turkey
turkmenistan uganda ukraine uruguay uzbekistan venezuela vietnam yemen zambia zimbabwe"""
COUNTRIES = {n: n for n in _NAMES.split()}  # Georgia is left out: it's also a US state
COUNTRIES.update({
    "united states": US, "united states of america": US, "us": US, "usa": US, "u s": US, "u s a": US,
    "can": CANADA, "méxico": MEXICO, "united kingdom": "united kingdom", "uk": "united kingdom", "gb": "united kingdom",
    "great britain": "united kingdom", "england": "united kingdom", "scotland": "united kingdom",
    "czech republic": "czechia", "korea": "south korea", "south korea": "south korea", "korea republic of": "south korea",
    "republic of korea": "south korea", "new zealand": "new zealand", "south africa": "south africa",
    "saudi arabia": "saudi arabia", "united arab emirates": "united arab emirates", "uae": "united arab emirates",
    "hong kong": "hong kong", "macau": "macau", "sri lanka": "sri lanka", "costa rica": "costa rica",
    "puerto rico": "puerto rico", "dominican republic": "dominican republic", "el salvador": "el salvador",
    "russian federation": "russia", "viet nam": "vietnam", "türkiye": "turkey", "turkiye": "turkey",
    "ivory coast": "ivory coast", "papua new guinea": "papua new guinea", "bosnia and herzegovina": "bosnia",
    "north macedonia": "north macedonia", "trinidad and tobago": "trinidad and tobago", "the netherlands": "netherlands"})

_US = """alabama alaska arizona arkansas california colorado connecticut delaware florida hawaii idaho illinois indiana
iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska
nevada ohio oklahoma oregon pennsylvania tennessee texas utah vermont virginia washington wisconsin wyoming american
al ak az ar co ct de fl ga hi id il in ia ks ky la me md ma mi mn ms mo mt ne nv nh nj nm ny nc nd oh ok or pa ri sc sd
tn tx ut vt va wa wv wi wy dc sf nyc seattle bellevue redmond kirkland tacoma spokane oakland irvine cupertino sunnyvale
austin dallas houston denver boulder chicago boston atlanta miami tampa orlando philadelphia pittsburgh phoenix detroit
minneapolis nashville charlotte raleigh durham baltimore sacramento fremont berkeley pasadena brooklyn manhattan"""
_US_LONG = """new hampshire|new jersey|new mexico|new york|north carolina|north dakota|rhode island|south carolina
south dakota|west virginia|washington dc|district of columbia|san francisco|bay area|san francisco bay area|los angeles
san jose|san diego|palo alto|mountain view|menlo park|santa clara|redwood city|santa monica|new york city|salt lake city
silicon valley|san mateo|south san francisco|foster city|santa barbara|long beach|culver city|las vegas|kansas city
st louis|san antonio|fort worth|el segundo"""
_CANADA = """ontario quebec québec alberta manitoba saskatchewan yukon nunavut canadian bc on qc ab mb sk ns nb nl pei
toronto ottawa waterloo kitchener mississauga brampton markham guelph vancouver burnaby victoria kelowna surrey richmond
coquitlam montreal montréal calgary edmonton halifax winnipeg regina saskatoon oakville vaughan burlington
gatineau laval fredericton moncton nanaimo kanata gta kw langley"""
_CANADA_LONG = """british columbia|nova scotia|new brunswick|prince edward island|north vancouver|west vancouver
greater toronto area|richmond hill|quebec city|newfoundland and labrador|northwest territories|new westminster
port coquitlam|kitchener waterloo|greater vancouver|metro vancouver"""


def _words(text):
    return [w.strip() for line in text.splitlines() for w in line.split("|") if w.strip()]


PLACES = {**{w: {US} for w in _US.split() + _words(_US_LONG)},
          **{w: {CANADA} for w in _CANADA.split() + _words(_CANADA_LONG)},
          "ca": {US, CANADA},  # California or Canada
          "north america": {US, CANADA, MEXICO}, "americas": {US, CANADA, MEXICO}}
# Cities with a namesake over the border: both countries are asked for.
PLACES.update({w: {US, CANADA} for w in ("richmond", "burlington", "surrey", "victoria", "vancouver", "waterloo")})


def _plain(text):
    return " ".join(re.sub(r"[^\w\s]|_", " ", (text or "").lower()).split())


def country_of(text):
    """The country this names, or None."""
    return COUNTRIES.get(_plain(text))


def places_in_countries(regions):
    """Every country your places are in, or (None, the place it doesn't know)."""
    out = set()
    for region in regions:
        for place in region.get("match") or []:
            name = " ".join(w for w in _plain(place).split() if w != "remote")
            if not name:
                continue  # "Remote" on its own names no country
            if name in COUNTRIES:
                out.add(COUNTRIES[name])
            elif name in PLACES:
                out |= PLACES[name]
            else:
                return None, place
    return (out or None), ""


ANYWHERE = {"anywhere", "worldwide", "global", "international"}


def scoping_countries(cfg):
    """I05: the countries a provider's own country filter may be narrowed to, or (None, why) to read everything.

    Narrowing is only safe when every job your settings could keep is in those countries. A bare "Remote" place (any
    remote job, wherever its posting is filed), a remote preference with no country ("Anywhere"), or a place this
    module can't place in a country all mean it is not: those jobs can sit under any country's filter."""
    def remote_any(place):
        words = _plain(str(place).lstrip("=")).split()
        return bool(words) and all(w == "remote" or w in ANYWHERE for w in words)

    regions = cfg.get("regions") or []
    for region in regions:
        for place in region.get("match") or []:
            if remote_any(place):
                return None, f"\"{place}\" keeps remote jobs from any country"
    countries, unknown = places_in_countries(regions)
    if countries is None:
        return None, f"Pathfinder doesn't know which country \"{unknown}\" is in" if unknown else "no country is named"
    extra = []
    for key in ("onsite_cities", "remote_regions"):
        for place in cfg.get(key) or []:
            if key == "remote_regions" and remote_any(place):
                return None, f"remote jobs from \"{place}\" are kept"
            extra.append(str(place).lstrip("="))
    if extra:
        more, unknown = places_in_countries([{"match": extra}])
        if more is None:
            return None, f"Pathfinder doesn't know which country \"{unknown}\" is in" if unknown else "no country is named"
        countries = countries | more
    return countries, ""
