"""Circular-number helpers shared by scripts and the later pipeline."""
from __future__ import annotations

import re


def norm_id(s: str) -> str:
    """Lowercase, strip whitespace and a leading 'sebi/' so different formats compare equal."""
    s = re.sub(r"\s+", "", str(s)).lower()
    return s[5:] if s.startswith("sebi/") else s


def build_dept_regex(codes: set[str]) -> re.Pattern[str]:
    """Regex matching the first known department code inside a circular number."""
    alts = "|".join(sorted((re.escape(c) for c in codes), key=len, reverse=True))
    return re.compile(rf"(?<![A-Z0-9])({alts})(?![A-Z0-9])")


def dept_from_number(number: str, pattern: re.Pattern[str]) -> str | None:
    """Return the first department code found in the number, or None."""
    m = pattern.search(str(number).upper())
    return m.group(1) if m else None