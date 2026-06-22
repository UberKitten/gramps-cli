"""Parse human date strings into a Gramps ``dateval``.

Gramps stores a date as ``dateval = [day, month, year, slash]`` where a 0
component means "unknown". The API computes ``sortval``/``year`` from this on
write, so we only need to produce the ``dateval`` list.

Supported inputs (case-insensitive):

* ``"1899"``                 -> ``[0, 0, 1899, False]``  (year only)
* ``"7/1899"`` / ``"1899-07"`` -> ``[0, 7, 1899, False]`` (month + year)
* ``"3 Jul 1899"``           -> ``[3, 7, 1899, False]``
* ``"1899-07-03"``           -> ``[3, 7, 1899, False]``
* ``"03/07/1899"``           -> ``[3, 7, 1899, False]`` (day/month/year)

Ambiguous numeric ``M/D/YYYY`` vs ``D/M/YYYY`` is resolved as day-first only
when the first field is > 12; otherwise month-first (US convention), matching
how the source charts were written.
"""

from __future__ import annotations

import re

_MONTHS = {
    name: num
    for num, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ],
        start=1,
    )
    for name in names
}

type DateVal = list[object]


class DateParseError(ValueError):
    """Raised when a date string cannot be parsed."""


def parse_dateval(text: str) -> DateVal:
    """Parse a human date string into ``[day, month, year, False]``."""
    raw = text.strip()
    if not raw:
        raise DateParseError("empty date")
    for parser in (_parse_iso, _parse_month_name, _parse_numeric, _parse_year_only):
        result = parser(raw)
        if result is not None:
            return result
    raise DateParseError(f"could not parse date {text!r}")


def _val(day: int, month: int, year: int) -> DateVal:
    return [day, month, year, False]


def _parse_year_only(raw: str) -> DateVal | None:
    if re.fullmatch(r"\d{3,4}", raw):
        return _val(0, 0, int(raw))
    return None


def _parse_iso(raw: str) -> DateVal | None:
    m = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", raw)
    if not m:
        return None
    year = int(m.group(1))
    month = int(m.group(2))
    day = int(m.group(3)) if m.group(3) else 0
    return _val(day, month, year)


def _parse_month_name(raw: str) -> DateVal | None:
    m = re.fullmatch(r"(?:(\d{1,2})\s+)?([A-Za-z]+)\.?\s+(\d{3,4})", raw)
    if not m:
        return None
    month = _MONTHS.get(m.group(2).lower())
    if month is None:
        return None
    day = int(m.group(1)) if m.group(1) else 0
    return _val(day, month, int(m.group(3)))


def _parse_numeric(raw: str) -> DateVal | None:
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{3,4})", raw)
    if m:
        first, second, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        # day-first only when unambiguous (first field can't be a month)
        if first > _MAX_MONTH:
            return _val(first, second, year)
        return _val(second, first, year)
    m = re.fullmatch(r"(\d{1,2})[/-](\d{3,4})", raw)  # month/year
    if m:
        return _val(0, int(m.group(1)), int(m.group(2)))
    return None


_MAX_MONTH = 12
