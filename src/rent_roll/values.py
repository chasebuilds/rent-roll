"""Dates, months and money in whole cents, so no total ever carries float noise.

Money is read from text straight into integer cents (no float in between) and printed back
with two decimals. Rounding of a computed share (a prorated rent, a percent of rent) is half
up on the cent. Dates are ISO `YYYY-MM-DD` only.
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import date, timedelta

_MONEY = re.compile(r"^(-)?\$?(\d{1,9})(?:\.(\d{1,2}))?$")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


class ValueParseError(ValueError):
    """A cell cannot be read as the value it should be."""


def parse_cents(text: str) -> int:
    """'1,234.5' or '1234.50' or '$12' to cents. Commas between thousands are allowed."""
    s = text.strip().replace(",", "")
    m = _MONEY.match(s)
    if not m:
        raise ValueParseError(f"{text!r} is not an amount")
    sign, whole, frac = m.groups()
    cents = int(whole) * 100 + int((frac or "0").ljust(2, "0"))
    return -cents if sign and cents else cents


def parse_date(text: str) -> date:
    m = _DATE.match(text.strip())
    if not m:
        raise ValueParseError(f"{text!r} is not a date in the form YYYY-MM-DD")
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError as e:
        raise ValueParseError(f"{text!r} is not a real date") from e


def money(cents: int) -> str:
    """Cents to '$1,234.56', '-$5.00' for a credit, and never '-$0.00'."""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def plain(cents: int) -> str:
    """Cents to '1234.56' for CSV and JSON text."""
    sign = "-" if cents < 0 else ""
    c = abs(cents)
    return f"{sign}{c // 100}.{c % 100:02d}"


def dollars(cents: int) -> float:
    """Cents to a float with exactly two decimals for JSON numbers."""
    return round(cents / 100, 2) + 0.0 if cents else 0.0


def share(cents: int, num: int, den: int) -> int:
    """cents * num / den rounded half up on the cent (exact integer arithmetic)."""
    if den <= 0:
        raise ValueError("share needs a positive denominator")
    neg = cents * num < 0
    q, r = divmod(abs(cents * num), den)
    if 2 * r >= den:
        q += 1
    return -q if neg else q


def pct_of(cents: int, pct: float) -> int:
    """pct percent of an amount, half up on the cent."""
    return share(cents, round(pct * 1000), 100_000)


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def month_start(key: str) -> date:
    y, m = key.split("-")
    return date(int(y), int(m), 1)


def days_in(key: str) -> int:
    d = month_start(key)
    return monthrange(d.year, d.month)[1]


def month_end(key: str) -> date:
    return month_start(key) + timedelta(days=days_in(key) - 1)


def add_months(key: str, n: int) -> str:
    d = month_start(key)
    k = d.year * 12 + d.month - 1 + n
    return f"{k // 12:04d}-{k % 12 + 1:02d}"


def months_between(first: str, last: str) -> list[str]:
    """Every month key from first to last, inclusive."""
    out, k = [], first
    while k <= last:
        out.append(k)
        k = add_months(k, 1)
    return out


def overlap_days(a0: date, a1: date, b0: date, b1: date) -> int:
    """Days in both half-open spans [a0, a1) and [b0, b1)."""
    return max(0, (min(a1, b1) - max(a0, b0)).days)


def pct(part: float, whole: float, places: int = 1) -> float:
    """Percent rounded, 0.0 when there is nothing to divide by, never negative zero."""
    if not whole:
        return 0.0
    v = round(100 * part / whole, places)
    return 0.0 if v == 0 else v


def num(v: float | None, places: int = 1) -> str:
    """A rounded number for display: a dash when missing, never a negative zero."""
    if v is None:
        return "-"
    r = round(v, places)
    return f"{0.0 if r == 0 else r:,.{places}f}"
