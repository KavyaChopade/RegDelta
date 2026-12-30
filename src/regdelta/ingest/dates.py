"""Date helpers for SEBI circulars: header dates, URL month, number year, family key."""
from __future__ import annotations

import re
from datetime import date

_MON3 = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTH = (r"january|february|march|april|may|june|july|august|september|october|november|december|"
          r"sept|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec")
_YEAR = r"((?:19|20)\d{2})"
_SEP = r"(?:,\s*|\s+)"  # ', ' or ',' or whitespace between day and year ("June 23,2023" occurs)
_MDY = re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?{_SEP}{_YEAR}\b", re.I)
_DMY = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH})\.?{_SEP}{_YEAR}\b", re.I)
# Every "label ... (?=(.{0,N}))" pattern uses a zero-width lookahead so that consecutive labels
# are not swallowed by the previous match (finditer matches never overlap).
_ISSUED = re.compile(r"issued\s+on\s*:\s*(?=(.{0,40}))", re.I | re.S)  # colon required: body text also says "issued on"
_UPDATED = re.compile(
    r"(?:last\s+updated|updated)\s+(?:on|as\s+on|up\s*to|upto)\s*:?\s*(?=(.{0,40}))", re.I | re.S)
_CUTOFF = re.compile(r"issued\s+(?:till|until|up\s*to|upto)\s+(?=(.{0,40}))", re.I | re.S)
_DATED = re.compile(r"\bdated\s*:?\s*(?=(.{0,32}))", re.I | re.S)
_URL_MONTH = re.compile(r"/([a-z]{3})-((?:19|20)\d{2})/")


def parse_date(text: str, max_start: int | None = None) -> date | None:
    """Earliest date in text ('July 11, 2023', '30 January 2026', 'June 23,2023'); None if absent."""
    best = None
    for rx, order in ((_MDY, "mdy"), (_DMY, "dmy")):
        m = rx.search(text)
        if m and (max_start is None or m.start() <= max_start):
            if best is None or m.start() < best[0]:
                best = (m.start(), m, order)
    if best is None:
        return None
    _, m, order = best
    mon, day, year = (m.group(1), m.group(2), m.group(3)) if order == "mdy" else (m.group(2), m.group(1), m.group(3))
    try:
        return date(int(year), _MON3[mon.lower()[:3]], int(day))
    except ValueError:
        return None


def extract_header_dates(text: str, short: int = 500, long: int = 4000) -> dict[str, date | None]:
    """Read 'Issued on:', 'Last updated on' (first `short` chars) and the consolidation cutoff (first `long`)."""
    head, body = text[:short], text[:long]
    m = _ISSUED.search(head)
    issued = parse_date(m.group(1), 3) if m else None
    m = _UPDATED.search(head)
    updated = parse_date(m.group(1), 3) if m else None
    cutoffs = [d for d in (parse_date(x.group(1), 3) for x in _CUTOFF.finditer(body)) if d]
    return {"issued_on": issued, "last_updated": updated, "cutoff": max(cutoffs) if cutoffs else None}


def latest_dated_ref(text: str, lo: date = date(1990, 1, 1), hi: date = date(2026, 12, 31)) -> date | None:
    """Latest date that follows the word 'dated' (citations); effective-from dates are ignored."""
    best = None
    for m in _DATED.finditer(text):
        d = parse_date(m.group(1), 3)
        if d and lo <= d <= hi and (best is None or d > best):
            best = d
    return best


def number_year(number: str, max_year: int = 2026) -> int | None:
    """Year inside a circular number: the last standalone 4-digit token between 1990 and max_year."""
    years = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", str(number))]
    years = [y for y in years if 1990 <= y <= max_year]
    return years[-1] if years else None


def url_month_year(url: object) -> tuple[int, int] | None:
    """(year, month) from a SEBI page URL such as .../jan-2026/..., else None."""
    m = _URL_MONTH.search(str(url).lower())
    if not m or m.group(1) not in _MON3:
        return None
    return int(m.group(2)), _MON3[m.group(1)]


def work_key_from_url(url: object) -> str | None:
    """Family key: the page slug without the numeric id and without a trailing '-updated-'."""
    m = re.search(r"/([^/]+)_\d+\.html$", str(url))
    if not m:
        return None
    slug = re.sub(r"-updated-?$", "", m.group(1))
    return slug.strip("-") or None