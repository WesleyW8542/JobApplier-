"""Posted pay: read a USD amount or range and its period from a posting.

Deterministic and conservative. The structured salary field is read leniently (a bare
"$150K - $180K" is clearly annual). Descriptions only count when an amount carries a "$" or
"USD" and has an explicit period right after it, so "$10M in funding" is never mistaken for
pay. Other currencies are ignored rather than converted.
"""

import re
from dataclasses import dataclass

HOURS = {"hour": 1.0, "week": 40.0, "month": 2080 / 12, "year": 2080.0}

_RANGE = re.compile(
    r"(?P<c1>US\s?\$|\$|USD\s*)?\s*"
    r"(?P<a1>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\s*(?P<k1>[kK]\b)?"
    r"(?:\s*(?:-|–|—|to)\s*(?P<c2>US\s?\$|\$|USD\s*)?\s*"
    r"(?P<a2>\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)\s*(?P<k2>[kK]\b)?)?"
)
_PREFIX = r"^\W{0,3}(?:USD\s*)?(?:per|an|a|/)?\s*"
_PERIODS = (
    ("hour", re.compile(_PREFIX + r"(?:hour|hourly|hr)\b", re.I)),
    ("year", re.compile(_PREFIX + r"(?:year|yearly|annual|annually|yr)\b", re.I)),
    ("month", re.compile(_PREFIX + r"(?:month|monthly|mo)\b", re.I)),
    ("week", re.compile(_PREFIX + r"(?:week|weekly|wk)\b", re.I)),
)
_OTHER_CURRENCY = re.compile(r"[€£¥₹]|\b(?:EUR|GBP|CAD|AUD|INR|JPY|CHF|SGD)\b")
# Hourly-equivalent bounds for something to count as pay at all.
_MIN_HOURLY, _MAX_HOURLY = 5.0, 1000.0


@dataclass(frozen=True)
class Pay:
    low: float
    high: float
    period: str  # hour | week | month | year
    source: str  # the text it was read from, for citations

    @property
    def hourly_low(self) -> float:
        return self.low / HOURS[self.period]

    @property
    def hourly_high(self) -> float:
        return self.high / HOURS[self.period]

    def label(self) -> str:
        amount = money(self.low)
        if self.high != self.low:
            amount += f"–{money(self.high)}"
        return f"{amount} per {self.period}"


def money(value: float) -> str:
    if value >= 1000:
        return f"${value:,.0f}"
    return f"${value:,.2f}".removesuffix(".00")


def _number(digits: str, k: str | None) -> float:
    value = float(digits.replace(",", ""))
    return value * 1000 if k else value


def _period_after(text: str) -> str | None:
    for name, rx in _PERIODS:
        if rx.match(text):
            return name
    return None


def _guess_period(high: float) -> str | None:
    if high < 300:
        return "hour"
    if 1000 <= high < 15000:
        return "month"
    if high >= 15000:
        return "year"
    return None


def _matches(text: str, *, strict: bool) -> list[tuple[Pay, int]]:
    found = []
    for m in _RANGE.finditer(text):
        if strict and not (m.group("c1") or m.group("c2")):
            continue
        low = _number(m.group("a1"), m.group("k1"))
        high = _number(m.group("a2"), m.group("k2") or m.group("k1")) if m.group("a2") else low
        if m.group("k2") and not m.group("k1") and low < 1000:
            low *= 1000  # "$150 - $180K"
        low, high = min(low, high), max(low, high)
        period = _period_after(text[m.end() :]) or (None if strict else _guess_period(high))
        if period is None:
            continue
        pay = Pay(low, high, period, "")
        if _MIN_HOURLY <= pay.hourly_low and pay.hourly_high <= _MAX_HOURLY:
            found.append((pay, m.start()))
    return found


def parse_pay(salary_text: str | None, description: str | None = None) -> Pay | None:
    """Posted USD pay for a job, from its salary field first, then its description."""
    for text, strict in ((salary_text, False), (description, True)):
        if not text:
            continue
        text = text[:20000]
        if _OTHER_CURRENCY.search(text) and "$" not in text:
            continue
        found = _matches(text, strict=strict)
        if not found:
            continue
        hourly = [f for f in found if f[0].period == "hour"]
        if hourly and len(hourly) < len(found):
            found = hourly  # e.g. a salary for full-time staff plus the intern hourly rate
        pays = [p for p, _ in found]
        if len({p.period for p in pays}) == 1:
            low, high, period = min(p.low for p in pays), max(p.high for p in pays), pays[0].period
        else:  # mixed periods (e.g. hourly and annual): compare as hourly
            low, high, period = (
                min(p.hourly_low for p in pays),
                max(p.hourly_high for p in pays),
                "hour",
            )
        start = found[0][1]
        source = text if not strict else text[max(0, start - 80) : start + 120]
        return Pay(round(low, 2), round(high, 2), period, " ".join(source.split())[:300])
    return None
