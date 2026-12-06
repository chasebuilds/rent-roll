"""The ledger method: credits to rent first, payments oldest charge first, NSF reopens, aging."""

from datetime import date

import pytest
from helpers import POLICY

from rent_roll.ledger import build_account, build_accounts, running_balances
from rent_roll.model import Entry

AS_OF = date(2026, 6, 30)
_seq = [0]


def E(day, typ="charge", code="rent", amount=100000, lease="L1", ref=""):  # noqa: N802
    _seq[0] += 1
    return Entry(_seq[0], f"E{_seq[0]}", date.fromisoformat(day), lease, typ, code, amount, ref)


def acc(*rows, as_of=AS_OF):
    return build_account("L1", list(rows), as_of)


def opens(a):
    return [(c.entry.day.isoformat(), c.open) for c in a.charges if c.open]


def test_paid_in_full():
    a = acc(E("2026-06-01"), E("2026-06-03", "payment"))
    assert a.balance == 0 and a.open == 0 and opens(a) == []


def test_payment_goes_to_oldest_charge_first():
    a = acc(E("2026-04-01"), E("2026-05-01"), E("2026-06-01"), E("2026-06-05", "payment"))
    assert opens(a) == [("2026-05-01", 100000), ("2026-06-01", 100000)]


def test_partial_payment_leaves_the_rest_of_the_oldest_open():
    a = acc(E("2026-05-01"), E("2026-06-01"), E("2026-06-05", "payment", amount=150000))
    assert opens(a) == [("2026-06-01", 50000)] and a.balance == 50000


def test_same_day_rent_before_fees():
    a = acc(E("2026-06-01", code="fee", amount=5000), E("2026-06-01"),
            E("2026-06-02", "payment", amount=100000))
    assert opens(a) == [("2026-06-01", 5000)]
    assert [c.entry.code for c in a.charges] == ["rent", "fee"]


def test_late_fee_is_a_charge_that_ages():
    a = acc(E("2026-05-01"), E("2026-05-07", "late_fee", "fee", 5000),
            E("2026-05-20", "payment", amount=100000))
    assert opens(a) == [("2026-05-07", 5000)] and a.balance == 5000


def test_prepayment_is_a_credit_balance():
    a = acc(E("2026-06-01"), E("2026-06-02", "payment"), E("2026-06-28", "payment"))
    assert a.balance == -100000 and a.unapplied_cash == 100000 and a.open == 0


def test_prepayment_pays_the_next_charge():
    a = acc(E("2026-05-28", "payment"), E("2026-06-01"))
    assert a.open == 0 and a.unapplied_cash == 0 and a.charges[0].paid == 100000


def test_nsf_reopens_the_charge_from_its_own_date():
    p = E("2026-05-02", "payment")
    a = acc(E("2026-05-01"), p, E("2026-05-09", "nsf", ref=p.entry))
    assert opens(a) == [("2026-05-01", 100000)] and a.balance == 100000


def test_nsf_then_repay_with_fee():
    p = E("2026-05-02", "payment")
    a = acc(E("2026-05-01"), p, E("2026-05-09", "nsf", ref=p.entry),
            E("2026-05-09", code="fee", amount=3500), E("2026-05-14", "payment", amount=103500))
    assert a.balance == 0 and a.open == 0


def test_nsf_after_later_charges_reopens_the_oldest():
    p = E("2026-04-02", "payment")
    a = acc(E("2026-04-01"), p, E("2026-05-01"), E("2026-05-02", "payment"),
            E("2026-05-10", "nsf", ref=p.entry))
    assert opens(a) == [("2026-05-01", 100000)]


def test_concession_credit_goes_to_its_own_month():
    a = acc(E("2026-04-01"), E("2026-05-01"), E("2026-05-01", "credit", amount=15000),
            E("2026-05-03", "payment", amount=185000))
    assert [c.credited for c in a.charges] == [0, 15000] and a.open == 0


def test_concession_credit_overflow_waits_for_the_next_rent_charge():
    a = acc(E("2026-05-01", amount=50000), E("2026-05-01", "credit", amount=150000),
            E("2026-06-01"))
    assert [c.credited for c in a.charges] == [50000, 100000] and a.unapplied_credit == 0


def test_credit_without_rent_is_a_credit_balance():
    a = acc(E("2026-05-01", "credit", amount=20000))
    assert a.unapplied_credit == 20000 and a.balance == -20000


def test_fee_credit_goes_to_fees():
    a = acc(E("2026-05-01"), E("2026-05-07", "late_fee", "fee", 5000),
            E("2026-05-08", "credit", "fee", 5000))
    assert [c.credited for c in a.charges] == [0, 5000] and a.open == 100000


def test_deposits_stay_out_of_the_balance():
    a = acc(E("2026-01-01", code="deposit"), E("2026-01-01", "payment", "deposit"),
            E("2026-01-01"), E("2026-01-02", "payment"))
    assert a.balance == 0 and a.deposit_held == 100000 and len(a.charges) == 1


def test_deposit_returned_and_nsf():
    p = E("2026-01-01", "payment", "deposit")
    a = acc(p, E("2026-01-05", "nsf", "deposit", ref=p.entry))
    assert a.deposit_held == 0
    a = acc(E("2026-01-01", "payment", "deposit"), E("2026-06-20", "credit", "deposit",
                                                     40000))
    assert a.deposit_held == 60000


def test_rows_after_the_as_of_date_are_ignored():
    a = acc(E("2026-06-01"), E("2026-07-01"), E("2026-07-02", "payment"))
    assert a.balance == 100000 and len(a.charges) == 1


@pytest.mark.parametrize("day,bucket", [("2026-06-30", 0), ("2026-05-31", 0),
                                        ("2026-05-30", 1), ("2026-05-01", 1),
                                        ("2026-04-30", 2), ("2026-04-01", 2),
                                        ("2026-03-31", 3), ("2025-12-01", 3)])
def test_aging_bucket_by_days_since_charge(day, bucket):
    a = acc(E(day))
    b = a.aging(AS_OF, POLICY)
    assert b[bucket] == 100000 and sum(b) == 100000


@pytest.mark.parametrize("day,past_due", [("2026-06-30", 0), ("2026-06-26", 0),
                                          ("2026-06-25", 100000), ("2026-06-01", 100000)])
def test_past_due_after_grace(day, past_due):
    assert acc(E(day)).past_due(AS_OF, POLICY) == past_due


@pytest.mark.parametrize("day", range(1, 11))
def test_past_due_starts_the_day_a_late_fee_is_allowed(day):
    """Rent charged on the 1st is past due on exactly the days RR006 accepts a late fee."""
    from rent_roll.checks import check_ledger
    from rent_roll.model import Inputs, Lease

    as_of = date(2026, 6, day)
    x = Lease(2, "L1", "A-101", "T1", date(2026, 1, 1), date(2026, 12, 31), 100000, 0, "none",
              0, 0, False, date(2026, 1, 1), None, None, "")
    rent = E("2026-06-01")
    fee = E(as_of.isoformat(), "late_fee", "fee", 5000)
    inp = Inputs({}, [x], [rent, fee], [], as_of)
    accounts = {"L1": acc(rent, as_of=as_of)}
    fee_ok = not [f for f in check_ledger(inp, accounts, POLICY) if f.rule == "RR006"]
    assert (accounts["L1"].past_due(as_of, POLICY) > 0) == fee_ok


@pytest.mark.parametrize("rows", [
    [("2026-05-01", "charge", 100000), ("2026-05-03", "payment", 60000)],
    [("2026-05-01", "charge", 100000), ("2026-05-03", "payment", 160000)],
    [("2026-05-01", "credit", 30000), ("2026-05-01", "charge", 100000)],
    [("2026-04-01", "charge", 100000), ("2026-05-01", "charge", 100000),
     ("2026-05-02", "payment", 50000), ("2026-05-02", "credit", 70000)]])
def test_balance_is_open_less_credit(rows):
    a = acc(*(E(d, t, amount=v) for d, t, v in rows))
    assert a.balance == a.open - a.unapplied_cash - a.unapplied_credit


def test_build_accounts_gives_every_lease_an_account():
    out = build_accounts([E("2026-05-01", lease="L2")], ["L1", "L2"], AS_OF)
    assert set(out) == {"L1", "L2"} and out["L1"].balance == 0 and out["L2"].balance == 100000


def test_running_balances_skip_deposits_and_sort_by_date():
    rows = [E("2026-05-03", "payment"), E("2026-05-01"), E("2026-05-01", "payment", "deposit")]
    assert [b for _, b in running_balances(rows)] == [100000, 0]
