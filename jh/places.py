"""Which country a job's location names, and where a remote job can be done from. Pure; a small word table.

A name the table misses leaves the country unknown (scored neutral, never excluded); the agent then sets it with
`jh set JOB country=XX`, and adds the name here when it keeps coming back."""

import re

# ISO code -> lowercase words that name the country or one of its cities. Whole words only.
COUNTRY_WORDS = {
    "IN": ("india", "bengaluru", "bangalore", "pune", "hyderabad", "mumbai", "delhi", "new delhi", "gurgaon", "gurugram",
           "noida", "chennai", "kolkata", "ahmedabad", "jaipur", "kochi", "trivandrum", "thiruvananthapuram",
           "coimbatore", "chandigarh", "indore", "mysore", "mysuru", "navi mumbai", "thane", "ajmer"),
    "US": ("united states", "usa", "u.s.", "us", "san francisco", "new york", "seattle", "mountain view",
           "palo alto", "menlo park", "sunnyvale", "san jose", "boston", "austin", "chicago", "los angeles",
           "washington", "atlanta", "denver", "redmond", "cupertino", "san mateo", "mclean"),
    "GB": ("united kingdom", "uk", "england", "london", "manchester", "cambridge", "edinburgh"),
    "IE": ("ireland", "dublin"),
    "NL": ("netherlands", "amsterdam", "rotterdam", "eindhoven", "the hague"),
    "DE": ("germany", "berlin", "munich", "münchen", "hamburg", "frankfurt", "stuttgart"),
    "FR": ("france", "paris"),
    "SE": ("sweden", "stockholm", "gothenburg"),
    "DK": ("denmark", "copenhagen"),
    "FI": ("finland", "helsinki"),
    "ES": ("spain", "madrid", "barcelona"),
    "PT": ("portugal", "lisbon"),
    "PL": ("poland", "warsaw", "krakow", "kraków"),
    "CH": ("switzerland", "zurich", "zürich", "geneva", "lausanne", "basel"),
    "AE": ("united arab emirates", "uae", "dubai", "abu dhabi"),
    "SG": ("singapore",),
    "MY": ("malaysia", "kuala lumpur", "petaling jaya", "cyberjaya", "penang", "selangor", "johor bahru"),
    "JP": ("japan", "tokyo", "osaka", "kyoto"),
    "CA": ("canada", "toronto", "vancouver", "montreal", "ottawa"),
    "AU": ("australia", "sydney", "melbourne"),
}
ANYWHERE = ("anywhere", "worldwide", "global", "globally", "any location", "any country")


def has_word(text, word):
    return re.search(rf"(?<![\w.]){re.escape(word)}(?![\w])", text) is not None


def country_of(location):
    """The ISO code of the first country the location names, by position in the text; None when none is named."""
    text = (location or "").lower()
    found = []
    for code, words in COUNTRY_WORDS.items():
        for word in words:
            match = re.search(rf"(?<![\w.]){re.escape(word)}(?![\w])", text)
            if match:
                found.append((match.start(), code))
    return min(found)[1] if found else None


def remote_scope_of(location):
    """Where a remote job can be done from: "anywhere", a country code, or None when the text does not say."""
    text = (location or "").lower()
    if any(has_word(text, word) for word in ANYWHERE):
        return "anywhere"
    return country_of(location)
