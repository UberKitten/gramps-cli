"""Tests for the human-date parser."""

from __future__ import annotations

import pytest

from gramps_cli.dates import DateParseError, parse_dateval


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1899", [0, 0, 1899, False]),
        ("3 Jul 1899", [3, 7, 1899, False]),
        ("3 July 1899", [3, 7, 1899, False]),
        ("Jul 1899", [0, 7, 1899, False]),
        ("1899-07-03", [3, 7, 1899, False]),
        ("1899-07", [0, 7, 1899, False]),
        ("7/1899", [0, 7, 1899, False]),
        ("03/07/1899", [7, 3, 1899, False]),  # month-first (US)
        ("15/06/1950", [15, 6, 1950, False]),  # day-first: 15 > 12
        ("June 1950", [0, 6, 1950, False]),
    ],
)
def test_parse_dateval(text: str, expected: list[object]) -> None:
    assert parse_dateval(text) == expected


def test_empty_raises() -> None:
    with pytest.raises(DateParseError):
        parse_dateval("   ")


def test_garbage_raises() -> None:
    with pytest.raises(DateParseError):
        parse_dateval("sometime last spring")


def test_unknown_month_name_raises() -> None:
    with pytest.raises(DateParseError):
        parse_dateval("3 Smarch 1899")
