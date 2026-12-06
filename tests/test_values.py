"""Money in cents, dates, months and percents: exact, half up, never negative zero."""

from datetime import date

import pytest

from rent_roll.values import (
    ValueParseError,
    add_months,
    days_in,
    dollars,
    money,
    month_end,
    month_key,
    months_between,
    num,
    overlap_days,
    parse_cents,
    parse_date,
    pct,
    pct_of,
    plain,
    share,
)


@pytest.mark.parametrize("text,cents", [
    ("0", 0), ("0.00", 0), ("1", 100), ("1.5", 150), ("1.05", 105), ("12.34", 1234),
    ("1,234.56", 123456), ("$75.00", 7500), ("  42.10 ", 4210), ("-5.00", -500),
    ("-0.00", 0), ("999999999.99", 99999999999), ("0.1", 10), ("0.01", 1), ("1000", 100000),
    ("-$3.20", -320)])
def test_parse_cents(text, cents):
    assert parse_cents(text) == cents


@pytest.mark.parametrize("text", ["", "abc", "1.234", "1O5.00", "1..2", "1.2.3", "$", "--1",
                                  "1e3", "nan", "inf", "12,34.5x", ".5"])
def test_parse_cents_rejects(text):
    with pytest.raises(ValueParseError):
        parse_cents(text)


def test_parse_cents_never_goes_through_float():
    assert parse_cents("0.29") == 29 and parse_cents("1.15") == 115 and parse_cents("4.35") == 435


@pytest.mark.parametrize("cents,text", [
    (0, "$0.00"), (1, "$0.01"), (100, "$1.00"), (123456, "$1,234.56"), (-500, "-$5.00"),
    (-1, "-$0.01"), (100000000, "$1,000,000.00"), (99, "$0.99")])
def test_money(cents, text):
    assert money(cents) == text


@pytest.mark.parametrize("cents,text", [(0, "0.00"), (5, "0.05"), (-1250, "-12.50"),
                                        (123456, "1234.56")])
def test_plain(cents, text):
    assert plain(cents) == text


@pytest.mark.parametrize("cents,value", [(0, 0.0), (1, 0.01), (-150, -1.5), (123456, 1234.56),
                                         (10, 0.1), (29, 0.29)])
def test_dollars_are_exact_two_decimals(cents, value):
    assert dollars(cents) == value and repr(dollars(cents)) == repr(value)


def test_dollars_never_negative_zero():
    assert str(dollars(0)) == "0.0"


@pytest.mark.parametrize("cents,n,d,out", [
    (100000, 15, 30, 50000), (100000, 1, 3, 33333), (100000, 2, 3, 66667), (1, 1, 2, 1),
    (3, 1, 2, 2), (100000, 31, 31, 100000), (0, 5, 7, 0), (-100, 1, 3, -33), (-101, 1, 2, -51),
    (123456, 17, 30, 69958)])
def test_share_rounds_half_up(cents, n, d, out):
    assert share(cents, n, d) == out


def test_share_needs_positive_denominator():
    with pytest.raises(ValueError):
        share(100, 1, 0)


@pytest.mark.parametrize("cents,p,out", [(100000, 10, 10000), (125000, 10, 12500),
                                         (133333, 5, 6667), (0, 10, 0), (100, 12.5, 13)])
def test_pct_of(cents, p, out):
    assert pct_of(cents, p) == out


@pytest.mark.parametrize("text,d", [("2026-01-31", date(2026, 1, 31)),
                                    ("2024-02-29", date(2024, 2, 29)),
                                    (" 2026-10-01 ", date(2026, 10, 1))])
def test_parse_date(text, d):
    assert parse_date(text) == d


@pytest.mark.parametrize("text", ["2026-02-30", "2026-13-01", "2026/03/01", "03/01/2026",
                                  "2026-3-1", "", "2026-00-10", "2025-02-29", "20260301",
                                  "2026-03-01T00:00"])
def test_parse_date_rejects(text):
    with pytest.raises(ValueParseError):
        parse_date(text)


@pytest.mark.parametrize("key,n,out", [("2026-01", 1, "2026-02"), ("2026-12", 1, "2027-01"),
                                       ("2026-01", -1, "2025-12"), ("2026-06", 18, "2027-12"),
                                       ("2026-03", 0, "2026-03"), ("2026-01", -13, "2024-12")])
def test_add_months(key, n, out):
    assert add_months(key, n) == out


@pytest.mark.parametrize("key,n", [("2026-01", 31), ("2026-02", 28), ("2024-02", 29),
                                   ("2026-04", 30), ("2026-12", 31)])
def test_days_in(key, n):
    assert days_in(key) == n and month_end(key).day == n


def test_month_key_and_range():
    assert month_key(date(2026, 3, 9)) == "2026-03"
    assert months_between("2025-11", "2026-02") == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert months_between("2026-02", "2026-01") == []


@pytest.mark.parametrize("a0,a1,b0,b1,n", [
    (date(2026, 1, 1), date(2026, 2, 1), date(2026, 1, 15), date(2026, 3, 1), 17),
    (date(2026, 1, 1), date(2026, 1, 10), date(2026, 1, 10), date(2026, 1, 20), 0),
    (date(2026, 1, 1), date(2026, 1, 10), date(2026, 2, 1), date(2026, 2, 20), 0),
    (date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 1), date(2026, 2, 1), 1)])
def test_overlap_days(a0, a1, b0, b1, n):
    assert overlap_days(a0, a1, b0, b1) == n


@pytest.mark.parametrize("part,whole,out", [(1, 3, 33.3), (2, 3, 66.7), (0, 0, 0.0),
                                            (5, 0, 0.0), (-0.0001, 1, 0.0), (1, 1, 100.0)])
def test_pct(part, whole, out):
    v = pct(part, whole)
    assert v == out and str(v) != "-0.0"


@pytest.mark.parametrize("v,places,out", [(None, 1, "-"), (-0.04, 1, "0.0"), (1234.56, 1,
                                                                             "1,234.6"),
                                          (2.0, 2, "2.00"), (-1.25, 1, "-1.2")])
def test_num_never_negative_zero(v, places, out):
    assert num(v, places) == out
