"""Location preferences: US states match by full name or postal code, as whole words.

Postings write places as "San Francisco, CA", "New York, NY, United States" or
"Remote in USA; Boston, MA". A preference of "California" should match the first, and a
plain substring search for "CA" would also hit "Chicago" or "Jamaica". So a state expands
to word-bounded patterns; any other preference (a city) keeps substring matching.
The same pattern text works in Python ``re`` and in PostgreSQL ``~*``.
"""

import re

US_STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC",
    "Florida": "FL", "Georgia": "GA", "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL",
    "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY", "Louisiana": "LA",
    "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA", "Michigan": "MI",
    "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ",
    "New Mexico": "NM", "New York": "NY", "North Carolina": "NC", "North Dakota": "ND",
    "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR", "Pennsylvania": "PA",
    "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD", "Tennessee": "TN",
    "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}  # fmt: skip
_BY_KEY = {k.lower(): (k, v) for k, v in US_STATES.items()} | {
    v.lower(): (k, v) for k, v in US_STATES.items()
}
# Common shorthand postings use instead of the state.
_EXTRA = {"NY": ["NYC"], "CA": ["Bay Area", "Silicon Valley"], "DC": ["Washington, DC"]}


def _word(text: str) -> str:
    return rf"(^|[^a-z0-9]){re.escape(text.lower())}([^a-z0-9]|$)"


def state_patterns(term: str) -> list[str] | None:
    """Word-bounded regexes for a US state name or code; None for anything else."""
    found = _BY_KEY.get(term.strip().lower())
    if found is None:
        return None
    name, code = found
    # "Washington" alone would also match Washington, DC: require the state's code there.
    names = [] if name == "Washington" else [name]
    # A bare code is ambiguous in prose, so it must follow a comma ("Austin, TX").
    patterns = [_word(n) for n in [*names, *_EXTRA.get(code, [])]]
    patterns.append(rf",\s*{code.lower()}([^a-z0-9]|$)")
    return patterns


def matches(location: str, term: str) -> bool | None:
    """Whether a posting's location matches a state preference; None if not a state."""
    patterns = state_patterns(term)
    if patterns is None:
        return None
    text = location.lower()
    return any(re.search(p, text) for p in patterns)
